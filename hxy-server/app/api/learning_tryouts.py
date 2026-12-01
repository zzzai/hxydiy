"""Recipient-bound practice on a published lesson using the employee's existing WeCom identity."""
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.staff_learning import (
    actor, available, checked_content, content_hash, error, grade_answers, iso, public_course,
    validate_section_order,
)
from app.db.session import get_db
from app.domain.learning_content import applies_to_store
from app.models import AuditLog
from app.models.staff_learning import LearningCourseVersion
from app.schemas.staff_learning import LearningActionIn

router = APIRouter(prefix="/staff-learning/tryouts", tags=["staff-learning"])
ENTITY = "staff_learning_tryout"
INVITATION = "learning_tryout_issued"
ACTION = "learning_tryout_action"


def unavailable():
    return error(404, "LEARNING_TRYOUT_UNAVAILABLE", "请从本人收到的企微试学消息进入")


def resolve_trial(key, request, authorization, db, *, lock=False):
    staff, role = actor(authorization, db, request)
    if role != "manager" or not staff.technician_id or not staff.wecom_binding:
        raise unavailable()
    q = select(AuditLog).where(
        AuditLog.entity_type == ENTITY, AuditLog.action == INVITATION,
        AuditLog.entity_id == str(key), AuditLog.store_id == staff.store_id,
    )
    grant = db.scalar(q.with_for_update() if lock else q)
    if not grant:
        raise unavailable()
    info = grant.detail
    if (info["staff_id"] != staff.id or info["technician_id"] != staff.technician_id
            or tuple(info["wecom_binding"]) != staff.wecom_binding):
        raise unavailable()
    if datetime.fromisoformat(info["expires_at"]) <= datetime.now(UTC):
        raise error(410, "LEARNING_TRYOUT_EXPIRED", "本次试学已结束")
    course = db.get(LearningCourseVersion, info["course_version_id"])
    if (not course or course.content_sha256 != info["content_sha256"] or not available(course)
            or not applies_to_store(course.content, staff.store_id)):
        raise error(410, "LEARNING_TRYOUT_COURSE_CLOSED", "这门试学课程已停止开放")
    checked_content(course)
    return staff, grant, course


def history(db, grant):
    return list(db.scalars(select(AuditLog).where(
        AuditLog.entity_type == ENTITY, AuditLog.entity_id == grant.entity_id,
        AuditLog.store_id == grant.store_id, AuditLog.action == ACTION,
    ).order_by(AuditLog.id)))


def projection(staff, grant, course, events):
    sections = [event.detail["sectionId"] for event in events if event.detail["kind"] == "mark_section"]
    attempts = [{**event.detail["result"], "id": str(event.id), "createdAt": iso(event.created_at)}
                for event in events if event.detail["kind"] == "submit"]
    item = {"id": grant.entity_id, "storeId": staff.store_id, "staffId": staff.id, "staffName": staff.name,
            "courseId": course.code, "courseVersion": course.version, "assignedAt": iso(grant.created_at),
            "dueAt": grant.detail["expires_at"], "revision": len(events),
            "sectionsRead": sections, "attempts": attempts, "followUps": []}
    return {"participant": {"staffId": staff.id, "storeId": staff.store_id, "name": staff.name},
            "course": public_course(course), "item": item}


@router.get("/{trial_id}")
def read_trial(trial_id: UUID, request: Request, authorization: str | None = Header(None),
               db: Session = Depends(get_db)):
    staff, grant, course = resolve_trial(trial_id, request, authorization, db)
    return projection(staff, grant, course, history(db, grant))


@router.post("/{trial_id}/actions")
def trial_action(trial_id: UUID, body: LearningActionIn, request: Request,
                 authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, grant, course = resolve_trial(trial_id, request, authorization, db, lock=True)
    if body.kind == "follow_up" or body.daily_plan_id is not None:
        raise error(422, "LEARNING_TRYOUT_ACTION", "试学支持阅读和本人作答")
    events = history(db, grant)
    state = projection(staff, grant, course, events)
    fingerprint = content_hash(body.model_dump(mode="json"))
    for event in events:
        if event.detail["request_id"] == body.request_id:
            if event.detail["fingerprint"] != fingerprint:
                raise error(409, "LEARNING_REQUEST_CONFLICT", "这次提交的内容已变化，请刷新")
            return state
    if len(events) != body.expected_revision:
        raise error(409, "LEARNING_REVISION_CONFLICT", "试学进度已更新，请刷新")
    read = state["item"]["sectionsRead"]
    if body.kind == "mark_section":
        validate_section_order(course.content, read, body.section_id)
        if body.section_id in read:
            return state
        data = {"sectionId": body.section_id}
    else:
        data = {"result": grade_answers(course.content, read, body.answers)}
    event = AuditLog(actor_type="staff", actor_id=str(staff.id), actor_role=staff.assignment_role,
                     assignment_id=staff.assignment_id, store_id=staff.store_id, scope_type="store",
                     scope_id=staff.store_id, entity_type=ENTITY, entity_id=grant.entity_id, action=ACTION,
                     detail={"kind": body.kind, "fingerprint": fingerprint, "request_id": body.request_id, **data})
    db.add(event)
    db.flush()
    response = projection(staff, grant, course, [*events, event])
    db.commit()
    return response
