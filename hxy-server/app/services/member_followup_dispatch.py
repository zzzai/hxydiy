"""Deliver one generic, person-bound reminder for each due follow-up revision."""

from collections import Counter
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.models import Store
from app.core.workbench_scope import store_enabled
from app.models.member_followup import MemberFollowupDelivery as Delivery, MemberFollowupTask as Task
from app.models.staff_external_identity import StaffExternalIdentity
from app.services import member_followups as follow
from app.services.wecom_staff import ATTEMPT_TTL, WecomMessageReceipt, WecomMessageRejected, WecomProviderError, get_wecom_provider, local_binding


def current_binding(db, task, *, lock=False):
    staff = follow.staff_for_store(db, task.owner_staff_id, task.store_id, role=task.owner_role,
                                  technician_id=task.owner_technician_id, lock=lock)
    if not staff:
        return None
    query = select(StaffExternalIdentity).where(
        StaffExternalIdentity.provider == "wecom", StaffExternalIdentity.corp_id == settings.wecom_corp_id,
        StaffExternalIdentity.status == "active", StaffExternalIdentity.store_id == task.store_id,
        StaffExternalIdentity.staff_id == staff.id, StaffExternalIdentity.provider_verified_at.is_not(None),
    ).execution_options(populate_existing=True)
    identity = db.scalar(query.with_for_update() if lock else query)
    if identity:
        try:
            local_binding(db, identity)
        except HTTPException:
            return None
    return identity


def due(task):
    return task.status in follow.OPEN and task.due_at is not None and follow.utc(task.due_at) <= follow.now()


def claim(db, task_id):
    task = follow.lock_task(db, task_id)
    if not settings.member_followup_delivery_enabled or not settings.wecom_staff_enabled or not task or not store_enabled("followups", task.store_id):
        return None, "disabled"
    if not follow.reconcile(db, task) or not due(task):
        return None, "not_due_or_stopped"
    existing = db.scalar(select(Delivery).where(Delivery.task_id == task.id, Delivery.task_version == task.version))
    if existing and existing.state != "suppressed":
        return None, "already_claimed"
    identity = current_binding(db, task, lock=True)
    if not identity:
        return None, "no_verified_binding"
    # A suppressed reservation never reached message/send; only that state is retryable.
    delivery = existing or Delivery(id=str(uuid4()), task_id=task.id, task_version=task.version)
    delivery.staff_id = task.owner_staff_id
    delivery.binding_id = identity.id
    delivery.binding_version = identity.binding_version
    delivery.state = "claimed"
    db.add(delivery)
    return delivery.id, "claimed"


def send_claim(db, task_id, notice_id, provider):
    task = follow.lock_task(db, task_id)
    delivery = follow.fresh(db, Delivery, notice_id, lock=True)
    if delivery.state != "claimed":
        return delivery.state
    if not settings.member_followup_delivery_enabled or not settings.wecom_staff_enabled or not store_enabled("followups", task.store_id):
        delivery.state = "suppressed"
        return delivery.state
    grant = follow.reconcile(db, task)
    identity = current_binding(db, task, lock=True) if grant and due(task) else None
    if (not identity or task.version != delivery.task_version or task.owner_staff_id != delivery.staff_id
            or identity.id != delivery.binding_id or identity.binding_version != delivery.binding_version):
        delivery.state = "suppressed"
        return delivery.state
    # The durable claim precedes the provider call. An ambiguous receipt or a
    # crash is never retried by a competing worker. Hold the authority locks
    # until the send finishes, so a concurrent withdrawal cannot slip past it.
    if not timedelta(0) <= follow.now() - follow.utc(identity.provider_verified_at) < timedelta(seconds=ATTEMPT_TTL):
        try:
            provider.verify_member(identity.userid)
        except WecomProviderError:
            delivery.state = "suppressed"
            return delivery.state
        identity.provider_verified_at = follow.now()
    path = "/technician/store/wecom" if task.owner_role == "manager" else "/technician/wecom"
    url = settings.h5_public_base_url.rstrip("/") + path + "?followup=" + delivery.id
    try:
        result = provider.send_textcard([identity.userid], "荷小悦 · 到期回访", "你有一条已到期的服务回访。", url, "打开回访")
        if isinstance(result, WecomMessageReceipt) and result.status == "accepted" and result.accepted_count == 1 and result.invalid_count == 0:
            delivery.state = "accepted"
        elif isinstance(result, WecomMessageReceipt) and result.accepted_count == 0:
            delivery.state = "rejected"
        else:
            delivery.state = "unknown"
    except WecomMessageRejected:
        delivery.state = "rejected"
    except Exception:
        delivery.state = "unknown"
    return delivery.state


def dispatch_due_followups(session_factory=SessionLocal, provider=None, batch_size=100):
    """Reconcile original-store ownership; send to one verified employee per due revision."""
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    if not settings.member_followup_delivery_enabled or not settings.wecom_staff_enabled:
        return {"disabled": 1}
    with session_factory() as db:
        stores = [store_id for store_id in db.scalars(select(Store.id).where(Store.status == "open"))
                  if store_enabled("followups", store_id)]
    if not stores:
        return {"disabled": 1}
    provider = provider or get_wecom_provider()
    counts = Counter()
    cursor = ""
    while True:
        with session_factory() as db:
            ids = list(db.scalars(select(Task.id).where(Task.store_id.in_(stores), Task.status.in_(follow.OPEN), Task.id > cursor)
                                  .order_by(Task.id).limit(batch_size)))
        if not ids:
            return dict(counts)
        for task_id in ids:
            with session_factory() as db:
                notice_id, status = claim(db, task_id)
                db.commit()
            if notice_id:
                with session_factory() as db:
                    status = send_claim(db, task_id, notice_id, provider)
                    db.commit()
            counts[status] += 1
        cursor = ids[-1]
