"""Check shelf store scope and the weekly as-of cutoff."""
from datetime import UTC, date, datetime, timedelta
import json
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api import manager_supply
from app.db.session import Base
from app.models import DailyMeetingSession, Store
from app.services.manager_supply_snapshot import FORMAT, STORE_MAP
from app.services.meeting_weekly import summarize_meeting_week
from test_member_followups import env, header


def snapshot(stamp):
    return {"format": FORMAT, "as_of": stamp.isoformat(),
            "products": [{"code": "soap", "name": "香皂", "unit": "块", "spec": "", "category": "耗材", "image": None}],
            "stores": {k: {"source_code": v[0], "orders": [{"number": v[0]+"-test", "status": "SHIPPED",
                      "updated_at": stamp.isoformat(), "lines": [{"code": "soap", "name": "香皂", "unit": "块",
                      "ordered": 3, "shipped": 2}]}]} for k, v in STORE_MAP.items()}}


def test_http_shelf_store_permissions_summary_and_source_loss(env, monkeypatch, tmp_path):
    client, factory, _ = env
    client.app.include_router(manager_supply.router, prefix="/api/v1")
    path = tmp_path / "shelf.json"
    monkeypatch.setattr(manager_supply, "SNAPSHOT", path)
    url = "/api/v1/admin/v2/manager/supply/shelf"
    with factory.begin() as db:
        for store_id, code in enumerate(STORE_MAP, 1):
            db.get(Store, store_id).store_code = code
    assert client.get(url).status_code == 401
    assert client.get(url, headers=header(11)).status_code == 403
    assert not client.get(url, headers=header(1)).json()["available"]
    now = datetime.now(UTC)
    path.write_text(json.dumps(snapshot(now)))
    for store_id, code in enumerate(STORE_MAP, 1):
        data = client.get(url, headers=header(store_id)).json()
        assert data["available"] and not data["stale"] and data["store_code"] == code
        assert [r["number"] for r in data["orders"]] == [STORE_MAP[code][0]+"-test"]
        assert data["products"][0]["unit"] == "块"
        summary = client.get(url+"?summary=true", headers=header(store_id)).json()
        assert summary["products"] == [] and summary["orders"][0]["lines"] == []
    path.write_text(json.dumps(snapshot(now - timedelta(days=2))))
    assert client.get(url, headers=header(1)).json()["stale"]
    broken = snapshot(now)
    broken["stores"][next(iter(STORE_MAP))]["orders"][0]["phone"] = "not-projected"
    path.write_text(json.dumps(broken))
    result = client.get(url, headers=header(1)).json()
    assert not result["available"] and result["orders"] == [] and result["as_of"] is None


def test_weekly_store_days_replay_only_available_decisions():
    start = date(2026, 12, 7)
    monday = datetime(2026, 12, 7, tzinfo=UTC)
    cutoff = monday + timedelta(days=6)
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        def add(store, days, quality, *, fault=False, late=False):
            when = monday + timedelta(days=days)
            later_review = [{"decision": "valid", "at": (cutoff+timedelta(hours=1)).isoformat()}] if late else []
            db.add(DailyMeetingSession(capture_id=str(uuid4()),store_id=store,staff_id=1,business_date=when.date(),
                created_at=when,retention_until=when+timedelta(days=90),saved_at=when if quality!="open" else None,
                status="saved" if quality!="open" else "open",quality="valid" if late else (quality if quality!="open" else "pending"),
                original_result={"at": when.isoformat(), "verdict":quality} if quality!="open" else None,
                reviews=later_review, technical_issues=[{"code":"local_storage","at":when.isoformat()}] if fault else []))
        add(1, 0, "valid"); add(1, 0, "invalid"); add(1, 1, "review", late=True); add(1, 2, "open", fault=True)
        add(1, 3, "invalid"); add(2, 1, "valid")
        db.commit()
        assert summarize_meeting_week(db,1,start,cutoff) == {
            "observed":4,"valid":1,"review":1,"technical":1,"other":1,"issue_records":1}
        assert summarize_meeting_week(db,2,start,cutoff)["valid"] == 1
        assert summarize_meeting_week(db,1,start,cutoff+timedelta(hours=2))["valid"] == 2
    engine.dispose()

def test_daily_shelf_freshness_uses_shanghai_rollover_and_completion_grace():
    from app.services.manager_supply_snapshot import snapshot_stale
    yesterday = datetime.fromisoformat("2026-12-03T06:01:00+08:00")
    assert not snapshot_stale(yesterday, datetime.fromisoformat("2026-12-04T06:29:59+08:00"))
    assert snapshot_stale(yesterday, datetime.fromisoformat("2026-12-04T06:30:00+08:00"))
    assert not snapshot_stale(datetime.fromisoformat("2026-12-04T06:01:00+08:00"),
                              datetime.fromisoformat("2026-12-04T23:59:00+08:00"))
