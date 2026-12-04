"""Read the branch-scoped supply feed without sharing upstream credentials with the app."""
import json
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.api.admin import _current_staff
from app.api.admin_v2 import _require_admin
from app.db.session import get_db
from app.models import Store
from app.services.manager_supply_snapshot import MAX_BYTES, STORE_MAP, snapshot_stale, timestamp, validate_snapshot

router = APIRouter(prefix="/admin/v2/manager/supply", tags=["manager-supply"])
SNAPSHOT = Path("/var/lib/hxy-manager-shelf/shelf.json")


@lru_cache(maxsize=1)
def _read(path, inode, mtime, size):
    if size <= 0 or size > MAX_BYTES:
        raise ValueError("Invalid snapshot size")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Snapshot exceeds limit")
    return validate_snapshot(json.loads(raw))


@router.get("/shelf")
def manager_shelf(summary: bool = False, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    if not staff.store_id:
        raise HTTPException(403, detail="请以有门店归属的工作台账号查看。")
    store = db.get(Store, staff.store_id)
    if store is None:
        raise HTTPException(404, detail="门店不存在")
    return shelf_for_store(store, summary)


def shelf_for_store(store: Store, summary: bool = False):
    result = {"store_id":store.id, "store_code":store.store_code, "available":False,
              "as_of":None, "stale":False, "products":[], "orders":[], "warehouse_returns":None}
    if store.store_code not in STORE_MAP:
        return result
    try:
        stat = SNAPSHOT.stat()
        data = _read(SNAPSHOT, stat.st_ino, stat.st_mtime_ns, stat.st_size)
        now = datetime.now(UTC)
        observed = timestamp(data["as_of"])
        age = now - observed
        if age < timedelta(minutes=-3):
            raise ValueError("Invalid collection time")
    except (OSError, ValueError, TypeError, OverflowError, RecursionError):
        return result
    branch = data["stores"][store.store_code]
    orders = branch["orders"]
    stale = snapshot_stale(observed, now)
    return {**result, "available":True,"as_of":data["as_of"],"stale":stale,
            "warehouse_returns":None if summary or stale else branch.get("warehouse_returns"),
            "products":[] if summary else data["products"],
            "orders":[{**row, "lines":[]} for row in orders if row["status"] in {"SHIPPED","PARTIALLY_SHIPPED"}] if summary else orders}
