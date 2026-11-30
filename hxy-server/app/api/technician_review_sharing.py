"""Manager-approved action excerpts for the proven project performer."""

from datetime import timedelta
import re

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, ConfigDict
from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import Session

from app.api.admin import _current_staff
from app.api.admin_v2 import _require_admin, _staff_store_id
from app.api.technician import current_technician
from app.db.session import get_db
from app.domain.service_portions import portions_view
from app.domain.service_record_status import recordable_service
from app.models import AuditLog, PositionOccupancy, Project, SelectionSession, ServiceFeedback, Staff, Technician
from app.services.technician_service_feedback import audit, fail, now, require_enabled, utc

router = APIRouter(tags=["service-feedback-workbench"])
EVENT = "tech_review_excerpt"
# Labels are ordinary service actions. Only validated clauses enter the technician response.
CODES = {
    "pressure": ("先询问力度是否要轻一点", {"力度太重", "力度太大", "力度重了", "希望力度轻一点", "力度轻一点"}),
    "heat": ("先询问水温是否合适", {"水温太高", "水温太低", "水温偏高", "水温偏低", "泡脚水有点烫"}),
    "quiet": ("服务开始前询问是否想安静", {"想安静", "希望安静一些", "今天想安静", "想安静休息"}),
    "pace": ("过程中询问节奏是否要放慢", {"节奏太快", "希望慢一点", "节奏可以慢一点"}),
}


class Share(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_key: str
    code: str


def source_codes(review):
    clauses = {x.strip() for x in re.split(r"[。！？；，、,;！?\n]+", review.note or "")}
    clauses.update(x for x in review.tags or [] if isinstance(x, str))
    return {k: label for k, (label, phrases) in CODES.items() if clauses & phrases}


def targets(db, review):
    selection = db.get(SelectionSession, review.selection_session_id)
    if not selection or not review.customer_id or selection.store_id != review.store_id or selection.customer_id != review.customer_id:
        return {}
    portions = portions_view(db, selection)
    items = []
    if portions:
        items = [(p["key"], p["project_id"], p["technician_id"]) for p in portions if p["status"] == "completed" and p["technician_id"]]
    else:
        # Legacy orders have no per-item performer proof when more than one project was recorded.
        ids = {str(i.get("project_id") or "") for i in selection.items or [] if isinstance(i, dict)}
        completed = db.execute(select(PositionOccupancy, Staff).join(Staff, Staff.technician_id == PositionOccupancy.serviced_by_technician_id)
            .where(PositionOccupancy.store_id == review.store_id, Staff.store_id == review.store_id,
                   PositionOccupancy.selection_session_id == selection.id, recordable_service(Staff.id))).all()
        if len(ids) == 1 and len(completed) == 1:
            items = [("legacy", ids.pop(), completed[0][0].serviced_by_technician_id)]
    result = {}
    for key, project_id, technician_id in items:
        if not str(project_id).isdigit():
            continue
        project = db.get(Project, int(project_id))
        tech = db.get(Technician, technician_id)
        if project and tech and project.store_id == review.store_id and tech.store_id == review.store_id and tech.status in ("available", "busy"):
            result[key] = {"project": project.name, "technician_id": tech.id, "technician": tech.name}
    return result


def manager_review(review_id, authorization, db):
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    require_enabled(_staff_store_id(staff))
    review = db.scalar(select(ServiceFeedback).where(ServiceFeedback.id == review_id,
                       ServiceFeedback.store_id == _staff_store_id(staff)).with_for_update())
    if not review:
        fail(404, "找不到本店服务评价")
    return staff, review


def events(db, store_id):
    return select(AuditLog).where(AuditLog.store_id == store_id, AuditLog.action == EVENT,
                                 AuditLog.entity_type == "service_feedback").order_by(AuditLog.id.desc())


@router.get("/manager/service-feedback/{review_id}/sharing")
def options(review_id: int, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    _, review = manager_review(review_id, authorization, db)
    event = db.scalar(events(db, review.store_id).where(AuditLog.entity_id == str(review_id)).limit(1))
    return {"projects": targets(db, review), "codes": source_codes(review), "shared": (event.detail or {}).get("code") if event else None}


@router.put("/manager/service-feedback/{review_id}/sharing")
def share(review_id: int, body: Share, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, review = manager_review(review_id, authorization, db)
    target = targets(db, review).get(body.project_key)
    if body.code not in source_codes(review) or not target:
        fail(422, "无法核对摘录来源或项目实际服务者")
    facts = {"project_key": body.project_key, "technician_id": target["technician_id"], "code": body.code}
    previous = db.scalar(events(db, review.store_id).where(AuditLog.entity_id == str(review.id)).limit(1))
    if previous and previous.detail == facts and utc(previous.created_at) > now() - timedelta(days=30):
        return {"shared": True}
    audit(db, "staff", staff.id, review.store_id, EVENT, "service_feedback", review.id, **facts)
    db.commit()
    return {"shared": True}


@router.delete("/manager/service-feedback/{review_id}/sharing")
def stop(review_id: int, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, review = manager_review(review_id, authorization, db)
    previous = db.scalar(events(db, review.store_id).where(AuditLog.entity_id == str(review.id)).limit(1))
    if previous and (previous.detail or {}).get("code"):
        audit(db, "staff", staff.id, review.store_id, EVENT, "service_feedback", review.id)
        db.commit()
    return {"shared": False}


def current_excerpt(db, staff, tech, review_id, event=None):
    if event is None:
        event = db.scalar(events(db, staff.store_id).where(AuditLog.entity_id == str(review_id)).limit(1))
    if not event or utc(event.created_at) <= now() - timedelta(days=30):
        return None
    detail = event.detail or {}
    if detail.get("technician_id") != tech.id or detail.get("code") not in CODES:
        return None
    review = db.get(ServiceFeedback, review_id)
    if not review or review.store_id != staff.store_id or detail["code"] not in source_codes(review):
        return None
    target = targets(db, review).get(detail.get("project_key"))
    if target and target["technician_id"] == tech.id:
        return {"review_id": review.id, "project": target["project"], "action": CODES[detail["code"]][0],
                "shared_at": utc(event.created_at)}
    return None


def shared_items(db, staff, tech, *, customer_id=None):
    latest = select(func.max(AuditLog.id)).where(AuditLog.store_id == staff.store_id, AuditLog.action == EVENT,
        AuditLog.entity_type == "service_feedback", AuditLog.created_at > now() - timedelta(days=30)).group_by(AuditLog.entity_id)
    visible = select(AuditLog).where(AuditLog.id.in_(latest), AuditLog.detail["technician_id"].as_integer() == tech.id)
    if customer_id is not None:
        review_ids = select(cast(ServiceFeedback.id, String)).where(ServiceFeedback.store_id == staff.store_id,
                                                                 ServiceFeedback.customer_id == customer_id)
        visible = visible.where(AuditLog.entity_id.in_(review_ids))
    history = db.scalars(visible.order_by(AuditLog.id.desc()).limit(50))
    items = []
    for event in history:
        item = current_excerpt(db, staff, tech, int(event.entity_id), event)
        if item:
            items.append(item)
    return items


@router.get("/technician/service-workbench/review-excerpts")
def mine(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, tech = current_technician(authorization, db)
    require_enabled(staff.store_id)
    return {"items": shared_items(db, staff, tech)}
