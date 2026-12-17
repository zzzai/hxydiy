"""管理后台 V2：房间/技师/项目/商品/标签/分层/自动化 — 完整 CRUD

权限：admin 可读写，staff 只读。所有写操作记录 AuditLog。
"""

from datetime import UTC, date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from copy import deepcopy
import csv
import hashlib
import hmac
import io
import json
import re
import unicodedata
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, ValidationError, field_validator, model_validator
from sqlalchemy import case, delete, select, func as sa_func, and_, exists, literal, or_, union, union_all
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.domain.learning_content import applies_to_store
from app.models.membership import MembershipCard
from app.domain.membership_entitlements import has_membership, legacy_membership_active
from app.schemas.member_cards import MembershipExplanation, MemberCardFactUpdate
from app.core.config import settings

from app.api.admin import _current_staff, _require_marketing_read, _summary_utc, hash_password, normalize_staff_role
from app.db.session import get_db
from app.domain.coupon_issuance import coupon_budget_exhausted, lock_coupon_template, try_issue_coupon
from app.domain.coupon_redeem import create_poster_token
from app.domain.service_portions import PortionAction, change_portion, portions_view
from app.domain.service_record_status import pending_record_summary
from app.services.operating_review import operating_review
from app.services.review_metrics import review_totals
from app.models import (
    CouponTemplate, UserCoupon, CouponPosterLink, MemberPlan, Recharge,
    LearningCourseVersion, StaffLearningAssignment, StaffLearningEvent,
    Project, PriceBook, Addon, Product, Store, SelectionChangeRequest, SelectionRevision, SelectionSession, ServiceFeedback, VisitFeedback, ServiceLine, PageContent, PageContentVersion,
    EventLog, Order, OrderEvent, User, AuditLog, Staff, StaffScopeAssignment, PositionOccupancy,
    MembershipBenefitGrant, CustomerTrustedDevice, MembershipCode,
    CustomerProfileCurrent, CustomerProfileRecord,
    ProjectCatalogVersion, ProjectOptionChoice, ProjectOptionGroup,
    TechnicianInvite, OperationalException, Technician, TechnicianLeaveRequest, TechnicianShift,
)
from app.domain.catalog_options import CatalogDomainError, copy_catalog_version_graph, lock_catalog_projects
from app.domain.membership_pricing import price_book_snapshot
from app.domain.customer_operational_tags import customer_tag_ids, tagged_user_ids
from app.domain.occupancy import audit_occupancy, occupancy_view, release_occupancy
from app.domain.staff_capabilities import staff_capabilities
from app.services.customer_membership import explain_store_card
from app.services.customer_profile_projection import rebuild_customer_profile_current
from app.services.member_sync_receipts import load_member_sync_receipts
from app.services.store_lifecycle import build_store_opening_check, enforce_store_opening_check, validate_store_can_close, validate_store_transition
from app.models.operations import Room, Technician
from app.models.customer_tag_contribution import CustomerTagContribution
from app.models.room_assign import RoomAssignment
from app.models.service import ServiceAssignment, ServiceOrder, Visit
from app.models.scrm import (
    CustomerTag, CustomerTagRelation, CustomerSegment,
    AutomationRule, AutomationLog,
)
from app.schemas.profile import ProfileRecordCreate
from app.schemas.catalog import ProductDetailModule
from app.schemas.staff_access import (
    ApiErrorResponse,
    StaffScopeAssignmentCreate,
    StaffScopeAssignmentList,
    StaffScopeAssignmentOut,
    StaffScopeAssignmentPatch,
)

router = APIRouter(prefix="/admin/v2", tags=["admin-v2"])

SQL_INTEGER_MAX = 2**63 - 1
MAX_PAGE_NUMBER = SQL_INTEGER_MAX // 100 + 1


class TrustedDeviceRevokeIn(BaseModel):
    reason: str = Field(min_length=2, max_length=200)


@router.get("/users/{user_id}/trusted-device")
def get_customer_trusted_device(user_id: int, authorization: str | None = Header(None), db: Session = Depends(get_db)) -> dict:
    staff = _current_staff(authorization, db); _require_admin(staff); _require_store_user(db, user_id, staff)
    device = db.scalar(select(CustomerTrustedDevice).where(CustomerTrustedDevice.user_id == user_id, CustomerTrustedDevice.status == "active").order_by(CustomerTrustedDevice.created_at.desc()))
    return {"bound": bool(device), "created_at": device.created_at if device else None, "last_seen_at": device.last_seen_at if device else None}


@router.get("/users/{user_id}/phone")
def reveal_customer_phone(
    user_id: int,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> dict:
    """Reveal a customer's full phone; every read is written to the audit log."""
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    user = _require_store_user(db, user_id, staff)
    viewed_at = datetime.now(UTC)
    _audit(db, staff, "view_customer_phone", "user", str(user_id), {
        "store_id": staff.store_id,
        "phone_present": bool(user.phone),
        "viewed_at": viewed_at.isoformat(),
    })
    db.commit()
    return {"user_id": user.id, "phone": user.phone or "", "viewed_at": viewed_at.isoformat()}


@router.post("/users/{user_id}/trusted-device/revoke")
def revoke_customer_trusted_device(user_id: int, body: TrustedDeviceRevokeIn, authorization: str | None = Header(None), db: Session = Depends(get_db)) -> dict:
    staff = _current_staff(authorization, db); _require_admin(staff); user = _require_store_user(db, user_id, staff)
    now = datetime.now(timezone.utc)
    devices = list(db.scalars(select(CustomerTrustedDevice).where(CustomerTrustedDevice.user_id == user_id, CustomerTrustedDevice.status == "active")))
    for device in devices: device.status = "revoked"; device.revoked_at = now
    user.customer_login_version = int(user.customer_login_version or 1) + 1
    db.query(MembershipCode).filter(MembershipCode.user_id == user_id, MembershipCode.status.in_(["issued", "scanned_pending"])).update({"status": "revoked"}, synchronize_session=False)
    db.add(AuditLog(actor_type="staff", actor_id=str(staff.id), store_id=staff.store_id, action="revoke_customer_trusted_device", entity_type="user", entity_id=str(user_id), detail={"reason": body.reason, "revoked_count": len(devices)}))
    db.commit()
    return {"revoked": bool(devices)}


# ─── helpers ─────────────────────────────────────────

def _require_admin(staff: Staff):
    try:
        normalized_role = normalize_staff_role(getattr(staff, "role", None), getattr(staff, "technician_id", None))
    except (AttributeError, ValueError, TypeError):
        # 登录层通常会先拦截旧/非法角色，但 endpoint helper 也必须独立保持
        # 结构化鉴权失败，避免测试 mock、内部调用或未来中间件绕过时冒泡成 500。
        normalized_role = None
    if normalized_role != "manager":
        raise HTTPException(status_code=403, detail={"code": "MANAGER_REQUIRED", "message": "仅店长可操作"})


def _require_store_data_reader(staff: Staff):
    """Full member/report/AI data is open to every staff role of the same store.

    Store scoping still comes only from the authenticated session via
    ``_staff_store_id``; writes and management operations keep ``_require_admin``.
    """
    try:
        normalized_role = normalize_staff_role(getattr(staff, "role", None), getattr(staff, "technician_id", None))
    except (AttributeError, ValueError, TypeError):
        normalized_role = None
    if normalized_role not in {"manager", "staff", "technician"}:
        raise HTTPException(status_code=403, detail={"code": "STORE_STAFF_REQUIRED", "message": "仅本店员工可查看"})


def _staff_store_id(staff: Staff) -> int:
    if not staff.store_id:
        raise HTTPException(status_code=403, detail="当前账号未绑定门店")
    return staff.store_id


def _scoped_store_id(staff: Staff, requested_store_id: int | None = None) -> int:
    store_id = _staff_store_id(staff)
    if requested_store_id is not None and requested_store_id != store_id:
        raise HTTPException(status_code=403, detail="无权访问其他门店数据")
    return store_id


def _require_headquarters_admin(staff: Staff) -> None:
    if staff.role != "admin" or staff.store_id is not None:
        raise HTTPException(status_code=403, detail={"code": "HEADQUARTERS_ADMIN_REQUIRED", "message": "仅未绑定门店的总部管理员可以维护门店主数据"})


def _is_headquarters_admin(staff: Staff) -> bool:
    """总部管理员是未绑定具体门店的 admin；绑定门店的 admin 仍是店长。"""
    # 使用 getattr 兼容少量旧测试/适配器传入的最小 staff 对象，缺少角色时按非总部处理。
    return getattr(staff, "role", None) == "admin" and getattr(staff, "store_id", None) is None


def _resolve_target_store_id(db: Session, staff: Staff, requested_store_id: int | None) -> int:
    """Resolve the store a content/marketing endpoint may act on.

    Store-scoped users are pinned to their own store. An unbound headquarters
    admin may select a store explicitly; without a selection the first store is
    used as the deterministic default.
    """
    if staff.store_id is not None:
        if requested_store_id not in (None, staff.store_id):
            raise HTTPException(status_code=403, detail={"code": "STORE_SCOPE_DENIED", "message": "不能操作其他门店"})
        return staff.store_id
    if staff.role != "admin":
        raise HTTPException(status_code=403, detail={"code": "STORE_SCOPE_REQUIRED", "message": "当前账号未绑定门店"})
    target = requested_store_id or db.scalar(select(Store.id).order_by(Store.id).limit(1))
    if target is None:
        raise HTTPException(status_code=400, detail={"code": "STORE_REQUIRED", "message": "请先创建门店"})
    if not db.get(Store, target):
        raise HTTPException(status_code=404, detail="门店不存在")
    return target


def _require_catalog_master_admin(staff: Staff) -> None:
    """目录/商品主数据只能由总部管理员维护。"""
    _require_headquarters_admin(staff)


def _require_catalog_write(
    staff: Staff,
    fields: set[str],
    *,
    publication_status: str | None = None,
    current_publication_status: str | None = None,
    store_allowed_publication_statuses: set[str] | None = None,
    allow_store_toggle: bool = True,
) -> None:
    """总部可完整写主数据；店长仅可修改本店 publication_status。"""
    if _is_headquarters_admin(staff):
        return
    try:
        normalized_role = normalize_staff_role(getattr(staff, "role", None), getattr(staff, "technician_id", None))
    except (AttributeError, TypeError, ValueError):
        normalized_role = None
    allowed_statuses = store_allowed_publication_statuses or {"published", "inactive"}
    if (allow_store_toggle and normalized_role == "manager" and staff.store_id is not None
            and fields == {"publication_status"} and publication_status in allowed_statuses
            and current_publication_status in {"draft", "candidate", "published", "inactive"}):
        return
    raise HTTPException(
        status_code=403,
        detail={"code": "HEADQUARTERS_ADMIN_REQUIRED", "message": "主数据仅总部管理员可维护，店长只能上下架本店内容"},
    )


def _reject_physical_resource_api() -> None:
    raise HTTPException(status_code=410, detail={"code": "DIY_PHYSICAL_RESOURCE_FORBIDDEN", "message": "DIY 管理端不提供物理资源派单操作"})


def _require_owned(entity, staff: Staff, not_found_detail: str):
    if not entity or entity.store_id != _staff_store_id(staff):
        raise HTTPException(status_code=404, detail=not_found_detail)
    return entity


def _store_user_ids(store_id: int):
    """门店顾客：有本店订单/选单，或由本店开通会员的顾客。"""
    order_users = select(Order.user_id).where(Order.store_id == store_id)
    selection_users = select(SelectionSession.customer_id).where(
        SelectionSession.store_id == store_id,
        SelectionSession.customer_id.is_not(None),
    )
    member_users = select(User.id).where(
        User.is_member == True,
        User.membership_store_id == store_id,
    )
    card_users = select(MembershipCard.user_id).where(MembershipCard.store_id == store_id)
    return union(order_users, selection_users, member_users, card_users)


def _require_store_user(db: Session, user_id: int, staff: Staff) -> User:
    user = db.scalar(select(User).where(
        User.id == user_id,
        User.id.in_(_store_user_ids(_staff_store_id(staff))),
    ))
    if not user:
        raise HTTPException(status_code=404, detail="顾客不存在")
    return user


def _locked_store_user(db: Session, user_id: int, staff: Staff) -> User:
    user = db.scalar(
        select(User)
        .where(
            User.id == user_id,
            User.id.in_(_store_user_ids(_staff_store_id(staff))),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not user:
        raise HTTPException(status_code=404, detail="顾客不存在")
    return user


def _audit(
    db: Session,
    actor: str | Staff,
    action: str,
    entity: str,
    eid: str,
    detail: dict = None,
    *,
    store_id: int | None = None,
):
    """写入带门店作用域的后台审计记录。

    新调用应传入 Staff 实例，这样门店归属不会依赖 detail JSON；保留字符串
    actor 兼容旧调用和系统脚本，并从 detail/实体标识中尽力读取历史作用域。
    """
    detail = detail or {}
    if isinstance(actor, Staff) or hasattr(actor, "staff"):
        actor_id = str(actor.id) if hasattr(actor, "staff") else actor.name
        store_id = store_id if store_id is not None else actor.store_id
    else:
        actor_id = actor
        store_id = store_id if store_id is not None else detail.get("store_id")
    if store_id is None and entity == "store":
        try:
            store_id = int(str(eid).split(":", 1)[0])
        except (TypeError, ValueError):
            store_id = None
    db.add(AuditLog(
        actor_type="staff",
        actor_id=actor_id,
        store_id=store_id,
        assignment_id=getattr(actor, "assignment_id", None),
        actor_role=getattr(actor, "assignment_role", None),
        scope_type=getattr(actor, "scope_type", None),
        scope_id=getattr(actor, "scope_id", None),
        action=action,
        entity_type=entity,
        entity_id=eid,
        detail=detail,
    ))


Paginated = dict  # { items, total, page, page_size }


TECHNICIAN_ACTIVE_SERVICE_STATUSES = {
    "draft", "waiting_assignment", "assigned", "ready", "in_service", "pending_checkout",
}
TECHNICIAN_HISTORY_SERVICE_STATUSES = {"completed", "cancelled"}
TECHNICIAN_REDACTED_ITEM_KEYS = {
    "amount", "amount_cents", "balance", "balance_cents", "cost", "discount",
    "member", "member_price", "member_price_cents", "pay_amount_cents", "phone",
    "price", "price_cents", "profile", "total", "total_amount_cents",
}


def _mask_phone(phone: str) -> str:
    return f"{phone[:3]}****{phone[-4:]}" if len(phone) >= 7 else "****"


def _redact_technician_item(value):
    if isinstance(value, dict):
        return {
            key: _redact_technician_item(item)
            for key, item in value.items()
            if key.lower() not in TECHNICIAN_REDACTED_ITEM_KEYS
            and not any(marker in key.lower() for marker in ("price", "amount", "member", "phone", "profile"))
        }
    if isinstance(value, list):
        return [_redact_technician_item(item) for item in value]
    return value


class StoreMasterIn(BaseModel):
    store_code: str
    name: str
    city: str = ""
    address: str
    phone: str = ""
    business_hours: str = ""
    status: Literal["preparing", "trial_open", "open", "suspended", "closed"] = "preparing"


class StoreMasterPatch(BaseModel):
    name: str | None = None
    city: str | None = None
    address: str | None = None
    phone: str | None = None
    business_hours: str | None = None
    status: Literal["preparing", "trial_open", "open", "suspended", "closed"] | None = None
    reason: str | None = Field(None, max_length=200)


def _store_master_view(store: Store) -> dict:
    return {
        "id": store.id,
        "store_code": store.store_code,
        "name": store.name,
        "city": store.city,
        "address": store.address,
        "phone": store.phone,
        "business_hours": store.business_hours,
        "status": store.status,
        "created_at": store.created_at.isoformat() if store.created_at else None,
        "updated_at": store.updated_at.isoformat() if store.updated_at else None,
    }


@router.get("/stores")
def list_store_master_data(
    page: int = 1,
    page_size: int = 50,
    keyword: str | None = Query(None, max_length=64),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> Paginated:
    staff = _current_staff(authorization, db)
    _require_headquarters_admin(staff)
    query = select(Store)
    if keyword and keyword.strip():
        term = f"%{keyword.strip()}%"
        query = query.where(or_(Store.name.ilike(term), Store.store_code.ilike(term), Store.city.ilike(term)))
    total = db.scalar(select(sa_func.count()).select_from(query.subquery())) or 0
    items = db.execute(query.order_by(Store.id).offset((page - 1) * page_size).limit(page_size)).scalars().all()
    return {"items": [_store_master_view(store) for store in items], "total": total, "page": page, "page_size": page_size}


@router.post("/stores")
def create_store_master_data(
    body: StoreMasterIn,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _current_staff(authorization, db)
    _require_headquarters_admin(staff)
    if db.scalar(select(Store).where(Store.store_code == body.store_code)):
        raise HTTPException(status_code=400, detail="门店编码已存在")
    store = Store(**body.model_dump())
    db.add(store)
    db.flush()
    _audit(db, staff, "create_store", "store", str(store.id), {"store_code": store.store_code})
    db.commit()
    db.refresh(store)
    return _store_master_view(store)


@router.patch("/stores/{store_id}")
def update_store_master_data(
    store_id: int,
    body: StoreMasterPatch,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _current_staff(authorization, db)
    _require_headquarters_admin(staff)
    store = db.get(Store, store_id)
    if not store:
        raise HTTPException(status_code=404, detail="门店不存在")
    changes = body.model_dump(exclude_unset=True, exclude={"reason"})
    status_changed = "status" in changes and changes["status"] != store.status
    if status_changed:
        validate_store_transition(store.status, changes["status"])
        if changes["status"] == "closed":
            validate_store_can_close(db, store.id)
    before = {field: getattr(store, field) for field in changes}
    for field, value in changes.items():
        setattr(store, field, value)
    if status_changed and changes["status"] == "open":
        enforce_store_opening_check(db, store)
    _audit(db, staff, "update_store", "store", str(store.id), {
        "before": before,
        "after": changes,
        "reason": body.reason or "",
    })
    db.commit()
    db.refresh(store)
    return _store_master_view(store)


@router.get("/stores/{store_id}/opening-check")
def store_opening_check(
    store_id: int,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _current_staff(authorization, db)
    _require_headquarters_admin(staff)
    store = db.get(Store, store_id)
    if not store:
        raise HTTPException(status_code=404, detail="门店不存在")
    return {"store_id": store.id, "status": store.status, **build_store_opening_check(db, store)}


@router.get("/brand/operating-review")
def brand_operating_review(response: Response, db: Session = Depends(get_db), authorization: str | None = Header(None)):
    """Read-only pilot evidence for unbound headquarters administrators."""
    staff = _current_staff(authorization, db)
    _require_headquarters_admin(staff)
    response.headers["Cache-Control"] = "private, no-store"
    return operating_review(db, datetime.now(UTC))


@router.get("/brand/overview")
def brand_overview(
    start_date: str | None = Query(None),
    end_date: str | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Cross-store operating overview for an unbound headquarters admin."""
    staff = _current_staff(authorization, db)
    _require_headquarters_admin(staff)

    local_tz = ZoneInfo("Asia/Shanghai")
    today = datetime.now(local_tz).date()
    try:
        period_start = date.fromisoformat(start_date) if start_date else today - timedelta(days=6)
        period_end = date.fromisoformat(end_date) if end_date else today
    except ValueError:
        raise HTTPException(status_code=400, detail={"code": "INVALID_DATE", "message": "日期必须为 YYYY-MM-DD"})
    if period_end < period_start:
        raise HTTPException(status_code=400, detail={"code": "INVALID_DATE_RANGE", "message": "结束日期不能早于开始日期"})
    start_at = datetime.combine(period_start, datetime.min.time(), tzinfo=local_tz).astimezone(UTC)
    end_at = datetime.combine(period_end + timedelta(days=1), datetime.min.time(), tzinfo=local_tz).astimezone(UTC)

    stores = list(db.scalars(select(Store).order_by(Store.id)))
    store_ids = [store.id for store in stores]
    orders = list(db.scalars(select(Order).where(
        Order.store_id.in_(store_ids),
        Order.created_at >= start_at,
        Order.created_at < end_at,
        Order.pay_status == "paid",
        Order.status.not_in(("cancelled", "expired", "refunded", "refund_rejected")),
    ))) if store_ids else []
    feedback = review_totals(db, store_ids, start_at, end_at)

    rows = {
        store.id: {
            "store_id": store.id,
            "store_code": store.store_code,
            "name": store.name,
            "city": store.city,
            "status": store.status,
            "paid_order_count": 0,
            "paid_amount_cents": 0,
            "customer_count": 0,
            "review_count": 0,
            "average_rating": None,
            "low_rating_count": 0,
            "_customer_ids": set(),
            "pending_low_rating_count": 0,
        }
        for store in stores
    }
    for order in orders:
        row = rows.get(order.store_id)
        if row is None:
            continue
        row["paid_order_count"] += 1
        row["paid_amount_cents"] += order.pay_amount_cents or 0
        if order.user_id:
            row["_customer_ids"].add(order.user_id)
    total_rating = 0
    for store_id, row in rows.items():
        row["customer_count"] = len(row.pop("_customer_ids"))
        if store_id in feedback:
            row.update(feedback[store_id])
            rating_sum = row.pop("rating_sum")
            total_rating += rating_sum
            row["average_rating"] = round(rating_sum / row["review_count"], 2)

    total_reviews = sum(row["review_count"] for row in rows.values())
    paid_order_count = sum(row["paid_order_count"] for row in rows.values())
    paid_amount_cents = sum(row["paid_amount_cents"] for row in rows.values())
    return {
        "scope": "brand",
        "period": {
            "start_date": period_start.isoformat(),
            "end_date": period_end.isoformat(),
            "timezone": "Asia/Shanghai",
        },
        "summary": {
            "store_count": len(stores),
            "open_store_count": sum(1 for store in stores if store.status in {"open", "trial_open"}),
            "paid_order_count": paid_order_count,
            "paid_amount_cents": paid_amount_cents,
            "average_order_value_cents": round(paid_amount_cents / paid_order_count) if paid_order_count else None,
            "review_count": total_reviews,
            "average_rating": round(total_rating / total_reviews, 2) if total_reviews else None,
            "low_rating_count": sum(row["low_rating_count"] for row in rows.values()),
            "pending_low_rating_count": sum(row["pending_low_rating_count"] for row in rows.values()),
        },
        "stores": sorted(rows.values(), key=lambda row: row["store_id"]),
        "generated_at": datetime.now(UTC).isoformat(),
    }


StaffManagedRole = Literal["manager", "staff"]
StaffManagedStatus = Literal["active", "disabled"]


class StaffAccountCreate(BaseModel):
    username: StrictStr = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    password: StrictStr = Field(min_length=8, max_length=128)
    name: StrictStr = Field(min_length=1, max_length=32)
    role: StaffManagedRole
    store_id: StrictInt = Field(gt=0)
    status: StaffManagedStatus = "active"


class StaffAccountPatch(BaseModel):
    name: StrictStr | None = Field(default=None, min_length=1, max_length=32)
    role: StaffManagedRole | None = None
    store_id: StrictInt | None = Field(default=None, gt=0)
    status: StaffManagedStatus | None = None
    password: StrictStr | None = Field(default=None, min_length=8, max_length=128)


def _staff_account_view(account: Staff) -> dict:
    return {
        "id": account.id,
        "username": account.username,
        "name": account.name,
        "role": account.role,
        "store_id": account.store_id,
        "status": account.status,
        "created_at": account.created_at.isoformat() if account.created_at else None,
    }


def _managed_staff_account(db: Session, staff_id: int) -> Staff:
    account = db.get(Staff, staff_id)
    if not account:
        raise HTTPException(status_code=404, detail="员工账号不存在")
    if account.role == "admin" or account.technician_id is not None or account.role == "technician":
        raise HTTPException(
            status_code=409,
            detail={"code": "STAFF_ACCOUNT_MANAGED_ELSEWHERE", "message": "总部和技师账号不在此处维护"},
        )
    return account


@router.get("/staff")
def list_staff_accounts(
    store_id: int | None = None,
    status: StaffManagedStatus | None = None,
    name: str | None = Query(None, max_length=64),
    username: str | None = Query(None, max_length=64),
    role: StaffManagedRole | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    operator = _current_staff(authorization, db)
    _require_headquarters_admin(operator)
    query = select(Staff).where(
        Staff.role.in_(("manager", "staff")),
        Staff.technician_id.is_(None),
    )
    if store_id is not None:
        query = query.where(Staff.store_id == store_id)
    if status is not None:
        query = query.where(Staff.status == status)
    if name and name.strip():
        query = query.where(Staff.name.icontains(name.strip(), autoescape=True))
    if username and username.strip():
        query = query.where(Staff.username.icontains(username.strip(), autoescape=True))
    if role is not None:
        query = query.where(Staff.role == role)
    total = db.scalar(select(sa_func.count()).select_from(query.subquery())) or 0
    accounts = list(db.scalars(
        query.order_by(Staff.store_id, Staff.id).offset((page - 1) * page_size).limit(page_size)
    ))
    return {
        "items": [_staff_account_view(account) for account in accounts],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/staff", status_code=201)
def create_staff_account(
    body: StaffAccountCreate,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    operator = _current_staff(authorization, db)
    _require_headquarters_admin(operator)
    if not db.get(Store, body.store_id):
        raise HTTPException(status_code=404, detail="门店不存在")
    if db.scalar(select(Staff.id).where(Staff.username == body.username)) is not None:
        raise HTTPException(
            status_code=409,
            detail={"code": "STAFF_USERNAME_EXISTS", "message": "登录名已存在"},
        )
    account = Staff(
        **body.model_dump(exclude={"password"}),
        password_hash=hash_password(body.password),
    )
    db.add(account)
    db.flush()
    _audit(
        db,
        operator,
        "create_staff_account",
        "staff",
        str(account.id),
        {"role": account.role, "store_id": account.store_id},
        store_id=account.store_id,
    )
    db.commit()
    db.refresh(account)
    return _staff_account_view(account)


@router.patch("/staff/{staff_id}")
def update_staff_account(
    staff_id: int,
    body: StaffAccountPatch,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    operator = _current_staff(authorization, db)
    _require_headquarters_admin(operator)
    account = _managed_staff_account(db, staff_id)
    changes = body.model_dump(exclude_unset=True)
    if "store_id" in changes and not db.get(Store, changes["store_id"]):
        raise HTTPException(status_code=404, detail="门店不存在")
    session_revoked = bool({"role", "store_id", "status", "password"} & changes.keys())
    for field, value in changes.items():
        if field == "password":
            account.password_hash = hash_password(value)
        else:
            setattr(account, field, value)
    if session_revoked:
        account.credentials_version = int(account.credentials_version or 1) + 1
    _audit(
        db,
        operator,
        "update_staff_account",
        "staff",
        str(account.id),
        {"fields": sorted(changes), "store_id": account.store_id, "session_revoked": session_revoked},
        store_id=account.store_id,
    )
    db.commit()
    db.refresh(account)
    return _staff_account_view(account)


def _assignment_view(assignment: StaffScopeAssignment) -> dict:
    return {
        "id": assignment.id,
        "staff_id": assignment.staff_id,
        "role": assignment.role,
        "scope_type": assignment.scope_type,
        "scope_id": assignment.scope_id,
        "status": assignment.status,
        "created_by_staff_id": assignment.created_by_staff_id,
        "created_at": assignment.created_at.isoformat() if assignment.created_at else None,
        "updated_at": assignment.updated_at.isoformat() if assignment.updated_at else None,
    }


def _require_assignment_manager(operator, target_role: str | None = None) -> None:
    actor_role = getattr(operator, "assignment_role", None)
    if actor_role == "brand_admin":
        return
    if actor_role == "hq_operator" and target_role != "brand_admin":
        return
    raise HTTPException(
        status_code=403,
        detail={"code": "ASSIGNMENT_MANAGEMENT_FORBIDDEN", "message": "当前工作区无权管理该授权"},
    )


def _assignment_target(db: Session, staff_id: int) -> Staff:
    account = db.get(Staff, staff_id)
    if not account:
        raise HTTPException(status_code=404, detail="员工账号不存在")
    if account.role == "technician" or account.technician_id is not None:
        raise HTTPException(
            status_code=409,
            detail={"code": "TECHNICIAN_ASSIGNMENT_FORBIDDEN", "message": "技师账号不使用管理后台工作区授权"},
        )
    return account


@router.get(
    "/staff/accounts/{staff_id}/assignments",
    response_model=StaffScopeAssignmentList,
    responses={401: {"model": ApiErrorResponse}, 403: {"model": ApiErrorResponse}},
)
def list_staff_scope_assignments(
    staff_id: int,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    operator = _current_staff(authorization, db)
    _require_assignment_manager(operator)
    _assignment_target(db, staff_id)
    assignments = list(db.scalars(
        select(StaffScopeAssignment)
        .where(StaffScopeAssignment.staff_id == staff_id)
        .order_by(StaffScopeAssignment.id)
    ))
    return {"items": [_assignment_view(item) for item in assignments], "total": len(assignments)}


@router.post(
    "/staff/accounts/{staff_id}/assignments",
    status_code=201,
    response_model=StaffScopeAssignmentOut,
    responses={401: {"model": ApiErrorResponse}, 403: {"model": ApiErrorResponse}},
)
def create_staff_scope_assignment(
    staff_id: int,
    body: StaffScopeAssignmentCreate,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    operator = _current_staff(authorization, db)
    _require_assignment_manager(operator, body.role)
    target = _assignment_target(db, staff_id)
    brand_role = body.role in {"brand_admin", "hq_operator"}
    if brand_role != (body.scope_type == "brand") or (brand_role and body.scope_id is not None) or (not brand_role and body.scope_id is None):
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_ROLE_SCOPE", "message": "角色与授权范围不匹配"},
        )
    if body.scope_type == "store" and not db.get(Store, body.scope_id):
        raise HTTPException(status_code=404, detail="门店不存在")
    duplicate = db.scalar(select(StaffScopeAssignment).where(
        StaffScopeAssignment.staff_id == staff_id,
        StaffScopeAssignment.role == body.role,
        StaffScopeAssignment.scope_type == body.scope_type,
        StaffScopeAssignment.scope_id.is_(None) if body.scope_id is None else StaffScopeAssignment.scope_id == body.scope_id,
        StaffScopeAssignment.status == "active",
    ))
    if duplicate:
        raise HTTPException(
            status_code=409,
            detail={"code": "STAFF_ASSIGNMENT_EXISTS", "message": "该工作区授权已存在"},
        )
    assignment = StaffScopeAssignment(
        staff_id=staff_id,
        role=body.role,
        scope_type=body.scope_type,
        scope_id=body.scope_id,
        created_by_staff_id=operator.id,
    )
    db.add(assignment)
    target.credentials_version = int(target.credentials_version or 1) + 1
    db.flush()
    _audit(
        db, operator, "create_staff_scope_assignment", "staff_scope_assignment", str(assignment.id),
        {"target_staff_id": staff_id, "target_assignment_id": assignment.id, "before": None, "after": _assignment_view(assignment)},
        store_id=assignment.scope_id,
    )
    db.commit()
    db.refresh(assignment)
    return _assignment_view(assignment)


@router.patch(
    "/staff/accounts/{staff_id}/assignments/{assignment_id}",
    response_model=StaffScopeAssignmentOut,
    responses={401: {"model": ApiErrorResponse}, 403: {"model": ApiErrorResponse}},
)
def update_staff_scope_assignment(
    staff_id: int,
    assignment_id: int,
    body: StaffScopeAssignmentPatch,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    operator = _current_staff(authorization, db)
    target = _assignment_target(db, staff_id)
    assignment = db.get(StaffScopeAssignment, assignment_id)
    if not assignment or assignment.staff_id != staff_id:
        raise HTTPException(status_code=404, detail="授权不存在")
    _require_assignment_manager(operator, assignment.role)
    before = _assignment_view(assignment)
    if assignment.role == "brand_admin" and assignment.status == "active" and body.status == "disabled":
        active_brand_admins = db.scalar(select(sa_func.count()).select_from(StaffScopeAssignment).where(
            StaffScopeAssignment.role == "brand_admin",
            StaffScopeAssignment.scope_type == "brand",
            StaffScopeAssignment.status == "active",
        )) or 0
        if active_brand_admins <= 1:
            raise HTTPException(
                status_code=409,
                detail={"code": "LAST_BRAND_ADMIN_REQUIRED", "message": "至少保留一个有效品牌管理员"},
            )
    if assignment.status == "disabled" and body.status == "active":
        duplicate = db.scalar(select(StaffScopeAssignment).where(
            StaffScopeAssignment.id != assignment.id,
            StaffScopeAssignment.staff_id == assignment.staff_id,
            StaffScopeAssignment.role == assignment.role,
            StaffScopeAssignment.scope_type == assignment.scope_type,
            StaffScopeAssignment.scope_id.is_(None) if assignment.scope_id is None else StaffScopeAssignment.scope_id == assignment.scope_id,
            StaffScopeAssignment.status == "active",
        ))
        if duplicate:
            raise HTTPException(
                status_code=409,
                detail={"code": "STAFF_ASSIGNMENT_EXISTS", "message": "该工作区授权已存在"},
            )
    status_changed = assignment.status != body.status
    assignment.status = body.status
    if status_changed:
        target.credentials_version = int(target.credentials_version or 1) + 1
    db.flush()
    _audit(
        db, operator, "update_staff_scope_assignment", "staff_scope_assignment", str(assignment.id),
        {
            "target_staff_id": staff_id,
            "target_assignment_id": assignment.id,
            "before": before,
            "after": _assignment_view(assignment),
        },
        store_id=assignment.scope_id,
    )
    db.commit()
    db.refresh(assignment)
    return _assignment_view(assignment)


def _customer_display_name(user: User) -> str:
    if user.nickname:
        return user.nickname
    if user.openid.startswith("anon_"):
        return f"匿名访客#{user.openid[-6:].upper()}"
    return f"用户{user.id}"


def _masked_phone(phone: str | None) -> str:
    if not phone:
        return ""
    return f"{phone[:3]}****{phone[-4:]}" if len(phone) == 11 else phone


class PageContentIn(BaseModel):
    title: str = "到店服务选单"
    subtitle: str = "按需要，自由搭配"
    promo_banners: list = []
    tea_options: list = []
    coupon_prompt: dict = {}
    brand_story: dict = {}
    published: bool = False


class SelectionChangeRejectIn(BaseModel):
    reason: str = ""


def _page_content_view(content: PageContent) -> dict:
    return {key: getattr(content, key) for key in (
        "id", "store_id", "page_key", "title", "subtitle", "promo_banners",
        "tea_options", "coupon_prompt", "brand_story", "published", "updated_at",
    )}


PAGE_CONTENT_SNAPSHOT_FIELDS = (
    "title", "subtitle", "promo_banners", "tea_options",
    "coupon_prompt", "brand_story", "published",
)


def _page_content_snapshot(content: PageContent) -> dict:
    return {key: deepcopy(getattr(content, key)) for key in PAGE_CONTENT_SNAPSHOT_FIELDS}


def _create_page_content_version(db: Session, content: PageContent, staff: Staff) -> PageContentVersion:
    current_max = db.scalar(
        select(sa_func.max(PageContentVersion.version_no)).where(
            PageContentVersion.store_id == content.store_id,
            PageContentVersion.page_key == content.page_key,
        )
    ) or 0
    version = PageContentVersion(
        store_id=content.store_id,
        page_key=content.page_key,
        version_no=int(current_max) + 1,
        snapshot=_page_content_snapshot(content),
        created_by_staff_id=staff.id,
    )
    db.add(version)
    return version


@router.get("/page-content")
def get_page_content_admin(
    page_key: str = Query("diy-home"),
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _current_staff(authorization, db)
    action_store_id = _resolve_target_store_id(db, staff, store_id)
    content = db.scalar(select(PageContent).where(PageContent.store_id == action_store_id, PageContent.page_key == page_key))
    if not content:
        content = PageContent(store_id=action_store_id, page_key=page_key)
        db.add(content)
        db.commit()
        db.refresh(content)
    return _page_content_view(content)


@router.put("/page-content")
def update_page_content(
    page_key: str = Query("diy-home"),
    store_id: int | None = Query(None),
    body: PageContentIn = ...,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    action_store_id = _resolve_target_store_id(db, staff, store_id)
    content = db.scalar(select(PageContent).where(PageContent.store_id == action_store_id, PageContent.page_key == page_key))
    if not content:
        content = PageContent(store_id=action_store_id, page_key=page_key)
        db.add(content)
    for key, value in body.model_dump().items():
        setattr(content, key, value)
    version = _create_page_content_version(db, content, staff) if content.published else None
    _audit(db, staff, "update_page_content", "page_content", f"{action_store_id}:{page_key}", {
        "store_id": action_store_id,
        "published": content.published,
        "version_no": version.version_no if version else None,
    })
    db.commit()
    db.refresh(content)
    return _page_content_view(content)


@router.get("/page-content/versions")
def list_page_content_versions(
    page_key: str = Query("diy-home"),
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _current_staff(authorization, db)
    action_store_id = _resolve_target_store_id(db, staff, store_id)
    versions = list(db.scalars(
        select(PageContentVersion)
        .where(
            PageContentVersion.store_id == action_store_id,
            PageContentVersion.page_key == page_key,
        )
        .order_by(PageContentVersion.version_no.desc())
        .limit(50)
    ))
    staff_ids = {version.created_by_staff_id for version in versions if version.created_by_staff_id}
    staff_names = {
        member.id: member.name
        for member in db.scalars(select(Staff).where(Staff.id.in_(staff_ids)))
    } if staff_ids else {}
    return {
        "items": [{
            "id": version.id,
            "version_no": version.version_no,
            "title": version.snapshot.get("title") if isinstance(version.snapshot, dict) else None,
            "subtitle": version.snapshot.get("subtitle") if isinstance(version.snapshot, dict) else None,
            "created_by": staff_names.get(version.created_by_staff_id),
            "created_at": version.created_at.isoformat() if version.created_at else None,
        } for version in versions],
        "total": len(versions),
    }


@router.post("/page-content/versions/{version_id}/rollback")
def rollback_page_content_version(
    version_id: int,
    page_key: str = Query("diy-home"),
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    action_store_id = _resolve_target_store_id(db, staff, store_id)
    version = db.scalar(select(PageContentVersion).where(
        PageContentVersion.id == version_id,
        PageContentVersion.store_id == action_store_id,
        PageContentVersion.page_key == page_key,
    ))
    if not version:
        raise HTTPException(status_code=404, detail="版本不存在")
    snapshot = version.snapshot if isinstance(version.snapshot, dict) else {}
    content = db.scalar(select(PageContent).where(
        PageContent.store_id == action_store_id,
        PageContent.page_key == page_key,
    ))
    if not content:
        content = PageContent(store_id=action_store_id, page_key=page_key)
        db.add(content)
    for key in PAGE_CONTENT_SNAPSHOT_FIELDS:
        if key in snapshot:
            setattr(content, key, deepcopy(snapshot[key]))
    content.published = True
    new_version = _create_page_content_version(db, content, staff)
    _audit(db, staff, "rollback_page_content", "page_content", f"{action_store_id}:{page_key}", {
        "store_id": action_store_id,
        "from_version_id": version.id,
        "from_version_no": version.version_no,
        "new_version_no": new_version.version_no,
    })
    db.commit()
    db.refresh(content)
    return _page_content_view(content)


class IssueCouponIn(BaseModel):
    user_id: int


@router.post("/coupons/{template_id}/issue")
def issue_coupon_to_customer(
    template_id: int,
    body: IssueCouponIn,
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    action_store_id = _resolve_target_store_id(db, staff, store_id)
    # Match customer claim lock order: user first, then template.
    user = db.scalar(select(User).where(
        User.id == body.user_id,
        User.id.in_(_store_user_ids(action_store_id)),
    ).with_for_update())
    if not user:
        raise HTTPException(status_code=404, detail="顾客不存在")
    template = lock_coupon_template(
        db, CouponTemplate.id == template_id,
        CouponTemplate.store_id == action_store_id,
    )
    if not template:
        raise HTTPException(status_code=404, detail="券模板不存在")
    if template.status != "published":
        raise HTTPException(status_code=409, detail={"code": "COUPON_NOT_PUBLISHED", "message": "券未上架，不能发放"})
    existing = db.scalar(
        select(sa_func.count()).select_from(UserCoupon).where(
            UserCoupon.user_id == user.id,
            UserCoupon.template_id == template.id,
            UserCoupon.status == "unused",
        )
    ) or 0
    if template.claim_limit and existing >= template.claim_limit:
        raise HTTPException(status_code=409, detail={
            "code": "COUPON_CLAIM_LIMIT_REACHED",
            "message": f"该顾客已持有 {existing} 张未使用券，超过每人限领 {template.claim_limit} 张",
        })
    now = datetime.now(UTC)
    coupon = try_issue_coupon(
        db, template, user.id, now + timedelta(days=template.validity_days or 30),
        claimed_at=now,
    )
    if coupon is None:
        raise coupon_budget_exhausted()
    _audit(db, staff, "issue_customer_coupon", "user_coupon", str(coupon.id), {
        "store_id": action_store_id,
        "user_id": user.id,
        "template_id": template.id,
        "template_code": template.code,
        "expire_at": coupon.expire_at.isoformat(),
    })
    db.commit()
    return {
        "id": coupon.id,
        "user_id": user.id,
        "template_id": template.id,
        "template_name": template.name,
        "expire_at": coupon.expire_at.isoformat(),
    }


@router.get("/coupons/{template_id}/redemptions")
def list_coupon_redemptions(
    template_id: int,
    status: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Coupon ledger rows for one template, with effective status filtering.

    This is a customer-coupon ledger, not a redemption-event list.  The
    dedicated redemption endpoint is the source for successful scan events.
    """
    staff = _require_marketing_read(_current_staff(authorization, db))
    action_store_id = _resolve_target_store_id(db, staff, store_id)
    template = db.scalar(select(CouponTemplate).where(
        CouponTemplate.id == template_id,
        CouponTemplate.store_id == action_store_id,
    ))
    if not template:
        raise HTTPException(status_code=404, detail="券模板不存在")
    if status not in (None, "unused", "locked", "used", "expired"):
        raise HTTPException(status_code=422, detail={"code": "COUPON_STATUS_INVALID", "message": "券状态筛选不合法"})
    now = datetime.now(UTC)
    base = select(UserCoupon).where(UserCoupon.template_id == template.id)
    if status == "used":
        base = base.where(UserCoupon.status == "used")
    elif status == "locked":
        base = base.where(UserCoupon.status == "locked", or_(UserCoupon.expire_at.is_(None), UserCoupon.expire_at > now))
    elif status == "unused":
        base = base.where(UserCoupon.status == "unused", or_(UserCoupon.expire_at.is_(None), UserCoupon.expire_at > now))
    elif status == "expired":
        base = base.where(or_(
            UserCoupon.status == "expired",
            and_(UserCoupon.status.in_(("unused", "locked")), UserCoupon.expire_at.is_not(None), UserCoupon.expire_at <= now),
        ))
    total = int(db.scalar(select(sa_func.count()).select_from(base.subquery())) or 0)
    coupons = list(db.scalars(base.order_by(UserCoupon.claimed_at.desc(), UserCoupon.id.desc()).offset((page - 1) * page_size).limit(page_size)))
    user_ids = {coupon.user_id for coupon in coupons}
    users = {user.id: user for user in db.scalars(select(User).where(User.id.in_(user_ids)))} if user_ids else {}
    items = []
    for coupon in coupons:
        expire_at = coupon.expire_at
        effective = "used" if coupon.status == "used" else "expired" if coupon.status == "expired" else "expired" if (
            expire_at is not None and (expire_at.replace(tzinfo=UTC) if expire_at.tzinfo is None else expire_at) <= now
        ) else "locked" if coupon.status == "locked" else "unused"
        user = users.get(coupon.user_id)
        items.append({
            "id": coupon.id,
            "user_id": coupon.user_id,
            "customer": _customer_display_name(user) if user else None,
            "phone_masked": _masked_phone(user.phone) if user else None,
            "status": effective,
            "stored_status": coupon.status,
            "used_order_id": coupon.used_order_id,
            "claimed_at": coupon.claimed_at.isoformat() if coupon.claimed_at else None,
            "expire_at": coupon.expire_at.isoformat() if coupon.expire_at else None,
        })
    return {
        "template": {"id": template.id, "name": template.name, "code": template.code},
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }



# ──────────────────────────────────────────────────────
# Coupon operations read models
# ──────────────────────────────────────────────────────

def _coupon_template_ids(db: Session, store_id: int) -> list[int]:
    return list(db.scalars(select(CouponTemplate.id).where(CouponTemplate.store_id == store_id)))


def _effective_coupon_status(coupon: UserCoupon, now: datetime) -> str:
    if coupon.status == "used":
        return "used"
    if coupon.status == "expired":
        return "expired"
    expire_at = coupon.expire_at
    if expire_at is not None:
        normalized = expire_at.replace(tzinfo=UTC) if expire_at.tzinfo is None else expire_at
        if normalized <= now:
            return "expired"
    return "locked" if coupon.status == "locked" else "unused"


def _coupon_source_map(db: Session, coupon_ids: list[int]) -> dict[int, str]:
    if not coupon_ids:
        return {}
    poster_ids = set(db.scalars(select(CouponPosterLink.coupon_id).where(CouponPosterLink.coupon_id.in_(coupon_ids))))
    audit_rows = db.execute(
        select(AuditLog.entity_id, AuditLog.action).where(
            AuditLog.entity_type == "user_coupon",
            AuditLog.entity_id.in_([str(coupon_id) for coupon_id in coupon_ids]),
            AuditLog.action.in_(("issue_customer_coupon", "manager_issue_half_price_coupon")),
        )
    ).all()
    direct_ids = {int(entity_id) for entity_id, _ in audit_rows if str(entity_id).isdigit()}
    return {
        coupon_id: "poster" if coupon_id in poster_ids else "direct" if coupon_id in direct_ids else "unknown"
        for coupon_id in coupon_ids
    }


def _coupon_report_period(days: int, start_date: date | None, end_date: date | None) -> tuple[datetime, datetime, dict]:
    """Resolve an optional Beijing natural-day range, preserving the UTC days mode."""
    if start_date is None and end_date is None:
        end = datetime.now(UTC)
        start = end - timedelta(days=days)
        return start, end, {"mode": "utc_rolling_days", "days": days, "timezone": "UTC"}
    if start_date is None or end_date is None:
        raise HTTPException(status_code=422, detail={"code": "DATE_RANGE_INCOMPLETE", "message": "开始日期和结束日期必须同时提供"})
    if end_date < start_date:
        raise HTTPException(status_code=422, detail={"code": "DATE_RANGE_INVALID", "message": "结束日期不能早于开始日期"})
    if (end_date - start_date).days > 90:
        raise HTTPException(status_code=422, detail={"code": "DATE_RANGE_TOO_LONG", "message": "日期范围最多 90 天"})
    local_tz = ZoneInfo("Asia/Shanghai")
    start_at = datetime.combine(start_date, datetime.min.time(), tzinfo=local_tz).astimezone(UTC)
    end_at = datetime.combine(end_date + timedelta(days=1), datetime.min.time(), tzinfo=local_tz).astimezone(UTC)
    return start_at, end_at, {
        "mode": "asia_shanghai_natural_day", "timezone": "Asia/Shanghai",
        "start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
        "utc_start_at": start_at.isoformat(), "utc_end_at": end_at.isoformat(), "days": days,
    }


@router.get("/coupons/overview")
def coupon_overview(
    days: int = Query(30, ge=1, le=90),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _require_marketing_read(_current_staff(authorization, db))
    target_store_id = _resolve_target_store_id(db, staff, store_id)
    period_start, period_end, period_meta = _coupon_report_period(days, start_date, end_date)
    templates = list(db.scalars(select(CouponTemplate).where(CouponTemplate.store_id == target_store_id).order_by(CouponTemplate.id)))
    template_ids = [template.id for template in templates]
    now = datetime.now(UTC)
    coupons = list(db.scalars(select(UserCoupon).where(UserCoupon.template_id.in_(template_ids)))) if template_ids else []
    counts = {"total": len(coupons), "unused": 0, "locked": 0, "used": 0, "expired": 0}
    for coupon in coupons:
        counts[_effective_coupon_status(coupon, now)] += 1
    period_coupons = [coupon for coupon in coupons if coupon.claimed_at and period_start <= (
        coupon.claimed_at.replace(tzinfo=UTC) if coupon.claimed_at.tzinfo is None else coupon.claimed_at
    ) < period_end]
    poster_rows = list(db.scalars(select(CouponPosterLink).where(CouponPosterLink.store_id == target_store_id))) if template_ids else []
    poster_claimed = sum(1 for poster in poster_rows if poster.coupon_id)
    audit_rows = list(db.scalars(select(AuditLog).where(
        AuditLog.action == "manager_redeem_coupon",
        AuditLog.store_id == target_store_id,
        AuditLog.created_at >= period_start,
        AuditLog.created_at < period_end,
    ).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()))) if template_ids else []
    coupon_by_id = {coupon.id: coupon for coupon in coupons}
    redeemed_events = [row for row in audit_rows if row.entity_id.isdigit() and int(row.entity_id) in coupon_by_id]
    redeemed_coupon_ids = {int(row.entity_id) for row in redeemed_events}
    period_customers = {coupon.user_id for coupon in period_coupons} | {
        coupon_by_id[coupon_id].user_id for coupon_id in redeemed_coupon_ids
    }
    return {
        "store_id": target_store_id,
        "days": days,
        "templates": {
            "total": len(templates),
            "published": sum(1 for template in templates if template.status == "published"),
            "draft": sum(1 for template in templates if template.status == "draft"),
        },
        "coupons": counts,
        "posters": {"total": len(poster_rows), "claimed": poster_claimed, "unclaimed": len(poster_rows) - poster_claimed},
        "period": {
            **period_meta,
            "issued": len(period_coupons),
            "redeemed_events": len(redeemed_events),
            "unique_customers": len(period_customers),
        },
        "issuance_policy": {
            "automatic_enabled": bool(settings.coupon_issuance_enabled),
            "label": "普通自动发券已启用" if settings.coupon_issuance_enabled else "普通自动发券暂停",
        },
    }


@router.get("/coupons/ledger")
def coupon_ledger(
    template_id: int | None = Query(None),
    status: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _require_marketing_read(_current_staff(authorization, db))
    target_store_id = _resolve_target_store_id(db, staff, store_id)
    templates = {template.id: template for template in db.scalars(
        select(CouponTemplate).where(CouponTemplate.store_id == target_store_id)
    )}
    if template_id is not None and template_id not in templates:
        raise HTTPException(status_code=404, detail="券模板不存在")
    if status not in (None, "unused", "locked", "used", "expired"):
        raise HTTPException(status_code=422, detail={"code": "COUPON_STATUS_INVALID", "message": "券状态筛选不合法"})
    now = datetime.now(UTC)
    base = select(UserCoupon).where(UserCoupon.template_id.in_(list(templates)))
    if template_id is not None:
        base = base.where(UserCoupon.template_id == template_id)
    if status == "used":
        base = base.where(UserCoupon.status == "used")
    elif status == "locked":
        base = base.where(UserCoupon.status == "locked", or_(UserCoupon.expire_at.is_(None), UserCoupon.expire_at > now))
    elif status == "unused":
        base = base.where(UserCoupon.status == "unused", or_(UserCoupon.expire_at.is_(None), UserCoupon.expire_at > now))
    elif status == "expired":
        base = base.where(or_(
            UserCoupon.status == "expired",
            and_(UserCoupon.status.in_(("unused", "locked")), UserCoupon.expire_at.is_not(None), UserCoupon.expire_at <= now),
        ))
    total = int(db.scalar(select(sa_func.count()).select_from(base.subquery())) or 0)
    coupons = list(db.scalars(base.order_by(UserCoupon.claimed_at.desc(), UserCoupon.id.desc()).offset((page - 1) * page_size).limit(page_size)))
    users = {user.id: user for user in db.scalars(select(User).where(User.id.in_({coupon.user_id for coupon in coupons})))} if coupons else {}
    sources = _coupon_source_map(db, [coupon.id for coupon in coupons])
    items = []
    for coupon in coupons:
        user = users.get(coupon.user_id)
        template = templates.get(coupon.template_id)
        items.append({
            "id": coupon.id,
            "template_id": coupon.template_id,
            "template_name": template.name if template else "历史券模板",
            "customer": _customer_display_name(user) if user else None,
            "phone_masked": _masked_phone(user.phone) if user else None,
            "status": _effective_coupon_status(coupon, now),
            "stored_status": coupon.status,
            "source": sources.get(coupon.id, "unknown"),
            "claimed_at": coupon.claimed_at.isoformat() if coupon.claimed_at else None,
            "expire_at": coupon.expire_at.isoformat() if coupon.expire_at else None,
            "used_order_id": coupon.used_order_id,
        })
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/coupons/posters")
def coupon_posters(
    template_id: int | None = Query(None),
    claimed: bool | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _require_marketing_read(_current_staff(authorization, db))
    target_store_id = _resolve_target_store_id(db, staff, store_id)
    templates = {template.id: template for template in db.scalars(
        select(CouponTemplate).where(CouponTemplate.store_id == target_store_id)
    )}
    if template_id is not None and template_id not in templates:
        raise HTTPException(status_code=404, detail="券模板不存在")
    base = select(CouponPosterLink).where(CouponPosterLink.store_id == target_store_id)
    if template_id is not None:
        base = base.where(CouponPosterLink.template_id == template_id)
    if claimed is True:
        base = base.where(CouponPosterLink.coupon_id.is_not(None))
    elif claimed is False:
        base = base.where(CouponPosterLink.coupon_id.is_(None))
    total = int(db.scalar(select(sa_func.count()).select_from(base.subquery())) or 0)
    posters = list(db.scalars(base.order_by(CouponPosterLink.created_at.desc(), CouponPosterLink.id.desc()).offset((page - 1) * page_size).limit(page_size)))
    staff_ids = {poster.created_by_staff_id for poster in posters}
    actor_names = {staff.id: staff.name for staff in db.scalars(select(Staff).where(Staff.id.in_(staff_ids)))} if staff_ids else {}
    coupon_ids = [poster.coupon_id for poster in posters if poster.coupon_id]
    coupons = {coupon.id: coupon for coupon in db.scalars(select(UserCoupon).where(UserCoupon.id.in_(coupon_ids)))} if coupon_ids else {}
    users = {user.id: user for user in db.scalars(select(User).where(User.id.in_({coupon.user_id for coupon in coupons.values()})))} if coupons else {}
    items = []
    for poster in posters:
        coupon = coupons.get(poster.coupon_id) if poster.coupon_id else None
        user = users.get(coupon.user_id) if coupon else None
        items.append({
            "id": poster.id,
            "template_id": poster.template_id,
            "template_name": templates.get(poster.template_id).name if templates.get(poster.template_id) else "历史券模板",
            "created_by": actor_names.get(poster.created_by_staff_id, "历史未记录"),
            "created_at": poster.created_at.isoformat() if poster.created_at else None,
            "expires_at": poster.expires_at.isoformat() if poster.expires_at else None,
            "claimed": bool(poster.coupon_id),
            "claimed_at": coupon.claimed_at.isoformat() if coupon and coupon.claimed_at else None,
            "customer": _customer_display_name(user) if user else None,
            "phone_masked": _masked_phone(user.phone) if user else None,
            "coupon_status": _effective_coupon_status(coupon, datetime.now(UTC)) if coupon else None,
        })
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/coupons/posters/{poster_id}/link")
def coupon_poster_link(
    poster_id: int,
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Return the deterministic signed entry for an existing poster.

    This does not create a second poster or coupon; it only exposes the same
    entry to an authorised reader so the original image can be downloaded.
    """
    staff = _require_marketing_read(_current_staff(authorization, db))
    target_store_id = _resolve_target_store_id(db, staff, store_id)
    poster = db.scalar(select(CouponPosterLink).where(
        CouponPosterLink.id == poster_id,
        CouponPosterLink.store_id == target_store_id,
    ))
    if not poster:
        raise HTTPException(status_code=404, detail="海报记录不存在")
    code = create_poster_token(poster.id, poster.store_id, poster.expires_at)
    base = settings.h5_public_base_url.rstrip("/")
    link = f"{base}/?store={poster.store_id}&c={code}"
    _audit(db, staff, "view_coupon_poster_link", "coupon_poster_link", str(poster.id), {
        "store_id": target_store_id,
        "claimed": poster.coupon_id is not None,
    })
    db.commit()
    return {
        "poster_id": poster.id,
        "claimed": poster.coupon_id is not None,
        "code": code,
        "link": link,
        "expires_at": poster.expires_at.isoformat() if poster.expires_at else None,
    }


@router.get("/coupons/redemptions")
def coupon_redemptions(
    template_id: int | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Successful scan-redemption events, independent of the claim window."""
    staff = _require_marketing_read(_current_staff(authorization, db))
    target_store_id = _resolve_target_store_id(db, staff, store_id)
    templates = {template.id: template for template in db.scalars(
        select(CouponTemplate).where(CouponTemplate.store_id == target_store_id)
    )}
    if template_id is not None and template_id not in templates:
        raise HTTPException(status_code=404, detail="券模板不存在")
    since, until, period_meta = _coupon_report_period(days, start_date, end_date)
    template_ids = [template_id] if template_id is not None else list(templates)
    matching_coupon_ids = list(db.scalars(select(UserCoupon.id).where(UserCoupon.template_id.in_(template_ids)))) if template_ids else []
    if not matching_coupon_ids:
        return {"items": [], "total": 0, "page": page, "page_size": page_size, "days": days, "period": period_meta}
    base = select(AuditLog).where(
        AuditLog.action == "manager_redeem_coupon",
        AuditLog.store_id == target_store_id,
        AuditLog.created_at >= since,
        AuditLog.created_at < until,
        AuditLog.entity_id.in_([str(coupon_id) for coupon_id in matching_coupon_ids]),
    )
    total = int(db.scalar(select(sa_func.count()).select_from(base.subquery())) or 0)
    events = list(db.scalars(base.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).offset((page - 1) * page_size).limit(page_size)))
    coupon_ids = [int(event.entity_id) for event in events if event.entity_id.isdigit()]
    coupons = {coupon.id: coupon for coupon in db.scalars(select(UserCoupon).where(UserCoupon.id.in_(coupon_ids)))} if coupon_ids else {}
    filtered = [(event, coupon) for event in events if (coupon := coupons.get(int(event.entity_id)) if event.entity_id.isdigit() else None)]
    users = {user.id: user for user in db.scalars(select(User).where(User.id.in_({coupon.user_id for _, coupon in filtered})))} if filtered else {}
    actor_ids = {int(event.actor_id) for event, _ in filtered if event.actor_id.isdigit()}
    actors = {staff.id: staff.name for staff in db.scalars(select(Staff).where(Staff.id.in_(actor_ids)))} if actor_ids else {}
    items = [{
        "id": event.id,
        "at": event.created_at.isoformat() if event.created_at else None,
        "coupon_id": coupon.id,
        "template_id": coupon.template_id,
        "template_name": templates[coupon.template_id].name,
        "customer": _customer_display_name(users.get(coupon.user_id)) if users.get(coupon.user_id) else None,
        "phone_masked": _masked_phone(users[coupon.user_id].phone) if users.get(coupon.user_id) else None,
        "actor_name": actors.get(int(event.actor_id), "历史未记录") if event.actor_id.isdigit() else "历史未记录",
        "result": "success",
    } for event, coupon in filtered]
    return {"items": items, "total": total, "page": page, "page_size": page_size, "days": days, "period": period_meta}

_CSV_FORMULA_PREFIX = re.compile(r"^[\s]*[=+@-]")
_CSV_PURE_NUMBER = re.compile(r"^[+-]?\d+(?:\.\d+)?$")


def _csv_safe(value) -> str:
    text = "" if value is None else str(value)
    # Prefix formulas even after leading spaces/tabs/line breaks, but do not
    # mangle ordinary negative numbers, dates, IDs or Chinese text.
    if text and _CSV_FORMULA_PREFIX.match(text) and not _CSV_PURE_NUMBER.fullmatch(text.strip()):
        return "'" + text
    return text


@router.get("/coupons/export")
def export_coupon_records(
    dataset: str = Query("ledger"),
    template_id: int | None = Query(None),
    status: str | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Export the current filter's full masked result, not just one page."""
    if dataset not in {"ledger", "redemptions"}:
        raise HTTPException(status_code=422, detail={"code": "EXPORT_DATASET_INVALID", "message": "未知导出类型"})
    staff = _require_marketing_read(_current_staff(authorization, db))
    target_store_id = _resolve_target_store_id(db, staff, store_id)
    templates = {template.id: template for template in db.scalars(
        select(CouponTemplate).where(CouponTemplate.store_id == target_store_id)
    )}
    if template_id is not None and template_id not in templates:
        raise HTTPException(status_code=404, detail="券模板不存在")
    if status not in (None, "unused", "locked", "used", "expired"):
        raise HTTPException(status_code=422, detail={"code": "COUPON_STATUS_INVALID", "message": "券状态筛选不合法"})
    now = datetime.now(UTC)
    period_start, period_end, period_meta = _coupon_report_period(days, start_date, end_date)
    output = io.StringIO(); output.write("\ufeff"); writer = csv.writer(output)
    row_count = 0
    if dataset == "ledger":
        query = select(UserCoupon).where(UserCoupon.template_id.in_(list(templates)))
        if start_date is not None or end_date is not None:
            query = query.where(UserCoupon.claimed_at >= period_start, UserCoupon.claimed_at < period_end)
        rows = list(db.scalars(query.order_by(UserCoupon.claimed_at.desc(), UserCoupon.id.desc())))
        if template_id is not None:
            rows = [row for row in rows if row.template_id == template_id]
        if status is not None:
            rows = [row for row in rows if _effective_coupon_status(row, now) == status]
        user_ids = {row.user_id for row in rows}
        users = {user.id: user for user in db.scalars(select(User).where(User.id.in_(user_ids)))}
        sources = _coupon_source_map(db, [row.id for row in rows])
        writer.writerow(["券ID", "券规则", "顾客", "手机号(脱敏)", "当前状态", "来源", "领取时间", "到期时间", "使用订单"])
        for row in rows:
            user = users.get(row.user_id); template = templates.get(row.template_id)
            writer.writerow([
                _csv_safe(row.id), _csv_safe(template.name if template else "历史券模板"),
                _csv_safe(_customer_display_name(user) if user else ""), _csv_safe(_masked_phone(user.phone) if user else ""),
                _csv_safe(_effective_coupon_status(row, now)), _csv_safe(sources.get(row.id, "unknown")),
                _csv_safe(row.claimed_at.isoformat() if row.claimed_at else ""), _csv_safe(row.expire_at.isoformat() if row.expire_at else ""),
                _csv_safe(row.used_order_id or ""),
            ])
        row_count = len(rows)
    else:
        template_ids = [template_id] if template_id is not None else list(templates)
        coupon_ids = list(db.scalars(select(UserCoupon.id).where(UserCoupon.template_id.in_(template_ids)))) if template_ids else []
        events = list(db.scalars(select(AuditLog).where(
            AuditLog.action == "manager_redeem_coupon",
            AuditLog.store_id == target_store_id,
            AuditLog.created_at >= period_start,
            AuditLog.created_at < period_end,
            AuditLog.entity_id.in_([str(coupon_id) for coupon_id in coupon_ids]),
        ).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()))) if coupon_ids else []
        coupons = {coupon.id: coupon for coupon in db.scalars(select(UserCoupon).where(UserCoupon.id.in_([int(event.entity_id) for event in events if event.entity_id.isdigit()])))}
        users = {user.id: user for user in db.scalars(select(User).where(User.id.in_({coupon.user_id for coupon in coupons.values()})))} if coupons else {}
        actors = {staff.id: staff.name for staff in db.scalars(select(Staff).where(Staff.id.in_([int(event.actor_id) for event in events if event.actor_id.isdigit()])))}
        writer.writerow(["核销时间", "券规则", "券ID", "顾客", "手机号(脱敏)", "操作人", "结果"])
        for event in events:
            coupon = coupons.get(int(event.entity_id)) if event.entity_id.isdigit() else None
            if coupon is None: continue
            user = users.get(coupon.user_id)
            writer.writerow([
                _csv_safe(event.created_at.isoformat() if event.created_at else ""), _csv_safe(templates.get(coupon.template_id).name if templates.get(coupon.template_id) else "历史券模板"),
                _csv_safe(coupon.id), _csv_safe(_customer_display_name(user) if user else ""), _csv_safe(_masked_phone(user.phone) if user else ""),
                _csv_safe(actors.get(int(event.actor_id), "历史未记录") if event.actor_id.isdigit() else "历史未记录"), "核销成功",
            ])
            row_count += 1
    _audit(db, staff, "export_coupon_records", "coupon_export", str(target_store_id), {
        "store_id": target_store_id, "dataset": dataset, "template_id": template_id,
        "status": status, "days": days, "start_date": start_date.isoformat() if start_date else None,
        "end_date": end_date.isoformat() if end_date else None,
        "period_mode": period_meta.get("mode"), "row_count": row_count, "phone_mode": "masked",
    })
    db.commit()
    filename = f"coupon-{dataset}-{target_store_id}-{now.strftime('%Y%m%d%H%M')}.csv"
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def _require_learning_read(staff: Staff) -> None:
    role = getattr(staff, "role", None)
    if role == "admin":
        return
    if role == "manager" and getattr(staff, "store_id", None) is not None:
        return
    raise HTTPException(status_code=403, detail={"code": "LEARNING_READ_DENIED", "message": "没有学习治理查看权限"})


def _member_receipt_summary(result: dict) -> dict:
    def compact(item):
        if not item:
            return None
        keys = (
            "receipt_id", "batch_id", "status", "successful_submit_at", "source_verified_at",
            "source_verified_on", "source_snapshot_sha256", "source_keyset_sha256",
            "candidate_input_sha256", "manifest_sha256", "source_cards", "current_cards",
            "new_cards", "new_users", "existing_user_matches", "duplicate_preview_new_cards",
            "protected_cards", "protected_users", "backup_recovery", "old_records_protected",
            "applied", "business_writes", "source_status", "blocked_reason", "blocked_detail",
            "evidence_reference", "current_processing",
        )
        return {key: item.get(key) for key in keys if key in item}
    return {
        "available": bool(result.get("available")),
        "has_receipt": bool(result.get("has_receipt")),
        "has_conflict": bool(result.get("has_conflict")),
        "current_state": result.get("current_state"),
        "reason": result.get("reason"),
        "last_success": compact(result.get("last_success")),
        "last_verification": compact(result.get("last_verification")),
        "latest_attempt": compact(result.get("latest_attempt")),
        "errors": result.get("errors", []),
        "conflicts": result.get("conflicts", []),
        "trust_note": result.get("trust_note"),
    }




@router.get("/member-sync/receipts")
def member_sync_receipts(
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Read the allowlisted redacted member-sync receipts for one store."""
    staff = _require_marketing_read(_current_staff(authorization, db))
    target_store_id = _resolve_target_store_id(db, staff, store_id)
    result = load_member_sync_receipts(store_id=target_store_id)
    summary = _member_receipt_summary(result)
    active_cards = int(db.scalar(select(sa_func.count()).select_from(MembershipCard).where(
        MembershipCard.store_id == target_store_id, MembershipCard.status == "active",
    )) or 0)
    return {
        **summary,
        "store_id": target_store_id,
        "current_effective_cards": active_cards,
        "current_effective_cards_scope": "membership_cards.status=active, current store",
        "generated_at": datetime.now(UTC).isoformat(),
    }


@router.get("/membership/overview")
def membership_overview(
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Read-only membership state; never reads a private import file or mutates a card."""
    staff = _current_staff(authorization, db)
    _require_marketing_read(staff)
    target_store_id = _resolve_target_store_id(db, staff, store_id)
    store_user_ids = _store_user_ids(target_store_id)
    cards = list(db.scalars(select(MembershipCard).where(MembershipCard.store_id == target_store_id)))
    legacy_members = int(db.scalar(select(sa_func.count()).select_from(User).where(
        User.id.in_(store_user_ids), User.is_member == True,
    )) or 0)
    active = [card for card in cards if card.status == "active"]
    observed = max((card.observed_at for card in cards if card.observed_at), default=None)
    receipt = load_member_sync_receipts(store_id=target_store_id)
    receipt_summary = _member_receipt_summary(receipt)
    last_success = receipt_summary.get("last_success")
    latest_attempt = receipt_summary.get("latest_attempt")
    if receipt_summary.get("has_conflict"):
        sync_status = {
            "state": "receipt_conflict",
            "label": "回执批次存在冲突，待核实",
            "detail": "冲突批次不作为可信成功或最近结果；请检查冲突证据后再判断当前状态。",
        }
    elif last_success:
        current = latest_attempt.get("current_processing") if latest_attempt else None
        detail = f"上次成功提交：{last_success.get('successful_submit_at') or '未记录'}；最近尝试：{latest_attempt.get('source_verified_at') if latest_attempt else '未记录'}。有效来源卡数量不等于最后同步时间或本次来源已核对。"
        if current:
            detail += f" 当前处理：{current.get('current_status_label') or current.get('current_status') or '待核实'}。"
        current_state = (current or {}).get("current_status")
        if current_state == "paused_by_user":
            sync_status = {"state": "receipt_available_paused", "label": "有历史成功回执；本次差异已获授权，用户要求暂缓", "detail": detail}
        elif current_state in {"authorized_pending_resume", "authorized_for_frozen_scope"}:
            sync_status = {"state": "receipt_available_authorized", "label": "有历史成功回执；本次差异已获授权，待恢复", "detail": detail}
        else:
            sync_status = {"state": "receipt_available", "label": "有历史成功回执；本次待核实", "detail": detail}
    elif latest_attempt:
        sync_status = {
            "state": "receipt_attempt_only",
            "label": "有最近尝试，无成功提交回执",
            "detail": f"最近尝试状态：{latest_attempt.get('status') or '未记录'}；不是已同步。",
        }
    else:
        sync_status = {
            "state": "unverified",
            "label": "待核实",
            "detail": "没有安全可用的脱敏批次回执；本页不使用本机私有输入或伪造线上同步状态。",
        }
    return {
        "store_id": target_store_id,
        "customers": int(db.scalar(select(sa_func.count()).select_from(store_user_ids.subquery())) or 0),
        "legacy_member_count": legacy_members,
        "cards": {
            "total": len(cards),
            "active": len(active),
            "disabled": sum(1 for card in cards if card.status == "disabled"),
            "annual": sum(1 for card in active if card.card_type == "annual"),
            "stored": sum(1 for card in active if card.card_type == "stored"),
            "expiring_30d": sum(1 for card in active if card.expires_at and (
                card.expires_at.replace(tzinfo=UTC) if card.expires_at.tzinfo is None else card.expires_at
            ) <= datetime.now(UTC) + timedelta(days=30)),
        },
        "last_observed_at": observed.isoformat() if observed else None,
        "sync_status": sync_status,
        "receipt": receipt_summary,
        "note": "旧会员标记不等同于当前有效门店权益；余额是来源快照，不是实时金额。",
    }


@router.get("/learning/overview")
def learning_overview(
    days: int = Query(30, ge=1, le=90),
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Read-only HQ/store view of course versions, progress and AI usage.

    Course answers, employee health data and customer data are never returned.
    This endpoint does not create assignments, grade employees, call a model or
    send messages.
    """
    staff = _current_staff(authorization, db)
    _require_learning_read(staff)
    target_store_id = _resolve_target_store_id(db, staff, store_id)
    courses = list(db.scalars(select(LearningCourseVersion).order_by(
        LearningCourseVersion.code, LearningCourseVersion.created_at.desc()
    )))
    assignments = list(db.scalars(select(StaffLearningAssignment).where(
        StaffLearningAssignment.store_id == target_store_id
    )))
    assignment_ids = [item.id for item in assignments]
    events = list(db.scalars(select(StaffLearningEvent).where(
        StaffLearningEvent.store_id == target_store_id,
        StaffLearningEvent.assignment_id.in_(assignment_ids),
    ))) if assignment_ids else []
    submitted = {event.assignment_id for event in events if event.kind == "submit"}
    by_course: dict[str, dict[str, int]] = {}
    for item in assignments:
        bucket = by_course.setdefault(item.course_version_id, {"assigned": 0, "completed": 0})
        bucket["assigned"] += 1
        if item.id in submitted:
            bucket["completed"] += 1
    course_items = []
    for course in courses:
        if not applies_to_store(course.content, target_store_id):
            continue
        content = course.content if isinstance(course.content, dict) else {}
        sections = content.get("sections") if isinstance(content.get("sections"), list) else []
        questions = content.get("questions") if isinstance(content.get("questions"), list) else []
        counts = by_course.get(course.id, {"assigned": 0, "completed": 0})
        integrity = False
        try:
            integrity = hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest() == course.content_sha256
        except Exception:
            integrity = False
        course_items.append({
            "id": course.id, "code": course.code, "version": course.version, "status": course.status,
            "title": content.get("title") or course.code,
            "category": content.get("category") or "", "minutes": content.get("minutes") or 0,
            "section_titles": [section.get("title") or section.get("id") for section in sections if isinstance(section, dict)],
            "section_count": len(sections), "question_count": len(questions),
            "content_integrity": integrity, "approval_reference_present": bool(course.approval_reference.strip()),
            "assigned": counts["assigned"], "completed": counts["completed"],
        })
    since = datetime.now(UTC) - timedelta(days=days)
    ai_rows = list(db.scalars(select(AuditLog).where(
        AuditLog.action.in_(("learning_ai_coach", "learning_ai_weekly_plan")),
        AuditLog.store_id == target_store_id,
        AuditLog.created_at >= since,
    ).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(200)))
    ai_success = 0; ai_error = 0; tokens = 0
    for row in ai_rows:
        detail = row.detail if isinstance(row.detail, dict) else {}
        if detail.get("status") == "success": ai_success += 1
        elif detail.get("status") == "error": ai_error += 1
        usage = detail.get("usage") if isinstance(detail.get("usage"), dict) else {}
        value = usage.get("total_tokens")
        if isinstance(value, int) and not isinstance(value, bool): tokens += value
    actor_ids = {int(row.actor_id) for row in ai_rows if row.actor_id and str(row.actor_id).isdigit()}
    actor_names = {actor.id: actor.name for actor in db.scalars(select(Staff).where(Staff.id.in_(actor_ids)))} if actor_ids else {}
    return {
        "store_id": target_store_id, "days": days,
        "config": {
            "learning_enabled": bool(settings.staff_learning_enabled),
            "ai_ready": bool(settings.learning_ai_ready),
            "ai_model": settings.learning_ai_model if settings.learning_ai_ready else None,
        },
        "courses": course_items,
        "assignments": {"total": len(assignments), "completed": len(submitted), "employees": len({item.staff_id for item in assignments})},
        "ai": {
            "calls": len(ai_rows), "success": ai_success, "error": ai_error, "total_tokens": tokens,
            "items": [{
                "id": row.id, "at": row.created_at.isoformat() if row.created_at else None,
                "action": row.action, "actor": actor_names.get(int(row.actor_id), "历史未记录") if row.actor_id and str(row.actor_id).isdigit() else "历史未记录",
                "status": (row.detail or {}).get("status", "unknown"),
                "code": (row.detail or {}).get("code", ""),
                "latency_ms": (row.detail or {}).get("latency_ms", 0),
                "total_tokens": ((row.detail or {}).get("usage") or {}).get("total_tokens", 0),
            } for row in ai_rows[:20]],
        },
    }

# ──────────────────────────────────────────────────────
# 0. 到店服务选单：独立于订单的顾客 DIY 需求
# ──────────────────────────────────────────────────────

_WORKFLOW_LABELS = {
    "new": "新订单",
    "waiting_service": "待服务",
    "in_service": "服务中",
    "post_service": "待离位",
    "completed": "已完成",
    "cancelled": "已取消",
}


def _selection_workflow_state(session: SelectionSession, occupancy: PositionOccupancy | None = None) -> str:
    """店长/技师看到的唯一订单工作状态，由选单和占用事实共同派生。"""
    if session.status in {"cancelled", "expired"}:
        return "cancelled"
    if occupancy is not None:
        if occupancy.status == "in_service":
            return "in_service"
        if occupancy.status == "post_service_present":
            return "post_service"
    if session.status == "submitted":
        return "new"
    if session.status == "confirmed":
        return "waiting_service"
    if session.status == "completed":
        return "completed"
    return "new"


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _selection_timeline(session: SelectionSession, occupancy: PositionOccupancy | None = None) -> list[dict]:
    events = [
        ("submitted", "顾客提交", session.submitted_at),
        ("confirmed", "门店接单", session.confirmed_at),
        ("occupied", "安排座位", occupancy.created_at if occupancy else None),
        ("started", "开始服务", occupancy.actual_start_at if occupancy else None),
        ("ended", "服务结束", occupancy.actual_service_end_at if occupancy else None),
        ("departed", "顾客离位", occupancy.departed_at if occupancy else None),
        ("cancelled", "订单取消", session.cancelled_at),
    ]
    return [
        {"key": key, "label": label, "at": _iso(at)}
        for key, label, at in events
        if at is not None
    ]


def _selection_view(session: SelectionSession, customer: User | None = None, feedback: ServiceFeedback | None = None) -> dict:
    return {
        "id": session.id,
        "store_id": session.store_id,
        "source": session.source,
        "device_label": session.device_label,
        "status": session.status,
        "customer_id": session.customer_id,
        "fulfillment_order_id": session.fulfillment_order_id,
        "customer": ({
            "id": customer.id,
            "nickname": _customer_display_name(customer),
            "phone": _masked_phone(customer.phone),
            "is_member": customer.is_member,
            "member_type": customer.member_type,
            "member_expire_at": customer.member_expire_at.isoformat() if customer.member_expire_at else None,
            "membership_cycle_id": customer.annual_membership_cycle_id,
        } if customer else None),
        "feedback": ({
            "id": feedback.id,
            "rating": feedback.rating,
            "tags": feedback.tags or [],
            "note": feedback.note,
            "created_at": feedback.created_at.isoformat() if feedback.created_at else None,
        } if feedback else None),
        "items": session.items or [],
        "diy_preferences": session.diy_preferences or {},
        "pricing_snapshot": session.pricing_snapshot or {},
        "store_total_cents": session.store_total_cents,
        "member_total_cents": session.member_total_cents,
        "created_at": session.created_at.isoformat() if session.created_at else None,
        "updated_at": session.updated_at.isoformat() if session.updated_at else None,
        "submitted_at": session.submitted_at.isoformat() if session.submitted_at else None,
        "confirmed_at": session.confirmed_at.isoformat() if session.confirmed_at else None,
        "cancelled_at": session.cancelled_at.isoformat() if session.cancelled_at else None,
    }


def _staff_selection_view(session: SelectionSession) -> dict:
    """普通员工的现场只读选单不携带顾客、评价、偏好或计价信息。"""
    return {
        "id": session.id,
        "source": session.source,
        "device_label": session.device_label,
        "status": session.status,
        "items": session.items or [],
        "submitted_at": session.submitted_at.isoformat() if session.submitted_at else None,
    }


class FeedbackFollowUpIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    follow_up_status: Literal["open", "in_progress", "resolved", "dismissed"]
    follow_up_note: str = Field(default="", max_length=1000)


def _feedback_view(row: ServiceFeedback | VisitFeedback, feedback_type: str) -> dict:
    return {
        "id": row.id,
        "feedback_type": feedback_type,
        "store_id": row.store_id,
        "selection_session_id": row.selection_session_id if feedback_type == "service_review" else None,
        "customer_id": row.customer_id,
        "rating": row.rating,
        "tags": row.tags or [],
        "note": row.note,
        "source": "completed_service" if feedback_type == "service_review" else row.source,
        "follow_up_status": row.follow_up_status,
        "follow_up_staff_id": row.follow_up_staff_id,
        "follow_up_note": row.follow_up_note,
        "followed_up_at": row.followed_up_at.isoformat() if row.followed_up_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/feedback")
def list_feedback(
    low_rating_only: bool = Query(False),
    follow_up_status: str | None = Query(None),
    feedback_type: Literal["service_review", "visit_feedback"] | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> Paginated:
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    store_id = _staff_store_id(staff)
    queries = []
    if feedback_type in {None, "service_review"}:
        query = select(
            ServiceFeedback.id.label("id"),
            literal("service_review").label("feedback_type"),
            ServiceFeedback.store_id.label("store_id"),
            ServiceFeedback.selection_session_id.label("selection_session_id"),
            ServiceFeedback.customer_id.label("customer_id"),
            ServiceFeedback.rating.label("rating"),
            ServiceFeedback.tags.label("tags"),
            ServiceFeedback.note.label("note"),
            literal("completed_service").label("source"),
            ServiceFeedback.follow_up_status.label("follow_up_status"),
            ServiceFeedback.follow_up_staff_id.label("follow_up_staff_id"),
            ServiceFeedback.follow_up_note.label("follow_up_note"),
            ServiceFeedback.followed_up_at.label("followed_up_at"),
            ServiceFeedback.created_at.label("created_at"),
        ).where(ServiceFeedback.store_id == store_id)
        if low_rating_only:
            query = query.where(ServiceFeedback.rating <= 2)
        if follow_up_status:
            query = query.where(ServiceFeedback.follow_up_status == follow_up_status)
        queries.append(query)
    if feedback_type in {None, "visit_feedback"}:
        query = select(
            VisitFeedback.id.label("id"),
            literal("visit_feedback").label("feedback_type"),
            VisitFeedback.store_id.label("store_id"),
            literal(None).label("selection_session_id"),
            VisitFeedback.customer_id.label("customer_id"),
            VisitFeedback.rating.label("rating"),
            VisitFeedback.tags.label("tags"),
            VisitFeedback.note.label("note"),
            VisitFeedback.source.label("source"),
            VisitFeedback.follow_up_status.label("follow_up_status"),
            VisitFeedback.follow_up_staff_id.label("follow_up_staff_id"),
            VisitFeedback.follow_up_note.label("follow_up_note"),
            VisitFeedback.followed_up_at.label("followed_up_at"),
            VisitFeedback.created_at.label("created_at"),
        ).where(VisitFeedback.store_id == store_id)
        if low_rating_only:
            query = query.where(VisitFeedback.rating <= 2)
        if follow_up_status:
            query = query.where(VisitFeedback.follow_up_status == follow_up_status)
        queries.append(query)

    combined = union_all(*queries).subquery()
    total = db.scalar(select(sa_func.count()).select_from(combined)) or 0
    records = db.execute(
        select(combined)
        .order_by(combined.c.created_at.desc(), combined.c.feedback_type.desc(), combined.c.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).mappings().all()
    rows = []
    for record in records:
        row = dict(record)
        row["tags"] = row["tags"] or []
        row["followed_up_at"] = row["followed_up_at"].isoformat() if row["followed_up_at"] else None
        row["created_at"] = row["created_at"].isoformat() if row["created_at"] else None
        rows.append(row)
    customer_ids = {row["customer_id"] for row in rows if row.get("customer_id")}
    phones = dict(db.execute(select(User.id, User.phone).where(User.id.in_(customer_ids))).all()) if customer_ids else {}
    for row in rows:
        phone = phones.get(row.get("customer_id")) if row.get("customer_id") else None
        row["customer_phone"] = phone or None
    return {
        "items": rows,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def _feedback_by_type(db: Session, feedback_type: str, feedback_id: int):
    model = ServiceFeedback if feedback_type == "service_review" else VisitFeedback
    return db.get(model, feedback_id)


@router.get("/feedback/{feedback_type}/{feedback_id}")
def get_feedback_detail(
    feedback_type: Literal["service_review", "visit_feedback"],
    feedback_id: int,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    feedback = _feedback_by_type(db, feedback_type, feedback_id)
    if not feedback or feedback.store_id != _staff_store_id(staff):
        raise HTTPException(status_code=404, detail="评价不存在")
    customer = db.get(User, feedback.customer_id) if feedback.customer_id else None
    result = _feedback_view(feedback, feedback_type)
    if isinstance(feedback, VisitFeedback):
        result["callback_phone"] = feedback.callback_phone
    result["customer_phone"] = customer.phone if customer and customer.phone else None
    return result


@router.patch("/feedback/{feedback_type}/{feedback_id}")
def update_feedback_follow_up_by_type(
    feedback_type: Literal["service_review", "visit_feedback"],
    feedback_id: int,
    body: FeedbackFollowUpIn,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    model = ServiceFeedback if feedback_type == "service_review" else VisitFeedback
    feedback = db.scalar(select(model).where(
        model.id == feedback_id, model.store_id == _staff_store_id(staff),
    ).with_for_update().execution_options(populate_existing=True))
    if not feedback or feedback.store_id != _staff_store_id(staff):
        raise HTTPException(status_code=404, detail="评价不存在")
    unchanged = (
        feedback.follow_up_status == body.follow_up_status
        and feedback.follow_up_note == body.follow_up_note.strip()
        and feedback.follow_up_staff_id == staff.id
    )
    if not unchanged:
        feedback.follow_up_status = body.follow_up_status
        feedback.follow_up_note = body.follow_up_note.strip()
        feedback.follow_up_staff_id = staff.id
        feedback.followed_up_at = datetime.now(timezone.utc)
        _audit(db, staff, "update_feedback_follow_up", feedback_type, str(feedback.id), {
            "store_id": feedback.store_id,
            "feedback_type": feedback_type,
            "follow_up_status": feedback.follow_up_status,
        })
    db.commit()
    customer = db.get(User, feedback.customer_id) if feedback.customer_id else None
    result = _feedback_view(feedback, feedback_type)
    result["customer_phone"] = customer.phone if customer and customer.phone else None
    return result


@router.patch("/feedback/{feedback_id}")
def update_feedback_follow_up(
    feedback_id: int,
    body: FeedbackFollowUpIn,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    feedback = db.scalar(select(ServiceFeedback).where(
        ServiceFeedback.id == feedback_id, ServiceFeedback.store_id == _staff_store_id(staff),
    ).with_for_update().execution_options(populate_existing=True))
    if not feedback or feedback.store_id != _staff_store_id(staff):
        raise HTTPException(status_code=404, detail="评价不存在")
    unchanged = (
        feedback.follow_up_status == body.follow_up_status
        and feedback.follow_up_note == body.follow_up_note.strip()
        and feedback.follow_up_staff_id == staff.id
    )
    if not unchanged:
        feedback.follow_up_status = body.follow_up_status
        feedback.follow_up_note = body.follow_up_note.strip()[:1000]
        feedback.follow_up_staff_id = staff.id
        feedback.followed_up_at = datetime.now(timezone.utc)
        _audit(db, staff, "update_feedback_follow_up", "service_feedback", str(feedback.id), {
            "store_id": feedback.store_id,
            "follow_up_status": feedback.follow_up_status,
        })
    db.commit()
    return {
        "id": feedback.id,
        "follow_up_status": feedback.follow_up_status,
        "follow_up_staff_id": feedback.follow_up_staff_id,
        "follow_up_note": feedback.follow_up_note,
        "followed_up_at": feedback.followed_up_at.isoformat() if feedback.followed_up_at else None,
    }


@router.get("/brand/exceptions")
def brand_exceptions(
    response: Response,
    status: str | None = "open",
    focus: Literal["all", "overdue", "unassigned"] = "all",
    offset: int = Query(0, ge=0),
    limit: int = Query(300, ge=1, le=300),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Cross-store exception queue for headquarters operations."""
    staff = _current_staff(authorization, db)
    _require_headquarters_admin(staff)
    response.headers["Cache-Control"] = "private, no-store"
    now = datetime.now(UTC)
    issue = OperationalException
    is_late = and_(issue.status == "open", issue.due_at < now)
    unassigned = issue.assigned_staff_id.is_(None)
    query = select(issue, Store).join(Store, Store.id == issue.store_id)
    if status:
        query = query.where(issue.status == status)
    counts = query.with_only_columns(
        Store.id, Store.name, Store.store_code, issue.exception_type,
        sa_func.count(issue.id), sa_func.sum(case((is_late, 1), else_=0)),
        sa_func.sum(case((unassigned, 1), else_=0)),
    ).group_by(Store.id, Store.name, Store.store_code, issue.exception_type)
    store_counts: dict[int, dict] = {}
    type_counts: dict[str, int] = {}
    totals = {"all": 0, "overdue": 0, "unassigned": 0}
    for store_id, name, code, kind, count, late, vacant in db.execute(counts):
        totals["all"] += count
        totals["overdue"] += late
        totals["unassigned"] += vacant
        group = store_counts.setdefault(store_id, {
            "store_id": store_id, "store_name": name, "store_code": code, "count": 0, "overdue": 0,
        })
        group["count"] += count
        group["overdue"] += late
        type_counts[kind] = type_counts.get(kind, 0) + count
    if focus == "overdue":
        query = query.where(is_late).order_by(issue.due_at.asc())
    elif focus == "unassigned":
        query = query.where(unassigned)
    rows = db.execute(query.order_by(issue.id.desc()).offset(offset).limit(limit)).all()
    owner_ids = {exception.assigned_staff_id for exception, _store in rows if exception.assigned_staff_id}
    owners = {member.id: member.name for member in db.scalars(select(Staff).where(Staff.id.in_(owner_ids)))} if owner_ids else {}
    items = []
    for exception, store in rows:
        due_at = _summary_utc(exception.due_at) if exception.due_at else None
        overdue = bool(exception.status == "open" and due_at and due_at < now)
        items.append({
            "id": exception.id,
            "store_id": store.id,
            "store_name": store.name,
            "store_code": store.store_code,
            "exception_type": exception.exception_type,
            "severity": exception.severity,
            "status": exception.status,
            "title": exception.title,
            "detail": exception.detail,
            "entity_type": exception.entity_type,
            "entity_id": exception.entity_id,
            "assigned_staff_id": exception.assigned_staff_id,
            "owner": owners.get(exception.assigned_staff_id),
            "due_at": due_at.isoformat() if due_at else None,
            "overdue": overdue,
            "created_at": exception.created_at.isoformat() if exception.created_at else None,
        })
    return {
        "items": items,
        "total": totals["all"],
        "matched": totals[focus],
        "summary": {
            "by_type": type_counts,
            "by_store": sorted(store_counts.values(), key=lambda row: row["count"], reverse=True),
            "overdue": totals["overdue"],
            "unassigned": totals["unassigned"],
        },
    }


@router.get("/brand/workforce")
def brand_workforce(
    day: str | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Cross-store workforce snapshot for headquarters."""
    staff = _current_staff(authorization, db)
    _require_headquarters_admin(staff)
    local_tz = ZoneInfo("Asia/Shanghai")
    try:
        board_date = date.fromisoformat(day) if day else datetime.now(local_tz).date()
    except ValueError:
        raise HTTPException(status_code=400, detail={"code": "INVALID_DATE", "message": "日期必须为 YYYY-MM-DD"})
    stores = list(db.scalars(select(Store).order_by(Store.id)))
    store_ids = [store.id for store in stores]
    if not store_ids:
        return {"date": board_date.isoformat(), "summary": {"technicians": 0, "on_duty": 0, "on_leave": 0, "bookings": 0}, "stores": []}
    technicians = list(db.scalars(select(Technician).where(Technician.store_id.in_(store_ids))))
    leaves = list(db.scalars(select(TechnicianLeaveRequest).where(
        TechnicianLeaveRequest.store_id.in_(store_ids),
        TechnicianLeaveRequest.status == "approved",
        TechnicianLeaveRequest.start_date <= board_date,
        TechnicianLeaveRequest.end_date >= board_date,
    )))
    leave_tech_ids = {leave.technician_id for leave in leaves}
    shifts = list(db.scalars(select(TechnicianShift).where(
        TechnicianShift.store_id.in_(store_ids),
        TechnicianShift.work_date == board_date,
    )))
    shift_by_tech = {shift.technician_id: shift for shift in shifts}
    booking_rows = db.execute(
        select(ServiceAssignment.technician_id, sa_func.count())
        .join(ServiceOrder, ServiceOrder.id == ServiceAssignment.service_order_id)
        .join(Order, Order.id == ServiceOrder.order_id)
        .where(
            ServiceAssignment.store_id.in_(store_ids),
            ServiceAssignment.status.in_(("assigned", "ready", "in_service")),
            Order.booking_date == board_date.isoformat(),
        )
        .group_by(ServiceAssignment.technician_id)
    ).all()
    bookings_by_tech = {technician_id: int(count) for technician_id, count in booking_rows}
    techs_by_store: dict[int, list[Technician]] = {}
    for technician in technicians:
        techs_by_store.setdefault(technician.store_id, []).append(technician)
    status_labels = {"available": "在岗", "busy": "服务中", "off": "休息", "resigned": "离职"}
    rows = []
    total_techs = total_on_duty = total_leave = total_bookings = 0
    for store in stores:
        store_techs = [technician for technician in techs_by_store.get(store.id, []) if technician.status != "resigned"]
        items = []
        for technician in store_techs:
            shift = shift_by_tech.get(technician.id)
            on_leave = technician.id in leave_tech_ids
            bookings = bookings_by_tech.get(technician.id, 0)
            on_duty = not on_leave and technician.status in ("available", "busy")
            items.append({
                "technician_id": technician.id,
                "name": technician.name,
                "status": technician.status,
                "status_label": "请假" if on_leave else status_labels.get(technician.status, technician.status),
                "on_duty": on_duty,
                "on_leave": on_leave,
                "shift_type": shift.shift_type if shift else None,
                "booking_count": bookings,
            })
        store_on_duty = sum(1 for item in items if item["on_duty"])
        store_leave = sum(1 for item in items if item["on_leave"])
        store_bookings = sum(item["booking_count"] for item in items)
        total_techs += len(items)
        total_on_duty += store_on_duty
        total_leave += store_leave
        total_bookings += store_bookings
        rows.append({
            "store_id": store.id,
            "store_code": store.store_code,
            "store_name": store.name,
            "status": store.status,
            "technician_count": len(items),
            "on_duty": store_on_duty,
            "on_leave": store_leave,
            "booking_count": store_bookings,
            "technicians": items,
        })
    return {
        "date": board_date.isoformat(),
        "summary": {
            "technicians": total_techs,
            "on_duty": total_on_duty,
            "on_leave": total_leave,
            "bookings": total_bookings,
        },
        "stores": rows,
    }


def _stale_selection_condition(now: datetime | None = None):
    """Submitted/confirmed orders older than 30 minutes that have not started service.

    SelectionSession has no trustworthy in-service/completed state; the linked
    PositionOccupancy is the authority. Waiting for service still counts as not
    started, while any real start/end timestamp or active service status removes
    the order from this queue.
    """
    cutoff = (now or datetime.now(UTC)) - timedelta(minutes=30)
    served = exists(select(PositionOccupancy.id).where(
        PositionOccupancy.store_id == SelectionSession.store_id,
        PositionOccupancy.selection_session_id == SelectionSession.id,
        or_(
            PositionOccupancy.status.in_(("in_service", "post_service_present", "cleaning")),
            PositionOccupancy.actual_start_at.isnot(None),
            PositionOccupancy.actual_service_end_at.isnot(None),
        ),
    ))
    return and_(
        SelectionSession.status.in_(("submitted", "confirmed")),
        # Legacy sessions may only have a confirmation time. Draft age is never evidence of waiting.
        sa_func.coalesce(SelectionSession.submitted_at, SelectionSession.confirmed_at) < cutoff,
        ~served,
    )


@router.get("/selection-sessions")
def list_selection_sessions(
    status: str | None = Query(None),
    needs_position_assignment: bool | None = Query(None),
    active_only: bool = Query(False),
    stale_only: bool = Query(False),
    period: Literal["all", "today", "7d"] = Query("all"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> Paginated:
    staff = _current_staff(authorization, db)
    store_id = _staff_store_id(staff)
    q = select(SelectionSession).where(SelectionSession.store_id == store_id)
    if active_only:
        q = q.where(SelectionSession.status.in_(("submitted", "confirmed")))
    if stale_only:
        q = q.where(_stale_selection_condition())
    if period != "all":
        local_now = datetime.now(ZoneInfo("Asia/Shanghai"))
        if period == "today":
            start_local = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        else:
            start_local = (local_now - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
        start_at = start_local.astimezone(UTC)
        q = q.where(
            sa_func.coalesce(SelectionSession.submitted_at, SelectionSession.created_at) >= start_at,
        )
    if staff.role == "staff":
        q = q.where(SelectionSession.status == "submitted")
    elif status:
        q = q.where(SelectionSession.status == status)
    unassigned = and_(
        SelectionSession.status.in_(("submitted", "confirmed")),
        SelectionSession.fulfillment_order_id.is_(None),
        ~select(PositionOccupancy.id).where(
            PositionOccupancy.selection_session_id == SelectionSession.id,
        ).exists(),
    )
    if needs_position_assignment is not None:
        q = q.where(unassigned if needs_position_assignment else ~unassigned)
    q = q.order_by(SelectionSession.created_at.desc())
    total = db.scalar(select(sa_func.count()).select_from(q.subquery())) or 0
    rows = db.execute(
        select(SelectionSession, User, ServiceFeedback)
        .outerjoin(User, User.id == SelectionSession.customer_id)
        .outerjoin(ServiceFeedback, ServiceFeedback.selection_session_id == SelectionSession.id)
        .where(SelectionSession.id.in_(select(q.subquery().c.id)))
        .order_by(SelectionSession.created_at.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).all()
    items = (
        [_staff_selection_view(session) for session, _, _ in rows]
        if staff.role == "staff"
        else [_selection_view(session, customer, feedback) for session, customer, feedback in rows]
    )
    session_ids = [session.id for session, _, _ in rows]
    positions = {
        occupancy.selection_session_id: (occupancy, room)
        for occupancy, room in db.execute(
            select(PositionOccupancy, Room)
            .join(Room, Room.id == PositionOccupancy.room_id)
            .where(PositionOccupancy.store_id == store_id, PositionOccupancy.selection_session_id.in_(session_ids))
            .order_by(PositionOccupancy.id)
        ).all()
    } if session_ids else {}
    for item, (session, _, _) in zip(items, rows):
        linked = positions.get(session.id)
        item["position"] = None if not linked else {
            "occupancy_id": linked[0].id, "room_id": linked[1].id,
            "name": linked[1].customer_label or linked[1].name, "status": linked[0].status,
        }
        workflow_state = _selection_workflow_state(session, linked[0] if linked else None)
        if staff.role != "staff":
            item["workflow_state"] = workflow_state
            item["workflow_label"] = _WORKFLOW_LABELS[workflow_state]
        item["needs_position_assignment"] = (
            linked is None and session.status in {"submitted", "confirmed"} and session.fulfillment_order_id is None
        )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def _service_anomaly_query(store_id: int):
    return (
        select(PositionOccupancy, Room, SelectionSession)
        .join(Room, Room.id == PositionOccupancy.room_id)
        .outerjoin(SelectionSession, SelectionSession.id == PositionOccupancy.selection_session_id)
        .where(
            PositionOccupancy.store_id == store_id,
            PositionOccupancy.status.in_(("waiting_service", "in_service", "post_service_present")),
            or_(
                SelectionSession.id.is_(None),
                SelectionSession.status.in_(("cancelled", "expired")),
                SelectionSession.store_id != PositionOccupancy.store_id,
                Room.store_id != PositionOccupancy.store_id,
            ),
        )
    )


def _service_anomaly_items(db: Session, store_id: int) -> list[dict]:
    rows = db.execute(
        _service_anomaly_query(store_id)
        .order_by(PositionOccupancy.id.desc())
        .limit(200)
    ).all()
    items = []
    for occupancy, room, selection in rows:
        if selection is None:
            reason = "missing_selection"
            label = "服务位有活动服务，但关联选单不存在"
        elif selection.store_id != occupancy.store_id:
            reason = "store_mismatch"
            label = "服务位与选单不属于同一门店"
        elif room.store_id != occupancy.store_id:
            reason = "room_store_mismatch"
            label = "服务位房间不属于当前门店"
        else:
            reason = "inactive_selection"
            label = "服务位关联的选单已取消或过期"
        items.append({
            "id": occupancy.id,
            "reason": reason,
            "label": label,
            "occupancy_status": occupancy.status,
            "room_id": room.id,
            "room_name": room.customer_label or room.name,
            "selection_session_id": occupancy.selection_session_id if selection is not None else None,
            "selection_status": selection.status if selection is not None else None,
        })
    return items


def _position_conflict_items(db: Session, store_id: int) -> list[dict]:
    rows = db.execute(
        select(PositionOccupancy, Room, SelectionSession)
        .join(Room, Room.id == PositionOccupancy.room_id)
        .join(SelectionSession, SelectionSession.id == PositionOccupancy.selection_session_id)
        .where(
            PositionOccupancy.store_id == store_id,
            PositionOccupancy.active_room_id.is_not(None),
            PositionOccupancy.status.in_(("waiting_service", "in_service", "post_service_present")),
            SelectionSession.status.in_(("submitted", "confirmed")),
        )
        .order_by(PositionOccupancy.id)
    ).all()
    grouped: dict[int, list] = {}
    for occupancy, room, _selection in rows:
        grouped.setdefault(room.parent_room_id or room.id, []).append((occupancy, room))
    if not grouped:
        return []
    display_rooms = {
        room.id: room for room in db.scalars(select(Room).where(Room.id.in_(grouped.keys())))
    }
    items = []
    for display_id, group in grouped.items():
        if len(group) <= 1:
            continue
        display_room = display_rooms.get(display_id) or group[0][1]
        occupancy_ids = [occupancy.id for occupancy, _room in group]
        items.append({
            "id": min(occupancy_ids),
            "reason": "position_conflict",
            "label": "同一服务区存在多个活动服务，需要核对",
            "occupancy_status": "conflict",
            "room_id": display_id,
            "room_name": display_room.customer_label or display_room.name,
            "selection_session_id": None,
            "selection_status": None,
            "occupancy_ids": occupancy_ids,
        })
    return items


def _all_service_anomaly_items(db: Session, store_id: int) -> list[dict]:
    return [*_service_anomaly_items(db, store_id), *_position_conflict_items(db, store_id)]


@router.get("/service-anomalies")
def manager_service_anomalies(
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Provable current-model anomalies only; no payment/order inference."""
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    store_id = _staff_store_id(staff)
    items = _all_service_anomaly_items(db, store_id)
    return {"items": items, "total": len(items)}


def _sync_service_anomalies_for_store(db: Session, store_id: int, actor_staff_id: int | None = None) -> dict:
    """Pure store-scoped sync used by the manager endpoint and the scheduler."""

    items = _all_service_anomaly_items(db, store_id)
    existing = list(db.scalars(select(OperationalException).where(
        OperationalException.store_id == store_id,
        OperationalException.exception_type.like("service_%"),
    )))
    by_key = {row.dedupe_key: row for row in existing}
    now = datetime.now(UTC)
    created = updated = reopened = resolved = 0
    detected_keys = {f"service_anomaly:{item['id']}:{item['reason']}"[:160] for item in items}
    for item in items:
        exception_type = f"service_{item['reason']}"
        dedupe_key = f"service_anomaly:{item['id']}:{item['reason']}"[:160]
        title = f"{item['label']}（{item['room_name']}）"
        detail = {
            "occupancy_id": item["id"],
            "room_id": item["room_id"],
            "room_name": item["room_name"],
            "occupancy_status": item["occupancy_status"],
            "selection_session_id": item["selection_session_id"],
            "selection_status": item["selection_status"],
            "occupancy_ids": item.get("occupancy_ids", [item["id"]]),
            "missing_scans": 0,
            "detector": "position_occupancy_link_v1",
        }
        row = by_key.get(dedupe_key)
        if row is None:
            db.add(OperationalException(
                store_id=store_id,
                exception_type=exception_type,
                severity="warning",
                status="open",
                dedupe_key=dedupe_key,
                title=title[:160],
                detail=detail,
                entity_type="position_occupancy",
                entity_id=str(item["id"]),
                due_at=now + timedelta(hours=24),
            ))
            created += 1
            continue
        if row.status == "resolved":
            row.status = "open"
            row.resolved_at = None
            row.resolution_note = ""
            reopened += 1
        row.title = title[:160]
        row.detail = detail
        updated += 1
    for row in existing:
        if row.dedupe_key in detected_keys or row.status == "resolved":
            continue
        detail = dict(row.detail or {})
        misses = int(detail.get("missing_scans") or 0) + 1
        detail["missing_scans"] = misses
        row.detail = detail
        if misses >= 5:
            row.status = "resolved"
            row.resolved_at = now
            row.resolution_note = "连续 5 次检测未再发现，系统自动关闭"
            resolved += 1
            db.add(AuditLog(
                actor_type="system", actor_id="service_anomaly_detector", store_id=store_id,
                action="auto_resolve_service_anomaly", entity_type="operational_exception",
                entity_id=str(row.id),
                detail={"dedupe_key": row.dedupe_key, "missing_scans": misses},
            ))
    if created or reopened or resolved:
        db.add(AuditLog(
            actor_type="staff" if actor_staff_id is not None else "system",
            actor_id=str(actor_staff_id) if actor_staff_id is not None else "service_anomaly_detector",
            store_id=store_id,
            action="sync_service_anomalies", entity_type="operational_exception",
            entity_id=str(store_id),
            detail={"detected": len(items), "created": created, "updated": updated, "reopened": reopened, "resolved": resolved},
        ))
    return {"detected": len(items), "created": created, "updated": updated, "reopened": reopened, "resolved": resolved}


@router.post("/service-anomalies/sync")
def sync_manager_service_anomalies(
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Upsert current service anomalies into the persistent exception queue."""
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    result = _sync_service_anomalies_for_store(db, _staff_store_id(staff), staff.id)
    db.commit()
    return result


@router.get("/access")
def get_staff_access(
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    """Expose the same capability matrix the API uses, for UI affordances/tests."""
    staff = _current_staff(authorization, db)
    return {
        "role": staff.role,
        "store_id": staff.store_id,
        "technician_id": staff.technician_id,
        "capabilities": staff_capabilities(staff.role, staff.store_id, staff.technician_id),
    }


@router.get("/manager/unassigned-services")
def manager_unassigned_services(
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Waiting services that have no assigned technician, with room context."""
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    store_id = _staff_store_id(staff)
    rows = db.execute(
        select(PositionOccupancy, Room, SelectionSession)
        .join(Room, Room.id == PositionOccupancy.room_id)
        .join(SelectionSession, SelectionSession.id == PositionOccupancy.selection_session_id)
        .where(
            PositionOccupancy.store_id == store_id,
            PositionOccupancy.status == "waiting_service",
            PositionOccupancy.serviced_by_technician_id.is_(None),
        )
        .order_by(PositionOccupancy.id)
        .limit(100)
    ).all()
    items = []
    for occupancy, room, selection in rows:
        items.append({
            "occupancy_id": occupancy.id,
            "room_id": room.id,
            "room_name": room.customer_label or room.name,
            "selection_session_id": selection.id,
            "items": [
                {"name": str(item.get("name") or item.get("project_name") or "服务项目"), "quantity": int(item.get("quantity") or 1)}
                for item in (selection.items or []) if isinstance(item, dict)
            ],
            "waiting_since": occupancy.created_at.isoformat() if occupancy.created_at else None,
        })
    return {"items": items, "total": len(items)}


@router.post("/manager/service-orders/{session_id}/portions/{key}/{action}")
def manager_portion(session_id: str, key: str, action: str, body: PortionAction,
                    authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    if action not in {"confirm", "release"}:
        raise HTTPException(404)
    return change_portion(db, _staff_store_id(staff), session_id, key, action, body.version, staff)


@router.get("/manager/service-orders")
def manager_service_orders(
    status: Literal["waiting_service", "in_service", "completed"] = Query("waiting_service"),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Store-wide service occupancy list for the manager mobile board."""
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    store_id = _staff_store_id(staff)
    local_now = datetime.now(ZoneInfo("Asia/Shanghai"))
    day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)
    query = (
        select(PositionOccupancy, Room, SelectionSession, Technician)
        .join(Room, Room.id == PositionOccupancy.room_id)
        .join(SelectionSession, SelectionSession.id == PositionOccupancy.selection_session_id)
        .outerjoin(Technician, Technician.id == PositionOccupancy.serviced_by_technician_id)
        .where(PositionOccupancy.store_id == store_id)
    )
    if status == "completed":
        query = query.where(
            PositionOccupancy.actual_service_end_at.isnot(None),
            PositionOccupancy.actual_service_end_at >= day_start,
        ).order_by(PositionOccupancy.actual_service_end_at.desc())
    else:
        query = query.where(PositionOccupancy.status == status).order_by(PositionOccupancy.created_at)
    rows = db.execute(query.limit(200)).all()
    selection_ids = [selection.id for _occupancy, _room, selection, _technician in rows]
    recorded = set(db.scalars(select(CustomerProfileRecord.selection_session_id).where(
        CustomerProfileRecord.store_id == store_id,
        CustomerProfileRecord.schema_version == 7,
        CustomerProfileRecord.selection_session_id.in_(selection_ids),
    ))) if selection_ids else set()
    items = [{
        "occupancy_id": occupancy.id,
        "room_id": room.id,
        "room_name": room.customer_label or room.name,
        "occupancy_status": occupancy.status,
        "technician_name": technician.name if technician else None,
        "selection_session_id": selection.id,
        "items": [
            {"name": str(item.get("name") or item.get("project_name") or "服务项目"), "quantity": int(item.get("quantity") or 1)}
            for item in (selection.items or []) if isinstance(item, dict)
        ],
        "portions": portions_view(db, selection),
        "record_completed": selection.id in recorded,
        "actual_start_at": occupancy.actual_start_at.isoformat() if occupancy.actual_start_at else None,
        "actual_end_at": occupancy.actual_service_end_at.isoformat() if occupancy.actual_service_end_at else None,
        "expected_end_at": occupancy.expected_end_at.isoformat() if occupancy.expected_end_at else None,
        "created_at": occupancy.created_at.isoformat() if occupancy.created_at else None,
    } for occupancy, room, selection, technician in rows]
    if status == "waiting_service":
        unseated = db.scalars(select(SelectionSession).where(
            SelectionSession.store_id == store_id, SelectionSession.status.in_(("submitted", "confirmed")),
            ~exists().where(PositionOccupancy.selection_session_id == SelectionSession.id),
            SelectionSession.submitted_at >= local_now.astimezone(UTC) - timedelta(hours=2),
        ).order_by(SelectionSession.submitted_at.desc()).limit(200))
        for session in unseated:
            portions = portions_view(db, session)
            if any(row["status"] in {"requested", "assigned"} for row in portions):
                items.append({"occupancy_id": None, "room_name": "未排座", "occupancy_status": "unassigned",
                              "selection_session_id": session.id, "portions": portions, "items": [],
                              "created_at": session.submitted_at.isoformat()})
    return {"status": status, "items": items, "total": len(items)}


@router.get("/manager/workbench")
def manager_workbench(
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    """店长工作台汇总：只返回需要关注的数量，不复制订单明细。"""
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    store_id = _staff_store_id(staff)
    local_now = datetime.now(ZoneInfo("Asia/Shanghai"))
    day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)
    today_orders = db.scalar(select(sa_func.count()).select_from(SelectionSession).where(
        SelectionSession.store_id == store_id,
        SelectionSession.status.in_(("submitted", "confirmed")),
        SelectionSession.created_at >= day_start,
    )) or 0
    in_service = db.scalar(select(sa_func.count()).select_from(PositionOccupancy).where(
        PositionOccupancy.store_id == store_id,
        PositionOccupancy.status == "in_service",
    )) or 0
    waiting_service = db.scalar(select(sa_func.count()).select_from(PositionOccupancy).where(
        PositionOccupancy.store_id == store_id,
        PositionOccupancy.status == "waiting_service",
    )) or 0
    unassigned_service = db.scalar(select(sa_func.count()).select_from(PositionOccupancy).where(
        PositionOccupancy.store_id == store_id,
        PositionOccupancy.status == "waiting_service",
        PositionOccupancy.serviced_by_technician_id.is_(None),
    )) or 0
    completed_today = db.scalar(select(sa_func.count()).select_from(PositionOccupancy).where(
        PositionOccupancy.store_id == store_id,
        PositionOccupancy.actual_service_end_at.isnot(None),
        PositionOccupancy.actual_service_end_at >= day_start,
    )) or 0
    stale_orders = db.scalar(select(sa_func.count()).select_from(SelectionSession).where(
        SelectionSession.store_id == store_id,
        _stale_selection_condition(),
    )) or 0
    service_anomalies = len(_all_service_anomaly_items(db, store_id))
    pending_checkout = db.scalar(select(sa_func.count()).select_from(Order).where(
        Order.store_id == store_id,
        Order.status == "pending_checkout",
    )) or 0
    low_reviews = review_totals(db, [store_id]).get(store_id, {}).get("pending_low_rating_count", 0)
    open_exceptions = db.scalar(select(sa_func.count()).select_from(OperationalException).where(
        OperationalException.store_id == store_id,
        OperationalException.status.in_(("open", "acknowledged")),
    )) or 0
    overdue_exceptions = db.scalar(select(sa_func.count()).select_from(OperationalException).where(
        OperationalException.store_id == store_id,
        OperationalException.status.in_(("open", "acknowledged")),
        OperationalException.due_at.isnot(None),
        OperationalException.due_at < datetime.now(UTC),
    )) or 0
    record_follow_up = pending_record_summary(db, store_id, datetime.now(UTC))
    attention = []
    if record_follow_up['pending_count']:
        attention.append({'key': 'record_pending', 'label': '近30天服务记录待补填', 'count': record_follow_up['pending_count']})
    if stale_orders:
        attention.append({"key": "stale_order", "label": "订单超过30分钟未开始", "count": stale_orders})
    if low_reviews:
        attention.append({"key": "low_review", "label": "低分评价待跟进", "count": low_reviews})
    if unassigned_service:
        attention.append({"key": "unassigned_service", "label": "待服务订单尚未分配技师", "count": unassigned_service})
    if service_anomalies:
        attention.append({"key": "service_anomaly", "label": "服务位与选单关联异常", "count": service_anomalies})
    if open_exceptions:
        attention.append({"key": "exception_queue", "label": "异常待处理", "count": open_exceptions})
    if overdue_exceptions:
        attention.append({"key": "exception_overdue", "label": "异常已逾期", "count": overdue_exceptions})
    return {
        "store_id": store_id,
        "generated_at": datetime.now(UTC).isoformat(),
        "record_follow_up": record_follow_up,
        "summary": {
            "today_orders": today_orders,
            "waiting_service": waiting_service,
            "unassigned_service": unassigned_service,
            "in_service": in_service,
            "completed_today": completed_today,
            "service_anomalies": service_anomalies,
            "pending_checkout": pending_checkout,
            "open_exceptions": open_exceptions,
            "overdue_exceptions": overdue_exceptions,
            "attention": sum(int(item["count"]) for item in attention if item["key"] != "exception_overdue"),
        },
        "attention": attention,
    }


@router.get("/selection-sessions/{session_id}")
def get_manager_selection_session(
    session_id: str,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    """店长订单深链详情；只读，不引入新的状态或分配操作。"""
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    session = _owned_selection(db, session_id, staff)
    customer = db.get(User, session.customer_id) if session.customer_id else None
    item = _selection_view(session, customer)
    linked = db.execute(
        select(PositionOccupancy, Room)
        .join(Room, Room.id == PositionOccupancy.room_id)
        .where(
            PositionOccupancy.store_id == session.store_id,
            PositionOccupancy.selection_session_id == session.id,
        )
        .order_by(PositionOccupancy.id.desc())
        .limit(1)
    ).first()
    item["position"] = None if linked is None else {
        "occupancy_id": linked[0].id,
        "room_id": linked[1].id,
        "name": linked[1].customer_label or linked[1].name,
        "status": linked[0].status,
    }
    workflow_state = _selection_workflow_state(session, linked[0] if linked else None)
    item["workflow_state"] = workflow_state
    item["workflow_label"] = _WORKFLOW_LABELS[workflow_state]
    item["timeline"] = _selection_timeline(session, linked[0] if linked else None)
    item["needs_position_assignment"] = (
        linked is None and session.status in {"submitted", "confirmed"} and session.fulfillment_order_id is None
    )
    return item


def _owned_selection(db: Session, session_id: str, staff: Staff) -> SelectionSession:
    session = db.get(SelectionSession, session_id)
    if not session or session.store_id != _staff_store_id(staff):
        raise HTTPException(status_code=404, detail="选单不存在")
    return session


def _locked_owned_selection(db: Session, session_id: str, staff: Staff) -> SelectionSession:
    session = db.scalar(
        select(SelectionSession)
        .where(SelectionSession.id == session_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not session or session.store_id != _staff_store_id(staff):
        raise HTTPException(status_code=404, detail="选单不存在")
    return session


class AssignSelectionPositionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    room_id: StrictInt = Field(gt=0)


@router.post("/selection-sessions/{session_id}/assign-position")
def assign_selection_position(
    session_id: str,
    body: AssignSelectionPositionIn,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    session = _locked_owned_selection(db, session_id, staff)
    if session.status not in {"submitted", "confirmed"}:
        raise HTTPException(status_code=409, detail="只有已提交或已确认的选单可以安排座位")
    existing = db.scalar(
        select(PositionOccupancy)
        .where(PositionOccupancy.selection_session_id == session.id)
        .order_by(PositionOccupancy.id.desc())
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if existing:
        if existing.active_session_id == session.id and existing.active_room_id == body.room_id:
            return occupancy_view(existing)
        raise HTTPException(status_code=409, detail={
            "code": "SELECTION_POSITION_ALREADY_ASSIGNED", "message": "该选单已有座位记录，请刷新后查看",
        })
    if session.fulfillment_order_id:
        raise HTTPException(status_code=409, detail="该选单已进入服务流程，请核对原服务位")

    target = db.scalar(select(Room).where(Room.id == body.room_id, Room.store_id == session.store_id))
    if not target:
        raise HTTPException(status_code=404, detail="服务位不存在")
    display_room_id = target.parent_room_id or target.id
    # Lock the existing display-room group in a stable order. Technician actions
    # already reject multiple active selections under the same parent room.
    room_group = list(db.scalars(
        select(Room).where(
            Room.store_id == session.store_id,
            or_(Room.id == display_room_id, Room.parent_room_id == display_room_id),
        ).order_by(Room.id).with_for_update().execution_options(populate_existing=True)
    ))
    target = next((room for room in room_group if room.id == body.room_id), None)
    parent = next((room for room in room_group if room.id == display_room_id), None)
    if (
        not target or (target.parent_room_id or target.id) != display_room_id
        or not target.is_service_position or target.is_space_container
        or target.operational_status != "active" or target.status != "available"
        or not parent or parent.operational_status != "active" or parent.status != "available"
    ):
        raise HTTPException(status_code=409, detail={
            "code": "POSITION_UNAVAILABLE", "message": "目标服务位暂不可用，请刷新后重新选择",
        })
    occupied = db.scalar(select(PositionOccupancy).where(
        PositionOccupancy.store_id == session.store_id,
        PositionOccupancy.active_room_id.in_([room.id for room in room_group]),
    ).order_by(PositionOccupancy.id).limit(1))
    if occupied:
        raise HTTPException(status_code=409, detail={
            "code": "POSITION_OCCUPIED" if occupied.active_room_id == target.id else "POSITION_OCCUPANCY_CONFLICT",
            "message": "该服务位或所属房间已有服务记录，请刷新后重新安排",
        })
    occupancy = PositionOccupancy(
        store_id=session.store_id, room_id=target.id, selection_session_id=session.id,
        active_room_id=target.id, active_session_id=session.id,
        status="waiting_service", source=session.source, hold_expires_at=None,
    )
    try:
        db.add(occupancy)
        db.flush()
        _audit(db, staff, "assign_selection_position", "selection_session", session.id, {
            "room_id": target.id, "occupancy_id": occupancy.id,
        })
        audit_occupancy(db, occupancy, "position_assigned", "staff", str(staff.id), {
            "selection_session_id": session.id, "room_id": target.id,
        })
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail={
            "code": "POSITION_OCCUPIED", "message": "座位或选单刚刚被安排，请刷新后查看",
        }) from exc
    db.refresh(occupancy)
    return occupancy_view(occupancy)


def _sync_unsettled_fulfillment_bill(
    db: Session,
    session: SelectionSession,
    pricing: dict,
) -> None:
    """把已转服务单但尚未收款的账单更新为本次确认冻结快照。"""
    if not session.fulfillment_order_id:
        return
    order = db.scalar(
        select(Order)
        .where(Order.id == session.fulfillment_order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not order or order.store_id != session.store_id:
        raise HTTPException(status_code=409, detail={
            "code": "FULFILLMENT_BILL_UNAVAILABLE",
            "message": "关联服务账单不存在或不属于当前门店",
        })
    service_order = db.scalar(
        select(ServiceOrder)
        .where(
            ServiceOrder.order_id == order.id,
            ServiceOrder.store_id == session.store_id,
        )
        .order_by(ServiceOrder.id.asc())
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not service_order:
        raise HTTPException(status_code=409, detail={
            "code": "FULFILLMENT_BILL_UNAVAILABLE",
            "message": "关联服务单不存在",
        })
    if (
        order.pay_status != "unpaid"
        or service_order.settled_at is not None
        or service_order.status == "completed"
    ):
        raise HTTPException(status_code=409, detail={
            "code": "FULFILLMENT_BILL_NOT_SYNCABLE",
            "message": "已收款或已结算的服务单不能追加确认项目",
        })
    pricing_lines = pricing.get("lines")
    if not isinstance(pricing_lines, list) or not all(isinstance(line, dict) for line in pricing_lines):
        raise HTTPException(status_code=409, detail={
            "code": "CONFIRMATION_PRICING_INVALID",
            "message": "确认冻结报价缺少服务账单项目",
        })
    frozen_items = [dict(line) for line in pricing_lines]
    payable_total = int(pricing.get("payable_total_cents", 0))
    store_total = int(pricing.get("store_total_cents", payable_total))
    order.items = frozen_items
    order.total_amount_cents = payable_total
    order.discount_cents = max(0, store_total - payable_total)
    order.member_discount_cents = max(
        0,
        store_total - int(pricing.get("member_total_cents", payable_total) or payable_total),
    )
    order.pay_amount_cents = payable_total
    service_order.items = frozen_items
    service_order.total_amount_cents = payable_total


def _selection_change_request_view(
    change: SelectionChangeRequest,
    session: SelectionSession,
    revision: SelectionRevision,
) -> dict:
    snapshot = revision.snapshot or {}
    return {
        "id": change.id,
        "state": change.state,
        "reason": change.reason,
        "created_at": change.created_at.isoformat() if change.created_at else None,
        "selection": {
            "id": session.id,
            "source": session.source,
            "device_label": session.device_label,
            "status": session.status,
        },
        "revision": {
            "id": revision.id,
            "revision_no": revision.revision_no,
            "added_items": snapshot.get("added_items", []),
            "pricing": snapshot.get("pricing", {}),
        },
    }


@router.get("/selection-change-requests")
def list_selection_change_requests(
    state: str = Query("awaiting_staff_confirmation"),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> Paginated:
    staff = _current_staff(authorization, db)
    store_id = _staff_store_id(staff)
    query = (
        select(SelectionChangeRequest, SelectionSession, SelectionRevision)
        .join(SelectionSession, SelectionSession.id == SelectionChangeRequest.selection_session_id)
        .join(SelectionRevision, SelectionRevision.id == SelectionChangeRequest.selection_revision_id)
        .where(SelectionSession.store_id == store_id)
        .order_by(SelectionChangeRequest.created_at.asc())
    )
    if state:
        query = query.where(SelectionChangeRequest.state == state)
    rows = db.execute(query).all()
    return {
        "items": [_selection_change_request_view(change, session, revision) for change, session, revision in rows],
        "total": len(rows),
    }


@router.post("/selection-sessions/{session_id}/confirm")
def confirm_selection_session(session_id: str, db: Session = Depends(get_db), authorization: str | None = Header(None)):
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    session = _locked_owned_selection(db, session_id, staff)
    if session.status == "confirmed":
        return _selection_view(session, db.get(User, session.customer_id) if session.customer_id else None)
    if session.status != "submitted":
        raise HTTPException(status_code=409, detail="只有已提交选单可以确认")
    submitted_revisions = list(db.scalars(
        select(SelectionRevision)
        .where(
            SelectionRevision.selection_session_id == session.id,
            SelectionRevision.state == "submitted",
        )
        .order_by(SelectionRevision.revision_no.desc(), SelectionRevision.id.asc())
        .with_for_update()
        .execution_options(populate_existing=True)
    ))
    revision = submitted_revisions[0] if submitted_revisions else None
    confirmed_at = datetime.now(timezone.utc)
    if revision is None:
        latest_revision_no = db.scalar(select(sa_func.max(SelectionRevision.revision_no)).where(
            SelectionRevision.selection_session_id == session.id,
        )) or 0
        revision = SelectionRevision(
            id=str(uuid.uuid4()),
            selection_session_id=session.id,
            revision_no=latest_revision_no + 1,
            state="submitted",
            idempotency_key=f"legacy-submit-confirm:{session.id}",
            snapshot={
                "items": list(session.items or []),
                "pricing": dict(session.pricing_snapshot or {}),
                "diy_preferences": dict(session.diy_preferences or {}),
            },
        )
        db.add(revision)
        db.flush()
    else:
        for superseded in submitted_revisions[1:]:
            superseded.state = "superseded"
    occupancy = db.scalar(
        select(PositionOccupancy)
        .where(PositionOccupancy.selection_session_id == session.id)
        .order_by(PositionOccupancy.id.desc())
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if occupancy and occupancy.status in {"post_service_present", "cleaning", "released"}:
        raise HTTPException(status_code=409, detail="服务已结束，当前选单不能确认")
    confirmed_items = []
    for item in (revision.snapshot or {}).get("items", []):
        service_line_id = str(uuid.uuid4())
        confirmed_item = {
            **item,
            "service_line_id": service_line_id,
            "state": "confirmed",
        }
        db.add(ServiceLine(
            id=service_line_id,
            selection_session_id=session.id,
            selection_revision_id=revision.id,
            snapshot=confirmed_item,
            state="pending",
        ))
        confirmed_items.append(confirmed_item)
    revision.state = "confirmed"
    revision.confirmed_at = confirmed_at
    revision.confirmed_by_staff_id = staff.id

    # 泡脚组合优惠只取前台确认的独立服务单位；确认后立即刷新冻结报价。
    session.items = confirmed_items
    from app.api.selections import refresh_session_pricing
    try:
        pricing = refresh_session_pricing(db, session, confirmed_at=confirmed_at)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={
            "code": "CONFIRMATION_PRICING_INVALID",
            "message": str(exc),
        }) from exc
    revision.snapshot = {
        **(revision.snapshot or {}),
        "items": confirmed_items,
        "pricing": pricing,
    }
    session.status = "confirmed"
    session.confirmed_at = confirmed_at
    _audit(db, staff, "confirm_selection", "selection_session", session.id)
    db.commit()
    db.refresh(session)
    return _selection_view(session, db.get(User, session.customer_id) if session.customer_id else None)


@router.post("/selection-sessions/{session_id}/cancel")
def cancel_selection_session(session_id: str, db: Session = Depends(get_db), authorization: str | None = Header(None)):
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    session = _owned_selection(db, session_id, staff)
    if session.status == "cancelled":
        return _selection_view(session, db.get(User, session.customer_id) if session.customer_id else None)
    if session.status not in {"submitted", "confirmed"}:
        raise HTTPException(status_code=409, detail="当前选单不能取消")
    session.status = "cancelled"
    session.cancelled_at = datetime.now(timezone.utc)
    occupancy = db.scalar(select(PositionOccupancy).where(
        PositionOccupancy.active_session_id == session.id,
    ))
    if occupancy and occupancy.status in {"held", "waiting_service"}:
        before = occupancy.status
        release_occupancy(occupancy, "选单已取消", now=session.cancelled_at)
        audit_occupancy(db, occupancy, "selection_cancelled", "staff", str(staff.id), {
            "from_status": before,
            "to_status": occupancy.status,
            "selection_session_id": session.id,
        })
    _audit(db, staff, "cancel_selection", "selection_session", session.id)
    db.commit()
    db.refresh(session)
    return _selection_view(session, db.get(User, session.customer_id) if session.customer_id else None)


class AnnualGiftRedeemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cycle_id: StrictStr = Field(min_length=1, max_length=64)
    service_line_id: StrictStr = Field(min_length=1, max_length=36)
    idempotency_key: StrictStr = Field(min_length=1, max_length=64)


class ServiceLineCancellationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: StrictStr = Field(min_length=2, max_length=200)


def _locked_service_line(db: Session, session_id: str, service_line_id: str) -> ServiceLine:
    line = db.scalar(
        select(ServiceLine)
        .where(
            ServiceLine.id == service_line_id,
            ServiceLine.selection_session_id == session_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if line is None:
        raise HTTPException(status_code=404, detail="服务项目不存在")
    return line


def _annual_gift_eligible_line(db: Session, session: SelectionSession, line: ServiceLine) -> Project:
    snapshot = line.snapshot or {}
    project_id = snapshot.get("project_id")
    if (
        line.state != "pending"
        or not isinstance(project_id, int)
        or int(snapshot.get("quantity") or 1) != 1
        or snapshot.get("item_kind") == "standalone_addon"
        or snapshot.get("addon_id") is not None
        or snapshot.get("addon_ids")
        or snapshot.get("option_choice_id") is not None
        or snapshot.get("option_choice_ids")
    ):
        raise HTTPException(status_code=409, detail={
            "code": "ANNUAL_GIFT_LINE_INELIGIBLE",
            "message": "赠送权益仅可核销一项未开始、无加项的单次服务",
        })
    project = db.get(Project, project_id)
    if (
        project is None
        or project.store_id != session.store_id
        or project.publication_status != "published"
    ):
        raise HTTPException(status_code=409, detail={
            "code": "ANNUAL_GIFT_LINE_INELIGIBLE",
            "message": "该服务项目当前不可用于赠送权益",
        })
    try:
        store_price = price_book_snapshot(db, project.id).prices["store"]
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={
            "code": "ANNUAL_GIFT_LINE_INELIGIBLE",
            "message": "该服务项目缺少有效门店价格",
        }) from exc
    if store_price > 9900:
        raise HTTPException(status_code=409, detail={
            "code": "ANNUAL_GIFT_LINE_INELIGIBLE",
            "message": "赠送权益仅可核销门店价不高于99元的服务",
        })
    return project


def _replace_session_item(session: SelectionSession, service_line_id: str, transform) -> list[dict]:
    items = []
    changed = False
    for item in session.items or []:
        if str(item.get("service_line_id") or "") == service_line_id:
            items.append(transform(dict(item)))
            changed = True
        else:
            items.append(dict(item))
    if not changed:
        raise HTTPException(status_code=409, detail="服务项目与当前确认选单不一致")
    return items


@router.post("/selection-sessions/{session_id}/annual-gift/redeem")
def redeem_annual_gift(
    session_id: str,
    body: AnnualGiftRedeemIn,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    session = _locked_owned_selection(db, session_id, staff)
    if session.status != "confirmed" or not session.customer_id:
        raise HTTPException(status_code=409, detail="仅已确认且已绑定顾客的选单可核销赠送权益")
    user = _locked_store_user(db, session.customer_id, staff)
    now = datetime.now(UTC)
    _activate_due_annual_cycle(db, user, now)
    db.flush()
    grant = _locked_membership_cycle(db, user.id, body.cycle_id)
    if grant is None or grant.store_id != session.store_id:
        raise HTTPException(status_code=404, detail="会员周期不存在")
    expires_at = _utc_time(grant.membership_expires_at) if grant.membership_expires_at else None
    if grant.redemption_idempotency_key not in {None, body.idempotency_key}:
        raise HTTPException(status_code=409, detail="该赠送权益已由其他核销请求处理")
    if (
        grant.cycle_state != "active"
        or _utc_time(grant.membership_started_at) > now
        or expires_at is None
        or expires_at <= now
    ):
        raise HTTPException(status_code=409, detail={
            "code": "ANNUAL_GIFT_UNAVAILABLE",
            "message": "该年度会员周期当前没有可用赠送权益",
        })
    line = _locked_service_line(db, session.id, body.service_line_id)
    if grant.status == "used" and grant.used_service_line_id == line.id and grant.redemption_idempotency_key == body.idempotency_key:
        return _selection_view(session, user)
    if grant.status != "available":
        raise HTTPException(status_code=409, detail={
            "code": "ANNUAL_GIFT_UNAVAILABLE",
            "message": "该年度会员周期当前没有可用赠送权益",
        })
    _annual_gift_eligible_line(db, session, line)
    if grant.used_service_line_id and grant.used_service_line_id != line.id:
        raise HTTPException(status_code=409, detail="该年度赠送权益已用于其他服务项目")
    session.items = _replace_session_item(
        session,
        line.id,
        lambda item: {
            **item,
            "annual_gift_cycle_id": grant.membership_cycle_id,
            "annual_gift_applied": True,
        },
    )
    line.snapshot = {**(line.snapshot or {}), "annual_gift_cycle_id": grant.membership_cycle_id}
    grant.status = "used"
    grant.used_service_line_id = line.id
    grant.used_at = now
    grant.redemption_idempotency_key = body.idempotency_key
    from app.api.selections import refresh_session_pricing
    try:
        pricing = refresh_session_pricing(db, session, confirmed_at=_utc_time(session.confirmed_at) if session.confirmed_at else now)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={"code": "CONFIRMATION_PRICING_INVALID", "message": str(exc)}) from exc
    _sync_unsettled_fulfillment_bill(db, session, pricing)
    _audit(db, staff, "redeem_annual_membership_gift", "membership_benefit_grant", str(grant.id), {
        "cycle_id": grant.membership_cycle_id,
        "selection_session_id": session.id,
        "service_line_id": line.id,
        "idempotency_key": body.idempotency_key,
        "payable_total_cents": pricing["payable_total_cents"],
    })
    db.commit()
    db.refresh(session)
    return _selection_view(session, user)


@router.post("/selection-sessions/{session_id}/service-lines/{service_line_id}/cancel")
def cancel_service_line(
    session_id: str,
    service_line_id: str,
    body: ServiceLineCancellationIn,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    session = _locked_owned_selection(db, session_id, staff)
    user = _locked_store_user(db, session.customer_id, staff) if session.customer_id else None
    if session.status != "confirmed":
        raise HTTPException(status_code=409, detail="仅已确认选单可取消服务项目")
    line = _locked_service_line(db, session.id, service_line_id)
    if line.state == "cancelled":
        return _selection_view(session, user)
    if line.state != "pending":
        raise HTTPException(status_code=409, detail="已开始或已完成的服务项目不能取消")
    grant = db.scalar(
        select(MembershipBenefitGrant)
        .where(MembershipBenefitGrant.used_service_line_id == line.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    session.items = [
        dict(item)
        for item in session.items or []
        if str(item.get("service_line_id") or "") != line.id
    ]
    line.state = "cancelled"
    line.snapshot = {**(line.snapshot or {}), "state": "cancelled", "cancellation_reason": body.reason.strip()}
    if grant is not None and grant.cycle_state == "active":
        grant.status = "available"
        grant.used_service_line_id = None
        grant.used_at = None
        grant.redemption_idempotency_key = None
    from app.api.selections import refresh_session_pricing
    try:
        pricing = refresh_session_pricing(
            db,
            session,
            confirmed_at=_utc_time(session.confirmed_at) if session.confirmed_at else datetime.now(UTC),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={"code": "CONFIRMATION_PRICING_INVALID", "message": str(exc)}) from exc
    _sync_unsettled_fulfillment_bill(db, session, pricing)
    _audit(db, staff, "cancel_service_line", "service_line", line.id, {
        "selection_session_id": session.id,
        "reason": body.reason.strip(),
        "released_cycle_id": grant.membership_cycle_id if grant and grant.cycle_state == "active" else None,
    })
    db.commit()
    db.refresh(session)
    return _selection_view(session, user)


@router.post("/selection-change-requests/{request_id}/approve")
def approve_selection_change_request(
    request_id: str,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    change_ref = db.get(SelectionChangeRequest, request_id)
    if not change_ref:
        raise HTTPException(status_code=404, detail="加选请求不存在")
    session = _locked_owned_selection(db, change_ref.selection_session_id, staff)
    change = db.scalar(
        select(SelectionChangeRequest)
        .where(SelectionChangeRequest.id == request_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not change or change.selection_session_id != session.id:
        raise HTTPException(status_code=404, detail="加选请求不存在")
    revision = db.scalar(
        select(SelectionRevision)
        .where(SelectionRevision.id == change.selection_revision_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not revision or revision.selection_session_id != session.id:
        raise HTTPException(status_code=409, detail="加选版本不存在")
    if change.state == "approved":
        lines = list(db.scalars(
            select(ServiceLine)
            .where(ServiceLine.selection_revision_id == change.selection_revision_id)
            .order_by(ServiceLine.id.asc())
            .with_for_update()
            .execution_options(populate_existing=True)
        ))
        return {"id": change.id, "state": change.state, "service_lines": [_service_line_view(line) for line in lines]}
    if change.state != "awaiting_staff_confirmation":
        raise HTTPException(status_code=409, detail="当前加选请求不能确认")
    if session.status != "confirmed":
        raise HTTPException(status_code=409, detail="当前选单状态不能确认加选")
    earliest_pending_revision_no = db.scalar(
        select(sa_func.min(SelectionRevision.revision_no))
        .join(
            SelectionChangeRequest,
            SelectionChangeRequest.selection_revision_id == SelectionRevision.id,
        )
        .where(
            SelectionChangeRequest.selection_session_id == session.id,
            SelectionChangeRequest.state == "awaiting_staff_confirmation",
        )
    )
    if earliest_pending_revision_no != revision.revision_no:
        raise HTTPException(status_code=409, detail={
            "code": "SELECTION_REVISION_OUT_OF_ORDER",
            "message": "请先处理更早提交的加选版本",
        })
    occupancy = db.scalar(
        select(PositionOccupancy)
        .where(PositionOccupancy.selection_session_id == session.id)
        .order_by(PositionOccupancy.id.desc())
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not occupancy or occupancy.status != "in_service":
        raise HTTPException(status_code=409, detail="服务已结束，当前加选不能确认")
    approved_at = datetime.now(timezone.utc)
    snapshot = revision.snapshot or {}
    lines = []
    confirmed_added_items = []
    from app.api.selections import _added_items
    # Pending or rejected targets are not confirmed units. Rebase while locked.
    added_items = _added_items(session.items or [], snapshot["items"]) if "items" in snapshot else snapshot.get("added_items", [])
    for item in added_items:
        service_line_id = str(uuid.uuid4())
        confirmed_item = {
            **item,
            "service_line_id": service_line_id,
            "state": "confirmed",
        }
        line = ServiceLine(
            id=service_line_id,
            selection_session_id=session.id,
            selection_revision_id=revision.id,
            snapshot=confirmed_item,
            state="pending",
        )
        db.add(line)
        lines.append(line)
        confirmed_added_items.append(confirmed_item)
    confirmed_items = [*(session.items or []), *confirmed_added_items]
    session.items = confirmed_items
    session.diy_preferences = snapshot.get("diy_preferences", session.diy_preferences or {})
    from app.api.selections import refresh_session_pricing
    try:
        pricing = refresh_session_pricing(db, session, confirmed_at=approved_at)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={
            "code": "CONFIRMATION_PRICING_INVALID",
            "message": str(exc),
        }) from exc
    revision.snapshot = {
        **snapshot,
        "items": confirmed_items,
        "added_items": confirmed_added_items,
        "pricing": pricing,
    }
    _sync_unsettled_fulfillment_bill(db, session, pricing)
    session.status = "confirmed"
    session.confirmed_at = session.confirmed_at or approved_at
    change.state = "approved"
    change.resolved_at = approved_at
    change.resolved_by_staff_id = staff.id
    revision.state = "confirmed"
    revision.confirmed_at = approved_at
    revision.confirmed_by_staff_id = staff.id
    _audit(db, staff, "approve_selection_change", "selection_change_request", change.id, {
        "selection_session_id": session.id,
        "service_line_count": len(lines),
    })
    db.commit()
    return {"id": change.id, "state": change.state, "service_lines": [_service_line_view(line) for line in lines]}


@router.post("/selection-change-requests/{request_id}/reject")
def reject_selection_change_request(
    request_id: str,
    body: SelectionChangeRejectIn,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    change_ref = db.get(SelectionChangeRequest, request_id)
    if not change_ref:
        raise HTTPException(status_code=404, detail="加选请求不存在")
    session = _locked_owned_selection(db, change_ref.selection_session_id, staff)
    change = db.scalar(
        select(SelectionChangeRequest)
        .where(SelectionChangeRequest.id == request_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not change or change.selection_session_id != session.id:
        raise HTTPException(status_code=404, detail="加选请求不存在")
    reason = body.reason.strip()
    if not reason:
        raise HTTPException(status_code=400, detail="拒绝加选必须填写原因")
    if change.state == "rejected":
        return {"id": change.id, "state": change.state, "reason": change.reason}
    if change.state != "awaiting_staff_confirmation":
        raise HTTPException(status_code=409, detail="当前加选请求不能拒绝")
    revision = db.scalar(
        select(SelectionRevision)
        .where(SelectionRevision.id == change.selection_revision_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not revision or revision.selection_session_id != session.id:
        raise HTTPException(status_code=409, detail="加选版本不存在")
    change.state = "rejected"
    change.reason = reason
    change.resolved_at = datetime.now(timezone.utc)
    change.resolved_by_staff_id = staff.id
    revision.state = "rejected"
    _audit(db, staff, "reject_selection_change", "selection_change_request", change.id, {
        "selection_session_id": session.id,
        "reason": reason,
    })
    db.commit()
    return {"id": change.id, "state": change.state, "reason": change.reason}


def _service_line_view(line: ServiceLine) -> dict:
    return {
        "id": line.id,
        "selection_session_id": line.selection_session_id,
        "selection_revision_id": line.selection_revision_id,
        "snapshot": line.snapshot or {},
        "state": line.state,
    }

# ──────────────────────────────────────────────────────
# 1. 房间管理
# ──────────────────────────────────────────────────────

class RoomIn(BaseModel):
    store_id: int
    code: str
    name: str
    room_type: str = "room"
    floor: str = ""
    capacity: int = 1
    room_group: str = "sofa"
    status: str = "available"
    note: str = ""
    sort_order: int = 0
    parent_room_id: int | None = None
    is_space_container: bool = False
    is_service_position: bool | None = None


@router.get("/rooms")
def list_rooms(
    store_id: int | None = Query(None),
    status: str | None = Query(None),
    page: int = 1, page_size: int = 50,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> Paginated:
    staff = _current_staff(authorization, db)
    scoped_store_id = _scoped_store_id(staff, store_id)
    q = select(Room).where(Room.store_id == scoped_store_id)
    if status:
        q = q.where(Room.status == status)
    q = q.order_by(Room.sort_order, Room.id)
    total = db.scalar(select(sa_func.count()).select_from(q.subquery()))
    items = db.execute(q.offset((page - 1) * page_size).limit(page_size)).scalars().all()
    bed_counts = dict(db.execute(
        select(Room.parent_room_id, sa_func.count(Room.id))
        .where(Room.parent_room_id.is_not(None), Room.room_type == "bed")
        .group_by(Room.parent_room_id)
    ).all())
    return {"items": [{
        "id": r.id, "store_id": r.store_id, "code": r.code, "name": r.name,
        "room_type": r.room_type, "floor": r.floor, "capacity": r.capacity,
        "room_group": r.room_group, "used_count": r.used_count,
        "current_tech": r.current_tech,
        "status": r.status, "note": r.note, "sort_order": r.sort_order,
        "operational_status": r.operational_status,
        "parent_room_id": r.parent_room_id,
        "is_space_container": r.is_space_container,
        "is_service_position": r.is_service_position,
        "bed_count": bed_counts.get(r.id, 0),
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    } for r in items], "total": total, "page": page, "page_size": page_size}


@router.post("/rooms")
def create_room(body: RoomIn, db: Session = Depends(get_db),
                authorization: str | None = Header(None)):
    s = _current_staff(authorization, db)
    _require_admin(s)
    _scoped_store_id(s, body.store_id)
    if db.scalar(select(Room).where(Room.code == body.code)):
        raise HTTPException(400, "编码已存在")
    payload = body.model_dump()
    if body.is_space_container:
        payload["is_service_position"] = False
        payload["customer_selectable"] = False
    elif body.is_service_position is None:
        payload["is_service_position"] = True
    if body.parent_room_id is not None:
        parent = _require_owned(db.get(Room, body.parent_room_id), s, "所属房间不存在")
        if not parent.is_space_container:
            raise HTTPException(400, "床位只能归属房间空间容器")
        if body.room_type != "bed":
            raise HTTPException(400, "只有床位可以归属房间空间容器")
    r = Room(**payload)
    db.add(r)
    _audit(db, s, "create_room", "room", body.code)
    db.commit()
    return {"id": r.id, "code": r.code}


@router.post("/rooms/{room_id}")
def update_room(room_id: int, body: dict, db: Session = Depends(get_db),
                authorization: str | None = Header(None)):
    s = _current_staff(authorization, db)
    _require_admin(s)
    r = _require_owned(db.get(Room, room_id), s, "房间不存在")
    if r.is_space_container:
        child_count = db.scalar(select(sa_func.count(Room.id)).where(Room.parent_room_id == r.id)) or 0
        if child_count:
            raise HTTPException(409, "请先移除房间内的床位，再删除房间")
    active_occupancy = db.scalar(select(PositionOccupancy).where(
        PositionOccupancy.active_room_id == r.id,
    ))
    if active_occupancy:
        raise HTTPException(409, "当前服务位已有活动占用，请在服务位看板完成现场操作")
    runtime_fields = {"status", "used_count", "current_tech", "version"}
    if runtime_fields.intersection(body):
        raise HTTPException(400, "房态和服务信息请使用房态操作或服务位看板更新")
    if "parent_room_id" in body:
        parent_id = body["parent_room_id"]
        if parent_id is not None:
            parent = _require_owned(db.get(Room, parent_id), s, "所属房间不存在")
            if not parent.is_space_container or r.room_type != "bed":
                raise HTTPException(400, "床位只能归属房间空间容器")
        if r.is_space_container and parent_id is not None:
            raise HTTPException(400, "空间容器不能归属其他房间")
    if body.get("is_space_container") is True:
        body["is_service_position"] = False
        body["customer_selectable"] = False
    for k, v in body.items():
        if hasattr(r, k) and k not in {"id", "store_id", *runtime_fields}:
            setattr(r, k, v)
    _audit(db, s, "update_room", "room", str(room_id))
    db.commit()
    return {"ok": True}


@router.delete("/rooms/{room_id}")
def delete_room(room_id: int, db: Session = Depends(get_db),
                authorization: str | None = Header(None)):
    s = _current_staff(authorization, db)
    _require_admin(s)
    r = _require_owned(db.get(Room, room_id), s, "房间不存在")
    active_occupancy = db.scalar(select(PositionOccupancy).where(
        PositionOccupancy.active_room_id == r.id,
    ))
    if active_occupancy:
        raise HTTPException(409, "当前服务位已有活动占用，请在服务位看板完成现场操作")
    db.delete(r)
    _audit(db, s, "delete_room", "room", str(room_id))
    db.commit()
    return {"ok": True}


# ──────────────────────────────────────────────────────
# 2. 技师管理
# ──────────────────────────────────────────────────────

class TechIn(BaseModel):
    store_id: int
    code: str
    name: str
    phone: str = ""
    avatar_url: str = ""
    gender: str = ""
    level: str = "初级"
    skills: list = []
    intro: str = ""
    commission_rules: dict = {}
    default_commission_rate: float = 0.3
    status: str = "available"
    sort_order: int = 0


@router.get("/technicians")
def list_technicians(
    store_id: int | None = Query(None),
    status: str | None = Query(None),
    level: str | None = Query(None),
    page: int = 1, page_size: int = 50,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> Paginated:
    staff = _current_staff(authorization, db)
    scoped_store_id = _scoped_store_id(staff, store_id)
    q = select(Technician).where(Technician.store_id == scoped_store_id)
    if status:
        q = q.where(Technician.status == status)
    if level:
        q = q.where(Technician.level == level)
    q = q.order_by(Technician.sort_order, Technician.id)
    total = db.scalar(select(sa_func.count()).select_from(q.subquery()))
    items = db.execute(q.offset((page - 1) * page_size).limit(page_size)).scalars().all()
    staff_rows = db.scalars(select(Staff).where(Staff.store_id == scoped_store_id)).all()
    staff_by_technician = {row.technician_id: row for row in staff_rows if row.technician_id is not None}
    invite_rows = db.scalars(select(TechnicianInvite).where(TechnicianInvite.store_id == scoped_store_id)).all()
    invite_by_technician = {row.technician_id: row for row in invite_rows}
    result = []
    for t in items:
        staff = staff_by_technician.get(t.id)
        invite = invite_by_technician.get(t.id)
        if not staff:
            login_status = "not_opened"
        elif staff.status == "active":
            login_status = "active"
        elif staff.status == "disabled":
            login_status = "disabled" if t.status != "resigned" else "resigned"
        else:
            login_status = "invited" if invite and invite.used_at is None else "not_opened"
        result.append({
            "id": t.id, "store_id": t.store_id, "code": t.code, "name": t.name,
            "phone": t.phone, "avatar_url": t.avatar_url, "gender": t.gender,
            "level": t.level, "skills": t.skills, "intro": t.intro,
            "commission_rules": t.commission_rules,
            "default_commission_rate": t.default_commission_rate,
            "status": t.status, "sort_order": t.sort_order,
            "hire_date": t.hire_date.isoformat() if t.hire_date else None,
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "username": staff.username if staff else None,
            "login_status": login_status,
            "credentials_version": staff.credentials_version if staff else None,
            "invite_expires_at": invite.expires_at.isoformat() if invite and invite.used_at is None else None,
        })
    return {"items": result, "total": total, "page": page, "page_size": page_size}


@router.post("/technicians")
def create_technician(body: TechIn, db: Session = Depends(get_db),
                      authorization: str | None = Header(None)):
    s = _current_staff(authorization, db)
    _require_admin(s)
    _scoped_store_id(s, body.store_id)
    if db.scalar(select(Technician).where(Technician.code == body.code)):
        raise HTTPException(400, "编码已存在")
    t = Technician(**body.model_dump())
    db.add(t)
    _audit(db, s, "create_tech", "technician", body.code)
    db.commit()
    return {"id": t.id, "code": t.code}


@router.post("/technicians/{tech_id}")
def update_technician(tech_id: int, body: dict, db: Session = Depends(get_db),
                      authorization: str | None = Header(None)):
    s = _current_staff(authorization, db)
    _require_admin(s)
    t = _require_owned(db.get(Technician, tech_id), s, "技师不存在")
    for k, v in body.items():
        if hasattr(t, k) and k not in {"id", "store_id"}:
            setattr(t, k, v)
    _audit(db, s, "update_tech", "technician", str(tech_id))
    db.commit()
    return {"ok": True}


@router.delete("/technicians/{tech_id}")
def delete_technician(tech_id: int, db: Session = Depends(get_db),
                      authorization: str | None = Header(None)):
    s = _current_staff(authorization, db)
    _require_admin(s)
    _require_owned(db.get(Technician, tech_id), s, "技师不存在")
    raise HTTPException(
        status_code=410,
        detail={
            "code": "TECHNICIAN_PHYSICAL_DELETE_FORBIDDEN",
            "message": "技师档案不可物理删除，请使用停用或办理离职",
        },
    )


# ──────────────────────────────────────────────────────
# 3. 项目管理（管理端 CRUD + 价格表同步）
# ──────────────────────────────────────────────────────

class AdminProject(BaseModel):
    id: int
    store_id: int
    code: str
    category: str
    category_mark: str = ""
    name: str
    duration_min: int | None = None
    summary: str = ""
    image_url: str = ""
    tags: list[Any] = Field(default_factory=list)
    detail_modules: list[Any] = Field(default_factory=list)
    diy_options: list[Any] = Field(default_factory=list)
    display_order: int = 0
    independently_visible: bool = True
    price_label: str = ""
    publication_status: str
    prices: dict[str, int] = Field(default_factory=dict)


class AdminProjectPage(BaseModel):
    items: list[AdminProject]
    total: int
    page: int
    page_size: int


class AdminProjectCreated(BaseModel):
    id: int
    code: str


class AdminProjectUpdated(AdminProjectCreated):
    ok: bool
    publication_status: str


class AdminProjectDuplicated(AdminProjectCreated):
    catalog_version_id: int


@router.get("/projects", response_model=list[AdminProject] | AdminProjectPage)
def list_projects_admin(
    store_id: int | None = Query(None, ge=1, le=SQL_INTEGER_MAX),
    status: str | None = Query(None),
    category: str | None = Query(None),
    page: int | None = Query(None, ge=1, le=MAX_PAGE_NUMBER),
    page_size: int | None = Query(None, ge=1, le=100),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    # FastAPI 注入时这些参数是原始值；部分契约测试会直接调用路由函数，
    # 此时默认值仍是 Query 对象，需要先还原为 None/实际默认值。
    if not isinstance(page, (int, type(None))):
        page = getattr(page, "default", None)
    if not isinstance(page_size, (int, type(None))):
        page_size = getattr(page_size, "default", None)
    staff = _current_staff(authorization, db)
    q = select(Project)
    if not _is_headquarters_admin(staff):
        scoped_store_id = _scoped_store_id(staff, store_id)
        q = q.where(Project.store_id == scoped_store_id)
    elif store_id is not None:
        q = q.where(Project.store_id == store_id)
    if status:
        q = q.where(Project.publication_status == status)
    if category:
        q = q.where(Project.category == category)
    if page is None and page_size is None:
        q = q.order_by(Project.id)
        projects = db.execute(q).scalars().all()
        total = None
        resolved_page = None
        resolved_page_size = None
    else:
        resolved_page = page or 1
        resolved_page_size = page_size or 50
        total = db.scalar(select(sa_func.count()).select_from(q.subquery())) or 0
        projects = db.execute(
            q.order_by(Project.id).offset((resolved_page - 1) * resolved_page_size).limit(resolved_page_size),
        ).scalars().all()
    result = []
    for p in projects:
        prices = db.execute(
            select(PriceBook)
            .where(
                PriceBook.project_id == p.id,
                or_(PriceBook.effective_to.is_(None), PriceBook.effective_to > datetime.now(UTC)),
            )
            .order_by(PriceBook.price_type, PriceBook.published_at.desc(), PriceBook.id.desc())
        ).scalars().all()
        price_map = {}
        for pb in prices:
            price_map.setdefault(pb.price_type, pb.amount_cents)
        result.append({
            "id": p.id, "store_id": p.store_id, "code": p.code,
            "category": p.category, "category_mark": p.category_mark,
            "name": p.name, "duration_min": p.duration_min,
            "summary": p.summary, "image_url": p.image_url,
            "tags": p.tags, "detail_modules": p.detail_modules,
            "diy_options": p.diy_options, "display_order": p.display_order,
            "independently_visible": p.independently_visible,
            "price_label": p.price_label,
            "publication_status": p.publication_status,
            "prices": price_map,  # {"store": 8900, "member": 6900, "group": 2990}
        })
    if total is None:
        return result
    return {"items": result, "total": total, "page": resolved_page, "page_size": resolved_page_size}


ProjectPriceType = Literal["store", "group", "member"]
ProjectPublicationStatus = Literal["draft", "candidate", "published", "inactive", "archived"]


class _StrictProjectModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("code", "name", "category", check_fields=False)
    @classmethod
    def _required_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

    @field_validator("prices", check_fields=False)
    @classmethod
    def _prices_are_non_negative(cls, value: dict[ProjectPriceType, int] | None):
        if value is not None and any(amount < 0 for amount in value.values()):
            raise ValueError("price amounts must be non-negative")
        return value


class ProjectCreate(_StrictProjectModel):
    store_id: StrictInt
    code: StrictStr = Field(min_length=1, max_length=32)
    category: StrictStr = Field(default="bath", min_length=1, max_length=32)
    category_mark: StrictStr = Field(default="", max_length=8)
    name: StrictStr = Field(min_length=1, max_length=64)
    duration_min: StrictInt | None = Field(default=None, ge=0)
    summary: StrictStr = Field(default="", max_length=512)
    image_url: StrictStr = Field(default="", max_length=512)
    tags: list = Field(default_factory=list)
    detail_modules: list = Field(default_factory=list)
    # 保留历史 DIY 选项字段，管理端编辑器仍会维护该兼容结构。
    diy_options: list = Field(default_factory=list)
    display_order: StrictInt = Field(default=0, ge=0)
    independently_visible: bool = True
    price_label: StrictStr = Field(default="", max_length=32)
    publication_status: ProjectPublicationStatus = "draft"
    prices: dict[ProjectPriceType, StrictInt] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _published_project_requires_store_price(self):
        if self.publication_status == "published" and "store" not in self.prices:
            raise ValueError("published project requires a store price")
        return self


class ProjectPatch(_StrictProjectModel):
    code: StrictStr | None = Field(default=None, min_length=1, max_length=32)
    category: StrictStr | None = Field(default=None, min_length=1, max_length=32)
    category_mark: StrictStr | None = Field(default=None, max_length=8)
    name: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    duration_min: StrictInt | None = Field(default=None, ge=0)
    summary: StrictStr | None = Field(default=None, max_length=512)
    image_url: StrictStr | None = Field(default=None, max_length=512)
    tags: list | None = None
    detail_modules: list | None = None
    diy_options: list | None = None
    display_order: StrictInt | None = Field(default=None, ge=0)
    independently_visible: bool | None = None
    price_label: StrictStr | None = Field(default=None, max_length=32)
    publication_status: ProjectPublicationStatus | None = None
    prices: dict[ProjectPriceType, StrictInt] | None = None

    @model_validator(mode="before")
    @classmethod
    def _reject_explicit_nulls(cls, value):
        if isinstance(value, dict):
            for key, item in value.items():
                if item is None:
                    raise ValueError(f"{key} must not be null")
        return value


class ProjectDuplicateIn(_StrictProjectModel):
    code: StrictStr = Field(min_length=1, max_length=32)
    name: StrictStr = Field(min_length=1, max_length=64)


def _published_catalog_referrer_ids(db: Session, target_project_id: int) -> list[int]:
    return list(db.scalars(
        select(ProjectCatalogVersion.project_id)
        .join(ProjectOptionGroup, ProjectOptionGroup.catalog_version_id == ProjectCatalogVersion.id)
        .join(ProjectOptionChoice, ProjectOptionChoice.option_group_id == ProjectOptionGroup.id)
        .where(
            ProjectCatalogVersion.status == "published",
            ProjectOptionChoice.linked_project_id == target_project_id,
        )
        .order_by(ProjectCatalogVersion.project_id)
    ))


def _locked_project_for_update(db: Session, project_id: int, staff: Staff) -> tuple[Project, list[int]]:
    # 首次只读取引用方 ID；随后以全局升序一次拿到相关 Project 锁，再重新读取反向引用。
    preliminary = _published_catalog_referrer_ids(db, project_id)
    projects = lock_catalog_projects(db, [project_id, *preliminary])
    project = projects.get(project_id)
    if project is None or (not _is_headquarters_admin(staff) and project.store_id != _staff_store_id(staff)):
        raise HTTPException(status_code=404, detail="项目不存在")
    referrers = _published_catalog_referrer_ids(db, project_id)
    return project, referrers


def _append_project_prices(db: Session, project_id: int, prices: dict[ProjectPriceType, int], publisher: str) -> None:
    now = datetime.now(UTC)
    for price_type, amount_cents in prices.items():
        for current in db.scalars(
            select(PriceBook).where(
                PriceBook.project_id == project_id,
                PriceBook.price_type == price_type,
                or_(PriceBook.effective_to.is_(None), PriceBook.effective_to > now),
            )
        ):
            current.effective_to = now
        db.add(PriceBook(
            project_id=project_id,
            price_type=price_type,
            amount_cents=amount_cents,
            publisher=publisher,
            published_at=now,
        ))


def _has_project_store_price(
    db: Session,
    project_id: int,
    pending_prices: dict[ProjectPriceType, int] | None = None,
) -> bool:
    if pending_prices is not None and "store" in pending_prices:
        return True
    return db.scalar(
        select(PriceBook.id)
        .where(
            PriceBook.project_id == project_id,
            PriceBook.price_type == "store",
            PriceBook.amount_cents >= 0,
            or_(PriceBook.effective_to.is_(None), PriceBook.effective_to > datetime.now(UTC)),
        )
        .limit(1)
    ) is not None


def _commit_project_or_conflict(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="项目编码或价格数据冲突") from exc


@router.post("/projects", response_model=AdminProjectCreated)
def create_project(body: ProjectCreate, db: Session = Depends(get_db),
                   authorization: str | None = Header(None)):
    staff = _current_staff(authorization, db)
    _require_catalog_master_admin(staff)
    data = body.model_dump(exclude={"prices"})
    project = Project(**data)
    db.add(project)
    db.flush()
    _append_project_prices(db, project.id, body.prices, staff.name)
    _audit(db, staff, "create_project", "project", project.code, store_id=project.store_id)
    _commit_project_or_conflict(db)
    return {"id": project.id, "code": project.code}


def _update_project_strict(project_id: int, body: ProjectPatch, db: Session, staff: Staff) -> dict:
    project, referrers = _locked_project_for_update(db, project_id, staff)
    _require_catalog_write(
        staff,
        set(body.model_fields_set),
        publication_status=body.publication_status,
        current_publication_status=project.publication_status,
    )
    data = body.model_dump(exclude_unset=True, exclude={"prices"})
    if "code" in data and data["code"] != project.code and referrers:
        raise HTTPException(status_code=409, detail="已发布目录引用的项目编码不可直接修改")
    if data.get("publication_status") in {"inactive", "archived"} and referrers:
        raise HTTPException(status_code=409, detail="仍被已发布目录引用的项目不可停用或归档")
    if data.get("publication_status") == "published" and not _has_project_store_price(
        db,
        project.id,
        body.prices if "prices" in body.model_fields_set else None,
    ):
        raise HTTPException(status_code=422, detail="正式项目必须配置非负门店价")
    for key, value in data.items():
        setattr(project, key, value)
    if "prices" in body.model_fields_set:
        _append_project_prices(db, project.id, body.prices or {}, staff.name)
    _audit(db, staff, "update_project", "project", str(project.id), store_id=project.store_id)
    _commit_project_or_conflict(db)
    return {"ok": True, "id": project.id, "code": project.code, "publication_status": project.publication_status}


@router.patch("/projects/{proj_id}", response_model=AdminProjectUpdated)
def patch_project(proj_id: int, body: ProjectPatch, db: Session = Depends(get_db),
                  authorization: str | None = Header(None)):
    staff = _current_staff(authorization, db)
    return _update_project_strict(proj_id, body, db, staff)


@router.post("/projects/{proj_id}", response_model=AdminProjectUpdated)
def update_project(proj_id: int, body: ProjectPatch, db: Session = Depends(get_db),
                   authorization: str | None = Header(None)):
    """保留旧 POST 路径，但使用与 PATCH 完全相同的严格契约。"""
    staff = _current_staff(authorization, db)
    return _update_project_strict(proj_id, body, db, staff)


@router.post("/projects/{proj_id}/duplicate", response_model=AdminProjectDuplicated)
def duplicate_project(proj_id: int, body: ProjectDuplicateIn, db: Session = Depends(get_db),
                      authorization: str | None = Header(None)):
    staff = _current_staff(authorization, db)
    _require_catalog_master_admin(staff)
    source, _ = _locked_project_for_update(db, proj_id, staff)
    duplicate = Project(
        store_id=source.store_id,
        code=body.code,
        category=source.category,
        category_mark=source.category_mark,
        name=body.name,
        duration_min=source.duration_min,
        summary=source.summary,
        image_url=source.image_url,
        tags=list(source.tags or []),
        detail_modules=list(source.detail_modules or []),
        diy_options=[],
        display_order=source.display_order,
        independently_visible=source.independently_visible,
        price_label=source.price_label,
        publication_status="draft",
    )
    db.add(duplicate)
    db.flush()
    latest_prices: dict[str, PriceBook] = {}
    for price in db.scalars(
        select(PriceBook)
        .where(
            PriceBook.project_id == source.id,
            or_(PriceBook.effective_to.is_(None), PriceBook.effective_to > datetime.now(UTC)),
        )
        .order_by(PriceBook.price_type, PriceBook.published_at.desc(), PriceBook.id.desc())
    ):
        latest_prices.setdefault(price.price_type, price)
    _append_project_prices(
        db,
        duplicate.id,
        {price_type: int(price.amount_cents) for price_type, price in latest_prices.items()},
        staff.name,
    )
    draft = ProjectCatalogVersion(project_id=duplicate.id, version=1, status="draft")
    db.add(draft)
    db.flush()
    if source.current_published_version_id is not None:
        try:
            copy_catalog_version_graph(db, source.current_published_version_id, draft.id)
        except CatalogDomainError as exc:
            db.rollback()
            raise HTTPException(status_code=409, detail="源项目已发布目录快照校验失败") from exc
    _audit(db, staff, "duplicate_project", "project", str(source.id), {"duplicate_project_id": duplicate.id})
    _commit_project_or_conflict(db)
    return {"id": duplicate.id, "code": duplicate.code, "catalog_version_id": draft.id}


@router.post("/projects/{proj_id}/archive", response_model=AdminProjectUpdated)
def archive_project(proj_id: int, db: Session = Depends(get_db),
                    authorization: str | None = Header(None)):
    staff = _current_staff(authorization, db)
    _require_catalog_master_admin(staff)
    return _update_project_strict(
        proj_id,
        ProjectPatch(publication_status="archived"),
        db,
        staff,
    )


# ──────────────────────────────────────────────────────
# 4. 加项管理（结构化 DIY 配置）
# ──────────────────────────────────────────────────────

class AddonIn(BaseModel):
    store_id: int
    code: str
    name: str
    parent_project_id: int | None = None
    duration_min: int | None = None
    summary: str = ""
    image_url: str = ""
    display_order: int = 0
    chargeable: bool = True
    store_price_cents: int = 0
    member_price_cents: int | None = None
    member_price_enabled: bool = False
    independently_sellable: bool = False
    can_attach_to_parent: bool = True
    publication_status: str = "draft"


class AddonPatchIn(BaseModel):
    code: str | None = None
    name: str | None = None
    parent_project_id: int | None = None
    duration_min: int | None = None
    summary: str | None = None
    image_url: str | None = None
    display_order: int | None = None
    chargeable: bool | None = None
    store_price_cents: int | None = None
    member_price_cents: int | None = None
    member_price_enabled: bool | None = None
    independently_sellable: bool | None = None
    can_attach_to_parent: bool | None = None
    publication_status: str | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_null_for_non_nullable_fields(cls, data):
        if isinstance(data, dict):
            non_nullable = {"summary", "image_url", "store_price_cents", "publication_status"}
            invalid = sorted(field for field in non_nullable if field in data and data[field] is None)
            if invalid:
                raise ValueError(f"{', '.join(invalid)} 不允许为 null")
        return data


def _validate_addon_payload(db: Session, body: AddonIn, store_id: int) -> None:
    if body.publication_status not in {"draft", "candidate", "published", "inactive", "archived"}:
        raise HTTPException(status_code=400, detail="加项发布状态无效")
    if body.parent_project_id is not None:
        project = db.get(Project, body.parent_project_id)
        if not project or project.store_id != store_id:
            raise HTTPException(status_code=400, detail="关联主项目不存在或不属于当前门店")
    if body.store_price_cents < 0 or (body.member_price_cents is not None and body.member_price_cents < 0):
        raise HTTPException(status_code=400, detail="加项价格不能为负数")
    if not body.chargeable and any((body.store_price_cents, body.member_price_cents or 0, body.member_price_enabled)):
        raise HTTPException(status_code=400, detail="免费选项不能配置会员价格或金额")
    if body.member_price_enabled and body.member_price_cents is None:
        raise HTTPException(status_code=400, detail="启用会员价时必须填写会员价")
    if body.member_price_enabled and body.member_price_cents > body.store_price_cents:
        raise HTTPException(status_code=400, detail="会员价不能高于门店价")


def _addon_view(addon: Addon) -> dict:
    store_price = int(addon.store_price_cents if addon.store_price_cents is not None else addon.price_cents)
    return {
        "id": addon.id,
        "store_id": addon.store_id,
        "code": addon.code,
        "name": addon.name,
        "parent_project_id": addon.parent_project_id,
        "duration_min": addon.duration_min,
        "summary": addon.summary,
        "image_url": addon.image_url,
        "display_order": addon.display_order,
        "chargeable": addon.chargeable,
        "store_price_cents": store_price,
        "member_price_cents": addon.member_price_cents,
        "member_price_enabled": addon.member_price_enabled,
        "independently_sellable": addon.independently_sellable,
        "can_attach_to_parent": addon.can_attach_to_parent,
        "publication_status": addon.publication_status,
    }


@router.get("/addons")
def list_addons_admin(
    store_id: int | None = Query(None),
    status: str | None = Query(None),
    parent_project_id: int | None = Query(None),
    page: int | None = Query(None, ge=1),
    page_size: int | None = Query(None, ge=1, le=100),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    stmt = select(Addon)
    if not _is_headquarters_admin(staff):
        scoped_store_id = _scoped_store_id(staff, store_id)
        stmt = stmt.where(Addon.store_id == scoped_store_id)
    elif store_id is not None:
        stmt = stmt.where(Addon.store_id == store_id)
    if status:
        stmt = stmt.where(Addon.publication_status == status)
    if parent_project_id is not None:
        stmt = stmt.where(Addon.parent_project_id == parent_project_id)
    if page is None and page_size is None:
        return [_addon_view(addon) for addon in db.scalars(stmt.order_by(Addon.display_order, Addon.id))]
    resolved_page = page or 1
    resolved_page_size = page_size or 50
    total = db.scalar(select(sa_func.count()).select_from(stmt.subquery())) or 0
    addons = db.scalars(
        stmt.order_by(Addon.display_order, Addon.id)
        .offset((resolved_page - 1) * resolved_page_size)
        .limit(resolved_page_size)
    ).all()
    return {
        "items": [_addon_view(addon) for addon in addons],
        "total": total,
        "page": resolved_page,
        "page_size": resolved_page_size,
    }


@router.post("/addons")
def create_addon(body: AddonIn, db: Session = Depends(get_db), authorization: str | None = Header(None)) -> dict:
    staff = _current_staff(authorization, db)
    _require_catalog_master_admin(staff)
    store_id = body.store_id
    if db.scalar(select(Addon).where(Addon.code == body.code)):
        raise HTTPException(status_code=409, detail="加项编码已存在")
    _validate_addon_payload(db, body, store_id)
    addon_data = body.model_dump()
    addon_data.update({
        "price_cents": body.store_price_cents if body.chargeable else 0,
        "store_price_cents": body.store_price_cents if body.chargeable else 0,
        "member_price_cents": body.member_price_cents if body.chargeable else None,
        "member_price_enabled": body.member_price_enabled if body.chargeable else False,
    })
    addon = Addon(**addon_data)
    db.add(addon)
    db.flush()
    _audit(db, staff, "create_addon", "addon", str(addon.id), {"code": addon.code})
    db.commit()
    db.refresh(addon)
    return _addon_view(addon)


@router.post("/addons/{addon_id}")
@router.patch("/addons/{addon_id}")
def update_addon(addon_id: int, body: AddonPatchIn, db: Session = Depends(get_db), authorization: str | None = Header(None)) -> dict:
    staff = _current_staff(authorization, db)
    addon = db.get(Addon, addon_id) if _is_headquarters_admin(staff) else _require_owned(
        db.get(Addon, addon_id), staff, "加项不存在"
    )
    if not addon:
        raise HTTPException(status_code=404, detail="加项不存在")
    patch_values = body.model_dump(exclude_unset=True)
    fields = set(patch_values)
    _require_catalog_write(
        staff,
        fields,
        publication_status=body.publication_status,
        current_publication_status=addon.publication_status,
    )
    current = _addon_view(addon)
    merged = AddonIn(
        store_id=addon.store_id,
        code=patch_values["code"] if "code" in patch_values else addon.code,
        name=patch_values["name"] if "name" in patch_values else addon.name,
        parent_project_id=patch_values["parent_project_id"] if "parent_project_id" in patch_values else addon.parent_project_id,
        duration_min=patch_values["duration_min"] if "duration_min" in patch_values else addon.duration_min,
        summary=patch_values["summary"] if "summary" in patch_values and patch_values["summary"] is not None else addon.summary,
        image_url=patch_values["image_url"] if "image_url" in patch_values and patch_values["image_url"] is not None else addon.image_url,
        display_order=patch_values["display_order"] if "display_order" in patch_values else addon.display_order,
        chargeable=patch_values["chargeable"] if "chargeable" in patch_values else addon.chargeable,
        store_price_cents=patch_values["store_price_cents"] if "store_price_cents" in patch_values and patch_values["store_price_cents"] is not None else current["store_price_cents"],
        member_price_cents=patch_values["member_price_cents"] if "member_price_cents" in patch_values else (
            addon.member_price_cents if addon.member_price_enabled else None
        ),
        member_price_enabled=patch_values["member_price_enabled"] if "member_price_enabled" in patch_values else addon.member_price_enabled,
        independently_sellable=patch_values["independently_sellable"] if "independently_sellable" in patch_values else addon.independently_sellable,
        can_attach_to_parent=patch_values["can_attach_to_parent"] if "can_attach_to_parent" in patch_values else addon.can_attach_to_parent,
        publication_status=patch_values["publication_status"] if "publication_status" in patch_values and patch_values["publication_status"] is not None else addon.publication_status,
    )
    duplicate = db.scalar(select(Addon).where(Addon.code == merged.code, Addon.id != addon.id))
    if duplicate:
        raise HTTPException(status_code=409, detail="加项编码已存在")
    _validate_addon_payload(db, merged, addon.store_id)
    for key, value in merged.model_dump().items():
        if key != "store_id":
            setattr(addon, key, value)
    addon.price_cents = merged.store_price_cents if merged.chargeable else 0
    addon.store_price_cents = merged.store_price_cents if merged.chargeable else 0
    addon.member_price_cents = merged.member_price_cents if merged.chargeable else None
    addon.member_price_enabled = merged.member_price_enabled if merged.chargeable else False
    _audit(db, staff, "update_addon", "addon", str(addon.id))
    db.commit()
    db.refresh(addon)
    return _addon_view(addon)


# ──────────────────────────────────────────────────────
# 5. 商品管理（管理端 CRUD）
# ──────────────────────────────────────────────────────

class AdminProduct(BaseModel):
    id: int
    store_id: int
    code: str
    name: str
    desc: str = ""
    spec: str = ""
    product_type: str
    price_cents: int
    member_price_cents: int | None = None
    image_url: str = ""
    detail_modules: list[ProductDetailModule] = Field(default_factory=list)
    display_order: int = 0
    publication_status: str


class AdminProductPage(BaseModel):
    items: list[AdminProduct]
    total: int
    page: int
    page_size: int


class AdminProductCreated(BaseModel):
    id: int
    code: str


class AdminProductLegacyUpdated(BaseModel):
    ok: bool


@router.get("/products", response_model=list[AdminProduct] | AdminProductPage)
def list_products_admin(
    store_id: int | None = Query(None, ge=1, le=SQL_INTEGER_MAX),
    status: str | None = Query(None),
    product_type: str | None = Query(None),
    page: int | None = Query(None, ge=1, le=MAX_PAGE_NUMBER),
    page_size: int | None = Query(None, ge=1, le=100),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    q = select(Product)
    if not _is_headquarters_admin(staff):
        scoped_store_id = _scoped_store_id(staff, store_id)
        q = q.where(Product.store_id == scoped_store_id)
    elif store_id is not None:
        q = q.where(Product.store_id == store_id)
    if status:
        q = q.where(Product.publication_status == status)
    if product_type:
        q = q.where(Product.product_type == product_type)
    if page is None and page_size is None:
        return [_product_view(product) for product in db.execute(q.order_by(Product.display_order, Product.id)).scalars().all()]

    resolved_page = page or 1
    resolved_page_size = page_size or 50
    total = db.scalar(select(sa_func.count()).select_from(q.subquery())) or 0
    products = db.execute(
        q.order_by(Product.display_order, Product.id).offset((resolved_page - 1) * resolved_page_size).limit(resolved_page_size),
    ).scalars().all()
    return {
        "items": [_product_view(product) for product in products],
        "total": total,
        "page": resolved_page,
        "page_size": resolved_page_size,
    }


class ProductIn(BaseModel):
    store_id: int
    code: str
    name: str
    desc: str = ""
    spec: str = ""
    product_type: str = "foot"
    price_cents: StrictInt = Field(default=990, ge=0)
    member_price_cents: StrictInt | None = Field(default=None, ge=0)
    image_url: str = ""
    detail_modules: list[ProductDetailModule] = Field(default_factory=list)
    display_order: StrictInt = Field(default=0, ge=0)
    publication_status: str = "draft"


ProductPublicationStatus = Literal["draft", "candidate", "published", "inactive", "archived"]


class ProductPatch(BaseModel):
    """商品主数据的部分更新；门店店长最终只允许提交 publication_status。"""

    model_config = ConfigDict(extra="forbid")

    code: StrictStr | None = Field(default=None, min_length=1, max_length=32)
    name: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    desc: StrictStr | None = Field(default=None, max_length=256)
    spec: StrictStr | None = Field(default=None, max_length=64)
    product_type: StrictStr | None = Field(default=None, min_length=1, max_length=16)
    price_cents: StrictInt | None = Field(default=None, ge=0)
    member_price_cents: StrictInt | None = Field(default=None, ge=0)
    image_url: StrictStr | None = Field(default=None, max_length=512)
    detail_modules: list[ProductDetailModule] | None = None
    display_order: StrictInt | None = Field(default=None, ge=0)
    publication_status: ProductPublicationStatus | None = None

    @model_validator(mode="before")
    @classmethod
    def _reject_explicit_nulls(cls, value):
        if isinstance(value, dict):
            for key, item in value.items():
                if item is None and key != "member_price_cents":
                    raise ValueError(f"{key} must not be null")
        return value


def _validate_product_prices(price_cents: int, member_price_cents: int | None) -> None:
    if member_price_cents is not None and member_price_cents > price_cents:
        raise HTTPException(
            status_code=422,
            detail={"code": "MEMBER_PRICE_EXCEEDS_STORE_PRICE", "message": "会员价不能高于门店价"},
        )


def _product_view(product: Product) -> dict:
    return {
        "id": product.id,
        "store_id": product.store_id,
        "code": product.code,
        "name": product.name,
        "desc": product.desc,
        "spec": product.spec,
        "product_type": product.product_type,
        "price_cents": product.price_cents,
        "member_price_cents": product.member_price_cents,
        "image_url": product.image_url,
        "detail_modules": product.detail_modules or [],
        "display_order": product.display_order,
        "publication_status": product.publication_status,
    }


@router.post("/products", response_model=AdminProductCreated)
def create_product(body: ProductIn, db: Session = Depends(get_db),
                   authorization: str | None = Header(None)):
    s = _current_staff(authorization, db)
    _require_catalog_master_admin(s)
    _validate_product_prices(body.price_cents, body.member_price_cents)
    p = Product(**body.model_dump())
    db.add(p)
    _audit(db, s, "create_product", "product", body.code, store_id=p.store_id)
    db.commit()
    return {"id": p.id, "code": p.code}


def _update_product(prod_id: int, body: ProductPatch, db: Session, staff: Staff) -> dict:
    fields = set(body.model_fields_set)
    p = db.get(Product, prod_id) if _is_headquarters_admin(staff) else _require_owned(db.get(Product, prod_id), staff, "商品不存在")
    if not p:
        raise HTTPException(status_code=404, detail="商品不存在")
    _require_catalog_write(
        staff,
        fields,
        publication_status=body.publication_status,
        current_publication_status=p.publication_status,
    )
    patch = body.model_dump(exclude_unset=True)
    _validate_product_prices(
        patch.get("price_cents", p.price_cents),
        patch.get("member_price_cents", p.member_price_cents),
    )
    for key, value in patch.items():
        if key != "store_id":
            setattr(p, key, value)
    _audit(db, staff, "update_product", "product", str(prod_id), store_id=p.store_id)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="商品编码冲突") from exc
    db.refresh(p)
    return _product_view(p)


@router.patch("/products/{prod_id}", response_model=AdminProduct)
def patch_product(prod_id: int, body: ProductPatch, db: Session = Depends(get_db),
                  authorization: str | None = Header(None)):
    s = _current_staff(authorization, db)
    return _update_product(prod_id, body, db, s)


@router.post("/products/{prod_id}", response_model=AdminProductLegacyUpdated)
def update_product(prod_id: int, body: dict, db: Session = Depends(get_db),
                   authorization: str | None = Header(None)):
    """保留旧 POST 路径：接受历史完整对象，忽略非商品字段并保留旧响应。"""
    s = _current_staff(authorization, db)
    known_fields = {key: value for key, value in body.items() if key in ProductPatch.model_fields}
    try:
        patch = ProductPatch.model_validate(known_fields)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False)) from exc
    _update_product(prod_id, patch, db, s)
    return {"ok": True}


# ──────────────────────────────────────────────────────
# 5. 用户标签管理
# ──────────────────────────────────────────────────────

@router.get("/tags")
def list_tags(db: Session = Depends(get_db),
              authorization: str | None = Header(None)) -> list:
    staff = _current_staff(authorization, db)
    store_id = _staff_store_id(staff)
    tags = db.execute(select(CustomerTag).where(
        CustomerTag.store_id == store_id,
    ).order_by(CustomerTag.id)).scalars().all()
    return [{
        "id": t.id, "name": t.name, "color": t.color,
        "tag_type": t.tag_type, "description": t.description,
        "auto_rule": t.auto_rule, "status": t.status,
        "user_count": db.scalar(
            select(sa_func.count()).select_from(tagged_user_ids(store_id, [t.id]).subquery())
        ),
    } for t in tags]


class TagIn(BaseModel):
    name: str
    color: str = "#1f8f75"
    tag_type: str = "manual"
    description: str = ""
    auto_rule: dict | None = None


PROFILE_SOURCE_VALUES = {"customer_statement", "service_observation", "both"}
PROFILE_FIELD_OPTIONS = {
    "age_range": {"18-25", "26-35", "31-40", "36-45", "46岁以上", "46-55", "56+", "不确定"},
    "gender": {"男", "女", "不记录"},
    "body_type": {"偏瘦", "标准", "匀称", "偏壮", "不记录"},
    "occupation": {"久坐", "久站", "体力工作", "教师", "办公室工作", "服务业", "自由职业", "学生", "退休", "其他", "不记录"},
}
PROFILE_PRESET_SIGNALS = {
    "肩颈紧张", "腰部不适", "腿部酸胀", "局部紧绷", "放松需求",
    "偏好轻柔力度", "偏好中等力度", "偏好强力力度",
}
PROFILE_FORCE_SIGNALS = {"偏好轻柔力度", "偏好中等力度", "偏好强力力度"}
PROFILE_FORBIDDEN_WORDS = ("确诊", "诊断", "疾病", "治疗", "治愈", "疗效", "癌", "处方")
PROFILE_PRIVATE_WORDS = ("微信", "手机号", "电话", "座机", "联系方式", "qq", "消费能力", "有钱", "贫穷", "性格", "人格")
PROFILE_EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PROFILE_MOBILE_PATTERN = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
PROFILE_LANDLINE_PATTERN = re.compile(r"(?<!\d)0\d{9,11}(?!\d)")


def _contains_private_profile_content(text: str) -> bool:
    normalized = unicodedata.normalize("NFKC", text)
    compact = re.sub(r"[\s\-()（）]", "", normalized)
    return (
        any(word in normalized.lower() for word in PROFILE_PRIVATE_WORDS)
        or bool(PROFILE_EMAIL_PATTERN.search(normalized))
        or bool(PROFILE_MOBILE_PATTERN.search(compact))
        or bool(PROFILE_LANDLINE_PATTERN.search(compact))
    )

ServiceArea = Literal["neck_shoulder", "waist_hip", "legs", "abdomen", "feet", "full_relaxation"]
AvoidArea = Literal["neck_shoulder", "waist_hip", "legs", "abdomen", "feet"]


def _reject_duplicate_codes(value: list[str]) -> list[str]:
    if len(value) != len(set(value)):
        raise ValueError("服务参考选项不能重复")
    return value


class ServiceReferenceCustomerReported(BaseModel):
    model_config = ConfigDict(extra="forbid")

    focus_areas: list[ServiceArea] = Field(default_factory=list, max_length=6)
    avoid_areas: list[AvoidArea] = Field(default_factory=list, max_length=5)
    force_preference: Literal["gentle", "medium", "strong"] | None = None
    temperature_preference: Literal["lower", "medium", "higher"] | None = None
    quote: str = Field(default="", max_length=100)

    @field_validator("focus_areas", "avoid_areas")
    @classmethod
    def validate_unique_areas(cls, value: list[str]) -> list[str]:
        return _reject_duplicate_codes(value)

    @field_validator("quote")
    @classmethod
    def validate_quote(cls, value: str) -> str:
        text = value.strip()
        if any(word in text for word in PROFILE_FORBIDDEN_WORDS):
            raise ValueError("服务参考仅支持非医疗描述，请勿填写诊断或治疗结论")
        if _contains_private_profile_content(text):
            raise ValueError("顾客原话请勿填写联系方式、消费能力或人格评价")
        return text


class ServiceReferenceTechnicianObserved(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service_feedback: Literal["suitable", "better_after_adjustment", "adjust_next_time"] | None = None


class ServiceReferenceNextVisit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan: Literal["repeat_current", "confirm_on_arrival"] | None = None


class ServiceReferenceProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[2]
    taxonomy_version: Literal["service_reference_v1"]
    customer_reported: ServiceReferenceCustomerReported = Field(default_factory=ServiceReferenceCustomerReported)
    technician_observed: ServiceReferenceTechnicianObserved = Field(default_factory=ServiceReferenceTechnicianObserved)
    next_visit: ServiceReferenceNextVisit = Field(default_factory=ServiceReferenceNextVisit)

    def storage_payload(self) -> dict:
        return self.model_dump(mode="json", exclude_unset=True, exclude_none=True)

    def has_content(self) -> bool:
        reported = self.customer_reported
        return bool(
            reported.focus_areas
            or reported.avoid_areas
            or reported.force_preference
            or reported.temperature_preference
            or reported.quote
            or self.technician_observed.service_feedback
            or self.next_visit.plan
        )


V3AgeBand = Literal["18_24", "25_34", "35_44", "45_54", "55_64", "65_plus"]
V3Build = Literal["slim", "balanced", "sturdy"]
V3HeightBand = Literal["shorter", "average", "taller"]
V3OccupationContext = Literal["desk_work", "standing_work", "frequent_driving", "physical_labor", "family_care", "freelance", "retired", "other"]
V3SleepQuality = Literal["good", "average", "poor"]
V3ServiceRelatedContext = Literal["long_term_condition", "recent_discomfort_recovery", "skin_sensitivity", "medication_mentioned", "pregnancy_postpartum", "other_reconfirm"]
V3Relaxation = Literal["quick", "gradual", "tense"]
V3DecisionPriority = Literal["price", "quality", "environment", "efficiency", "fixed_technician", "fixed_time"]
V3BudgetPreference = Literal["value", "balanced", "experience", "unexpressed"]
V4BodyArea = Literal["neck_shoulder", "back", "waist_hip", "arm", "knee", "leg", "abdomen", "feet", "skin"]
V4BodyContext = Literal["old_injury", "post_procedure_recovery", "recent_discomfort", "long_term_discomfort", "skin_sensitivity", "reconfirm"]
V5BodyRegion = Literal["head", "neck", "shoulder", "chest", "abdomen", "upper_back", "mid_back", "lower_back", "side_waist", "upper_arm", "elbow", "wrist", "hand", "hip", "buttock", "thigh", "knee", "calf", "ankle", "foot"]
V5BodySide = Literal["left", "right", "center"]
V5BodyContext = Literal["previous_injury_mentioned", "post_procedure_recovery_mentioned", "recent_discomfort_mentioned", "long_term_discomfort_mentioned", "skin_sensitivity_mentioned", "reconfirm_requested"]
V5BodyCurrentState = Literal["currently_uncomfortable", "occasional_discomfort", "no_current_discomfort", "needs_reconfirmation"]
V5BodySessionHandling = Literal["avoid", "lighter", "normal_after_confirmation", "observe_and_reconfirm"]
V5_CENTER_BODY_REGIONS = {"head", "neck", "chest", "abdomen", "upper_back", "mid_back", "lower_back"}
V5_LATERAL_BODY_REGIONS = {"shoulder", "side_waist", "upper_arm", "elbow", "wrist", "hand", "hip", "buttock", "thigh", "knee", "calf", "ankle", "foot"}


class ServiceReferenceV3PersonalContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    age_band: V3AgeBand | None = None
    build: V3Build | None = None
    height_band: V3HeightBand | None = None


class ServiceReferenceV3WorkLifestyle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    occupation_contexts: list[V3OccupationContext] = Field(default_factory=list, max_length=2)
    sleep_quality: V3SleepQuality | None = None

    @field_validator("occupation_contexts")
    @classmethod
    def validate_unique_occupation_contexts(cls, value: list[str]) -> list[str]:
        return _reject_duplicate_codes(value)


class ServiceReferenceV3ServiceRelatedContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contexts: list[V3ServiceRelatedContext] = Field(default_factory=list, max_length=1)
    quote: str = Field(default="", max_length=100)

    @field_validator("contexts")
    @classmethod
    def validate_unique_contexts(cls, value: list[str]) -> list[str]:
        return _reject_duplicate_codes(value)

    @field_validator("quote")
    @classmethod
    def validate_quote(cls, value: str) -> str:
        text = value.strip()
        if any(word in text for word in PROFILE_FORBIDDEN_WORDS):
            raise ValueError("服务参考仅支持顾客自述，不得填写诊断或治疗结论")
        if _contains_private_profile_content(text):
            raise ValueError("顾客原话请勿填写联系方式、消费能力或人格评价")
        return text


class ServiceReferenceV3CommunicationConsumption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_priorities: list[V3DecisionPriority] = Field(default_factory=list, max_length=6)
    budget_preference: V3BudgetPreference | None = None

    @field_validator("decision_priorities")
    @classmethod
    def validate_unique_decision_priorities(cls, value: list[str]) -> list[str]:
        return _reject_duplicate_codes(value)


class ServiceReferenceV3CustomerReported(BaseModel):
    model_config = ConfigDict(extra="forbid")

    personal_context: ServiceReferenceV3PersonalContext = Field(default_factory=ServiceReferenceV3PersonalContext)
    work_lifestyle: ServiceReferenceV3WorkLifestyle = Field(default_factory=ServiceReferenceV3WorkLifestyle)
    service_related_context: ServiceReferenceV3ServiceRelatedContext = Field(default_factory=ServiceReferenceV3ServiceRelatedContext)
    focus_areas: list[ServiceArea] = Field(default_factory=list, max_length=6)
    avoid_areas: list[AvoidArea] = Field(default_factory=list, max_length=5)
    force_preference: Literal["gentle", "medium", "strong"] | None = None
    temperature_preference: Literal["lower", "medium", "higher"] | None = None
    communication_consumption: ServiceReferenceV3CommunicationConsumption = Field(default_factory=ServiceReferenceV3CommunicationConsumption)

    @field_validator("focus_areas", "avoid_areas")
    @classmethod
    def validate_unique_areas(cls, value: list[str]) -> list[str]:
        return _reject_duplicate_codes(value)


class ServiceReferenceV3SessionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    relaxation: V3Relaxation | None = None


class ServiceReferenceV3TechnicianObserved(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_response: ServiceReferenceV3SessionResponse = Field(default_factory=ServiceReferenceV3SessionResponse)
    service_feedback: Literal["suitable", "better_after_adjustment", "adjust_next_time"] | None = None


class ServiceReferenceV3NextVisit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan: Literal["repeat_current", "confirm_on_arrival"] | None = None


class ServiceReferenceV3Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[3]
    taxonomy_version: Literal["service_reference_v2"]
    customer_reported: ServiceReferenceV3CustomerReported = Field(default_factory=ServiceReferenceV3CustomerReported)
    technician_observed: ServiceReferenceV3TechnicianObserved = Field(default_factory=ServiceReferenceV3TechnicianObserved)
    next_visit: ServiceReferenceV3NextVisit = Field(default_factory=ServiceReferenceV3NextVisit)

    def storage_payload(self) -> dict:
        return self.model_dump(mode="json", exclude_unset=True, exclude_none=True)

    def has_content(self) -> bool:
        def populated(value) -> bool:
            if isinstance(value, dict):
                return any(populated(child) for child in value.values())
            if isinstance(value, list):
                return any(populated(child) for child in value)
            return isinstance(value, str) and bool(value.strip())

        return populated(self.model_dump(exclude={"schema_version", "taxonomy_version"}))


class ServiceReferenceV4BodyNote(BaseModel):
    """A service-relevant fact the customer stated; never a technician diagnosis."""

    model_config = ConfigDict(extra="forbid")

    area: V4BodyArea
    context: V4BodyContext
    reconfirm_next_visit: StrictBool = True


class ServiceReferenceV4CustomerReported(ServiceReferenceV3CustomerReported):
    body_service_notes: list[ServiceReferenceV4BodyNote] = Field(default_factory=list, max_length=3)


class ServiceReferenceV4Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[4]
    taxonomy_version: Literal["service_reference_v3"]
    customer_reported: ServiceReferenceV4CustomerReported = Field(default_factory=ServiceReferenceV4CustomerReported)
    technician_observed: ServiceReferenceV3TechnicianObserved = Field(default_factory=ServiceReferenceV3TechnicianObserved)
    next_visit: ServiceReferenceV3NextVisit = Field(default_factory=ServiceReferenceV3NextVisit)

    def storage_payload(self) -> dict:
        return self.model_dump(mode="json", exclude_unset=True, exclude_none=True)

    def has_content(self) -> bool:
        return ServiceReferenceV3Profile(
            schema_version=3,
            taxonomy_version="service_reference_v2",
            customer_reported=ServiceReferenceV3CustomerReported.model_validate(self.customer_reported.model_dump(exclude={"body_service_notes"})),
            technician_observed=self.technician_observed,
            next_visit=self.next_visit,
        ).has_content() or bool(self.customer_reported.body_service_notes)


class ServiceReferenceV5BodyNote(BaseModel):
    """A precise, customer-reported body point and the service action for this visit."""

    model_config = ConfigDict(extra="forbid")

    region: V5BodyRegion
    side: V5BodySide
    context: V5BodyContext
    current_state: V5BodyCurrentState
    session_handling: V5BodySessionHandling
    reconfirm_next_visit: StrictBool = True

    @model_validator(mode="after")
    def validate_point_and_reconfirmation(self):
        if self.region in V5_CENTER_BODY_REGIONS and self.side != "center":
            raise ValueError("中央部位必须使用 center 侧别")
        if self.region in V5_LATERAL_BODY_REGIONS and self.side not in {"left", "right"}:
            raise ValueError("左右部位必须使用 left 或 right 侧别")
        if not self.reconfirm_next_visit:
            raise ValueError("身体相关情况必须在下次服务前再次确认")
        return self


class ServiceReferenceV5CustomerReported(BaseModel):
    """Only service-continuity facts are writable in the active v5 contract."""

    model_config = ConfigDict(extra="forbid")

    focus_areas: list[ServiceArea] = Field(default_factory=list, max_length=6)
    avoid_areas: list[AvoidArea] = Field(default_factory=list, max_length=5)
    force_preference: Literal["gentle", "medium", "strong"] | None = None
    temperature_preference: Literal["lower", "medium", "higher"] | None = None
    communication_preference: Literal["quiet", "chat", "explain_before_action"] | None = None
    body_service_notes: list[ServiceReferenceV5BodyNote] = Field(default_factory=list, max_length=3)

    @field_validator("focus_areas", "avoid_areas")
    @classmethod
    def validate_unique_areas(cls, value: list[str]) -> list[str]:
        return _reject_duplicate_codes(value)

    @field_validator("body_service_notes")
    @classmethod
    def validate_unique_body_points(cls, value: list[ServiceReferenceV5BodyNote]) -> list[ServiceReferenceV5BodyNote]:
        keys = [(note.region, note.side) for note in value]
        if len(keys) != len(set(keys)):
            raise ValueError("身体部位不能重复记录")
        return value


class ServiceReferenceV5TechnicianObserved(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_adjustments: list[Literal["pressure_lighter", "pressure_stronger", "pace_slower", "temperature_lower", "temperature_higher", "focus_area", "avoid_area", "end_early"]] = Field(default_factory=list, max_length=3)
    service_feedback: Literal["suitable", "better_after_adjustment", "adjust_next_time"] | None = None
    service_note: str = Field(default="", max_length=200)
    recording_outcome: Literal["no_additional_notes"] | None = None

    @field_validator("service_adjustments")
    @classmethod
    def validate_unique_adjustments(cls, value: list[str]) -> list[str]:
        return _reject_duplicate_codes(value)

    @field_validator("service_note")
    @classmethod
    def validate_service_note(cls, value: str) -> str:
        return ServiceReferenceCustomerReported.validate_quote(value)


class ServiceReferenceV5Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[5]
    taxonomy_version: Literal["service_reference_v4"]
    customer_reported: ServiceReferenceV5CustomerReported = Field(default_factory=ServiceReferenceV5CustomerReported)
    technician_observed: ServiceReferenceV5TechnicianObserved = Field(default_factory=ServiceReferenceV5TechnicianObserved)
    next_visit: ServiceReferenceV3NextVisit = Field(default_factory=ServiceReferenceV3NextVisit)

    def storage_payload(self) -> dict:
        return self.model_dump(mode="json", exclude_unset=True, exclude_none=True)

    @model_validator(mode="after")
    def validate_no_additional_notes(self):
        if self.technician_observed.recording_outcome:
            content = self.model_dump(exclude={"schema_version", "taxonomy_version"})
            content["technician_observed"].pop("recording_outcome", None)
            def populated(value):
                if isinstance(value, dict):
                    return any(populated(child) for child in value.values())
                if isinstance(value, list):
                    return bool(value)
                return isinstance(value, str) and bool(value.strip())
            if populated(content):
                raise ValueError("本次无补充不能与服务内容同时保存")
        return self

    def has_content(self) -> bool:
        reported = self.customer_reported
        observed = self.technician_observed
        return bool(
            reported.focus_areas
            or reported.avoid_areas
            or reported.force_preference
            or reported.temperature_preference
            or reported.communication_preference
            or reported.body_service_notes
            or observed.service_adjustments
            or observed.service_feedback
            or observed.service_note
            or observed.recording_outcome
            or self.next_visit.plan
        )


from app.schemas.service_record import ProjectServiceRecord
from app.schemas.service_handoff import ServiceHandoffRecord, safe_handoff_lines


class CustomerProfileRecordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: int
    selection_session_id: str | None = None
    technician_id: int | None = None
    source: Literal["customer_statement", "service_observation", "both"] = "customer_statement"
    schema_version: Literal[1, 2, 3, 4, 5, 6, 7] = 1
    taxonomy_version: Literal["service_reference_v1", "service_reference_v2", "service_reference_v3", "service_reference_v4", "service_record_v1", "service_handoff_v1"] | None = None
    customer_confirmed: StrictBool = False
    profile: dict[str, StrictStr] | ServiceReferenceProfile | ServiceReferenceV3Profile | ServiceReferenceV4Profile | ServiceReferenceV5Profile | ProjectServiceRecord | ServiceHandoffRecord = Field(default_factory=dict)
    signals: list[str] = Field(default_factory=list, max_length=30)
    note: str = Field(default="", max_length=500)
    correction_of_id: int | None = None
    correction_reason: str = Field(default="", max_length=256)

    @field_validator("profile")
    @classmethod
    def validate_profile(cls, value: dict[str, str] | ServiceReferenceProfile | ServiceReferenceV3Profile | ServiceReferenceV4Profile | ServiceReferenceV5Profile) -> dict[str, str] | ServiceReferenceProfile | ServiceReferenceV3Profile | ServiceReferenceV4Profile | ServiceReferenceV5Profile:
        if isinstance(value, (ServiceReferenceProfile, ServiceReferenceV3Profile, ServiceReferenceV4Profile, ServiceReferenceV5Profile, ProjectServiceRecord, ServiceHandoffRecord)):
            return value
        unknown_fields = set(value) - set(PROFILE_FIELD_OPTIONS)
        if unknown_fields:
            raise ValueError("画像基础信息包含不支持的字段")
        cleaned: dict[str, str] = {}
        for field, raw in value.items():
            text = raw.strip()
            if not text or text == "不记录":
                continue
            if text not in PROFILE_FIELD_OPTIONS[field]:
                raise ValueError(f"{field} 不是支持的选项")
            if any(word in text for word in PROFILE_FORBIDDEN_WORDS):
                raise ValueError("画像记录仅支持非医疗描述，请勿填写诊断或治疗结论")
            cleaned[field] = text
        return cleaned

    @field_validator("signals")
    @classmethod
    def validate_signals(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            text = str(item).strip()
            if not text or len(text) > 64:
                raise ValueError("画像标签长度不合法")
            if any(word in text for word in PROFILE_FORBIDDEN_WORDS):
                raise ValueError("画像记录仅支持非医疗描述，请勿填写诊断或治疗结论")
            if text not in cleaned:
                cleaned.append(text)
        if len(set(cleaned) & PROFILE_FORCE_SIGNALS) > 1:
            raise ValueError("力度偏好只能选择一项")
        return cleaned

    @field_validator("note")
    @classmethod
    def validate_note(cls, value: str) -> str:
        text = value.strip()
        if any(word in text for word in PROFILE_FORBIDDEN_WORDS):
            raise ValueError("画像记录仅支持非医疗描述，请勿填写诊断或治疗结论")
        return text

    @model_validator(mode="after")
    def validate_service_reference_version(self):
        if self.schema_version == 7:
            if self.taxonomy_version != "service_handoff_v1" or not isinstance(self.profile, ServiceHandoffRecord):
                raise ValueError("服务交接记录内外版本必须一致")
            if self.signals or self.note:
                raise ValueError("服务交接记录不能混用旧版标签或备注")
            if self.customer_confirmed and self.profile.recording_outcome:
                raise ValueError("本次没有新情况不代表顾客确认")
            ServiceReferenceCustomerReported.validate_quote(self.profile.private_note)
            self.source = "both" if self.customer_confirmed else "service_observation"
        elif isinstance(self.profile, ServiceHandoffRecord):
            raise ValueError("服务交接记录内外版本必须一致")
        elif self.schema_version == 6:
            if self.taxonomy_version != 'service_record_v1' or not isinstance(self.profile, ProjectServiceRecord):
                raise ValueError('新版服务记录内外版本必须一致')
            if self.signals or self.note:
                raise ValueError('新版记录不能混用旧版标签或备注')
            if self.customer_confirmed and self.profile.recording_outcome:
                raise ValueError('本次没有新情况不代表顾客确认')
            for text in (self.profile.service_note, self.profile.heat_note):
                ServiceReferenceCustomerReported.validate_quote(text)
            self.source = 'both' if self.customer_confirmed else 'service_observation'
        elif isinstance(self.profile, ProjectServiceRecord):
            raise ValueError('新版服务记录内外版本必须一致')
        elif self.schema_version in {1, 2, 3, 4}:
            raise ValueError("v1 至 v4 服务参考仅支持历史读取，请使用当前服务交接记录")
        elif self.schema_version == 5:
            if self.taxonomy_version != "service_reference_v4" or not isinstance(self.profile, ServiceReferenceV5Profile):
                raise ValueError("v5 服务参考必须使用 service_reference_v4 结构")
            if self.profile.schema_version != self.schema_version or self.profile.taxonomy_version != self.taxonomy_version:
                raise ValueError("服务参考内外版本必须一致")
            if self.signals or self.note:
                raise ValueError("v5 服务参考不能混用旧版标签或备注")
            if self.customer_confirmed and self.profile.technician_observed.recording_outcome:
                raise ValueError("本次无补充仅表示技师完成记录，不能作为顾客确认")
            if not self.profile.has_content():
                raise ValueError("请至少记录一项服务参考")
            self.source = "both" if self.customer_confirmed else "service_observation"
        elif self.taxonomy_version is not None or self.customer_confirmed or isinstance(self.profile, (ServiceReferenceProfile, ServiceReferenceV3Profile, ServiceReferenceV4Profile, ServiceReferenceV5Profile, ServiceHandoffRecord)):
            raise ValueError("旧版画像不能携带 v2 服务参考元数据")
        return self

@router.post("/tags")
def create_tag(body: TagIn, db: Session = Depends(get_db),
               authorization: str | None = Header(None)):
    s = _current_staff(authorization, db)
    _require_admin(s)
    store_id = _staff_store_id(s)
    if db.scalar(select(CustomerTag).where(CustomerTag.store_id == store_id, CustomerTag.name == body.name)):
        raise HTTPException(400, "标签名已存在")
    t = CustomerTag(store_id=store_id, **body.model_dump())
    db.add(t)
    _audit(db, s, "create_tag", "tag", body.name)
    db.commit()
    return {"id": t.id}


@router.post("/tags/{tag_id}")
def update_tag(tag_id: int, body: dict, db: Session = Depends(get_db),
               authorization: str | None = Header(None)):
    s = _current_staff(authorization, db)
    _require_admin(s)
    t = db.scalar(select(CustomerTag).where(
        CustomerTag.id == tag_id,
        CustomerTag.store_id == _staff_store_id(s),
    ))
    if not t:
        raise HTTPException(404)
    for k, v in body.items():
        if hasattr(t, k) and k != "id":
            setattr(t, k, v)
    db.commit()
    return {"ok": True}


@router.delete("/tags/{tag_id}")
def delete_tag(tag_id: int, db: Session = Depends(get_db),
               authorization: str | None = Header(None)):
    s = _current_staff(authorization, db)
    _require_admin(s)
    t = db.scalar(select(CustomerTag).where(
        CustomerTag.id == tag_id,
        CustomerTag.store_id == _staff_store_id(s),
    ).with_for_update())
    if not t:
        raise HTTPException(404)
    if db.scalar(select(CustomerTagContribution.id).where(
        CustomerTagContribution.tag_id == tag_id,
    ).limit(1)):
        raise HTTPException(409, detail={"code": "TAG_HAS_CONTRIBUTIONS", "message": "该标签已有贡献记录，不能删除，请停用标签"})
    # 删除关联
    db.execute(select(CustomerTagRelation).where(CustomerTagRelation.tag_id == tag_id)).scalars()
    rels = db.execute(
        select(CustomerTagRelation).where(CustomerTagRelation.tag_id == tag_id)
    ).scalars().all()
    for r in rels:
        db.delete(r)
    db.delete(t)
    db.commit()
    return {"ok": True}


def _profile_record_view(record: CustomerProfileRecord, db: Session) -> dict:
    creator = db.get(Staff, record.created_by_staff_id)
    technician = db.get(Technician, record.technician_id) if record.technician_id else None
    return {
        "id": record.id,
        "store_id": record.store_id,
        "user_id": record.user_id,
        "selection_session_id": record.selection_session_id,
        "technician_id": record.technician_id,
        "technician_name": technician.name if technician else None,
        "created_by_staff_id": record.created_by_staff_id,
        "created_by_name": creator.name if creator else "",
        "source": record.source or "customer_statement",
        "schema_version": record.schema_version or 1,
        "taxonomy_version": record.taxonomy_version,
        "customer_confirmed": bool(record.customer_confirmed),
        "confirmed_at": record.confirmed_at.isoformat() if record.confirmed_at else None,
        "profile": record.profile or {},
        "signals": record.signals or [],
        "note": record.note,
        "correction_of_id": record.correction_of_id,
        "correction_reason": record.correction_reason,
        "disclaimer": "仅作到店服务参考，不构成医疗建议",
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "updated_at": record.updated_at.isoformat() if record.updated_at else None,
    }


def _management_profile_record_view(record: CustomerProfileRecord, db: Session) -> dict:
    """Return only service-continuity facts; never expose profile dimensions or private notes."""
    view = _profile_record_view(record, db)
    if record.schema_version == 7 and record.taxonomy_version == "service_handoff_v1":
        raw_profile = record.profile if isinstance(record.profile, dict) else {}
        management_safe_profile = {
            **raw_profile,
            "body_focus": [],
            "basic_info": None,
            "private_note": "",
        }
        view["profile"] = {
            "schema_version": 7,
            "taxonomy_version": "service_handoff_v1",
            "service_lines": safe_handoff_lines(management_safe_profile),
            **({"body_reconfirm_required": True} if raw_profile.get("body_focus") else {}),
        }
        view["note"] = ""
        view["signals"] = []
        view["correction_reason"] = ""
        return view
    if record.schema_version not in {2, 3, 4, 5, 6}:
        view["profile"] = {}
        view["note"] = ''
        view["signals"] = []
        view["correction_reason"] = ''
        return view

    raw_profile = record.profile if isinstance(record.profile, dict) else {}
    reported = raw_profile.get("customer_reported") if isinstance(raw_profile.get("customer_reported"), dict) else {}
    observed = raw_profile.get("technician_observed") if isinstance(raw_profile.get("technician_observed"), dict) else {}
    next_visit = raw_profile.get("next_visit") if isinstance(raw_profile.get("next_visit"), dict) else {}
    safe_profile: dict[str, object] = {
        "schema_version": record.schema_version,
        "taxonomy_version": record.taxonomy_version,
    }
    safe_reported: dict[str, object] = {}
    allowed_lists = {
        "focus_areas": {"neck_shoulder", "waist_hip", "legs", "abdomen", "feet", "full_relaxation"},
        "avoid_areas": {"neck_shoulder", "waist_hip", "legs", "abdomen", "feet"},
    }
    for field, allowed in allowed_lists.items():
        value = reported.get(field)
        filtered = [item for item in value if isinstance(item, str) and item in allowed] if isinstance(value, list) else []
        if filtered:
            safe_reported[field] = filtered
    allowed_values = {
        "force_preference": {"gentle", "medium", "strong"},
        "temperature_preference": {"lower", "medium", "higher"},
        "communication_preference": {"quiet", "chat", "explain_before_action"},
    }
    for field, allowed in allowed_values.items():
        value = reported.get(field)
        if isinstance(value, str) and value in allowed:
            safe_reported[field] = value
    if safe_reported:
        safe_profile["customer_reported"] = safe_reported
    safe_observed: dict[str, object] = {}
    adjustments = observed.get("service_adjustments")
    allowed_adjustments = {"pressure_lighter", "pressure_stronger", "pace_slower", "temperature_lower", "temperature_higher", "focus_area", "avoid_area", "end_early"}
    filtered_adjustments = [item for item in adjustments if isinstance(item, str) and item in allowed_adjustments] if isinstance(adjustments, list) else []
    if filtered_adjustments:
        safe_observed["service_adjustments"] = filtered_adjustments
    feedback = observed.get("service_feedback")
    if feedback in {"suitable", "better_after_adjustment", "adjust_next_time"}:
        safe_observed["service_feedback"] = feedback
    if safe_observed:
        safe_profile["technician_observed"] = safe_observed
    plan = next_visit.get("plan")
    if plan in {"repeat_current", "confirm_on_arrival"}:
        safe_profile["next_visit"] = {"plan": plan}
    if record.schema_version in {4, 5} and isinstance(reported.get("body_service_notes"), list) and reported["body_service_notes"]:
        view["body_reconfirm_required"] = True
    view["profile"] = safe_profile
    view["note"] = ''
    view["signals"] = []
    view["correction_reason"] = ''
    return view


def _profile_payload(body: CustomerProfileRecordIn) -> dict:
    if isinstance(body.profile, (ProjectServiceRecord, ServiceHandoffRecord)):
        return body.profile.storage_payload()
    if isinstance(body.profile, (ServiceReferenceProfile, ServiceReferenceV3Profile, ServiceReferenceV4Profile, ServiceReferenceV5Profile)):
        return body.profile.storage_payload()
    return body.profile


def _profile_request_fingerprint(body: CustomerProfileRecordIn, technician_id: int | None) -> str:
    payload = {
        "user_id": body.user_id,
        "selection_session_id": body.selection_session_id,
        "technician_id": technician_id,
        "source": body.source,
        "schema_version": body.schema_version,
        "taxonomy_version": body.taxonomy_version,
        "customer_confirmed": body.customer_confirmed,
        "profile": _profile_payload(body),
        "signals": body.signals,
        "note": body.note,
        "correction_of_id": body.correction_of_id,
        "correction_reason": body.correction_reason.strip(),
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _same_profile_request(record: CustomerProfileRecord, body: CustomerProfileRecordIn, technician_id: int | None) -> bool:
    return _profile_request_fingerprint(body, technician_id) == hashlib.sha256(json.dumps({
        "user_id": record.user_id,
        "selection_session_id": record.selection_session_id,
        "technician_id": record.technician_id,
        "source": record.source or "customer_statement",
        "schema_version": record.schema_version or 1,
        "taxonomy_version": record.taxonomy_version,
        "customer_confirmed": bool(record.customer_confirmed),
        "profile": record.profile or {},
        "signals": record.signals or [],
        "note": record.note or "",
        "correction_of_id": record.correction_of_id,
        "correction_reason": (record.correction_reason or "").strip(),
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _require_profile_idempotency_key(idempotency_key: str | None) -> str:
    key = (idempotency_key or "").strip()
    if not 8 <= len(key) <= 128:
        raise HTTPException(status_code=400, detail="画像记录必须携带长度为 8 至 128 的 Idempotency-Key")
    return key


@router.get("/service-orders")
def list_technician_service_orders(
    status: Literal["in_progress", "history"] = "in_progress",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> Paginated:
    staff = _current_staff(authorization, db)
    role = normalize_staff_role(staff.role, staff.technician_id)
    if role not in {"technician", "manager"}:
        raise HTTPException(status_code=403, detail="当前账号无权查看服务单")
    store_id = _staff_store_id(staff)
    statuses = TECHNICIAN_ACTIVE_SERVICE_STATUSES if status == "in_progress" else TECHNICIAN_HISTORY_SERVICE_STATUSES
    scoped = select(ServiceOrder).where(ServiceOrder.store_id == store_id, ServiceOrder.status.in_(statuses))
    total = db.scalar(select(sa_func.count()).select_from(scoped.subquery())) or 0
    rows = db.scalars(
        scoped.order_by(ServiceOrder.created_at.desc(), ServiceOrder.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = []
    for service_order in rows:
        visit = db.get(Visit, service_order.visit_id)
        user = db.get(User, visit.user_id) if visit and visit.user_id else None
        items.append({
            "id": service_order.id,
            "visit_id": service_order.visit_id,
            "status": service_order.status,
            "items": _redact_technician_item(service_order.items or []),
            "customer": {
                "id": user.id if user else None,
                "nickname": user.nickname if user else "",
                "phone_masked": _mask_phone(user.phone) if user else "",
            },
            "started_at": service_order.started_at.isoformat() if service_order.started_at else None,
            "finished_at": service_order.finished_at.isoformat() if service_order.finished_at else None,
            "created_at": service_order.created_at.isoformat() if service_order.created_at else None,
        })
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/customers/{customer_id}/profile-records")
def create_profile_record(
    customer_id: int,
    body: ProfileRecordCreate,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
):
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    store_id = _staff_store_id(staff)
    idempotency_key = _require_profile_idempotency_key(idempotency_key)
    _require_store_user(db, customer_id, staff)
    if not body.tags and not body.service_note:
        raise HTTPException(status_code=422, detail="请至少记录一项服务参考")
    existing = db.scalar(select(CustomerProfileRecord).where(
        CustomerProfileRecord.store_id == store_id,
        CustomerProfileRecord.created_by_staff_id == staff.id,
        CustomerProfileRecord.idempotency_key == idempotency_key,
    ))
    if existing:
        if (
            existing.user_id == customer_id
            and existing.selection_session_id is None
            and existing.technician_id is None
            and (existing.profile or {}) == {}
            and (existing.signals or []) == body.tags
            and (existing.note or "") == body.service_note
        ):
            return {
                "id": existing.id,
                "store_id": existing.store_id,
                "customer_id": existing.user_id,
                "technician_id": None,
                "disclaimer": "仅作到店服务参考，不构成医疗建议",
                "created_at": existing.created_at.isoformat() if existing.created_at else None,
            }
        raise HTTPException(status_code=409, detail="该幂等键已用于内容不同的画像记录")
    record = CustomerProfileRecord(
        store_id=store_id,
        user_id=customer_id,
        technician_id=None,
        created_by_staff_id=staff.id,
        source="customer_statement",
        idempotency_key=idempotency_key,
        profile={},
        signals=body.tags,
        note=body.service_note,
    )
    db.add(record)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(CustomerProfileRecord).where(
            CustomerProfileRecord.store_id == store_id,
            CustomerProfileRecord.created_by_staff_id == staff.id,
            CustomerProfileRecord.idempotency_key == idempotency_key,
        ))
        if existing and existing.user_id == customer_id and (existing.signals or []) == body.tags and (existing.note or "") == body.service_note:
            return {
                "id": existing.id,
                "store_id": existing.store_id,
                "customer_id": existing.user_id,
                "technician_id": None,
                "disclaimer": "仅作到店服务参考，不构成医疗建议",
                "created_at": existing.created_at.isoformat() if existing.created_at else None,
            }
        raise HTTPException(status_code=409, detail="该幂等键已用于内容不同的画像记录")
    db.add(AuditLog(
        actor_type="staff", actor_id=str(staff.id), store_id=store_id,
        action="manager_create_customer_profile_record", entity_type="customer_profile_record", entity_id=str(record.id),
        detail={"customer_id": customer_id, "technician_id": None, "tags": body.tags, "idempotency_key": idempotency_key},
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(CustomerProfileRecord).where(
            CustomerProfileRecord.store_id == store_id,
            CustomerProfileRecord.created_by_staff_id == staff.id,
            CustomerProfileRecord.idempotency_key == idempotency_key,
        ))
        if existing and existing.user_id == customer_id and (existing.signals or []) == body.tags and (existing.note or "") == body.service_note:
            return {
                "id": existing.id,
                "store_id": existing.store_id,
                "customer_id": existing.user_id,
                "technician_id": None,
                "disclaimer": "仅作到店服务参考，不构成医疗建议",
                "created_at": existing.created_at.isoformat() if existing.created_at else None,
            }
        raise HTTPException(status_code=409, detail="该幂等键已用于内容不同的画像记录")
    db.refresh(record)
    response = {
        "id": record.id,
        "store_id": record.store_id,
        "customer_id": record.user_id,
        "technician_id": record.technician_id,
        "disclaimer": "仅作到店服务参考，不构成医疗建议",
        "created_at": record.created_at.isoformat() if record.created_at else None,
    }
    response.update({"tags": record.signals or [], "service_note": record.note})
    return response


@router.post("/customer-profile-records")
def create_customer_profile_record(
    body: CustomerProfileRecordIn,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
):
    staff = _current_staff(authorization, db)
    store_id = _staff_store_id(staff)
    role = normalize_staff_role(staff.role, staff.technician_id)
    if role not in {"technician", "manager"}:
        raise HTTPException(status_code=403, detail="当前账号无权新增画像记录")
    if body.schema_version in (3, 4, 5, 6, 7) and role != "technician":
        raise HTTPException(status_code=403, detail="管理端仅可读取新版服务参考")
    if body.schema_version in (6, 7):
        from app.api.technician import current_technician
        current_technician(authorization, db)
    if body.schema_version in (3, 4, 5, 6, 7) and not body.selection_session_id:
        raise HTTPException(status_code=422, detail="新版服务参考必须关联已完成服务")
    idempotency_key = _require_profile_idempotency_key(idempotency_key)
    is_bound_technician = role == "technician" and bool(staff.technician_id)
    if is_bound_technician and body.schema_version == 1 and "source" not in body.model_fields_set:
        raise HTTPException(status_code=422, detail="技师记录必须明确选择记录来源")
    if is_bound_technician and (body.technician_id is not None or (body.correction_of_id is not None and body.schema_version not in {5, 6, 7})):
        raise HTTPException(status_code=403, detail="技师不能代填他人画像或更正历史记录")
    technician_id = staff.technician_id if is_bound_technician else body.technician_id
    if is_bound_technician:
        if not body.selection_session_id:
            raise HTTPException(status_code=403, detail="技师画像记录必须关联已完成服务")
    if body.schema_version in (2, 3, 4, 5, 6, 7) and not body.selection_session_id:
        raise HTTPException(status_code=422, detail="服务参考必须关联已完成服务")
    _require_store_user(db, body.user_id, staff)
    if not _profile_payload(body) and not body.signals and not body.note:
        raise HTTPException(status_code=422, detail="请至少记录一项服务参考")
    unsupported_signals = [signal for signal in body.signals if signal not in PROFILE_PRESET_SIGNALS and not db.scalar(select(CustomerTag.id).where(
        CustomerTag.store_id == store_id,
        CustomerTag.name == signal,
        CustomerTag.status == "active",
    ))]
    if unsupported_signals:
        raise HTTPException(status_code=422, detail="服务观察仅支持预设项或本门店启用标签")
    existing = db.scalar(select(CustomerProfileRecord).where(
        CustomerProfileRecord.store_id == store_id,
        CustomerProfileRecord.created_by_staff_id == staff.id,
        CustomerProfileRecord.idempotency_key == idempotency_key,
    ))
    if existing:
        if _same_profile_request(existing, body, technician_id):
            return _profile_record_view(existing, db)
        raise HTTPException(status_code=409, detail="该幂等键已用于内容不同的画像记录")
    if body.selection_session_id:
        session = db.get(SelectionSession, body.selection_session_id)
        if not session or session.store_id != store_id or session.customer_id != body.user_id:
            raise HTTPException(status_code=404, detail="本次服务记录不存在")
        if body.schema_version == 6 and body.profile.template == 'herbal_signature_v1':
            if not any(item.get('code') == 'hxy-xiaoqi-90' or not item.get('code') and item.get('name') == '招牌草本泡' for item in (session.items or [])):
                raise HTTPException(status_code=422, detail='本次服务不包含招牌草本泡，请重新打开记录')
        occupancy = db.scalar(select(PositionOccupancy).where(
            PositionOccupancy.selection_session_id == session.id,
        ).order_by(PositionOccupancy.id.desc()))
        if not occupancy or not occupancy.actual_service_end_at:
            raise HTTPException(status_code=409, detail="服务完成后才能记录顾客画像")
        if is_bound_technician:
            service_audit = db.scalar(select(AuditLog).where(
                AuditLog.store_id == store_id,
                AuditLog.actor_type == "staff",
                AuditLog.actor_id == str(staff.id),
                AuditLog.action == "technician_finish_service",
                AuditLog.entity_type == "position_occupancy",
                # 以完成服务的占用实体作为权威关联。历史审计 detail 可能缺失或被
                # 序列化为不同类型，不能仅依赖其中的 selection_session_id。
                AuditLog.entity_id == str(occupancy.id),
            ))
            if not service_audit:
                raise HTTPException(status_code=403, detail="技师只能记录本人完成服务的顾客画像")
    if technician_id:
        technician = db.get(Technician, technician_id)
        if not technician or technician.store_id != store_id:
            raise HTTPException(status_code=404, detail="技师不存在")
    if body.correction_of_id is not None:
        original = db.scalar(select(CustomerProfileRecord).where(
            CustomerProfileRecord.id == body.correction_of_id,
            CustomerProfileRecord.store_id == store_id,
            CustomerProfileRecord.user_id == body.user_id,
        ))
        if not original:
            raise HTTPException(status_code=404, detail="原画像记录不存在")
        if body.schema_version in {5, 6, 7}:
            original = db.scalar(select(CustomerProfileRecord).where(CustomerProfileRecord.id == original.id).with_for_update())
            if original.schema_version != body.schema_version or original.created_by_staff_id != staff.id or original.technician_id != technician_id or original.selection_session_id != body.selection_session_id:
                raise HTTPException(status_code=403, detail='只能更正本人本次服务的新版记录')
            if db.scalar(select(CustomerProfileRecord.id).where(CustomerProfileRecord.correction_of_id == original.id)):
                raise HTTPException(status_code=409, detail='这条记录已有新版本，请重新打开历史记录')
        elif original.schema_version in (3, 4, 5, 6, 7):
            raise HTTPException(status_code=403, detail="管理端不能更正新版服务参考")
        if not body.correction_reason.strip():
            raise HTTPException(status_code=422, detail="更正记录需要填写原因")
    record = CustomerProfileRecord(
        store_id=store_id,
        user_id=body.user_id,
        selection_session_id=body.selection_session_id,
        technician_id=technician_id,
        created_by_staff_id=staff.id,
        profile=_profile_payload(body),
        signals=body.signals,
        note=body.note,
        correction_of_id=body.correction_of_id,
        correction_reason=body.correction_reason.strip(),
        source=body.source,
        schema_version=body.schema_version,
        taxonomy_version=body.taxonomy_version,
        customer_confirmed=body.customer_confirmed,
        confirmed_at=datetime.now(timezone.utc) if body.customer_confirmed else None,
        idempotency_key=idempotency_key,
    )
    db.add(record)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(CustomerProfileRecord).where(
            CustomerProfileRecord.store_id == store_id,
            CustomerProfileRecord.created_by_staff_id == staff.id,
            CustomerProfileRecord.idempotency_key == idempotency_key,
        ))
        if existing and _same_profile_request(existing, body, technician_id):
            return _profile_record_view(existing, db)
        raise HTTPException(status_code=409, detail="该幂等键已用于内容不同的画像记录")
    if body.schema_version not in (6, 7):
        rebuild_customer_profile_current(db, customer_id=body.user_id, store_id=store_id)
    # 已存在的门店运营标签自动建立关联；画像原始信号仍保留在记录快照中，避免跨门店污染标签字典。
    for signal in body.signals:
        tag = db.scalar(select(CustomerTag).where(
            CustomerTag.store_id == store_id,
            CustomerTag.name == signal,
            CustomerTag.status == "active",
        ))
        if tag and not db.scalar(select(CustomerTagRelation).where(
            CustomerTagRelation.user_id == body.user_id,
            CustomerTagRelation.tag_id == tag.id,
        )):
            db.add(CustomerTagRelation(user_id=body.user_id, tag_id=tag.id, source="profile"))
    _audit(db, staff, "create_customer_profile_record", "user", str(body.user_id), {
        "record_id": record.id,
        "selection_session_id": body.selection_session_id,
        "technician_id": technician_id,
        "source": body.source,
        "idempotency_key": idempotency_key,
        "signals": body.signals,
    })
    if not is_bound_technician and technician_id:
        _audit(db, staff, "manager_entered_customer_profile_record", "user", str(body.user_id), {
            "record_id": record.id,
            "technician_id": technician_id,
        })
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(CustomerProfileRecord).where(
            CustomerProfileRecord.store_id == store_id,
            CustomerProfileRecord.created_by_staff_id == staff.id,
            CustomerProfileRecord.idempotency_key == idempotency_key,
        ))
        if existing and _same_profile_request(existing, body, technician_id):
            return _profile_record_view(existing, db)
        raise HTTPException(status_code=409, detail="该幂等键已用于内容不同的画像记录")
    db.refresh(record)
    return _profile_record_view(record, db)


@router.get("/users/{user_id}/customer-profile-records")
def list_customer_profile_records(
    user_id: int,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _current_staff(authorization, db)
    if normalize_staff_role(staff.role, staff.technician_id) == "technician":
        raise HTTPException(status_code=403, detail="技师端不提供顾客历史画像读取")
    _require_store_user(db, user_id, staff)
    records = db.scalars(select(CustomerProfileRecord).where(
        CustomerProfileRecord.store_id == _staff_store_id(staff),
        CustomerProfileRecord.user_id == user_id,
    ).order_by(CustomerProfileRecord.created_at.desc(), CustomerProfileRecord.id.desc())).all()
    return {"items": [_management_profile_record_view(record, db) for record in records]}


@router.get("/service-reference-summary")
def service_reference_summary(
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    """门店结构化服务参考的隐私安全聚合，不返回任何单条记录。"""
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    store_id = _staff_store_id(staff)
    superseded_ids = select(CustomerProfileRecord.correction_of_id).where(
        CustomerProfileRecord.store_id == store_id,
        CustomerProfileRecord.correction_of_id.is_not(None),
    )
    records = list(db.scalars(select(CustomerProfileRecord).where(
        CustomerProfileRecord.store_id == store_id,
        CustomerProfileRecord.schema_version.in_([3, 4, 5]),
        ~CustomerProfileRecord.id.in_(superseded_ids),
    )))
    total = len(records)
    confirmed = sum(bool(record.customer_confirmed) for record in records)
    corrected = sum(record.correction_of_id is not None for record in records)
    percent = lambda value: round(value / total * 100, 2) if total else 0.0
    return {
        "total": total,
        "confirmed": confirmed,
        "confirmation_rate_percent": percent(confirmed),
        "corrected": corrected,
        "correction_rate_percent": percent(corrected),
    }


@router.get("/users/{user_id}/customer-profile-current")
def get_customer_profile_current(
    user_id: int,
    include_expired: bool = Query(False),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """供店长在服务前查看顾客已确认的当前画像，不返回原始记录或敏感自述。"""
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    _require_store_user(db, user_id, staff)

    statement = select(CustomerProfileCurrent).where(
        CustomerProfileCurrent.customer_id == user_id,
        CustomerProfileCurrent.store_id == _staff_store_id(staff),
        CustomerProfileCurrent.profile_code.in_(("focus_area", "avoid_area", "force_preference", "temperature_preference")),
    )
    if not include_expired:
        statement = statement.where(CustomerProfileCurrent.status == "active")
    rows = db.scalars(statement.order_by(
        CustomerProfileCurrent.profile_code,
        CustomerProfileCurrent.body_area_code,
        CustomerProfileCurrent.body_side,
        CustomerProfileCurrent.id,
    )).all()
    profile_codes = sorted({row.profile_code for row in rows})
    if rows:
        _audit(db, staff, "manager_view_customer_profile_current", "user", str(user_id), {
            "profile_codes": profile_codes,
            "count": len(rows),
        })
        db.commit()
    return {
        "items": [
            {
                "profile_code": row.profile_code,
                "profile_value": row.profile_value_json,
                "body_area_code": row.body_area_code or None,
                "body_side": row.body_side or None,
                "last_confirmed_at": row.last_confirmed_at,
                "valid_until": row.valid_until,
                "taxonomy_version": row.taxonomy_version,
                "status": row.status,
            }
            for row in rows
        ],
    }


# ──────────────────────────────────────────────────────
# 6. 用户列表（带标签/分层筛选 + 打标/移除标签）
# ──────────────────────────────────────────────────────

def _member_card_facts(card: MembershipCard) -> dict:
    def utc(value):
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)

    return {"card_id": card.id, "store_id": card.store_id, "user_id": card.user_id,
            "card_type": card.card_type, "balance_cents": card.balance_cents, "status": card.status,
            "started_at": utc(card.started_at).isoformat(),
            "expires_at": utc(card.expires_at).isoformat() if card.expires_at else None,
            "recorded_at": utc(card.observed_at).isoformat()}


def _member_card_digest(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@router.post("/membership-cards/{card_id}/facts")
def update_member_card_facts(
    card_id: int, body: MemberCardFactUpdate, store_id: int | None = Query(None),
    authorization: str | None = Header(None), db: Session = Depends(get_db),
) -> dict:
    """Preview or register checked source facts without creating wallet transactions."""
    staff = _current_staff(authorization, db)
    if _is_headquarters_admin(staff):
        if store_id is None:
            raise HTTPException(status_code=422, detail="请选择权益门店")
    else:
        _require_admin(staff)
        store_id = _scoped_store_id(staff, store_id)
    card = db.scalar(select(MembershipCard).where(
        MembershipCard.id == card_id, MembershipCard.store_id == store_id,
    ).with_for_update().execution_options(populate_existing=True))
    if card is None:
        raise HTTPException(status_code=404, detail="来源卡不存在")

    observation = body.observed_at.astimezone(UTC)
    payload = {"balance_cents": body.balance_cents, "status": body.status,
               "observed_at": observation.isoformat(), "evidence": body.evidence, "reason": body.reason}
    request_hash = _member_card_digest(payload)
    if body.apply:
        previous = db.scalar(select(AuditLog).where(
            AuditLog.action == "update_member_card_facts", AuditLog.entity_type == "membership_card",
            AuditLog.entity_id == str(card.id), AuditLog.store_id == store_id,
            AuditLog.detail["checked_by_staff_id"].as_integer() == staff.id,
            AuditLog.detail["idempotency_key"].as_string() == body.idempotency_key,
        ))
        if previous:
            if previous.detail["request_hash"] != request_hash:
                raise HTTPException(status_code=409, detail={"code": "IDEMPOTENCY_CONFLICT", "message": "同一请求编号不能登记不同事实"})
            return previous.detail["result"]

    before = _member_card_facts(card)
    version = _member_card_digest(before)
    if body.apply and body.expected_version != version:
        raise HTTPException(status_code=409, detail={"code": "MEMBER_CARD_VERSION_CONFLICT", "message": "来源卡已更新，请重新核对并预览"})
    if observation <= datetime.fromisoformat(before["recorded_at"]) or observation > datetime.now(UTC):
        raise HTTPException(status_code=409, detail={"code": "STALE_CARD_OBSERVATION", "message": "核对时间必须晚于已记录事实且不能在未来"})
    if body.balance_cents is not None and card.card_type != "stored":
        raise HTTPException(status_code=422, detail="仅储值卡可登记本金余额")
    if body.status == "active" and card.expires_at and datetime.fromisoformat(before["expires_at"]) <= datetime.now(UTC):
        raise HTTPException(status_code=409, detail={"code": "EXPIRED_CARD_RESTORE_FORBIDDEN", "message": "已到期来源卡不能通过事实更新恢复"})
    after = {**before, "recorded_at": observation.isoformat()}
    if body.balance_cents is not None:
        after["balance_cents"] = body.balance_cents
    if body.status is not None:
        after["status"] = body.status
    preview_token = hmac.new(settings.jwt_secret.encode(),
                             f"member-card-facts:{staff.id}:{version}:{request_hash}".encode(), hashlib.sha256).hexdigest()
    if not body.apply:
        return {"applied": False, "before": before, "after": after, "version": version,
                "preview_token": preview_token, "balance_realtime": False}
    if not hmac.compare_digest(body.preview_token, preview_token):
        raise HTTPException(status_code=409, detail={"code": "CARD_PREVIEW_MISMATCH", "message": "提交内容与预览不一致，请重新预览"})
    card.balance_cents = after["balance_cents"]
    card.status = after["status"]
    card.observed_at = observation
    result = {"applied": True, "before": before, "after": after,
              "version": _member_card_digest(after), "balance_realtime": False}
    _audit(db, staff, "update_member_card_facts", "membership_card", str(card.id), {
        **payload, "checked_by_staff_id": staff.id, "registered_at": datetime.now(UTC).isoformat(),
        "idempotency_key": body.idempotency_key, "request_hash": request_hash,
        "before": before, "after": after, "result": result,
    }, store_id=store_id)
    db.commit()
    return result


@router.get("/users/{user_id}/membership-entitlements", response_model=MembershipExplanation)
def get_membership_entitlements(
    user_id: int, store_id: int | None = Query(None),
    authorization: str | None = Header(None), db: Session = Depends(get_db),
) -> dict:
    staff = _current_staff(authorization, db)
    if _is_headquarters_admin(staff):
        if store_id is None:
            raise HTTPException(status_code=422, detail="请选择权益门店")
        user = db.scalar(select(User).where(User.id == user_id, User.id.in_(_store_user_ids(store_id))))
        if user is None:
            raise HTTPException(status_code=404, detail="顾客不存在")
    else:
        _require_admin(staff)
        store_id = _scoped_store_id(staff, store_id)
        user = _require_store_user(db, user_id, staff)
    now = datetime.now(UTC)
    cards = db.scalars(select(MembershipCard).where(
        MembershipCard.user_id == user_id, MembershipCard.store_id == store_id,
    ).order_by(MembershipCard.id)).all()
    return {"active": has_membership(db, user, store_id=store_id, now=now),
            "store_id": store_id, "legacy_active": legacy_membership_active(user, now),
            "cards": [explain_store_card(db, card, now) for card in cards]}


@router.get("/users")
def list_users(
    tag_id: int | None = Query(None),
    segment_id: int | None = Query(None),
    search: str | None = Query(None),
    is_member: bool | None = Query(None),
    page: int = 1, page_size: int = 30,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> Paginated:
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    store_id = _staff_store_id(staff)
    q = select(User).where(User.id.in_(_store_user_ids(store_id)))
    if tag_id:
        sub = tagged_user_ids(store_id, [tag_id])
        q = q.where(User.id.in_(sub))
    if segment_id:
        seg = db.get(CustomerSegment, segment_id)
        if seg and seg.conditions:
            conds = seg.conditions
            if "tags" in conds:
                tag_names = conds["tags"]
                tag_ids_sub = select(CustomerTag.id).where(
                    CustomerTag.store_id == store_id,
                    CustomerTag.name.in_(tag_names),
                )
                tagged_users = tagged_user_ids(store_id, tag_ids_sub)
                q = q.where(User.id.in_(tagged_users))
            if conds.get("is_member"):
                q = q.where(User.is_member == True)
            if conds.get("total_spend_gt"):
                # 子查询：已完成订单总额
                spend_sub = (
                    select(Order.user_id, sa_func.sum(Order.pay_amount_cents).label("total"))
                    .where(Order.status == "completed", Order.store_id == store_id)
                    .group_by(Order.user_id)
                    .having(sa_func.sum(Order.pay_amount_cents) > conds["total_spend_gt"])
                    .subquery()
                )
                q = q.where(User.id.in_(select(spend_sub.c.user_id)))
    if search:
        search_term = search.strip()
        if search_term:
            q = q.where(or_(
                User.nickname.ilike(f"%{search_term}%"),
                User.phone.ilike(f"%{search_term}%"),
            ))
    if is_member is not None:
        q = q.where(User.is_member == is_member)
    q = q.order_by(User.id.desc())
    total = db.scalar(select(sa_func.count()).select_from(q.subquery()))
    users = db.execute(q.offset((page - 1) * page_size).limit(page_size)).scalars().all()
    items = []
    for u in users:
        visible_tags = db.scalars(select(CustomerTag).where(
            CustomerTag.store_id == store_id,
            CustomerTag.id.in_(customer_tag_ids(store_id, u.id)),
        ).order_by(CustomerTag.id)).all()
        tag_info = [{"id": t.id, "name": t.name, "color": t.color} for t in visible_tags]
        items.append({
            "id": u.id, "nickname": _customer_display_name(u),
            "phone_tail": u.phone[-4:] if u.phone else "",
            "phone_masked": _masked_phone(u.phone),
            "is_member": u.is_member, "member_type": u.member_type,
            "has_store_membership": has_membership(db, u, store_id=store_id),
            "membership_cycle_id": u.annual_membership_cycle_id,
            "member_expire_at": u.member_expire_at.isoformat() if u.member_expire_at else None,
            "balance_cents": u.balance_cents,
            "tags": tag_info,
            "created_at": u.created_at.isoformat() if u.created_at else None,
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
        })
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/customers/export")
def export_customers(
    tag_id: int | None = Query(None),
    search: str | None = Query(None),
    is_member: bool | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Export the current store's customer list as masked CSV.

    Full phone numbers are deliberately excluded from bulk export. Every export
    is audited with the filter set and row count.
    """
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    store_id = _staff_store_id(staff)
    q = select(User).where(User.id.in_(_store_user_ids(store_id)))
    if tag_id:
        q = q.where(User.id.in_(tagged_user_ids(store_id, [tag_id])))
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.where(or_(User.nickname.ilike(term), User.phone.ilike(term)))
    if is_member is not None:
        q = q.where(User.is_member == is_member)
    users = list(db.scalars(q.order_by(User.id.desc()).limit(5000)))
    user_ids = [user.id for user in users]
    tags_by_user: dict[int, list[str]] = {}
    if user_ids:
        rows = db.execute(
            select(CustomerTagRelation.user_id, CustomerTag.name)
            .join(CustomerTag, CustomerTag.id == CustomerTagRelation.tag_id)
            .where(CustomerTag.store_id == store_id, CustomerTagRelation.user_id.in_(user_ids))
        ).all()
        for user_id, tag_name in rows:
            tags_by_user.setdefault(user_id, []).append(tag_name)

    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(["顾客ID", "昵称", "手机号(脱敏)", "会员", "会员类型", "标签", "注册时间"])
    for user in users:
        writer.writerow([
            user.id,
            _customer_display_name(user),
            _masked_phone(user.phone),
            "是" if user.is_member else "否",
            user.member_type or "",
            "|".join(tags_by_user.get(user.id, [])),
            user.created_at.isoformat() if user.created_at else "",
        ])
    _audit(db, staff, "export_customer_list", "customer_export", str(store_id), {
        "store_id": store_id,
        "tag_id": tag_id,
        "search": bool(search),
        "is_member": is_member,
        "row_count": len(users),
        "phone_mode": "masked",
    })
    db.commit()
    filename = f"customers-{store_id}-{datetime.now(UTC).strftime('%Y%m%d%H%M')}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/customer-exports")
def list_customer_exports(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Recent masked customer exports for the current store."""
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    store_id = _staff_store_id(staff)
    rows = list(db.scalars(select(AuditLog).where(
        AuditLog.action == "export_customer_list",
        AuditLog.store_id == store_id,
    ).order_by(AuditLog.id.desc()).limit(limit)))
    numeric_actor_ids = [int(row.actor_id) for row in rows if row.actor_id and str(row.actor_id).isdigit()]
    actor_names = {
        str(member.id): member.name
        for member in db.scalars(select(Staff).where(Staff.id.in_(numeric_actor_ids)))
    } if numeric_actor_ids else {}
    return {
        "items": [{
            "id": row.id,
            "actor": actor_names.get(str(row.actor_id), f"员工 {row.actor_id}"),
            "row_count": (row.detail or {}).get("row_count", 0),
            "tag_id": (row.detail or {}).get("tag_id"),
            "search": (row.detail or {}).get("search"),
            "is_member": (row.detail or {}).get("is_member"),
            "phone_mode": (row.detail or {}).get("phone_mode", "masked"),
            "created_at": row.created_at.isoformat() if row.created_at else None,
        } for row in rows],
        "total": len(rows),
    }


class MembershipUpdateIn(BaseModel):
    """线下年度权益卡的严格周期输入。"""

    model_config = ConfigDict(extra="forbid")

    member_type: Literal["annual"] | None = None
    is_member: StrictBool | None = None
    cycle_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    member_started_at: datetime | None = None
    member_expire_at: datetime | None = None

    @field_validator("cycle_id")
    @classmethod
    def _cycle_id_not_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("cycle_id must not be blank")
        return value

    @field_validator("member_started_at", "member_expire_at")
    @classmethod
    def _membership_time_is_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("membership timestamps must be timezone-aware")
        return value

    @model_validator(mode="after")
    def _validate_transition(self):
        annual = self.member_type == "annual" or self.is_member is True
        cancelled = self.is_member is False
        if annual and cancelled:
            raise ValueError("annual membership cannot conflict with is_member=false")
        if not annual and not cancelled:
            raise ValueError("must provide annual enrollment or is_member=false")
        if cancelled:
            if any(value is not None for value in (self.member_type, self.cycle_id, self.member_started_at, self.member_expire_at)):
                raise ValueError("cancellation cannot include annual cycle fields")
            return self
        if not all((self.cycle_id, self.member_started_at, self.member_expire_at)):
            raise ValueError("annual membership requires cycle_id, member_started_at and member_expire_at")
        if self.member_expire_at <= self.member_started_at:
            raise ValueError("member_expire_at must be after member_started_at")
        return self


def _utc_time(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _same_instant(left: datetime | None, right: datetime | None) -> bool:
    if left is None or right is None:
        return left is right
    return _utc_time(left) == _utc_time(right)


def _grant_for_cycle(db: Session, user_id: int, cycle_id: str) -> MembershipBenefitGrant | None:
    return db.scalar(
        select(MembershipBenefitGrant)
        .where(
            MembershipBenefitGrant.user_id == user_id,
            MembershipBenefitGrant.membership_cycle_id == cycle_id,
        )
        .with_for_update()
    )


def _ensure_annual_cycle_grant(
    db: Session,
    user: User,
    cycle_id: str,
    started_at: datetime,
) -> MembershipBenefitGrant:
    grant = _grant_for_cycle(db, user.id, cycle_id)
    if grant is not None:
        return grant
    try:
        with db.begin_nested():
            grant = MembershipBenefitGrant(
                user_id=user.id,
                benefit_type="annual_project_gift",
                membership_cycle_id=cycle_id,
                membership_started_at=started_at,
                status="available",
            )
            db.add(grant)
            db.flush()
    except IntegrityError:
        grant = _grant_for_cycle(db, user.id, cycle_id)
        if grant is None:
            raise
    return grant


class MembershipPaymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payment_channel: StrictStr = Field(min_length=2, max_length=32)
    payment_reference: StrictStr = Field(min_length=2, max_length=64)
    rights_confirmed: StrictBool

    @field_validator("payment_channel", "payment_reference")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

    @model_validator(mode="after")
    def _rights_confirmed(self):
        if not self.rights_confirmed:
            raise ValueError("rights_confirmed must be true")
        return self


class MembershipCancellationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cycle_id: StrictStr = Field(min_length=1, max_length=64)
    reason: StrictStr = Field(min_length=2, max_length=200)
    refund_disposition: StrictStr = Field(min_length=2, max_length=64)


class MembershipRecoveryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cycle_id: StrictStr = Field(min_length=1, max_length=64)
    reason: StrictStr = Field(min_length=2, max_length=200)
    idempotency_key: StrictStr = Field(min_length=1, max_length=64)


def _next_annual_expiry(started_at: datetime) -> datetime:
    try:
        return started_at.replace(year=started_at.year + 1)
    except ValueError:  # 2 月 29 日续至非闰年时固定为 2 月 28 日的同一时刻。
        return started_at.replace(year=started_at.year + 1, month=2, day=28)


def _payment_reference_for_storage(channel: str, reference: str) -> str:
    # 线下人工收据是门店凭据；其余支付渠道仅留末六位，不能存完整流水。
    return reference if channel == "manual_receipt" else f"***{reference[-6:]}"


def _membership_cycle_view(user: User, grant: MembershipBenefitGrant) -> dict:
    return {
        "ok": True,
        "is_member": user.is_member,
        "cycle_id": grant.membership_cycle_id,
        "member_started_at": grant.membership_started_at.isoformat(),
        "member_expire_at": grant.membership_expires_at.isoformat() if grant.membership_expires_at else None,
        "cycle_state": grant.cycle_state,
        "benefit_status": grant.status,
    }


def _locked_membership_cycle(db: Session, user_id: int, cycle_id: str) -> MembershipBenefitGrant | None:
    return db.scalar(
        select(MembershipBenefitGrant)
        .where(
            MembershipBenefitGrant.user_id == user_id,
            MembershipBenefitGrant.membership_cycle_id == cycle_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _activate_due_annual_cycle(db: Session, user: User, now: datetime) -> MembershipBenefitGrant | None:
    """Activate a paid renewal only at its fixed start instant."""
    grants = list(db.scalars(
        select(MembershipBenefitGrant)
        .where(
            MembershipBenefitGrant.user_id == user.id,
            MembershipBenefitGrant.benefit_type == "annual_project_gift",
        )
        .order_by(MembershipBenefitGrant.membership_started_at.asc(), MembershipBenefitGrant.id.asc())
        .with_for_update()
        .execution_options(populate_existing=True)
    ))
    for grant in grants:
        if (
            grant.cycle_state == "scheduled"
            and _utc_time(grant.membership_started_at) <= now
            and grant.membership_expires_at is not None
            and _utc_time(grant.membership_expires_at) > now
        ):
            grant.cycle_state = "active"
    active = [
        grant for grant in grants
        if grant.cycle_state == "active"
        and _utc_time(grant.membership_started_at) <= now
        and grant.membership_expires_at is not None
        and _utc_time(grant.membership_expires_at) > now
    ]
    if not active:
        return None
    current = active[-1]
    current_expiry = _utc_time(current.membership_expires_at)
    existing_expiry = _utc_time(user.member_expire_at) if user.member_expire_at else None
    user.is_member = True
    user.member_type = "annual"
    user.member_expire_at = max(current_expiry, existing_expiry) if existing_expiry else current_expiry
    user.annual_membership_cycle_id = current.membership_cycle_id
    user.membership_store_id = current.store_id or user.membership_store_id
    return current


@router.post("/users/{user_id}/membership/enroll")
def enroll_annual_membership(
    user_id: int,
    body: MembershipPaymentIn,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    user = _locked_store_user(db, user_id, staff)
    now = datetime.now(UTC)
    if user.is_member and user.member_expire_at and _utc_time(user.member_expire_at) > now:
        raise HTTPException(status_code=409, detail="当前会员有效，请使用续费")
    cycle_id = f"annual-{user.id}-{uuid.uuid4().hex[:16]}"
    grant = _ensure_annual_cycle_grant(db, user, cycle_id, now)
    grant.membership_expires_at = _next_annual_expiry(now)
    grant.store_id = _staff_store_id(staff)
    grant.cycle_state = "active"
    grant.payment_channel = body.payment_channel
    grant.payment_reference = _payment_reference_for_storage(body.payment_channel, body.payment_reference)
    grant.rights_confirmed = body.rights_confirmed
    user.is_member = True
    user.member_type = "annual"
    user.member_expire_at = grant.membership_expires_at
    user.annual_membership_cycle_id = cycle_id
    user.membership_store_id = _staff_store_id(staff)
    _audit(db, staff, "enroll_annual_membership", "user", str(user.id), {
        "cycle_id": cycle_id, "payment_channel": body.payment_channel,
        "payment_reference": grant.payment_reference, "rights_confirmed": True,
    })
    db.commit()
    return _membership_cycle_view(user, grant)


@router.post("/users/{user_id}/membership/renew")
def renew_annual_membership(
    user_id: int,
    body: MembershipPaymentIn,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    user = _locked_store_user(db, user_id, staff)
    now = datetime.now(UTC)
    if not user.is_member or not user.annual_membership_cycle_id or not user.member_expire_at:
        raise HTTPException(status_code=409, detail="当前没有可续费的年度会员")
    previous_expiry = _utc_time(user.member_expire_at)
    if previous_expiry - now > timedelta(days=90):
        raise HTTPException(status_code=409, detail="仅可在到期前90天内续费")
    cycle_id = f"annual-{user.id}-{uuid.uuid4().hex[:16]}"
    grant = _ensure_annual_cycle_grant(db, user, cycle_id, previous_expiry)
    grant.membership_expires_at = _next_annual_expiry(previous_expiry)
    grant.store_id = _staff_store_id(staff)
    grant.cycle_state = "scheduled"
    grant.payment_channel = body.payment_channel
    grant.payment_reference = _payment_reference_for_storage(body.payment_channel, body.payment_reference)
    grant.rights_confirmed = body.rights_confirmed
    # 会员资格延展至新到期时间，但当前周期仍是正在生效的旧周期。
    # 新周期在固定起点到达前保持 scheduled，不能提前核销或误伤旧周期。
    user.member_expire_at = grant.membership_expires_at
    _audit(db, staff, "renew_annual_membership", "user", str(user.id), {
        "previous_expire_at": previous_expiry.isoformat(), "cycle_id": cycle_id,
        "payment_channel": body.payment_channel, "payment_reference": grant.payment_reference,
    })
    db.commit()
    return _membership_cycle_view(user, grant)


@router.post("/users/{user_id}/membership/cancel")
def cancel_annual_membership(
    user_id: int,
    body: MembershipCancellationIn,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    user = _locked_store_user(db, user_id, staff)
    grant = _locked_membership_cycle(db, user.id, body.cycle_id)
    if grant is None or grant.store_id not in {None, _staff_store_id(staff)}:
        raise HTTPException(status_code=404, detail="会员周期不存在")
    if grant.cycle_state == "cancelled":
        return _membership_cycle_view(user, grant)
    was_active = grant.cycle_state == "active"
    grant.cycle_state = "cancelled"
    grant.cancelled_at = datetime.now(UTC)
    grant.cancellation_reason = body.reason.strip()
    grant.refund_disposition = body.refund_disposition.strip()
    if grant.status == "available":
        grant.status = "voided"
    if was_active:
        user.is_member = False
        user.member_type = None
    _audit(db, staff, "cancel_annual_membership", "user", str(user.id), {
        "cycle_id": grant.membership_cycle_id, "reason": grant.cancellation_reason,
        "refund_disposition": grant.refund_disposition, "benefit_status": grant.status,
    })
    db.commit()
    return _membership_cycle_view(user, grant)


@router.post("/users/{user_id}/membership/recover")
def recover_annual_membership(
    user_id: int,
    body: MembershipRecoveryIn,
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> dict:
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    user = _locked_store_user(db, user_id, staff)
    grant = _locked_membership_cycle(db, user.id, body.cycle_id)
    if grant is None or grant.store_id not in {None, _staff_store_id(staff)}:
        raise HTTPException(status_code=404, detail="会员周期不存在")
    if grant.recovery_idempotency_key not in {None, body.idempotency_key}:
        raise HTTPException(status_code=409, detail="该周期已由其他异常恢复请求处理")
    if grant.cycle_state != "cancelled" and grant.recovery_idempotency_key is None:
        raise HTTPException(status_code=409, detail="仅已取消周期可异常恢复")
    now = datetime.now(UTC)
    grant.recovery_idempotency_key = body.idempotency_key
    grant.cycle_state = "active" if _utc_time(grant.membership_started_at) <= now else "scheduled"
    if grant.status == "voided":
        grant.status = "available"
    if grant.cycle_state == "active" and grant.membership_expires_at and _utc_time(grant.membership_expires_at) > now:
        user.is_member = True
        user.member_type = "annual"
        previous_expiry = _utc_time(user.member_expire_at) if user.member_expire_at else None
        user.member_expire_at = max(_utc_time(grant.membership_expires_at), previous_expiry) if previous_expiry else grant.membership_expires_at
        user.annual_membership_cycle_id = grant.membership_cycle_id
        user.membership_store_id = _staff_store_id(staff)
    _audit(db, staff, "recover_annual_membership", "user", str(user.id), {
        "cycle_id": grant.membership_cycle_id, "reason": body.reason.strip(),
        "idempotency_key": body.idempotency_key, "benefit_status": grant.status,
    })
    db.commit()
    return _membership_cycle_view(user, grant)


@router.patch("/users/{user_id}/membership")
def set_user_membership(user_id: int, body: MembershipUpdateIn, db: Session = Depends(get_db),
                        authorization: str | None = Header(None)):
    """仅接受带稳定周期和 aware 有效期的年度权益卡开通，或显式取消。"""
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    user = _locked_store_user(db, user_id, staff)
    previous = user.is_member
    previous_member_type = user.member_type
    grant: MembershipBenefitGrant | None = None

    if body.is_member is False:
        user.is_member = False
        user.member_type = None
        # 保留 cycle/expiry 作为审计与同周期重开幂等依据，不能由取消制造新权益。
    else:
        assert body.cycle_id is not None
        assert body.member_started_at is not None
        assert body.member_expire_at is not None
        same_cycle = user.annual_membership_cycle_id == body.cycle_id
        if same_cycle:
            grant = _grant_for_cycle(db, user.id, body.cycle_id)
            if (
                grant is None
                or not _same_instant(grant.membership_started_at, body.member_started_at)
                or not _same_instant(user.member_expire_at, body.member_expire_at)
                or user.member_type not in {None, "annual"}
            ):
                raise HTTPException(status_code=409, detail="同一会员周期不能变更起止时间或会员类型")
        elif user.annual_membership_cycle_id is not None and user.member_expire_at is not None:
            if _utc_time(body.member_started_at) < _utc_time(user.member_expire_at):
                raise HTTPException(status_code=409, detail="续办周期开始时间不得早于上一周期到期时间")
        if grant is None:
            grant = _ensure_annual_cycle_grant(
                db,
                user,
                body.cycle_id,
                body.member_started_at,
            )
        user.is_member = True
        user.member_type = "annual"
        user.member_expire_at = body.member_expire_at
        user.annual_membership_cycle_id = body.cycle_id
        user.membership_store_id = _staff_store_id(staff)

    # 会员身份变化后，重算该顾客未完结选单的计价快照（draft/submitted）。
    from app.api.selections import refresh_session_pricing
    open_sessions = db.scalars(select(SelectionSession).where(
        SelectionSession.customer_id == user_id,
        SelectionSession.status.in_(["draft", "submitted"]),
    ))
    for session in open_sessions:
        refresh_session_pricing(db, session)
    _audit(db, staff, "set_membership", "user", str(user_id), {
        "is_member": user.is_member,
        "previous": previous,
        "previous_member_type": previous_member_type,
        "member_type": user.member_type,
        "membership_cycle_id": user.annual_membership_cycle_id,
        "membership_store_id": user.membership_store_id,
        "member_expire_at": user.member_expire_at.isoformat() if user.member_expire_at else None,
        "grant_id": grant.id if grant else None,
    })
    db.commit()
    return {
        "ok": True,
        "is_member": user.is_member,
        "member_type": user.member_type,
        "membership_cycle_id": user.annual_membership_cycle_id,
        "membership_store_id": user.membership_store_id,
        "member_expire_at": user.member_expire_at.isoformat() if user.member_expire_at else None,
        "grant_id": grant.id if grant else None,
    }


@router.post("/users/{user_id}/tags")
def add_user_tag(user_id: int, body: dict, db: Session = Depends(get_db),
                 authorization: str | None = Header(None)):
    """手动打标：body = {"tag_id": 3}"""
    s = _current_staff(authorization, db)
    _require_admin(s)
    _require_store_user(db, user_id, s)
    tag_id = body.get("tag_id")
    if not db.scalar(select(CustomerTag.id).where(
        CustomerTag.id == tag_id,
        CustomerTag.store_id == _staff_store_id(s),
    )):
        raise HTTPException(404, "标签不存在")
    exist = db.scalar(select(CustomerTagRelation).where(
        CustomerTagRelation.user_id == user_id, CustomerTagRelation.tag_id == tag_id
    ))
    if exist:
        return {"ok": True, "msg": "已有此标签"}
    db.add(CustomerTagRelation(user_id=user_id, tag_id=tag_id, source="manual"))
    _audit(db, s, "add_tag", "user", str(user_id), {"tag_id": tag_id})
    db.commit()
    return {"ok": True}


@router.delete("/users/{user_id}/tags/{tag_id}")
def remove_user_tag(user_id: int, tag_id: int, db: Session = Depends(get_db),
                    authorization: str | None = Header(None)):
    s = _current_staff(authorization, db)
    _require_admin(s)
    _require_store_user(db, user_id, s)
    rel = db.scalar(select(CustomerTagRelation).where(
        CustomerTagRelation.user_id == user_id, CustomerTagRelation.tag_id == tag_id
    ))
    if rel:
        db.delete(rel)
        _audit(db, s, "remove_tag", "user", str(user_id), {"tag_id": tag_id})
        db.commit()
    return {"ok": True}


# ──────────────────────────────────────────────────────
# 7. 用户分群管理
# ──────────────────────────────────────────────────────

@router.get("/segments")
def list_segments(db: Session = Depends(get_db),
                  authorization: str | None = Header(None)) -> list:
    staff = _current_staff(authorization, db)
    store_id = _staff_store_id(staff)
    segs = db.execute(select(CustomerSegment).where(
        CustomerSegment.store_id == store_id,
    ).order_by(CustomerSegment.id)).scalars().all()
    return [{
        "id": sg.id, "name": sg.name, "description": sg.description,
        "conditions": sg.conditions, "user_count": sg.user_count,
        "status": sg.status,
    } for sg in segs]


class SegmentIn(BaseModel):
    name: str
    description: str = ""
    conditions: dict = {}


@router.post("/segments")
def create_segment(body: SegmentIn, db: Session = Depends(get_db),
                   authorization: str | None = Header(None)):
    s = _current_staff(authorization, db)
    _require_admin(s)
    sg = CustomerSegment(store_id=_staff_store_id(s), **body.model_dump())
    db.add(sg)
    _audit(db, s, "create_segment", "segment", body.name)
    db.commit()
    return {"id": sg.id}


@router.post("/segments/{seg_id}")
def update_segment(seg_id: int, body: dict, db: Session = Depends(get_db),
                   authorization: str | None = Header(None)):
    s = _current_staff(authorization, db)
    _require_admin(s)
    sg = db.scalar(select(CustomerSegment).where(
        CustomerSegment.id == seg_id,
        CustomerSegment.store_id == _staff_store_id(s),
    ))
    if not sg:
        raise HTTPException(404)
    for k, v in body.items():
        if hasattr(sg, k) and k != "id":
            setattr(sg, k, v)
    db.commit()
    return {"ok": True}


@router.post("/segments/{seg_id}/recount")
def recount_segment(seg_id: int, db: Session = Depends(get_db),
                    authorization: str | None = Header(None)):
    """重新计算分群人数（实时查询）"""
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    store_id = _staff_store_id(staff)
    sg = db.scalar(select(CustomerSegment).where(
        CustomerSegment.id == seg_id,
        CustomerSegment.store_id == _staff_store_id(staff),
    ))
    if not sg:
        raise HTTPException(404)
    # 使用 list_users 同样的逻辑粗略计算
    q = select(User).where(User.id.in_(_store_user_ids(store_id)))
    conds = sg.conditions
    if conds.get("tags"):
        tag_ids_sub = select(CustomerTag.id).where(
            CustomerTag.store_id == store_id,
            CustomerTag.name.in_(conds["tags"]),
        )
        tagged = tagged_user_ids(store_id, tag_ids_sub)
        q = q.where(User.id.in_(tagged))
    if conds.get("is_member"):
        q = q.where(User.is_member == True)
    count = db.scalar(select(sa_func.count()).select_from(q.subquery()))
    sg.user_count = count or 0
    db.commit()
    return {"user_count": sg.user_count}


# ──────────────────────────────────────────────────────
# 8. 自动化规则管理
# ──────────────────────────────────────────────────────

@router.get("/automations")
def list_automations(
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> list:
    staff = _current_staff(authorization, db)
    action_store_id = _resolve_target_store_id(db, staff, store_id)
    rules = db.execute(select(AutomationRule).where(
        AutomationRule.store_id == action_store_id,
    ).order_by(AutomationRule.id)).scalars().all()
    return [{
        "id": r.id, "name": r.name, "description": r.description,
        "trigger_event": r.trigger_event, "conditions": r.conditions,
        "actions": r.actions, "is_enabled": r.is_enabled,
        "cooldown_days": r.cooldown_days,
        "trigger_count": r.trigger_count,
        "last_triggered_at": r.last_triggered_at.isoformat() if r.last_triggered_at else None,
    } for r in rules]


class AutomationIn(BaseModel):
    name: str
    description: str = ""
    trigger_event: str
    conditions: dict | None = None
    actions: list = []
    is_enabled: bool = True
    cooldown_days: int = 0


TRIGGER_EVENTS = [
    {"value": "new_user", "label": "新用户注册"},
    {"value": "first_order", "label": "首单完成"},
    {"value": "order_completed", "label": "服务完成"},
    {"value": "no_visit_30d", "label": "30 天未访问"},
    {"value": "member_expiring", "label": "会员即将到期"},
    {"value": "high_spender", "label": "高客单价（单笔 > 200）"},
]


@router.get("/automations/trigger-events")
def list_trigger_events(
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _current_staff(authorization, db)
    _resolve_target_store_id(db, staff, store_id)
    return TRIGGER_EVENTS


@router.post("/automations")
def create_automation(
    body: AutomationIn,
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    s = _current_staff(authorization, db)
    _require_admin(s)
    action_store_id = _resolve_target_store_id(db, s, store_id)
    r = AutomationRule(store_id=action_store_id, **body.model_dump())
    db.add(r)
    _audit(db, s, "create_automation", "automation", body.name, store_id=action_store_id)
    db.commit()
    return {"id": r.id}


@router.post("/automations/{rule_id}")
def update_automation(
    rule_id: int,
    body: dict,
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    s = _current_staff(authorization, db)
    _require_admin(s)
    action_store_id = _resolve_target_store_id(db, s, store_id)
    r = db.scalar(select(AutomationRule).where(
        AutomationRule.id == rule_id,
        AutomationRule.store_id == action_store_id,
    ))
    if not r:
        raise HTTPException(404)
    for k, v in body.items():
        if hasattr(r, k) and k != "id":
            setattr(r, k, v)
    db.commit()
    return {"ok": True}


@router.delete("/automations/{rule_id}")
def delete_automation(
    rule_id: int,
    store_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    s = _current_staff(authorization, db)
    _require_admin(s)
    action_store_id = _resolve_target_store_id(db, s, store_id)
    r = db.scalar(select(AutomationRule).where(
        AutomationRule.id == rule_id,
        AutomationRule.store_id == action_store_id,
    ))
    if not r:
        raise HTTPException(404)
    db.delete(r)
    db.commit()
    return {"ok": True}


@router.get("/automations/{rule_id}/logs")
def list_automation_logs(
    rule_id: int,
    store_id: int | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    action_store_id = _resolve_target_store_id(db, staff, store_id)
    rule = db.scalar(select(AutomationRule).where(
        AutomationRule.id == rule_id,
        AutomationRule.store_id == action_store_id,
    ))
    if not rule:
        raise HTTPException(404)
    total = db.scalar(
        select(sa_func.count()).select_from(AutomationLog).where(AutomationLog.rule_id == rule_id)
    ) or 0
    logs = list(db.scalars(
        select(AutomationLog)
        .where(AutomationLog.rule_id == rule_id)
        .order_by(AutomationLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ))
    user_ids = {log.user_id for log in logs if log.user_id}
    users = {user.id: user for user in db.scalars(select(User).where(User.id.in_(user_ids)))} if user_ids else {}
    return {
        "items": [{
            "id": log.id,
            "user_id": log.user_id,
            "customer": _customer_display_name(users[log.user_id]) if log.user_id in users else None,
            "phone_masked": _masked_phone(users[log.user_id].phone) if log.user_id in users else None,
            "action_type": log.action_type,
            "action_detail": log.action_detail,
            "success": log.success,
            "error_message": log.error_message,
            "created_at": log.created_at.isoformat() if log.created_at else None,
        } for log in logs],
        "total": total,
        "page": page,
        "page_size": page_size,
    }



# ──────────────────────────────────────────────────────
# 8.5 房间分配（技师+项目绑定）
# ──────────────────────────────────────────────────────

@router.get("/assignments")
def list_assignments(
    room_id: int | None = Query(None),
    technician_id: int | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
) -> list:
    """查询房间-技师绑定关系"""
    _reject_physical_resource_api()
    staff = _current_staff(authorization, db)
    store_id = _staff_store_id(staff)
    own_room_ids = select(Room.id).where(Room.store_id == store_id)
    own_technician_ids = select(Technician.id).where(Technician.store_id == store_id)
    q = select(RoomAssignment).where(
        RoomAssignment.room_id.in_(own_room_ids),
        RoomAssignment.technician_id.in_(own_technician_ids),
    )
    if room_id:
        q = q.where(RoomAssignment.room_id == room_id)
    if technician_id:
        q = q.where(RoomAssignment.technician_id == technician_id)
    q = q.where(RoomAssignment.is_active == True)
    q = q.order_by(RoomAssignment.id)
    assigns = db.execute(q).scalars().all()
    result = []
    for a in assigns:
        room = db.get(Room, a.room_id)
        tech = db.get(Technician, a.technician_id)
        if not room or not tech:
            continue
        # 获取项目名称和提成
        project_details = []
        for pid in (a.project_ids or []):
            proj = db.get(Project, pid)
            if proj and proj.store_id == store_id:
                comm = a.commission_overrides.get(str(pid), proj.commission_cents) if hasattr(proj, 'commission_cents') else 0
                project_details.append({
                    "id": proj.id, "name": proj.name, "code": proj.code,
                    "commission_cents": comm,
                    "duration_min": proj.duration_min
                })
        result.append({
            "id": a.id, "room_id": a.room_id, "room_name": room.name,
            "technician_id": a.technician_id, "technician_name": tech.name,
            "technician_level": tech.level,
            "project_ids": a.project_ids,
            "project_details": project_details,
            "commission_overrides": a.commission_overrides,
            "is_active": a.is_active,
            "note": a.note,
        })
    return result



# ============================================================
# 8.8 房间操作（开房/服务/结账/打扫/休息/维修）
# ============================================================

VALID_ROOM_STATUSES = [
    "available", "occupied", "in_service", "cleaning", "resting",
    "reserved", "maintenance", "overtime_rest", "inspection",
    "pending_checkout", "off_duty", "booked"
]

VALID_TRANSITIONS = {
    "available": ["occupied", "reserved", "maintenance", "resting"],
    "occupied": ["in_service", "cleaning", "available"],
    "in_service": ["pending_checkout", "inspection"],
    "pending_checkout": ["cleaning", "available"],
    "cleaning": ["available", "inspection"],
    "resting": ["available"],
    "reserved": ["occupied", "available"],
    "maintenance": ["available"],
    "overtime_rest": ["available"],
    "inspection": ["available", "cleaning", "maintenance"],
    "off_duty": ["available"],
    "booked": ["occupied", "available"],
}


class RoomOperateIn(BaseModel):
    action: str  # 目标状态: occupied/in_service/pending_checkout/cleaning/resting/maintenance/available/reserved
    technician_id: int | None = None
    note: str = ""


@router.get("/rooms/stats")
def room_stats(db: Session = Depends(get_db), authorization: str | None = Header(None)):
    """房间统计：各状态数量 + 待结账汇总"""
    staff = _current_staff(authorization, db)
    store_id = _staff_store_id(staff)
    from app.models.operations import Room
    from sqlalchemy import func
    rows = db.execute(
        select(Room.status, Room.operational_status, func.count(Room.id))
        .where(Room.store_id == store_id, Room.is_service_position.is_(True))
        .group_by(Room.status, Room.operational_status)
    ).all()
    stats = {status: 0 for status in VALID_ROOM_STATUSES}
    stats["inactive"] = 0
    stats["total"] = 0
    for status, operational_status, cnt in rows:
        if operational_status == "inactive":
            stats["inactive"] += cnt
        elif status in stats:
            stats[status] = cnt
        stats["total"] += cnt
    # 待结账金额（从 orders 表）
    from app.models import Order
    pending = db.scalar(
        select(func.coalesce(func.sum(Order.pay_amount_cents), 0))
        .where(Order.status == "pending_checkout", Order.store_id == store_id)
    ) or 0
    pending_count = db.scalar(
        select(func.count(Order.id))
        .where(Order.status == "pending_checkout", Order.store_id == store_id)
    ) or 0
    stats["pending_amount_cents"] = pending
    stats["pending_count"] = pending_count
    return stats


@router.post("/rooms/{room_id}/operate")
def operate_room(room_id: int, body: RoomOperateIn,
                 db: Session = Depends(get_db),
                 authorization: str | None = Header(None)):
    """房间状态操作"""
    _reject_physical_resource_api()
    s = _current_staff(authorization, db)
    _require_admin(s)
    from app.models.operations import Room
    room = _require_owned(db.get(Room, room_id), s, "房间不存在")
    if room.is_space_container or not room.is_service_position:
        raise HTTPException(400, "房间是空间容器，请操作房间内的具体床位")
    active_occupancy = db.scalar(select(PositionOccupancy).where(
        PositionOccupancy.active_room_id == room.id,
    ))
    if active_occupancy:
        raise HTTPException(409, "当前服务位已有活动占用，请在服务位看板完成现场操作")
    target = body.action
    if target not in VALID_TRANSITIONS.get(room.status, []):
        raise HTTPException(400, f"当前状态 {room.status} 不能直接变为 {target}")
    old_status = room.status
    room.status = target
    if target == "occupied" and body.technician_id:
        from app.models.operations import Technician
        tech = db.get(Technician, body.technician_id)
        if tech and tech.store_id == room.store_id:
            room.current_tech = tech.name
            room.used_count = 1
        else:
            raise HTTPException(404, "技师不存在")
    if target == "in_service":
        room.used_count = max(room.used_count or 0, 1)
    if target in ("available", "cleaning"):
        room.used_count = 0
        room.current_tech = ""
    if body.note:
        room.note = body.note
    _audit(db, s, "room_operate", "room", str(room_id), {
        "from_status": old_status,
        "to_status": target,
        "technician_id": body.technician_id,
    })
    db.commit()
    return {"id": room.id, "code": room.code, "status": room.status, "old_status": old_status}


@router.get("/rooms/pending-checkout")
def pending_checkout_orders(db: Session = Depends(get_db),
                            authorization: str | None = Header(None)):
    """待结账订单列表"""
    staff = _current_staff(authorization, db)
    store_id = _staff_store_id(staff)
    from app.models import Order
    orders = db.execute(
        select(Order).where(
            Order.status == "pending_checkout",
            Order.store_id == store_id,
        )
        .order_by(Order.created_at.desc()).limit(20)
    ).scalars().all()
    return [{
        "id": o.id,
        "order_no": o.order_no,
        "items": o.items,
        "pay_amount_cents": o.pay_amount_cents,
        "created_at": o.created_at.isoformat() if o.created_at else "",
    } for o in orders]


class AssignmentIn(BaseModel):
    room_id: int
    technician_id: int
    project_ids: list = []
    commission_overrides: dict = {}
    note: str = ""


@router.post("/assignments")
def create_assignment(body: AssignmentIn, db: Session = Depends(get_db),
                      authorization: str | None = Header(None)):
    """为房间绑定技师和项目"""
    _reject_physical_resource_api()
    s = _current_staff(authorization, db)
    _require_admin(s)
    _staff_store_id(s)
    room = _require_owned(db.get(Room, body.room_id), s, "房间不存在")
    tech = _require_owned(db.get(Technician, body.technician_id), s, "技师不存在")
    if room.store_id != tech.store_id:
        raise HTTPException(400, "房间与技师不属于同一门店")
    for project_id in body.project_ids:
        _require_owned(db.get(Project, project_id), s, "项目不存在")
    # 检查是否已有相同绑定
    exist = db.scalar(select(RoomAssignment).where(
        RoomAssignment.room_id == body.room_id,
        RoomAssignment.technician_id == body.technician_id,
        RoomAssignment.is_active == True,
    ))
    if exist:
        # 更新现有绑定
        exist.project_ids = body.project_ids
        exist.commission_overrides = body.commission_overrides
        exist.note = body.note
        _audit(db, s, "update_assignment", "assignment", str(exist.id))
        db.commit()
        return {"id": exist.id, "updated": True}
    a = RoomAssignment(**body.model_dump())
    db.add(a)
    _audit(db, s, "create_assignment", "assignment", f"room_{body.room_id}_tech_{body.technician_id}")
    db.commit()
    return {"id": a.id}


@router.delete("/assignments/{assign_id}")
def delete_assignment(assign_id: int, db: Session = Depends(get_db),
                      authorization: str | None = Header(None)):
    """移除房间绑定（软删除）"""
    _reject_physical_resource_api()
    s = _current_staff(authorization, db)
    _require_admin(s)
    a = db.get(RoomAssignment, assign_id)
    if not a:
        raise HTTPException(404, "绑定不存在")
    _require_owned(db.get(Room, a.room_id), s, "绑定不存在")
    a.is_active = False
    _audit(db, s, "delete_assignment", "assignment", str(assign_id))
    db.commit()
    return {"ok": True}


@router.get("/assignments/room/{room_id}")
def get_room_detail(room_id: int, db: Session = Depends(get_db),
                    authorization: str | None = Header(None)):
    """获取房间详情：含绑定的技师和项目"""
    _reject_physical_resource_api()
    staff = _current_staff(authorization, db)
    room = _require_owned(db.get(Room, room_id), staff, "房间不存在")
    assigns = db.execute(
        select(RoomAssignment).where(
            RoomAssignment.room_id == room_id,
            RoomAssignment.is_active == True,
        )
    ).scalars().all()
    technicians = []
    for a in assigns:
        tech = db.get(Technician, a.technician_id)
        if tech:
            proj_details = []
            for pid in (a.project_ids or []):
                proj = db.get(Project, pid)
                if proj and proj.store_id == room.store_id:
                    comm = a.commission_overrides.get(str(pid), proj.commission_cents if hasattr(proj, 'commission_cents') else 0)
                    proj_details.append({
                        "id": proj.id, "name": proj.name, "code": proj.code,
                        "commission_cents": comm,
                    })
            technicians.append({
                "id": tech.id, "name": tech.name, "level": tech.level,
                "projects": proj_details,
                "commission_rules": tech.commission_rules,
                "default_commission_rate": tech.default_commission_rate,
                "assignment_id": a.id,
            })
    return {
        "id": room.id, "name": room.name, "code": room.code,
        "room_type": room.room_type, "status": room.status,
        "technicians": technicians,
    }


# ──────────────────────────────────────────────────────
# 9. 仪表盘（聚合概览）
# ──────────────────────────────────────────────────────

@router.get("/dashboard")
def admin_dashboard(db: Session = Depends(get_db),
                    authorization: str | None = Header(None)):
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    store_id = _staff_store_id(staff)
    store_user_ids = select(Order.user_id).where(Order.store_id == store_id).distinct()
    total_users = db.scalar(select(sa_func.count()).select_from(User).where(User.id.in_(store_user_ids)))
    total_members = db.scalar(select(sa_func.count()).select_from(User).where(
        User.id.in_(store_user_ids), User.is_member == True,
    ))
    total_orders = db.scalar(select(sa_func.count()).select_from(Order).where(Order.store_id == store_id))
    total_rooms = db.scalar(select(sa_func.count()).select_from(Room).where(Room.store_id == store_id))
    total_techs = db.scalar(select(sa_func.count()).select_from(Technician).where(Technician.store_id == store_id))
    total_tags = db.scalar(select(sa_func.count()).select_from(CustomerTag))
    total_segments = db.scalar(select(sa_func.count()).select_from(CustomerSegment))
    total_automations = db.scalar(select(sa_func.count()).select_from(AutomationRule))
    return {
        "total_users": total_users, "total_members": total_members,
        "total_orders": total_orders, "total_rooms": total_rooms,
        "total_techs": total_techs, "total_tags": total_tags,
        "total_segments": total_segments, "total_automations": total_automations,
    }
