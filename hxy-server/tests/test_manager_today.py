"""Exercise the agenda through HTTP with two synthetic store managers."""
from datetime import timedelta

from sqlalchemy import select

from app.api import manager_daily
from app.api.manager_today import router
from app.db.session import Base
from app.models import AuditLog, DailyAreaPhoto, DailyStoreCheckin, MediaAsset, Staff, StaffScopeAssignment, Store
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
    with sessions() as db:
        audits = list(db.scalars(select(AuditLog).where(AuditLog.action == "manager_view_today").order_by(AuditLog.id)))
        assert [(row.actor_id, row.store_id, row.entity_id) for row in audits] == [("1", 1, "1"), ("2", 2, "2")]
    for response, public, spa in [(one, 6, 0), (two, 8, 4)]:
        checklist = response.json()["checklist"]
        assert len({area["key"] for area in checklist}) == public + spa
        assert sum(area["group"] == "public" for area in checklist) == public
        assert sum(area["group"] == "spa" for area in checklist) == spa
        assert not any(area["photographed"] for area in checklist)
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


def test_member_insights_never_contact_or_read_another_store(env):
    from app.models import MembershipCard, User

    client, sessions, provider = env
    client.app.include_router(router, prefix="/api/v1")
    Base.metadata.create_all(sessions.kw["bind"])
    stamp = now() - timedelta(days=1)
    with sessions.begin() as db:
        for store in (1, 2):
            user = User(openid=f"jade-{store}", nickname=f"Scoped {store}", phone=f"1390000060{store:02}")
            db.add(user)
            db.flush()
            db.add(MembershipCard(user_id=user.id, store_id=store, source="meiguanjia_export",
                source_card_key=f"jade-{store}", card_type="annual", status="active", started_at=stamp,
                expires_at=stamp + timedelta(days=365), observed_at=stamp, balance_cents=0))
    path = PATH.replace("today", "member-insights")
    for store in (1, 2):
        response = client.get(path, headers=header(store))
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["store_id"] == store and payload["coverage"] is None
        assert payload["items"][0]["member"] == f"Scoped {store}"
        profile = PATH.replace("today", f"member-profile/{payload['items'][0]['id']}")
        result = client.get(profile, headers=header(store))
        assert result.status_code == 200 and result.json()["total"] == 0
        assert "no-store" in result.headers["cache-control"]
        assert client.get(profile, headers=header(3 - store)).status_code == 404
        assert client.get(profile, headers=header(11)).status_code == 403
        assert client.get(profile + "?store_id=2", headers=header(store)).status_code == 422
        assert payload["items"][0]["stage"] == "card_only" and payload["items"][0]["strategy"] == "observe"
        assert "1390000060" not in response.text and "no-store" in response.headers["cache-control"]
        assert client.get(path + "?offset=20", headers=header(store)).json()["items"] == []
        assert client.get(path + "?store_id=2", headers=header(store)).status_code == 422
    assert client.get(path, headers=header(11)).status_code == 403
    assert client.post(path, headers=header(1)).status_code == 405
    with sessions() as db:
        insight_audits = list(db.scalars(select(AuditLog).where(AuditLog.action == "manager_view_member_insights")))
        profile_audits = list(db.scalars(select(AuditLog).where(AuditLog.action == "manager_view_member_profile")))
        assert {(row.actor_id, row.store_id) for row in insight_audits} == {("1", 1), ("2", 2)}
        assert {(row.actor_id, row.store_id) for row in profile_audits} == {("1", 1), ("2", 2)}
    assert not provider.calls


def test_followup_reads_are_audited_without_data_leaks(env):
    client, sessions, _ = env
    task_id = make(env)
    path = "/api/v1/admin/v2/manager/member-followups"
    assert client.get(path + "?read_only=true", headers=header(1)).status_code == 200
    assert client.get(path + "/options", headers=header(1)).status_code == 200
    detail = client.get(path + "/" + task_id + "?read_only=true", headers=header(1))
    assert detail.status_code == 200 and detail.json()["id"] == task_id
    assert client.get(path + "/grants/101", headers=header(1)).status_code == 200
    assert client.get("/api/v1/technician/member-followups", headers=header(11)).status_code == 200
    with sessions() as db:
        rows = list(db.scalars(select(AuditLog).where(AuditLog.store_id == 1).order_by(AuditLog.id)))
        manager_actions = {row.action for row in rows if row.actor_id == "1"}
        assert {"followup_view_tasks", "followup_view_options", "followup_view_detail", "followup_view_grant"} <= manager_actions
        detail_audit = next(row for row in rows if row.action == "followup_view_detail" and row.actor_id == "1")
        assert detail_audit.entity_type == "followup_task" and detail_audit.entity_id == task_id
        assert detail_audit.detail["read_only"] is True
        technician_audit = next(row for row in rows if row.action == "followup_view_tasks" and row.actor_id == "11")
        assert technician_audit.actor_role == "technician"
        assert all(PHONE not in str(row.detail) and "合成会员" not in str(row.detail) for row in rows)


def test_manager_browsing_expired_followup_keeps_the_old_task(env):
    client, sessions, _ = env
    task_id = make(env)
    with sessions.begin() as db:
        grant = db.get(Grant, db.get(Task, task_id).grant_id)
        grant.followup_expires_at = now() - timedelta(minutes=2)
        old_version = db.get(Task, task_id).version
        old_events = list(db.scalars(select(Event.id).where(Event.task_id == task_id)))
    path = "/api/v1/admin/v2/manager/member-followups"
    items = client.get(path + "?read_only=true", headers=header(1)).json()["items"]
    assert any(item["id"] == task_id and not item["available"] for item in items)
    assert client.get(path + "/" + task_id + "?read_only=true", headers=header(1)).status_code == 410
    assert client.get(path + "/" + task_id + "?read_only=true", headers=header(2)).status_code == 404
    with sessions() as db:
        task = db.get(Task, task_id)
        assert task.version == old_version and task.status == "pending"
        assert list(db.scalars(select(Event.id).where(Event.task_id == task_id))) == old_events
