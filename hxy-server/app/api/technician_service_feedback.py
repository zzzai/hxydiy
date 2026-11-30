"""Private service feedback and consented customer handoffs."""

from datetime import timedelta
import json
from typing import Literal

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.technician import current_technician
from app.api.technician_review_sharing import current_excerpt, router as review_router
from app.core.customer_auth import current_customer_id
from app.core.workbench_scope import store_enabled
from app.db.session import get_db
from app.domain.customer_phone_proof import verified_report_user
from app.domain.membership_entitlements import has_membership
from app.models import PositionOccupancy, Staff, Store, Technician, User
from app.models.technician_service_feedback import TechnicianServiceGrant as Grant, TechnicianServiceHandoff as Handoff, TechnicianServiceNote as Note
from app.services.technician_feedback_draft import draft as prepare_draft, provider as draft_provider
from app.services.technician_service_feedback import (
    OPTIONS, audit, authorized_followup, available_owner, can_read_previous, digest, fail, formal_service, formal_services, now,
    own_grant, prior_handoffs, require_enabled, token_for, utc,
)

router = APIRouter(tags=["service-feedback-workbench"])
STAFF = "/technician/service-workbench"
CUSTOMER = "/service-confirm"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Issue(Strict):
    phase: Literal["before", "after"] = "after"
    occupancy_id: int | None = Field(None, gt=0)
    request_key: str = Field(min_length=8, max_length=96)


class Decision(Strict):
    decision: Literal["accept", "decline"]
    phase: Literal["before", "after"] = "after"
    followup_channel: Literal["phone", "in_person"] | None = None


class Choices(Strict):
    values: list[str] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def distinct_options(self):
        if any(v not in OPTIONS for v in self.values) or len({OPTIONS[v][0] for v in self.values}) != len(self.values):
            raise ValueError("每类请选择一个有效要点")
        return self


class NoteInput(Strict):
    review_id: int | None = Field(None, gt=0)
    grant_id: int | None = Field(None, gt=0)
    request_key: str = Field(min_length=8, max_length=96)
    customer_request: str = Field("", max_length=200)
    action: str = Field("", max_length=200)
    response: str = Field("", max_length=200)
    private_note: str = Field("", max_length=200)
    proposed: list[str] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def validate_note(self):
        Choices(values=self.proposed)
        if not any((self.customer_request, self.action, self.response, self.private_note, self.proposed)):
            raise ValueError("请填写一项本次内容")
        if self.grant_id and self.review_id:
            raise ValueError("评价改进仅供本人记录")
        if self.grant_id is None and (self.customer_request or self.action or self.response or self.proposed):
            raise ValueError("无身份随记只保存本人私有短句")
        return self


def current_feedback_technician(authorization, db):
    staff, tech = current_technician(authorization, db)
    require_enabled(staff.store_id)
    if not db.scalar(select(Store.id).where(Store.id == staff.store_id, Store.status == "open")):
        fail(404, "本店暂未开放服务记录")
    return staff, tech


def withdrawal_only(grant):
    return {"id": grant.id, "status": "withdrawal_only", "confirmed": True, "proposed": [], "approved": [], "options": {}}


def description(db, grant):
    expired = grant.status == "pending" and grant.token_expires_at and utc(grant.token_expires_at) <= now()
    return {"id": grant.id, "source": grant.source, "phase": grant.phase, "status": "expired" if expired else grant.status,
            "store_name": db.get(Store, grant.store_id).name,
            "technician_name": db.get(Technician, grant.technician_id).name,
            "record_expires_at": grant.record_expires_at, "followup_channel": grant.followup_channel,
            "followup_expires_at": grant.followup_expires_at, "confirmed": grant.customer_confirmed_at is not None}


def note_view(row):
    return {"id": row.id, "grant_id": row.grant_id, "review_id": row.review_id, "customer_request": row.customer_request,
            "action": row.action, "response": row.response, "private_note": row.private_note,
            "proposed": row.proposed, "reviewed": row.reviewed_at is not None, "created_at": row.created_at}


def customer_view(db, grant):
    note = db.scalar(select(Note).where(Note.grant_id == grant.id))
    choices = db.scalars(select(Handoff.value).where(Handoff.grant_id == grant.id, Handoff.value.is_not(None),
                                                     Handoff.expires_at > now())).all()
    return {**description(db, grant), "proposed": (note.proposed if note and grant.status == "authorized" else []),
            "approved": choices, "options": {k: v[1] for k, v in OPTIONS.items()}}


def resolve_token(db, token, lock=False):
    if len(token) != 64:
        fail(404, "确认码不可用")
    q = select(Grant).where(Grant.token_hash == digest(token))
    grant = db.scalar(q.with_for_update() if lock else q)
    if not grant:
        fail(404, "确认码不可用")
    return grant


def customer_grant(db, grant_id, authorization):
    customer_id = current_customer_id(authorization, db)
    # Lock the customer before the grant so cross-encounter corrections serialize.
    db.scalar(select(User.id).where(User.id == customer_id).with_for_update())
    grant = db.scalar(select(Grant).where(Grant.id == grant_id, Grant.customer_id == customer_id).with_for_update())
    if not grant:
        fail(404, "找不到本人的记录")
    return grant


@router.get(STAFF)
def home(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, tech = current_feedback_technician(authorization, db)
    services = db.execute(formal_services(staff.id, tech.id, staff.store_id)
        .order_by(PositionOccupancy.id.desc()).limit(30)).all()
    grants = db.scalars(select(Grant).where(Grant.store_id == staff.store_id, Grant.staff_id == staff.id,
        Grant.technician_id == tech.id).order_by(Grant.id.desc()).limit(50)).all()
    notes = db.scalars(select(Note).outerjoin(Grant, Note.grant_id == Grant.id).where(
        Note.store_id == staff.store_id, Note.staff_id == staff.id, Note.technician_id == tech.id,
        (Note.grant_id.is_(None)) | ((Grant.status == "authorized") & (Grant.technician_id == tech.id)),
    ).order_by(Note.id.desc()).limit(50)).all()
    ids = {g.id for g in grants} | {n.grant_id for n in notes if n.grant_id}
    formal = db.scalars(select(Grant).where(Grant.id.in_(ids), Grant.source == "formal")).all() if ids else []
    verified = set()
    if formal:
        verified = {(o.id, user.id) for o, _, user in db.execute(formal_services(staff.id, tech.id, staff.store_id)
                    .where(PositionOccupancy.id.in_([g.occupancy_id for g in formal])))}
    unavailable = {g.id for g in formal if (g.occupancy_id, g.customer_id) not in verified}
    grants = [g for g in grants if g.id not in unavailable]
    return {"options": {k: v[1] for k, v in OPTIONS.items()},
            "services": [{"occupancy_id": o.id, "nickname": user.nickname or "本次顾客", "ended": bool(o.actual_service_end_at),
                          "at": o.actual_service_end_at or o.actual_start_at} for o, _, user in services],
            "grants": [{**description(db, g), "nickname": (db.get(User, g.customer_id).nickname if g.customer_id
                             and g.status == "authorized" else None)} for g in grants],
            "notes": [note_view(n) for n in notes if n.grant_id not in unavailable]}


@router.post(STAFF + "/grants")
def issue(body: Issue, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, tech = current_feedback_technician(authorization, db)
    # Serialize issue/replay for an individual issuer, including the first-ever issue.
    db.scalar(select(Staff.id).where(Staff.id == staff.id).with_for_update())
    old = db.scalar(select(Grant).where(Grant.store_id == staff.store_id, Grant.staff_id == staff.id, Grant.issue_key == body.request_key))
    if old and (old.technician_id != tech.id or old.occupancy_id != body.occupancy_id or (old.source == "offline" and old.phase != body.phase)):
        fail(409, "此次重试与原请求不同")
    moment = now()
    if body.occupancy_id is not None:
        row = db.execute(formal_services(staff.id, tech.id, staff.store_id).where(PositionOccupancy.id == body.occupancy_id)).first()
        if not row:
            fail(404, "找不到本人可核验的服务")
        o, _, user = row
        old = old or db.scalar(select(Grant).where(Grant.occupancy_id == o.id))
        if old and (old.store_id != staff.store_id or old.staff_id != staff.id or old.technician_id != tech.id or old.customer_id != user.id):
            fail(409, "本次服务归属已变化")
        source, phase, status, customer_id = "formal", "after" if o.actual_service_end_at else "before", "authorized", user.id
        if not old and o.actual_service_end_at and utc(o.actual_service_end_at) + timedelta(days=1) <= moment:
            fail(409, "本次服务已超过补记期限")
    else:
        source, phase, status, customer_id = "offline", body.phase, "pending", None
    if old:
        grant = old
        if (old.source == "formal" and old.status == "authorized" and not old.customer_confirmed_at
                and old.token_expires_at and utc(old.token_expires_at) <= moment
                and old.record_expires_at and utc(old.record_expires_at) > moment
                and old.issue_key != body.request_key):
            old.issue_key = body.request_key
            old.token_hash = digest(token_for(old))
            old.token_expires_at = moment + timedelta(minutes=10)
            db.commit()
    else:
        grant = Grant(store_id=staff.store_id, staff_id=staff.id, technician_id=tech.id, customer_id=customer_id,
            occupancy_id=body.occupancy_id, source=source, phase=phase, status=status, issue_key=body.request_key,
            record_expires_at=(utc(o.actual_service_end_at) if body.occupancy_id and o.actual_service_end_at else moment) + timedelta(days=1))
        db.add(grant)
        db.flush()
        grant.token_hash = digest(token_for(grant))
        grant.token_expires_at = moment + timedelta(minutes=10)
        audit(db, "staff", staff.id, staff.store_id, "tech_service_grant_issue", "service_grant", grant.id, source=source)
        db.commit()
    usable = grant.status in ("authorized", "pending") and not grant.customer_confirmed_at and utc(grant.token_expires_at) > moment
    return {**description(db, grant), "token": token_for(grant) if usable else None, "token_expires_at": grant.token_expires_at}


@router.get(STAFF + "/grants/{grant_id}")
def context(grant_id: int, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, tech = current_feedback_technician(authorization, db)
    g = own_grant(db, grant_id, staff, tech)
    readable = can_read_previous(db, g)
    facts = prior_handoffs(db, g) if readable else []
    note = db.scalar(select(Note).where(Note.grant_id == grant_id)) if g.status == "authorized" else None
    if facts:
        audit(db, "staff", staff.id, staff.store_id, "tech_service_read_handoffs", "service_grant", g.id)
        db.commit()
    can_schedule = bool(g.customer_id and store_enabled("followups", g.store_id) and authorized_followup(
        db, grant_id=g.id, store_id=g.store_id, customer_id=g.customer_id))
    return {**description(db, g), "can_read_previous": readable, "handoffs": facts,
            "can_schedule_followup": can_schedule, "note": note_view(note) if note else None}


@router.post(STAFF + "/notes")
def save_note(body: NoteInput, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, tech = current_feedback_technician(authorization, db)
    db.scalar(select(Staff.id).where(Staff.id == staff.id).with_for_update())
    if body.grant_id:
        own_grant(db, body.grant_id, staff, tech, active=True, lock=True)
    if body.review_id:
        if not current_excerpt(db, staff, tech, body.review_id):
            fail(404, "本次评价摘录不可用")
    hashed = digest(json.dumps(body.model_dump(exclude={"request_key"}), sort_keys=True, ensure_ascii=False))
    old = db.scalar(select(Note).where(Note.store_id == staff.store_id, Note.staff_id == staff.id, Note.request_key == body.request_key))
    if old:
        if old.technician_id != tech.id or old.request_hash != hashed:
            fail(409, "此次重试与原记录不同")
        return note_view(old)
    if body.grant_id and db.scalar(select(Note.id).where(Note.grant_id == body.grant_id)):
        fail(409, "本次服务已保存反馈")
    row = Note(store_id=staff.store_id, staff_id=staff.id, technician_id=tech.id, request_hash=hashed, **body.model_dump())
    db.add(row)
    db.flush()
    audit(db, "staff", staff.id, staff.store_id, "tech_service_note_save", "service_note", row.id)
    db.commit()
    return note_view(row)


@router.get(CUSTOMER + "/mine")
def mine(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    customer_id = current_customer_id(authorization, db)
    grants = db.scalars(select(Grant).where(Grant.customer_id == customer_id, Grant.customer_confirmed_at.is_not(None), Grant.status.in_(("authorized", "revoked")),
        ).order_by(Grant.id.desc()).limit(100)).all()
    return {"items": [customer_view(db, g) if store_enabled("feedback", g.store_id) else withdrawal_only(g)
                      for g in grants if store_enabled("feedback", g.store_id) or g.status == "authorized"]}


@router.get(CUSTOMER + "/code/{token}")
def preview(token: str, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    g = resolve_token(db, token)
    owner_id = current_customer_id(authorization, db) if authorization else None
    if owner_id and g.customer_id == owner_id and g.customer_confirmed_at:
        return customer_view(db, g) if store_enabled("feedback", g.store_id) else withdrawal_only(g)
    require_enabled(g.store_id)
    if g.customer_confirmed_at or g.status in ("declined", "revoked") or not g.token_expires_at or utc(g.token_expires_at) <= now():
        fail(410, "该确认码已使用或过期")
    if not available_owner(db, g) or (g.source == "formal" and not formal_service(db, g)):
        fail(410, "本次服务已不可确认")
    if g.customer_id and owner_id and g.customer_id != owner_id:
        fail(404, "此确认码不属于当前会员")
    return {**description(db, g), "proposed": [], "approved": [], "options": {}}


@router.post(CUSTOMER + "/code/{token}")
def decide(token: str, body: Decision, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    customer_id = current_customer_id(authorization, db)
    user = db.scalar(select(User).where(User.id == customer_id).with_for_update())
    g = resolve_token(db, token, lock=True)
    require_enabled(g.store_id)
    if g.customer_id and g.customer_id != customer_id:
        fail(404, "此确认码不属于当前会员")
    if g.customer_confirmed_at or g.status in ("declined", "revoked") or not g.token_expires_at or utc(g.token_expires_at) <= now():
        fail(410, "该确认码已使用或过期")
    if not available_owner(db, g) or (g.source == "formal" and not formal_service(db, g)):
        fail(410, "本次服务已不可确认")
    moment = now()
    if body.decision == "decline":
        g.status = "declined"
        audit(db, "customer", customer_id, g.store_id, "tech_service_decline", "service_grant", g.id)
        db.commit()
        return {"status": "declined"}
    if g.source == "offline" and not has_membership(db, user, store_id=g.store_id):
        fail(403, "本次线下确认仅对该店可用的会员开放")
    if body.followup_channel == "phone":
        g.followup_contact = verified_report_user(authorization, db).phone
    if g.source == "offline" and body.phase == "after":
        g.phase = "after"
    if g.source == "formal" and formal_service(db, g)[0].actual_service_end_at:
        g.phase = "after"
    g.customer_id = customer_id
    g.customer_confirmed_at = moment
    g.status = "authorized"
    g.followup_channel = body.followup_channel
    g.followup_expires_at = moment + timedelta(days=7) if body.followup_channel else None
    audit(db, "customer", customer_id, g.store_id, "tech_service_consent", "service_grant", g.id, phase=g.phase, channel=g.followup_channel)
    db.commit()
    return customer_view(db, g)


@router.put(CUSTOMER + "/mine/{grant_id}/handoff")
def review(grant_id: int, body: Choices, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    g = customer_grant(db, grant_id, authorization)
    require_enabled(g.store_id)
    note = db.scalar(select(Note).where(Note.grant_id == g.id))
    if not note or g.status != "authorized":
        fail(409, "该服务没有可确认的要点")
    if not g.customer_confirmed_at:
        fail(409, "请先同意本次服务记录")
    moment = now()
    if utc(g.customer_confirmed_at) + timedelta(days=90) <= moment:
        fail(409, "本次交接有效期已结束")
    # Customers may correct a proposed dimension or remove it; staff cannot submit a decision.
    dimensions = {OPTIONS[v][0] for v in note.proposed}
    chosen = {OPTIONS[v][0]: v for v in body.values}
    if not set(chosen).issubset(dimensions):
        fail(422, "请从本次的交接事项中选择")
    for dim in sorted(dimensions):
        state = db.scalar(select(Handoff).where(Handoff.store_id == g.store_id, Handoff.customer_id == g.customer_id, Handoff.dimension == dim).with_for_update())
        if state and state.grant_id > g.id:
            if dim in chosen:
                fail(409, "这项偏好已有新的服务记录，请从较新的记录更正")
            continue
        # Rejecting an unconfirmed proposal does not remove another service's confirmed preference.
        if dim not in chosen and (not state or state.grant_id != g.id):
            continue
        if not state:
            state = Handoff(store_id=g.store_id, customer_id=g.customer_id, dimension=dim, grant_id=g.id)
            db.add(state)
        state.grant_id, state.value = g.id, chosen.get(dim)
        state.confirmed_at, state.expires_at = moment, utc(g.customer_confirmed_at) + timedelta(days=90)
    note.reviewed_at = moment
    audit(db, "customer", g.customer_id, g.store_id, "tech_service_handoff_review", "service_grant", g.id, dimensions=sorted(chosen))
    db.commit()
    return customer_view(db, g)


@router.post(CUSTOMER + "/mine/{grant_id}/revoke")
def revoke(grant_id: int, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    g = customer_grant(db, grant_id, authorization)
    if g.status != "revoked":
        g.status, g.revoked_at = "revoked", now()
        g.followup_channel = g.followup_contact = g.followup_expires_at = None
        for state in db.scalars(select(Handoff).where(Handoff.grant_id == g.id).with_for_update()):
            state.value = None
        audit(db, "customer", g.customer_id, g.store_id, "tech_service_revoke", "service_grant", g.id)
        db.commit()
    return {"status": "revoked"}


@router.delete(CUSTOMER + "/mine/{grant_id}/followup")
def stop_followup(grant_id: int, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    g = customer_grant(db, grant_id, authorization)
    if g.followup_channel:
        g.followup_channel = g.followup_contact = g.followup_expires_at = None
        audit(db, "customer", g.customer_id, g.store_id, "tech_service_followup_stop", "service_grant", g.id)
        db.commit()
    return customer_view(db, g) if store_enabled("feedback", g.store_id) else withdrawal_only(g)


class DraftInput(Strict):
    grant_id: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=200)


@router.post(STAFF + "/draft")
def draft(body: DraftInput, authorization: str | None = Header(None), db: Session = Depends(get_db), ai=Depends(draft_provider)):
    staff, tech = current_feedback_technician(authorization, db)
    own_grant(db, body.grant_id, staff, tech, active=True)
    db.rollback()
    result = prepare_draft(body.text, ai)
    staff, tech = current_feedback_technician(authorization, db)
    own_grant(db, body.grant_id, staff, tech, active=True)
    return result


router.include_router(review_router)
