"""Exercise the agenda through HTTP with two synthetic store managers."""
from datetime import timedelta

from sqlalchemy import select

from app.api import manager_daily
from app.api.manager_today import router
from app.db.session import Base
from app.models import DailyAreaPhoto, DailyStoreCheckin, MediaAsset, Staff, StaffScopeAssignment, Store
from app.domain.staff_workspaces import create_scoped_token
from test_member_followups import Event, Grant, PHONE, Task, env, header, make, now

PATH = "/api/v1/admin/v2/manager/today"


def test_today_is_read_only_and_scoped(env):
    client, sessions, provider = env
    client.app.include_router(router, prefix="/api/v1")
    client.app.include_router(manager_daily.router, prefix="/api/v1")
    Base.metadata.create_all(sessions.kw["bind"])
    first, second = make(env), make(env, 201, 2)
    with sessions.begin() as db:
        db.get(Store, 2).store_code = "hxy-anyang-huafu-002"
    one = client.get(PATH, headers=header(1))
    assert one.status_code == 200, one.text
    assert "no-store" in one.headers["cache-control"]
    assert [f["id"] for f in one.json()["followups"]] == [first]
    assert PHONE not in one.text and len(one.json()["areas"]) == 6
    two = client.get(PATH, headers=header(2))
    assert [f["id"] for f in two.json()["followups"]] == [second]
    assert len(two.json()["areas"]) == 12
    for store, count in [(1, 6), (2, 12)]:
        daily = client.get(PATH.replace("/today", "/daily"), params={"read_only": True}, headers=header(store))
        assert daily.status_code == 200, daily.text
        assert daily.json()["checkin_id"] is None and len(daily.json()["areas"]) == count
    assert client.get(PATH + "?store_id=2", headers=header(1)).status_code == 422
    assert client.get(PATH, headers=header(11)).status_code == 403
    with sessions.begin() as db:
        db.get(Grant, 101).revoked_at = now()
        initial_events = len(db.scalars(select(Event)).all())
    assert client.get(PATH, headers=header(1)).json()["followups"] == []
    with sessions() as db:
        assert len(db.scalars(select(Event)).all()) == initial_events
        assert db.get(Task, first).status == "pending"
        assert db.scalar(select(DailyStoreCheckin)) is None
    # A second workspace can restrict follow-ups without hiding the store checklist.
    with sessions.begin() as db:
        db.add(StaffScopeAssignment(id=101, staff_id=1, scope_type="store", scope_id=2, role="store_manager", status="active"))
        token = create_scoped_token(db.get(Staff, 1), db.get(StaffScopeAssignment, 1))
    limited = client.get(PATH, headers={"Authorization": "Bearer " + token})
    assert limited.status_code == 200 and not limited.json()["followups_available"]
    assert limited.json()["followups"] == [] and len(limited.json()["areas"]) == 6
    assert not provider.calls


def test_unsuccessful_contact_remains_pending_and_replay_safe(env):
    client, sessions, provider = env
    task_id = make(env)
    path = "/api/v1/technician/member-followups/" + task_id
    operation = {"version": 1, "outcome": "not_reached", "note": "电话无人接听"}
    denied = client.post(path + "/result", headers=header(21, "wrong-store-attempt"), json=operation)
    assert denied.status_code == 404
    response = client.post(path + "/result", headers=header(11, "scoped-attempt"), json=operation)
    assert response.status_code == 200, response.text
    assert client.post(path + "/result", headers=header(11, "scoped-attempt"), json=operation).json() == response.json()
    detail = client.get(path, headers=header(11)).json()
    assert detail["status"] == "pending" and detail["due_at"] is None
    assert detail["last_contact_result"] == "not_reached"
    assert [e["kind"] for e in detail["history"]].count("not_reached") == 1
    assert not provider.calls

def test_legacy_and_read_only_inspection_reads_preserve_expired_original(env):
    client, sessions, _ = env
    client.app.include_router(manager_daily.router, prefix="/api/v1")
    Base.metadata.create_all(sessions.kw["bind"])
    old = now() - timedelta(days=100)
    with sessions.begin() as db:
        day = DailyStoreCheckin(store_id=1, manager_staff_id=1, business_date=old.date(), created_at=old)
        media = MediaAsset(store_id=1, purpose="daily_area", media_type="image", original_name="test.jpg",
                           object_key="synthetic/old.jpg", content_type="image/jpeg", size_bytes=100)
        db.add_all([day, media])
        db.flush()
        row = DailyAreaPhoto(checkin_id=day.id, area="restroom", slot=1, media_id=media.id, created_by_staff_id=1)
        db.add(row)
        db.flush()
        ids = day.id, row.id, media.id
    route = PATH.replace("/today", "/daily")
    assert client.get(route, params={"read_only": True}, headers=header(1)).json()["checkin_id"] is None
    assert client.get(route, headers=header(1)).json()["checkin_id"] is not None
    with sessions() as db:
        assert db.get(DailyStoreCheckin, ids[0]) is not None
        assert db.get(DailyAreaPhoto, ids[1]).media_id == ids[2]
        assert db.get(MediaAsset, ids[2]).deleted_at is None
