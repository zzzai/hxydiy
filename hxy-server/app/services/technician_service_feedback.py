"""Service ownership and customer-confirmed preferences, scoped to one store."""

from datetime import UTC, datetime, timedelta
import hashlib
import hmac

from fastapi import HTTPException
from sqlalchemy import and_, or_, select

from app.core.config import settings
from app.core.workbench_scope import store_enabled
from app.domain.service_record_status import _not_superseded_reference, recordable_service
from app.models import AuditLog, CustomerProfileRecord, PositionOccupancy, SelectionSession, Staff, Store, Technician, User
from app.models.technician_service_feedback import TechnicianServiceGrant as Grant, TechnicianServiceHandoff as Handoff, TechnicianServiceNote as Note
from app.schemas.service_handoff import ServiceHandoffRecord


OPTIONS = {
    "quiet": ("communication", "下次先问是否想安静"),
    "chat": ("communication", "下次先问是否想聊天"),
    "lighter": ("pressure", "下次从较轻力度开始确认"),
    "warmer": ("temperature", "下次先确认是否想暖一点"),
    "cooler": ("temperature", "下次先确认是否想凉一点"),
    "ask_first": ("next_action", "下次开始前先问需要调整什么"),
}


def now():
    return datetime.now(UTC)


def utc(value):
    return value.replace(tzinfo=UTC) if value and value.tzinfo is None else value


def fail(status, message):
    raise HTTPException(status_code=status, detail=message)


def audit(db, actor, actor_id, store_id, action, entity, entity_id, **facts):
    db.add(AuditLog(actor_type=actor, actor_id=str(actor_id), store_id=store_id, action=action,
                    entity_type=entity, entity_id=str(entity_id), detail=facts))


def token_for(grant):
    payload = f"service-feedback:v1:{grant.id}:{grant.issue_key}".encode()
    return hmac.new(settings.jwt_secret.encode(), payload, hashlib.sha256).hexdigest()


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def require_enabled(store_id):
    if not store_enabled("feedback", store_id):
        fail(404, "本店暂未开放服务记录")


def available_owner(db, grant):
    if not store_enabled("feedback", grant.store_id):
        return False
    return db.scalar(select(Staff.id).join(Technician, Staff.technician_id == Technician.id)
                     .join(Store, Store.id == Staff.store_id).where(
                         Staff.id == grant.staff_id, Staff.status == "active", Staff.store_id == grant.store_id,
                         Technician.id == grant.technician_id, Technician.store_id == grant.store_id,
                         Technician.status.in_(("available", "busy")), Store.status == "open")) is not None


def formal_services(staff_id, technician_id, store_id):
    active = and_(PositionOccupancy.status == "in_service",
                  PositionOccupancy.active_room_id == PositionOccupancy.room_id,
                  PositionOccupancy.active_session_id == SelectionSession.id,
                  PositionOccupancy.departed_at.is_(None), PositionOccupancy.released_at.is_(None),
                  PositionOccupancy.actual_service_end_at.is_(None), SelectionSession.status.in_(("submitted", "confirmed")))
    return (select(PositionOccupancy, SelectionSession, User)
            .join(SelectionSession, SelectionSession.id == PositionOccupancy.selection_session_id)
            .join(User, User.id == SelectionSession.customer_id)
            .where(PositionOccupancy.store_id == store_id, SelectionSession.store_id == store_id,
                   PositionOccupancy.serviced_by_technician_id == technician_id,
                   ~User.openid.startswith("anon_"), or_(active, recordable_service(staff_id))))


def formal_service(db, grant, *, lock=False):
    query = formal_services(grant.staff_id, grant.technician_id, grant.store_id).where(
        PositionOccupancy.id == grant.occupancy_id, SelectionSession.customer_id == grant.customer_id)
    if lock:
        query = query.with_for_update(of=(PositionOccupancy, SelectionSession))
    return db.execute(query).first()


def own_grant(db, grant_id, staff, tech, *, lock=False, active=False):
    q = select(Grant).where(Grant.id == grant_id, Grant.staff_id == staff.id,
                            Grant.store_id == staff.store_id, Grant.technician_id == tech.id)
    grant = db.scalar(q.with_for_update() if lock else q)
    if grant is None or not available_owner(db, grant):
        fail(404, "找不到本店本人服务")
    if grant.source == "formal" and not formal_service(db, grant, lock=lock):
        fail(404, "本次正式服务归属已变化")
    if active:
        if grant.status != "authorized" or not grant.record_expires_at or utc(grant.record_expires_at) <= now():
            fail(409, "本次记录授权不可用")
    return grant


def can_read_previous(db, grant):
    if grant.status != "authorized" or grant.phase != "before" or not grant.record_expires_at or utc(grant.record_expires_at) <= now():
        return False
    if db.scalar(select(Note.id).where(Note.grant_id == grant.id)):
        return False
    if grant.source == "formal":
        service = formal_service(db, grant)
        return service is not None and service[0].actual_service_end_at is None
    return grant.customer_confirmed_at is not None


def prior_handoffs(db, grant):
    if not can_read_previous(db, grant):
        return []
    items = []
    states = db.scalars(select(Handoff).where(Handoff.store_id == grant.store_id,
                                              Handoff.customer_id == grant.customer_id)).all()
    for state in states:
        if state.value in OPTIONS and state.grant_id != grant.id and utc(state.expires_at) > now():
            items.append({"label": OPTIONS[state.value][1], "confirmed_at": state.confirmed_at})
    # Older v7 records can contribute explicitly confirmed, structured next actions only.
    # A later customer decision, including a withdrawal, blocks the corresponding legacy projection.
    legacy = db.scalar(select(CustomerProfileRecord).where(CustomerProfileRecord.store_id == grant.store_id,
        CustomerProfileRecord.user_id == grant.customer_id, CustomerProfileRecord.customer_confirmed.is_(True),
        CustomerProfileRecord.schema_version == 7, CustomerProfileRecord.taxonomy_version == "service_handoff_v1",
        CustomerProfileRecord.confirmed_at >= now() - timedelta(days=90), _not_superseded_reference(),
    ).order_by(CustomerProfileRecord.confirmed_at.desc(), CustomerProfileRecord.id.desc()).limit(1))
    if legacy and not any(s.dimension == "next_action" for s in states):
        try:
            profile = ServiceHandoffRecord.model_validate(legacy.profile)
        except ValueError:
            return items
        regions = {"neck_shoulder": "肩颈", "waist_back": "腰背", "leg": "腿部", "knee": "膝盖", "foot": "足部"}
        actions = {"focus": "重点", "lighter": "力度", "avoid": "是否避开", "confirm": "感受"}
        items.extend({"label": f"本次先确认{regions[f.region]}的{actions[f.next_action]}", "confirmed_at": legacy.confirmed_at}
                     for f in profile.body_focus)
    return items


def authorized_followup(db, *, grant_id, store_id, customer_id):
    if not store_enabled("feedback", store_id) or not db.scalar(select(Store.id).where(Store.id == store_id, Store.status == "open")):
        return None
    grant = db.scalar(select(Grant).where(Grant.id == grant_id, Grant.store_id == store_id,
        Grant.customer_id == customer_id, Grant.status == "authorized", Grant.customer_confirmed_at.is_not(None),
        Grant.revoked_at.is_(None), Grant.followup_channel.in_(("phone", "in_person")),
        Grant.followup_expires_at > now()).execution_options(populate_existing=True))
    if grant and grant.followup_channel == "phone":
        if not grant.followup_contact or db.scalar(select(User.phone).where(User.id == customer_id)) != grant.followup_contact:
            return None
    return grant
