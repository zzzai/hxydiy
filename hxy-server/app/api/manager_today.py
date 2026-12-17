"""Read-only agenda for the authenticated store manager."""
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.admin import _current_staff, normalize_staff_role
from app.api.admin_v2 import _require_admin, _staff_store_id
from app.api.manager_daily import _checkin, _checklist_version, _media_url, _today
from app.api.member_followups import manager as followup_manager
from app.core.workbench_scope import store_enabled
from app.db.session import get_db
from app.domain.inspection_checklist import CHECKLISTS, HUAFU_SPA_ROOMS, new_checklist_version
from app.models import AuditLog, DailyAreaPhoto, DailyStoreCheckin, MediaAsset, Store
from app.models.member_followup import MemberFollowupTask
from app.services import member_followups
from app.services.manager_member_insights import member_insights, store_member_profile
from app.services.inspection_issues import followups_by_root, issue_status, latest_review, roots_query
from app.services.inspection_reviews import review_view

router = APIRouter(prefix="/admin/v2/manager", tags=["manager-today"])


def _audit_read(db: Session, actor, action: str, entity_type: str, entity_id: str | int, detail: dict | None = None):
    role = normalize_staff_role(getattr(actor, "role", None), getattr(actor, "technician_id", None)) or getattr(actor, "role", None) or "manager"
    db.add(AuditLog(
        actor_type="staff", actor_id=str(actor.id), actor_role=role, store_id=actor.store_id,
        scope_type="store", scope_id=actor.store_id, action=action, entity_type=entity_type,
        entity_id=str(entity_id), detail=detail or {},
    ))
    db.commit()


@router.get("/today")
def today(request: Request, response: Response, authorization: str | None = Header(None),
          db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "private, no-store"
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    store_id = _staff_store_id(staff)
    if request.query_params:
        raise HTTPException(422, "门店与日期由当前身份确定")
    store = db.get(Store, store_id)
    if store is None:
        raise HTTPException(404, "门店不存在")
    day = _today()
    checkin = _checkin(db, store_id, staff.id, day, create=False)
    version = (_checklist_version(checkin, day) if checkin else
               new_checklist_version(store.store_code))
    seen = set()
    if checkin:
        seen.update(db.scalars(select(DailyAreaPhoto.area).join(MediaAsset, MediaAsset.id == DailyAreaPhoto.media_id)
                    .where(DailyAreaPhoto.checkin_id == checkin.id, MediaAsset.store_id == store_id,
                           MediaAsset.media_type == "image", MediaAsset.deleted_at.is_(None))))
    checklist = [
        {"key": key, "label": label, "group": "spa" if key in HUAFU_SPA_ROOMS else "public",
         "photographed": key in seen}
        for key, label in CHECKLISTS[version].items()
    ]
    areas = [{"key": row["key"], "label": row["label"]} for row in checklist if not row["photographed"]]

    roots = db.execute(roots_query().where(DailyStoreCheckin.store_id == store_id)
                       .order_by(DailyStoreCheckin.business_date, DailyAreaPhoto.id)).all()
    history = followups_by_root(db, [root.id for root, *_ in roots])
    issues = []
    for root, photo, _, media in roots:
        last = latest_review(root, history[root.id])
        status = issue_status(last)
        if status == "closed":
            continue
        if review_view(last)["retry_scheduled"]:
            status = "reviewing"
        evidence = last.result or root.result
        issues.append({"id": root.id, "area": photo.area, "label": CHECKLISTS[3][photo.area], "status": status,
                       "image_url": _media_url(media), "location": evidence.get("location"), "evidence": evidence.get("evidence"),
                       "action": evidence.get("action")})

    followups = []
    actor = None
    if store_enabled("followups", store_id):
        try:
            actor = followup_manager(authorization, db)
            member_followups.check_actor(db, actor)
        except HTTPException as failure:
            if failure.status_code != 403:
                raise
            actor = None
    if actor is not None:
        query = (select(MemberFollowupTask).where(MemberFollowupTask.store_id == store_id,
                 MemberFollowupTask.status.in_(member_followups.OPEN))
                 .order_by(MemberFollowupTask.due_at.asc().nulls_last(), MemberFollowupTask.id))
        for task in db.scalars(query):
            grant = member_followups.active_grant(db, task)
            if grant:
                followups.append(member_followups.summary(db, task, grant, actor))

    result = {"staff_id": staff.id, "store_id": store_id, "store_name": store.name, "business_date": day, "as_of": member_followups.now(), "areas": areas,
              "checklist": checklist, "issues": issues, "followups_available": actor is not None, "followups": followups}
    _audit_read(db, staff, "manager_view_today", "store", store_id, {
        "business_date": str(day), "issues_count": len(issues), "followups_count": len(followups),
        "followups_available": actor is not None,
    })
    return result


@router.get("/member-insights")
def insights(request: Request, response: Response, offset: int = Query(0, ge=0),
             limit: int = Query(12, ge=1, le=40), actor=Depends(followup_manager), db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "private, no-store"
    if set(request.query_params) - {"limit", "offset"}:
        raise HTTPException(422, "仅支持本店名单分页")
    member_followups.check_actor(db, actor)
    result = member_insights(db, actor.store_id, member_followups.now(), offset, limit)
    _audit_read(db, actor, "manager_view_member_insights", "store", actor.store_id, {
        "offset": offset, "limit": limit, "items_count": len(result.get("items") or []),
    })
    return result


@router.get("/member-profile/{member_id}")
def member_profile(member_id: int, request: Request, response: Response, offset: int = Query(0, ge=0),
                   limit: int = Query(5, ge=1, le=20), actor=Depends(followup_manager), db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "private, no-store"
    if set(request.query_params) - {"limit", "offset"}:
        raise HTTPException(422, "仅支持本店消费分页")
    member_followups.check_actor(db, actor)
    result = store_member_profile(db, actor.store_id, member_id, member_followups.now(), offset, limit)
    if result is None:
        raise HTTPException(404, "本店没有该会员的消费档案")
    _audit_read(db, actor, "manager_view_member_profile", "user", member_id, {
        "offset": offset, "limit": limit, "items_count": len(result.get("items") or []),
    })
    return result
