import json
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import Base
from app.models import DailyAreaPhoto, DailyAreaPhotoReview, DailyStoreCheckin, MediaAsset, Store
from app.models.member_consumption import MembershipConsumptionBatch as Batch
from app.services.operating_review import STORE_CODES, _cohort, operating_review


def at(day, hour=10):
    return datetime(2026, 12, day, hour, tzinfo=UTC) - timedelta(hours=8)


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        for index, code in enumerate((*STORE_CODES, "not-the-pilot"), 1):
            session.add(Store(id=index, store_code=code, name=f"Shop {index}", address="private", status="open"))
        session.commit()
        yield session
    engine.dispose()


def batch(key, end, created, **overrides):
    values = dict(batch_key=key, store_id=1, source=settings.member_source, page_count=1, status="applied",
                  coverage_gaps={"missing": True}, last_page_complete=True, observed_at=created, created_at=created,
                  query_range_start=at(1, 0), query_range_end=end, evidence_ref="secret",
                  source_snapshot_sha256="1"*64, manifest_sha256="2"*64)
    return Batch(**{**values, **overrides})


def test_replay_does_not_move_a_late_recovery_into_the_morning(db):
    db.add_all([batch("old", at(10, 0), at(10, 2)),
                batch("recovery", at(12, 0), at(12, 15), observed_at=at(12, 8)),
                batch("future", at(13, 0), at(13, 1)),
                batch("blocked", at(12, 0), at(12, 6), status="blocked"),
                batch("other", at(12, 0), at(12, 3), source="different")])
    db.commit()
    statements = []
    event.listen(db.bind, "before_cursor_execute", lambda conn, cur, sql, *args: statements.append(sql))
    assert operating_review(db, at(11, 9))["stores"][0]["membership"]["current"]["state"] == "before_check"
    assert operating_review(db, at(11))["stores"][0]["membership"]["current"]["state"] == "late"
    review = operating_review(db, at(12, 17))
    assert len(review["stores"]) == 2
    a, b = [store["membership"] for store in review["stores"]]
    assert a["partial"] and a["current"]["state"] == "on_time"
    assert a["current"]["through"] == "2026-12-11"
    assert len(a["checks"]) == 7 and a["checks"][-1]["days_behind"] == 2
    assert b["current"]["state"] == "unknown" and b["current"]["days_behind"] is None
    assert not any(v in json.dumps(review) for v in ("private", "secret", "11111111", "22222222"))
    assert statements and all(sql.lstrip().upper().startswith("SELECT ") for sql in statements)


def test_no_false_green_from_incomplete_or_future_window(db):
    db.add_all([batch("good", at(10, 0), at(10, 3)),
                batch("last", at(12, 0), at(12, 2), last_page_complete=False),
                batch("future", at(18, 0), at(12, 3), store_id=2)])
    db.commit()
    a, b = [s["membership"] for s in operating_review(db, at(12))["stores"]]
    assert a["current"]["state"] == b["current"]["state"] == "incomplete"
    assert a["current"]["through"] == "2026-12-09"
    assert a["cohort"] is b["cohort"] is None


def test_additional_dates_exclude_backfills_disappearances_and_conflicts():
    baseline = dict(start="2026-12-01", through="2026-12-03", newer_incomplete=False)
    current = {**baseline, "through": "2026-12-11"}
    d1, d2, d4 = [date(2026, 12, d) for d in (1, 2, 4)]
    old = (baseline, {k: {d1} for k in range(6)}, {5})
    new = {0: {d1, d4}, 1: {d1}, 2: {d1, d2}, 3: {d1, d4}}
    result = _cohort(old, (current, new, {3}))
    assert [result[k] for k in ("initial", "additional", "still_one", "excluded")] == [5, 1, 1, 3]
    assert _cohort(old, ({**current, "start": "2026-12-02"}, new, set())) is None


def test_compare_original_ai_across_weeks_not_retake_or_manual_or_extra_slots(db):
    for cid, day in enumerate((2, 9, 10), 1):
        db.add(DailyStoreCheckin(id=cid, store_id=2, manager_staff_id=1, business_date=at(day).date(),
               created_at=at(day), status="draft" if cid == 3 else "submitted",
               submitted_at=None if cid == 3 else at(day), checklist_version=2 if cid == 1 else 3))
    for index, (area, old, new) in enumerate([
        ("cashier", "fix", "fix"), ("water_room", "retake", "fix"), ("restroom", "fix", "fix"),
        ("foot_area", "fix", "fix"), ("rest_area", "fix", "fix"), ("cashier", "pass", "fix"),
    ]):
        for cid, value in enumerate((old, new), 1):
            key = index * 2 + cid
            created = at(2 if cid == 1 else 9)
            db.add(MediaAsset(id=key, store_id=1 if index == 3 and cid == 2 else 2, object_key=str(key),
                   original_name="private", content_type="image/jpeg", size_bytes=1,
                   purpose="daily_area", media_type="image", created_at=created))
            db.add(DailyAreaPhoto(id=key, checkin_id=cid, area=area, media_id=key,
                   slot=2 if index == 5 else 1, created_by_staff_id=1, created_at=created))
            manual = key == 1
            db.add(DailyAreaPhotoReview(photo_id=key, media_id=key, state="done", model="demo",
                   rubric="changed" if key == 6 else "standard", result={"verdict": value},
                   manual_verdict="pass" if manual else None, manual_at=created if manual else None,
                   created_at=created, finished_at=at(13) if key == 10 else created))
    db.commit()
    first, second = [s["inspection"] for s in operating_review(db, at(12))["stores"]]
    assert not first["dates"] and second["dates"] == ["2026-12-09", "2026-12-02"]
    assert second["repeated"] == ["收银台"]
    areas = {item["area"]: item for item in second["areas"]}
    assert areas["收银台"]["earlier_manual"] == ["pass"] and not areas["收银台"]["latest_manual"]
    assert areas["打水房"]["earlier"] == "retake" and areas["仓库"]["earlier"] is None
    assert areas["足疗区"]["latest"] == areas["休息区"]["latest"] == "unknown"
    assert operating_review(db, at(13))["stores"][1]["inspection"]["repeated"] == ["收银台", "休息区"]
