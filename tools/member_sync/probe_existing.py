"""Print only existing source keys; run inside the API container with a read-only transaction."""
from datetime import datetime, timezone
import json
from sqlalchemy import select, text
from app.models import MembershipCard, Store, AuditLog
from scripts.import_member_cards import SessionLocal

TARGET_STORE_ID = 1
shop_id, store_code = {1: (1581453, "hxy-anyang-ziwei-001"),
                       2: (1582031, "hxy-anyang-huafu-002")}[TARGET_STORE_ID]
SCOPE = {"tenant_id": 1581452, "shop_id": shop_id, "store_id": TARGET_STORE_ID,
         "source": "meiguanjia_export", "store_code": store_code}

with SessionLocal() as db:
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    db.execute(text("SET LOCAL statement_timeout = '15s'"))
    if db.scalar(text("SHOW transaction_read_only")) != "on":
        raise RuntimeError("readonly_transaction_required")
    store = db.get(Store, TARGET_STORE_ID)
    if store is None or store.store_code != SCOPE["store_code"]:
        raise RuntimeError("store_identity_mismatch")
    rows = db.execute(select(MembershipCard.store_id, MembershipCard.source_card_key)
                      .where(MembershipCard.source == SCOPE["source"])).all()
    if any(row.store_id not in (1, 2) for row in rows):
        raise RuntimeError("source_store_conflict")
    keys = sorted(row.source_card_key for row in rows if row.store_id == TARGET_STORE_ID)
    first = not keys and TARGET_STORE_ID == 2 and db.scalar(select(AuditLog.id).where(
        AuditLog.action == "member_card_batch_applied", AuditLog.store_id == TARGET_STORE_ID).limit(1)) is None
    if len(keys) != len(set(keys)) or (not keys and not first):
        raise RuntimeError("invalid_existing_keyset")
    db.rollback()
print(json.dumps({"scope": SCOPE, "observed_at_utc": datetime.now(timezone.utc).isoformat(),
                  "empty_store_verified": first, "source_keys": keys, "source_cards": len(keys), "business_writes": 0, "transaction_read_only": True},
                 sort_keys=True))
