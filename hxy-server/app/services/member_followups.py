"""Store-scoped service promises. Contact authority always comes from the customer grant."""

from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import json
import re
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.core.workbench_scope import store_enabled
from app.models import Staff, StaffScopeAssignment, Store, Technician, User
from app.models.staff_external_identity import StaffExternalIdentity
from app.services.wecom_staff import local_binding
from app.models.member_followup import MemberFollowupEvent as Event, MemberFollowupTask as Task
from app.models.technician_service_feedback import TechnicianServiceGrant as Grant, TechnicianServiceHandoff, TechnicianServiceNote
from app.services.technician_service_feedback import authorized_followup, formal_service


OPEN = ("pending", "awaiting_reply")
TOPICS = {"pressure": "力度", "temperature": "温度", "communication": "沟通方式"}


@dataclass(frozen=True)
class Actor:
    id: int
    store_id: int
    role: str
    technician_id: int | None
    credentials_version: int
    binding_id: int | None
    binding_version: int | None


def require_store(store_id):
    if not store_enabled("followups", store_id):
        fail(403, "FOLLOWUP_DISABLED", "本店尚未启用服务回访")


def check_actor(db, actor, *, lock=False):
    require_store(actor.store_id)
    staff = staff_for_store(db, actor.id, actor.store_id, role=actor.role, technician_id=actor.technician_id, lock=lock)
    if not staff or staff.credentials_version != actor.credentials_version:
        fail(403, "FOLLOWUP_STORE_REQUIRED", "当前门店身份已变化，请重新进入")
    if actor.binding_id is not None:
        binding = fresh(db, StaffExternalIdentity, actor.binding_id, lock=lock, read=True)
        if (not binding or binding.binding_version != actor.binding_version
                or local_binding(db, binding).id != actor.id):
            fail(401, "FOLLOWUP_BINDING_CHANGED", "企微身份已变化，请重新进入")



def now():
    return datetime.now(UTC)


def utc(value):
    return value.replace(tzinfo=UTC) if value is not None and value.tzinfo is None else value


def fail(status, code, message):
    raise HTTPException(status, detail={"code": code, "message": message})


def missing():
    fail(404, "FOLLOWUP_NOT_FOUND", "找不到当前身份可处理的回访")


def fresh(db, model, row_id, *, lock=False, read=False):
    query = select(model).where(model.id == row_id).execution_options(populate_existing=True)
    return db.scalar(query.with_for_update(read=read) if lock else query)


def staff_for_store(db, staff_id, store_id, *, role=None, technician_id=None, lock=False, keep_assignment=False):
    staff = fresh(db, Staff, staff_id, lock=lock, read=True) if staff_id else None
    if not staff or not (store := db.get(Store, store_id)) or store.status != "open":
        return None
    if staff.status != "active" or staff.store_id != store_id or staff.role not in ("technician", "manager"):
        return None
    if role and staff.role != role:
        return None
    if staff.temporary_expires_at and utc(staff.temporary_expires_at) <= now():
        return None
    query = select(StaffScopeAssignment).where(StaffScopeAssignment.staff_id == staff.id).execution_options(populate_existing=True)
    scopes = list(db.scalars(query.with_for_update(read=True) if lock else query))
    active = [s for s in scopes if s.status == "active"]
    if staff.role == "manager" or scopes:
        expected = "store_manager" if staff.role == "manager" else "store_staff"
        if len(active) != 1 or (active[0].role, active[0].scope_type, active[0].scope_id) != (expected, "store", store_id):
            return None
    if staff.role == "technician":
        tech = fresh(db, Technician, staff.technician_id, lock=lock, read=True)
        statuses = ("available", "busy", "off") if keep_assignment else ("available", "busy")
        if not tech or tech.store_id != store_id or tech.status not in statuses:
            return None
        if technician_id is not None and tech.id != technician_id:
            return None
    return staff


def source_owner(db, grant):
    if grant.source == "formal":
        evidence = formal_service(db, grant)
        if not evidence or evidence[0].actual_service_end_at is None:
            return None
    elif grant.source == "offline":
        if grant.phase != "after" and not db.scalar(select(TechnicianServiceNote.id).where(
            TechnicianServiceNote.grant_id == grant.id, TechnicianServiceNote.staff_id == grant.staff_id,
            TechnicianServiceNote.store_id == grant.store_id, TechnicianServiceNote.reviewed_at.is_not(None),
        )):
            return None
    else:
        return None
    return staff_for_store(db, grant.staff_id, grant.store_id, role="technician", technician_id=grant.technician_id, lock=True)


def store_manager(db, store_id, preferred_id):
    manager = staff_for_store(db, preferred_id, store_id, role="manager")
    if manager:
        return manager
    ids = db.scalars(select(Staff.id).where(Staff.store_id == store_id, Staff.role == "manager",
                                            Staff.status == "active").order_by(Staff.id))
    return next((s for staff_id in ids if (s := staff_for_store(db, staff_id, store_id, role="manager"))), None)


def dnd(db, store_id, customer_id):
    return db.scalar(select(Event.id).where(Event.store_id == store_id, Event.customer_id == customer_id,
                                            Event.kind == "do_not_contact").limit(1)) is not None


def active_grant(db, task):
    grant = authorized_followup(db, grant_id=task.grant_id, store_id=task.store_id, customer_id=task.customer_id)
    if grant and grant.followup_channel == task.channel and not dnd(db, task.store_id, task.customer_id):
        return grant
    return None


def lock_authority(db, customer_id, grant_id):
    # Shared by create, state changes and dispatch. This serializes a store stop
    # against another grant for the same customer and also fences grant revocation.
    db.scalar(select(User.id).where(User.id == customer_id).with_for_update())
    db.scalar(select(Grant.id).where(Grant.id == grant_id).with_for_update())


def lock_task(db, task_id, store_id=None):
    query = select(Task.customer_id, Task.grant_id).where(Task.id == task_id)
    if store_id is not None:
        query = query.where(Task.store_id == store_id)
    refs = db.execute(query).first()
    if not refs:
        return None
    lock_authority(db, *refs)
    return fresh(db, Task, task_id, lock=True)


def set_owner(task, staff):
    task.owner_role = staff.role if staff else "manager"
    task.owner_staff_id = staff.id if staff else None
    task.owner_technician_id = staff.technician_id if staff and staff.role == "technician" else None


def log_event(db, task, kind, *, actor_id=None, key=None, digest=None, note="", next_at=None):
    db.add(Event(task_id=task.id, store_id=task.store_id, customer_id=task.customer_id, kind=kind,
                 actor_id=actor_id, owner_staff_id=task.owner_staff_id, version=task.version,
                 request_key=key, request_hash=digest, note=note, next_at=next_at))


def reconcile(db, task):
    grant = active_grant(db, task)
    if task.status not in OPEN:
        return grant
    if not grant:
        task.status = "stopped"
        task.due_at = None
        task.version += 1
        log_event(db, task, "authority_ended")
        db.flush()
        return None
    if not staff_for_store(db, task.owner_staff_id, task.store_id, role=task.owner_role,
                           technician_id=task.owner_technician_id, keep_assignment=True):
        fallback = store_manager(db, task.store_id, task.created_by)
        if task.owner_role != "manager" or task.owner_staff_id != (fallback.id if fallback else None):
            set_owner(task, fallback)
            task.version += 1
            log_event(db, task, "returned_to_manager")
            db.flush()
    return grant


def member_label(user):
    name = re.sub(r"[0-9][0-9 +()-]{6,}[0-9]", "", user.nickname or "").strip() if user else ""
    return name[:64] or (f"顾客 {user.id}" if user else "顾客")


def summary(db, task, grant, actor):
    owner = db.get(Staff, task.owner_staff_id) if task.owner_staff_id else None
    authorized = grant is not None and task.status != "stopped"
    last_contact = db.scalar(select(Event.kind).where(Event.task_id == task.id,
        Event.kind.in_(("not_reached", "awaiting_reply", "replied"))).order_by(Event.version.desc()).limit(1)) if authorized else None
    return {
        "id": task.id, "version": task.version, "status": task.status, "due_at": utc(task.due_at),
        "last_contact_result": last_contact,
        "owner_label": owner.name if owner else "本店店长待接手", "owner_role": task.owner_role,
        "owned": actor.id == task.owner_staff_id, "available": authorized,
        "member_label": member_label(db.get(User, task.customer_id)) if authorized else "",
        "reason": task.reason if authorized else "", "channel": task.channel if authorized else None,
    }


OPENING_TOPICS = {
    "quiet": ("安静", "交流", "沟通"), "chat": ("聊天", "交流", "沟通"),
    "lighter": ("力度", "力道", "轻重"), "warmer": ("温度", "暖", "冷", "热"), "cooler": ("温度", "凉", "冷", "热"),
}

OPENINGS = {
    "quiet": "上次您提到服务时想安静一些，后来这样安排，您觉得合适吗？",
    "chat": "上次您提到服务时希望多些交流，您觉得当时的沟通合适吗？",
    "lighter": "上次您提到力度希望轻一些，后来您觉得力度合适吗？",
    "warmer": "上次您提到希望暖一些，后来您觉得温度合适吗？",
    "cooler": "上次您提到希望凉一些，后来您觉得温度合适吗？",
}


def opening_for(db, task):
    values = db.scalars(select(TechnicianServiceHandoff.value).where(
        TechnicianServiceHandoff.grant_id == task.grant_id, TechnicianServiceHandoff.store_id == task.store_id,
        TechnicianServiceHandoff.customer_id == task.customer_id, TechnicianServiceHandoff.confirmed_at <= now(),
        TechnicianServiceHandoff.expires_at > now()).order_by(TechnicianServiceHandoff.confirmed_at.desc(),
                                                               TechnicianServiceHandoff.id.desc()))
    return next((OPENINGS[value] for value in values if value in OPENINGS and
                 any(word in task.reason for word in OPENING_TOPICS[value])),
                "您好，上次和您约好想问问，那次服务之后您感觉怎么样？")


def detail(db, task, grant, actor):
    if not grant or task.status == "stopped":
        fail(410, "FOLLOWUP_AUTHORITY_ENDED", "本次联系授权已结束")
    item = summary(db, task, grant, actor)
    events = db.scalars(select(Event).where(Event.task_id == task.id, Event.kind.notin_(("matched", "opening_draft"))).order_by(Event.version)).all()
    item["history"] = [{"actor_label": db.get(Staff, e.actor_id).name if e.actor_id else "", "kind": e.kind, "note": e.note, "next_at": utc(e.next_at),
                        "created_at": utc(e.created_at)} for e in events]
    if item["owned"] and task.status in OPEN:
        item["opening"] = opening_for(db, task)
        if task.channel == "phone":
            item["contact"] = grant.followup_contact
    return item


def request_key(value):
    key = (value or "").strip()
    if key.startswith("ai-draft-") or not 8 <= len(key) <= 96:
        fail(400, "FOLLOWUP_REQUEST_KEY_REQUIRED", "请携带本次操作的请求编号")
    return key


def fingerprint(action, subject, body):
    payload = body.model_dump(mode="json")
    if action == "create" and payload.get("reason_topic") is None:
        payload.pop("reason_topic", None)
    for field in ("due_at", "next_at"):
        value = getattr(body, field, None)
        if value:
            payload[field] = value.astimezone(UTC).isoformat()
    data = json.dumps([action, subject, payload], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def receipt(task_id, version):
    return {"id": task_id, "version": version}


def replay(db, actor, key, digest):
    event = db.scalar(select(Event).where(Event.store_id == actor.store_id, Event.actor_id == actor.id,
                                          Event.request_key == key))
    if event is None:
        return None
    if event.request_hash != digest:
        fail(409, "FOLLOWUP_KEY_REUSED", "这个请求编号已用于另一项操作")
    return receipt(event.task_id, event.version)


def create(db, actor, role, body, key, digest):
    query = select(Grant.customer_id).where(Grant.id == body.grant_id, Grant.store_id == actor.store_id)
    if role == "technician":
        query = query.where(Grant.staff_id == actor.id, Grant.technician_id == actor.technician_id)
    customer_id = db.scalar(query)
    if not customer_id:
        missing()
    lock_authority(db, customer_id, body.grant_id)
    check_actor(db, actor, lock=True)
    grant = authorized_followup(db, grant_id=body.grant_id, store_id=actor.store_id, customer_id=customer_id)
    if not grant or dnd(db, actor.store_id, customer_id):
        fail(409, "FOLLOWUP_CONSENT_REQUIRED", "顾客当前未授权本店就这次服务联系")
    if not utc(grant.customer_confirmed_at) <= body.due_at <= utc(grant.followup_expires_at):
        fail(422, "FOLLOWUP_TIME_OUTSIDE_CONSENT", "约定时间须在本次授权期限内")
    previous = replay(db, actor, key, digest)
    if previous:
        return previous
    task = db.scalar(select(Task).where(Task.store_id == actor.store_id, Task.grant_id == grant.id))
    if task:
        topic_label = db.scalar(select(Event.note).where(Event.task_id == task.id, Event.kind == "created"))
        if ((task.reason, utc(task.original_due_at)) != (body.reason, body.due_at)
                or (body.reason_topic and topic_label != TOPICS[body.reason_topic])):
            fail(409, "FOLLOWUP_ALREADY_EXISTS", "本次服务已有回访约定，请打开已有回访")
        log_event(db, task, "matched", actor_id=actor.id, key=key, digest=digest)
        return receipt(task.id, task.version)
    task = Task(id=str(uuid4()), store_id=actor.store_id, customer_id=customer_id, grant_id=grant.id,
                created_by=actor.id, reason=body.reason, channel=grant.followup_channel, status="pending",
                original_due_at=body.due_at, due_at=body.due_at, version=1)
    owner = source_owner(db, grant) or store_manager(db, actor.store_id, actor.id)
    if owner is None:
        fail(409, "FOLLOWUP_OWNER_REQUIRED", "本店暂无可接手的在岗负责人")
    set_owner(task, owner)
    db.add(task)
    db.flush()
    log_event(db, task, "created", actor_id=actor.id, key=key, digest=digest, next_at=body.due_at,
              note=TOPICS.get(body.reason_topic, ""))
    return receipt(task.id, task.version)


def change(db, actor, role, task_id, action, body, key, digest):
    task = lock_task(db, task_id, actor.store_id)
    if not task:
        missing()
    check_actor(db, actor, lock=True)
    # Immutable receipts may be returned to the original actor after a handoff.
    previous = replay(db, actor, key, digest)
    if previous:
        return previous
    grant = reconcile(db, task)
    if role != "manager" and task.owner_staff_id != actor.id:
        missing()
    if not grant or task.status not in OPEN:
        fail(409, "FOLLOWUP_INACTIVE", "这件回访已结束")
    if task.version != body.version:
        fail(409, "FOLLOWUP_CHANGED", "这件回访已更新，请重新打开核对")
    kind = action
    if action == "assign":
        target = staff_for_store(db, body.staff_id, task.store_id, lock=True)
        if not target:
            fail(422, "FOLLOWUP_OWNER_INVALID", "请选择本店在岗负责人")
        if task.owner_staff_id == target.id:
            fail(409, "FOLLOWUP_SAME_OWNER", "该员工已经是负责人")
        set_owner(task, target)
        note = body.reason
    elif action == "handoff":
        set_owner(task, store_manager(db, task.store_id, task.created_by))
        note = body.reason
    else:
        if task.owner_staff_id != actor.id:
            fail(403, "FOLLOWUP_OWNER_REQUIRED", "只有当前负责人可以登记结果")
        if body.next_at and not now() < body.next_at <= utc(grant.followup_expires_at):
            fail(422, "FOLLOWUP_TIME_OUTSIDE_CONSENT", "下次约定须晚于现在且在本次授权期限内")
        kind = body.outcome
        task.status = ("stopped" if kind == "do_not_contact" else
                       "pending" if kind == "not_reached" or (kind == "replied" and body.next_at) else kind)
        task.due_at = body.next_at
        note = body.note
    task.version += 1
    log_event(db, task, kind, actor_id=actor.id, key=key, digest=digest, note=note, next_at=task.due_at)
    db.flush()
    return receipt(task.id, task.version)
