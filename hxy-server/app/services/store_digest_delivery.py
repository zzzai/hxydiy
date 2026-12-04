"""At-most-once, store-scoped operational digests. Customer contact is outside this channel."""
from collections import Counter
from datetime import UTC, date, timedelta
from zoneinfo import ZoneInfo
from hashlib import sha256
from html import escape
from urllib.parse import urlencode

from sqlalchemy import select

from app.core.config import settings
from app.models import AuditLog, Store
from app.services.technician_service_feedback import audit
from app.services.wecom_notify import verified_manager_bindings
from app.services.wecom_staff import WecomMessageRejected, WecomProviderError, get_wecom_provider

TOPICS = {"member_strategy":"查看会员策略", "stock_alert":"查看货架"}
CLAIM = "store_digest_claim"
RECEIPT = "store_digest_receipt"


def lock_store(db, store_id):
    # PostgreSQL serializes on one branch row. SQLite has no FOR UPDATE.
    if db.get_bind().dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    return db.scalar(select(Store.id).where(Store.id == store_id).with_for_update()) is not None


def audit_exists(db, store_id, action, key):
    return db.scalar(select(AuditLog.id).where(AuditLog.store_id == store_id, AuditLog.action == action,
                                               AuditLog.entity_type == "store_digest", AuditLog.entity_id == key).limit(1)) is not None


def key_for(store_id, topic, day, staff_id):
    return sha256(f"v1|{store_id}|{topic}|{day.isoformat()}|{staff_id}".encode()).hexdigest()


def deliver_store_digest(factory, *, store_id, topic, business_day, content_key, title, description, provider=None):
    if topic not in TOPICS or not isinstance(business_day, date):
        raise ValueError("Unknown digest scope")
    if not description.strip() or not title.strip() or not content_key or len(content_key) > 128:
        return {}
    if not settings.wecom_staff_enabled or not settings.h5_public_base_url.startswith("https://"):
        return {"disabled":1}
    with factory() as db:
        targets = [(i.id, i.staff_id, i.binding_version) for i in verified_manager_bindings(db, store_id)]
    counts = Counter()
    address = settings.h5_public_base_url.rstrip("/") + "/technician/store/wecom?" + urlencode({"digest":topic})
    for identity_id, staff_id, version in targets:
        key = key_for(store_id, topic, business_day, staff_id)
        context = {"day":business_day.isoformat(), "topic":topic, "content":content_key,
                   "binding":identity_id, "binding_version":version}
        with factory.begin() as db:
            if not lock_store(db, store_id):
                break
            if audit_exists(db, store_id, CLAIM, key):
                counts["duplicate"] += 1
                continue
            if not any(i.id == identity_id and i.binding_version == version and i.staff_id == staff_id
                       for i in verified_manager_bindings(db,store_id)):
                counts["revoked"] += 1
                continue
            audit(db,"system","store-digest",store_id,CLAIM,"store_digest",key,**context)
        state = "revoked"
        with factory() as db:
            recipient = next((i.userid for i in verified_manager_bindings(db,store_id)
                              if i.id == identity_id and i.staff_id == staff_id and i.binding_version == version), None)
        if recipient:
            try:
                receipt = (provider or get_wecom_provider()).send_textcard(
                    [recipient], title, escape(description), address, TOPICS[topic])
                state = "accepted" if receipt.accepted_count == 1 else "rejected"
            except WecomMessageRejected:
                state = "rejected"
            except WecomProviderError:
                state = "unknown"
        with factory.begin() as db:
            audit(db,"system","store-digest",store_id,RECEIPT,"store_digest",key,state=state,**context)
        counts[state] += 1
    return dict(counts)


def latest_store_digest(db, store_id, topic, staff_id, at):
    day = at.astimezone(ZoneInfo("Asia/Shanghai")).date()
    key = key_for(store_id, topic, day, staff_id)
    record = db.scalar(select(AuditLog).where(AuditLog.store_id == store_id,
        AuditLog.entity_type == "store_digest", AuditLog.entity_id == key,
        AuditLog.action.in_((CLAIM,RECEIPT))).order_by(AuditLog.id.desc()).limit(1))
    if not record:
        return "not_sent"
    if record.action == RECEIPT:
        return record.detail.get("state","unknown")
    claimed = record.created_at if record.created_at.tzinfo else record.created_at.replace(tzinfo=UTC)
    return "unknown" if at - claimed >= timedelta(minutes=10) else "processing"
