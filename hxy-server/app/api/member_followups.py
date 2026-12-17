"""Manager and technician views of the same service follow-up."""

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from jose import jwt
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.admin import _current_staff
from app.core.config import settings
from app.db.session import get_db
from app.models import AuditLog, Staff, User
from app.models.member_followup import MemberFollowupDelivery as Delivery, MemberFollowupEvent as Event, MemberFollowupTask as Task
from app.models.technician_service_feedback import TechnicianServiceGrant as Grant
from app.schemas.member_followup import MemberFollowupAssign, MemberFollowupCreate, MemberFollowupDraft, MemberFollowupHandoff, MemberFollowupResult
from app.services import member_followups as follow
from app.services.member_followup_dispatch import current_binding
from app.services import member_followup_draft
from app.services.technician_service_feedback import authorized_followup


def actor_for(role):
    def actor(authorization: str | None = Header(None), db: Session = Depends(get_db)):
        current = _current_staff(authorization, db)
        if not current.store_id or current.role != role:
            follow.fail(403, "FOLLOWUP_ROLE_REQUIRED", "当前身份不能进入这个回访工作台")
        follow.require_store(current.store_id)
        staff = follow.staff_for_store(db, current.id, current.store_id, role=role)
        if not staff:
            follow.fail(403, "FOLLOWUP_STORE_REQUIRED", "请核对本店在岗身份后重新进入")
        claims = jwt.decode(authorization[7:], settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        wecom = claims.get("auth_method") == "wecom"
        return follow.Actor(staff.id, staff.store_id, role, staff.technician_id, staff.credentials_version,
                            claims.get("external_identity_id") if wecom else None,
                            claims.get("binding_version") if wecom else None)
    return actor


def restrict_request(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store, private"
    allowed = {"keyword"} if request.url.path.endswith("/options") else set()
    if request.method == "GET" and request.url.path.endswith("/member-followups"):
        allowed = {"due_only", "offset"}
    if request.method == "GET" and "/manager/member-followups" in request.url.path:
        suffix = request.url.path.partition("/manager/member-followups")[2].strip("/")
        if not suffix or "/" not in suffix and suffix not in ("options", "assignees"):
            allowed = allowed | {"read_only"}
    if set(request.query_params) - allowed:
        follow.fail(422, "FOLLOWUP_SCOPE_OVERRIDE", "回访范围由当前登录身份确定")


manager_router = APIRouter(prefix="/admin/v2/manager/member-followups", tags=["member-followups-manager"],
                           dependencies=[Depends(restrict_request)])
technician_router = APIRouter(prefix="/technician/member-followups", tags=["member-followups-technician"],
                              dependencies=[Depends(restrict_request)])
manager = actor_for("manager")
technician = actor_for("technician")


def _audit_read(db: Session, staff, action: str, entity_type: str, entity_id: str | int, detail: dict | None = None):
    db.add(AuditLog(
        actor_type="staff", actor_id=str(staff.id), actor_role=staff.role, store_id=staff.store_id,
        scope_type="store", scope_id=staff.store_id, action=action, entity_type=entity_type,
        entity_id=str(entity_id), detail=detail or {},
    ))
    db.commit()


def option_for(grant, user):
    return {"id": grant.id, "label": follow.member_label(user), "channel": grant.followup_channel,
            "confirmed_at": follow.utc(grant.customer_confirmed_at), "expires_at": follow.utc(grant.followup_expires_at)}


def grant_entry(db, staff, grant_id):
    query = select(Grant.customer_id).where(Grant.id == grant_id, Grant.store_id == staff.store_id)
    if staff.role == "technician":
        query = query.where(Grant.staff_id == staff.id, Grant.technician_id == staff.technician_id)
    customer_id = db.scalar(query)
    if not customer_id:
        follow.missing()
    follow.lock_authority(db, customer_id, grant_id)
    follow.check_actor(db, staff, lock=True)
    grant = authorized_followup(db, grant_id=grant_id, store_id=staff.store_id, customer_id=customer_id)
    if not grant or follow.dnd(db, staff.store_id, customer_id):
        follow.fail(409, "FOLLOWUP_CONSENT_REQUIRED", "顾客当前未授权本店就这次服务联系")
    existing = db.scalar(select(Task).where(Task.store_id == staff.store_id, Task.grant_id == grant_id).with_for_update())
    if existing:
        current = follow.reconcile(db, existing)
        db.commit()
        if not current:
            follow.fail(410, "FOLLOWUP_AUTHORITY_ENDED", "本次联系授权已结束")
        if staff.role == "manager" or existing.owner_staff_id == staff.id:
            return {"state": "existing", "task_id": existing.id}
        return {"state": "assigned"}
    return {"state": "available", "grant": option_for(grant, db.get(User, customer_id))}


def store_options(db, staff, keyword):
    now = follow.now()
    used = select(Task.id).where(Task.store_id == Grant.store_id, Task.grant_id == Grant.id).exists()
    stopped = select(Event.id).where(Event.store_id == Grant.store_id, Event.customer_id == Grant.customer_id,
                                     Event.kind == "do_not_contact").exists()
    query = (select(Grant, User).join(User, User.id == Grant.customer_id)
             .where(Grant.store_id == staff.store_id, Grant.status == "authorized", Grant.revoked_at.is_(None),
                    Grant.customer_confirmed_at.is_not(None), Grant.followup_expires_at > now,
                    Grant.followup_channel.in_(("phone", "in_person")), ~used, ~stopped))
    if staff.role == "technician":
        query = query.where(Grant.staff_id == staff.id, Grant.technician_id == staff.technician_id)
    keyword = keyword.strip()
    if keyword:
        condition = User.nickname.contains(keyword, autoescape=True)
        if len(keyword) == 11 and keyword.isascii() and keyword.isdecimal():
            condition = or_(condition, User.phone == keyword)
        query = query.where(condition)
    grants = []
    for grant, user in db.execute(query.order_by(Grant.customer_confirmed_at.desc(), Grant.id.desc())):
        if authorized_followup(db, grant_id=grant.id, store_id=staff.store_id, customer_id=user.id):
            grants.append(option_for(grant, user))
            if len(grants) == 30:
                break
    return {"grants": grants, "staff": []}


def store_assignees(db, staff):
    employees = []
    if staff.role == "manager":
        ids = db.scalars(select(Staff.id).where(Staff.store_id == staff.store_id,
                         Staff.role.in_(("manager", "technician")), Staff.status == "active").order_by(Staff.id))
        for staff_id in ids:
            owner = follow.staff_for_store(db, staff_id, staff.store_id)
            if owner:
                employees.append({"id": owner.id, "label": owner.name, "role": owner.role})
    return {"grants": [], "staff": employees}


def list_tasks(db, staff, due_only, offset, read_only=False):
    query = select(Task.id).where(Task.store_id == staff.store_id)
    if staff.role == "technician":
        query = query.where(Task.owner_role == "technician", Task.owner_staff_id == staff.id)
    if due_only:
        query = query.where(Task.status.in_(follow.OPEN), Task.due_at <= follow.now())
    query = query.order_by(Task.status.in_(follow.OPEN).desc(), Task.due_at.asc().nulls_last(),
                           Task.created_at.desc(), Task.id)
    ids = list(db.scalars(query)) if due_only else list(db.scalars(query.offset(offset).limit(41)))
    items = []
    if read_only:
        follow.check_actor(db, staff)
    for task_id in ids if due_only else ids[:40]:
        if read_only:
            task = db.scalar(select(Task).where(Task.id == task_id, Task.store_id == staff.store_id))
            if task is not None:
                grant = follow.active_grant(db, task)
                if not due_only or grant:
                    items.append(follow.summary(db, task, grant, staff))
            if due_only and items:
                break
            continue
        task = follow.lock_task(db, task_id, staff.store_id)
        if not task:
            continue
        follow.check_actor(db, staff, lock=True)
        grant = follow.reconcile(db, task)
        if staff.role == "manager" or (task.owner_staff_id == staff.id and task.owner_role == "technician"):
            if not due_only or (grant and task.status in follow.OPEN and task.due_at and follow.utc(task.due_at) <= follow.now()):
                items.append(follow.summary(db, task, grant, staff))
        db.commit()
        if due_only and items:
            break
    return {"items": items, "next_offset": offset + 40 if not due_only and len(ids) > 40 else None}


def open_task(db, staff, task_id, read_only=False):
    if read_only:
        follow.check_actor(db, staff)
        task = db.scalar(select(Task).where(Task.id == task_id, Task.store_id == staff.store_id))
        if task is None:
            follow.missing()
        grant = follow.active_grant(db, task)
        if not grant or task.status == "stopped":
            follow.fail(410, "FOLLOWUP_AUTHORITY_ENDED", "本次联系授权已结束")
        return follow.detail(db, task, grant, staff)
    task = follow.lock_task(db, task_id, staff.store_id)
    if not task:
        follow.missing()
    follow.check_actor(db, staff, lock=True)
    grant = follow.reconcile(db, task)
    if staff.role != "manager" and (task.owner_role != "technician" or task.owner_staff_id != staff.id):
        db.commit()
        follow.missing()
    if not grant:
        db.commit()
        follow.fail(410, "FOLLOWUP_AUTHORITY_ENDED", "本次联系授权已结束")
    item = follow.detail(db, task, grant, staff)
    db.commit()
    return item


def open_notice(db, staff, delivery_id):
    notice = db.get(Delivery, delivery_id)
    if (not notice or staff.binding_id is None or notice.staff_id != staff.id
            or notice.binding_id != staff.binding_id
            or notice.binding_version != staff.binding_version):
        follow.missing()
    task = follow.lock_task(db, notice.task_id, staff.store_id)
    if not task:
        follow.missing()
    follow.check_actor(db, staff, lock=True)
    grant = follow.reconcile(db, task)
    notice = follow.fresh(db, Delivery, delivery_id, lock=True)
    identity = current_binding(db, task) if grant and task.owner_staff_id == staff.id else None
    if (not identity or identity.id != notice.binding_id or identity.binding_version != notice.binding_version
            or not grant or task.status not in follow.OPEN or notice.state not in ("accepted", "unknown", "claimed")
            or notice.task_version != task.version or task.owner_staff_id != staff.id or task.owner_role != staff.role):
        db.commit()
        follow.missing()
    item = follow.detail(db, task, grant, staff)
    if not notice.opened_at:
        notice.opened_at = follow.now()
    db.commit()
    return item


def mutate(db, staff, action, subject, body, header_key):
    key = follow.request_key(header_key)
    digest = follow.fingerprint(action, subject, body)
    try:
        if action == "create":
            result = follow.create(db, staff, staff.role, body, key, digest)
        else:
            result = follow.change(db, staff, staff.role, subject, action, body, key, digest)
        db.commit()
        return result
    except IntegrityError:
        db.rollback()
        receipt = follow.replay(db, staff, key, digest)
        if receipt:
            return receipt
        follow.fail(409, "FOLLOWUP_CHANGED", "另一次操作已更新回访，请刷新核对")


def add_common_routes(router, actor):
    @router.get("/grants/{grant_id}", name=f"{router.tags[0]}_grant_entry")
    def selected_grant(grant_id: int, staff=Depends(actor), db: Session = Depends(get_db)):
        result = grant_entry(db, staff, grant_id)
        _audit_read(db, staff, "followup_view_grant", "followup_grant", grant_id, {
            "state": result.get("state"), "has_grant": bool(result.get("grant")),
        })
        return result

    @router.post("/{task_id}/draft", name=f"{router.tags[0]}_draft")
    def draft(task_id: str, body: MemberFollowupDraft, staff=Depends(actor), db: Session = Depends(get_db)):
        return member_followup_draft.prepare(db, staff, task_id, body.version)

    @router.get("/options", name=f"{actor.__name__}_{router.tags[0]}_options")
    def options(keyword: str = Query("", max_length=64), staff=Depends(actor), db: Session = Depends(get_db)):
        result = store_options(db, staff, keyword)
        _audit_read(db, staff, "followup_view_options", "store", staff.store_id, {
            "result_count": len(result.get("grants") or []), "keyword_used": bool(keyword.strip()),
        })
        return result

    @router.get("", name=f"{router.tags[0]}_list")
    def tasks(read_only: bool = False, due_only: bool = False, offset: int = Query(0, ge=0), staff=Depends(actor), db: Session = Depends(get_db)):
        effective_read_only = read_only and staff.role == "manager"
        result = list_tasks(db, staff, due_only, offset, effective_read_only)
        _audit_read(db, staff, "followup_view_tasks", "store", staff.store_id, {
            "read_only": effective_read_only, "due_only": due_only, "offset": offset,
            "count": len(result.get("items") or []), "next_offset": result.get("next_offset"),
        })
        return result

    @router.post("", name=f"{router.tags[0]}_create")
    def create(body: MemberFollowupCreate, key: str | None = Header(None, alias="Idempotency-Key"),
               staff=Depends(actor), db: Session = Depends(get_db)):
        return mutate(db, staff, "create", body.grant_id, body, key)

    @router.get("/notices/{delivery_id}", name=f"{router.tags[0]}_notice")
    def notice(delivery_id: str, staff=Depends(actor), db: Session = Depends(get_db)):
        result = open_notice(db, staff, delivery_id)
        _audit_read(db, staff, "followup_view_notice", "followup_delivery", delivery_id, {
            "task_id": result.get("id"), "includes_contact": bool(result.get("contact")),
        })
        return result

    @router.get("/{task_id}", name=f"{router.tags[0]}_detail")
    def detail(task_id: str, read_only: bool = False, staff=Depends(actor), db: Session = Depends(get_db)):
        effective_read_only = read_only and staff.role == "manager"
        result = open_task(db, staff, task_id, effective_read_only)
        _audit_read(db, staff, "followup_view_detail", "followup_task", task_id, {
            "read_only": effective_read_only, "status": result.get("status"),
            "includes_contact": bool(result.get("contact")),
        })
        return result

    @router.post("/{task_id}/result", name=f"{router.tags[0]}_result")
    def result(task_id: str, body: MemberFollowupResult, key: str | None = Header(None, alias="Idempotency-Key"),
               staff=Depends(actor), db: Session = Depends(get_db)):
        return mutate(db, staff, "result", task_id, body, key)


@manager_router.get("/assignees")
def assignees(staff=Depends(manager), db: Session = Depends(get_db)):
    return store_assignees(db, staff)


add_common_routes(manager_router, manager)
add_common_routes(technician_router, technician)


@manager_router.post("/{task_id}/assign")
def assign(task_id: str, body: MemberFollowupAssign, key: str | None = Header(None, alias="Idempotency-Key"),
           staff=Depends(manager), db: Session = Depends(get_db)):
    return mutate(db, staff, "assign", task_id, body, key)


@technician_router.post("/{task_id}/handoff")
def handoff(task_id: str, body: MemberFollowupHandoff, key: str | None = Header(None, alias="Idempotency-Key"),
            staff=Depends(technician), db: Session = Depends(get_db)):
    return mutate(db, staff, "handoff", task_id, body, key)
