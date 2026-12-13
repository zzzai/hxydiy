"""Produce one statically scoped, hash-pinned runtime per authorized store."""
import hashlib
from pathlib import Path
import re

HOLD = Path("/root/hxy-diy-private-operations/member-sync-agent/huafu-hold.sha256")

ZIWEI = "3f30e71c3909725e255d8ae7c41362e8f65938cbef384062261dc0c9faf23925"
HUAFU = "a6c2c10cce3519359e3fe53158fe9e0f0dde6fca7b562a0779393f187966dfa2"


def bind(name, data, store, hold_file=HOLD):
    if store not in ("ziwei", "huafu"):
        raise ValueError("unknown_store")
    if name == "batch/import_member_card_batch.py" and hashlib.sha256(data).hexdigest() != ZIWEI:
        raise ValueError("unreviewed_card_guard")
    if store == "ziwei":
        return data

    def replace(old, new, count=1):
        nonlocal data
        if data.count(old) != count:
            raise ValueError("store_binding_drift:" + name)
        data = data.replace(old, new)

    if name in ("probe_existing.py", "contracts.py"):
        replace(b"TARGET_STORE_ID = 1\n", b"TARGET_STORE_ID = 2\n")
    if name == "contracts.py":
        token = hold_file.read_bytes().strip()
        if not re.fullmatch(b"[a-f0-9]{64}", token):
            raise ValueError("invalid_huafu_hold")
        replace(b'HELD_DIGEST = None', b'HELD_DIGEST = "' + token + b'"')
    if name in ("member_financial_import.py", "batch/import_member_card_batch.py"):
        replace(b'STORE_CODE = "hxy-anyang-ziwei-001"', b'STORE_CODE = "hxy-anyang-huafu-002"')
        replace(b"STORE_ID = 1\n", b"STORE_ID = 2\n")
    if name == "batch/import_member_card_batch.py":
        replace(b'== "1581453"', b'== "1582031"', 2)
        if hashlib.sha256(data).hexdigest() != HUAFU:
            raise ValueError("unreviewed_store_guard")
    if name in ("controlled_batch.py", "batch/prepare_current_batch.py",
                "batch/verify_backup_recovery.py", "batch/verify_batch_database.py"):
        replace(ZIWEI.encode(), HUAFU.encode())
    return data
