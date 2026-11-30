"""Synthetic HTTP contracts for the two-store follow-up loop; no external sends."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import importlib.util
from pathlib import Path
import os
from threading import Barrier
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt
import pytest
from sqlalchemy import create_engine, event, func, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.admin import create_staff_token
from app.api.member_followups import manager_router, technician_router
from app.core.config import settings
from app.db.session import Base, get_db
from app.models import AuditLog, PositionOccupancy, Room, SelectionSession, Staff, StaffScopeAssignment, Store, Technician, User, VisitFeedback
from app.models.member_followup import MemberFollowupDelivery as Delivery, MemberFollowupEvent as Event, MemberFollowupTask as Task
from app.models.staff_external_identity import StaffExternalIdentity as Binding
from app.models.technician_service_feedback import TechnicianServiceGrant as Grant, TechnicianServiceHandoff, TechnicianServiceNote
from app.services.member_followup_dispatch import claim, dispatch_due_followups, send_claim
from app.services.wecom_staff import WecomMessageReceipt


M = "/api/v1/admin/v2/manager/member-followups"
T = "/api/v1/technician/member-followups"
PHONE = "13900000031"
REVIEW_PHONE = "13900000098"


def now():
    return datetime.now(UTC)


class Provider:
    def __init__(self):
        self.calls = []

    def verify_member(self, userid):
        return None

    def send_textcard(self, *args):
        self.calls.append(args)
        return WecomMessageReceipt("accepted", 1, 0)


def grant(db, key, shop, tech, *, channel="in_person", customer=1, phase="after"):
    item = Grant(id=key, store_id=shop, customer_id=customer, staff_id=tech, technician_id=tech, source="offline",
                 phase=phase, status="authorized", customer_confirmed_at=now() - timedelta(hours=2),
                 followup_channel=channel, followup_contact=PHONE if channel == "phone" else None,
                 followup_expires_at=now() + timedelta(days=2))
    db.add(item)
    return item


@pytest.fixture
def env(monkeypatch):
    pg_url = os.environ.get("FOLLOWUP_TEST_DATABASE_URL")
    namespace = "followup_" + uuid4().hex
    if pg_url:
        url = make_url(pg_url)
        if url.host not in ("127.0.0.1", "localhost") or not url.database.startswith("qa_"):
            pytest.fail("Synthetic fixture requires a loopback qa_ database")
        admin = create_engine(url)
        with admin.begin() as connection:
            connection.execute(text("CREATE SCHEMA " + namespace))
        engine = create_engine(url, connect_args={"options": "-csearch_path=" + namespace})
    else:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        @event.listens_for(engine, "connect")
        def enable_fk(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
    for attr, value in {"technician_followup_stores": "1,2", "technician_feedback_stores": "1,2",
                        "member_followup_delivery_enabled": True, "wecom_corp_id": "test-corp", "wecom_agent_id": "1", "wecom_agent_secret": "test-only",
                        "wecom_staff_enabled": True, "h5_public_base_url": "https://synthetic.invalid",
                        "wecom_callback_url": "https://synthetic.invalid/api/v1/auth/wecom/callback"}.items():
        monkeypatch.setattr(settings, attr, value)
    provider = Provider()
    monkeypatch.setattr("app.services.wecom_staff.get_wecom_provider", lambda: provider)
    tables = {model.__table__ for model in (
        AuditLog, PositionOccupancy, Room, SelectionSession, Staff, StaffScopeAssignment, Store, Technician,
        User, VisitFeedback, Binding, Grant, TechnicianServiceHandoff, TechnicianServiceNote, Task, Event, Delivery)}
    pending = list(tables)
    while pending:
        for key in pending.pop().foreign_keys:
            target = key.column.table
            if target not in tables:
                tables.add(target)
                pending.append(target)
    Base.metadata.create_all(engine, tables=list(tables))
    sessions = sessionmaker(engine, expire_on_commit=False, autoflush=False)
    with sessions.begin() as db:
        for shop in (1, 2, 3):
            db.add(Store(id=shop, store_code=f"FU{shop}", name=f"合成门店{shop}", address="Synthetic", status="open"))
        db.flush()
        for who, shop in ((11, 1), (12, 1), (21, 2), (22, 2)):
            db.add(Technician(id=who, store_id=shop, code=f"{shop}-{who}", name="09号", status="available"))
        db.add(User(id=1, openid="fake-known", nickname="合成会员", phone=PHONE))
        db.add(User(id=2, openid="fake-other", nickname="同名会员"))
        db.flush()
        for who, shop in ((1, 1), (2, 2), (3, 3), (11, 1), (12, 1), (21, 2), (22, 2)):
            is_manager = who < 10
            db.add(Staff(id=who, store_id=shop, username=f"fake-{who}", name=f"员工{who}", password_hash="unused",
                         role="manager" if is_manager else "technician", technician_id=None if is_manager else who))
            db.flush()
            if is_manager:
                db.add(StaffScopeAssignment(id=who, staff_id=who, scope_type="store", scope_id=shop,
                                            role="store_manager", status="active"))
            db.add(Binding(id=who, provider="wecom", corp_id="test-corp", userid=f"fake-{who}", staff_id=who,
                           store_id=shop, technician_id=None if is_manager else who, provider_verified_at=now()))
        db.flush()
        grant(db, 101, 1, 11, channel="phone")
        grant(db, 201, 2, 21)
        grant(db, 102, 1, 12)
        db.add(VisitFeedback(id=301, store_id=1, customer_id=2, source="store_qr", identity_hash="x",
                             request_fingerprint="q", idempotency_key_hash="w", rating=3, callback_phone=REVIEW_PHONE))
    app = FastAPI()
    app.include_router(manager_router, prefix="/api/v1")
    app.include_router(technician_router, prefix="/api/v1")
    def override():
        with sessions() as db:
            yield db
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            yield client, sessions, provider
    finally:
        engine.dispose()
        if pg_url:
            with admin.begin() as connection:
                connection.execute(text("DROP SCHEMA " + namespace + " CASCADE"))
            admin.dispose()


def header(who, key=None, *, wecom=False, binding_version=1):
    role = "manager" if who < 10 else "technician"
    token = create_staff_token(who, role)
    if wecom:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        claims.update(auth_method="wecom", external_identity_id=who, binding_version=binding_version)
        if role == "manager":
            claims.update(token_type="staff_scope", assignment_id=who, role="store_manager", scope_type="store", scope_id=who)
        token = jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    headers = {"Authorization": "Bearer " + token}
    if key:
        headers["Idempotency-Key"] = key
    return headers


def promise(grant_id, reason="约好的力度回访"):
    return {"grant_id": grant_id, "reason": reason, "due_at": (now() - timedelta(minutes=1)).isoformat()}


def make(env, grant_id=101, actor=1):
    client, _, _ = env
    response = client.post(M if actor < 10 else T, headers=header(actor, str(uuid4())), json=promise(grant_id))
    assert response.status_code == 200, response.text
    return response.json()["id"]


def send(env):
    return dispatch_due_followups(env[1], env[2], batch_size=1)


def test_two_stores_one_person_one_promise_and_personal_notice(env):
    client, sessions, provider = env
    body = promise(101)
    result = client.post(M, headers=header(1, "dispatch-one"), json=body)
    assert result.status_code == 200, result.text
    task = result.json()["id"]
    for key in ("dispatch-one", "dispatch-alias"):
        assert client.post(M, headers=header(1, key), json=body).json() == result.json()
        assert client.post(M, headers=header(1, key), json={**body, "reason": "另一件事"}).status_code == 409
    other = make(env, 201, 21)
    assert [x["id"] for x in client.get(T, headers=header(11)).json()["items"]] == [task]
    assert [x["id"] for x in client.get(T, headers=header(21)).json()["items"]] == [other]
    assert client.get(T, params={"due_only": True}, headers=header(12)).json()["items"] == []
    assert client.get(T + "/" + task, headers=header(12)).status_code == 404
    assert client.get(M + "/" + task, headers=header(2)).status_code == 404
    assert client.get(T, params={"store_id": 2}, headers=header(11)).status_code == 422
    assert PHONE not in client.get(M + "/" + task, headers=header(1)).text
    assert PHONE not in client.get(T, headers=header(11)).text
    assert client.get(T + "/" + task, headers=header(11)).json()["contact"] == PHONE
    assert send(env) == {"accepted": 2}
    assert send(env) == {"already_claimed": 2}
    assert {tuple(x[0]) for x in provider.calls} == {("fake-11",), ("fake-21",)}
    assert all(PHONE not in str(x) and body["reason"] not in str(x) and "合成会员" not in str(x) for x in provider.calls)
    url = next(x[3] for x in provider.calls if x[0] == ["fake-11"])
    notice = url.split("?followup=")[1]
    assert "/technician/wecom?" in url and task not in url and notice != task
    path = T + "/notices/" + notice
    assert client.get(path, headers=header(11)).status_code == 404
    assert client.get(path, headers=header(21, wecom=True)).status_code == 404
    with sessions() as db:
        assert db.get(Delivery, notice).opened_at is None
    assert client.get(path, headers=header(11, wecom=True)).json()["id"] == task
    with sessions() as db:
        opened_at = db.get(Delivery, notice).opened_at
        assert opened_at and db.scalar(select(func.count(Task.id))) == 2
    assert client.get(path, headers=header(11, wecom=True)).status_code == 200
    with sessions() as db:
        assert db.get(Delivery, notice).opened_at == opened_at


def test_statuses_reschedule_and_recorded_reply_are_distinct(env):
    client, sessions, _ = env
    task = make(env)
    path = T + "/" + task
    body = {"version": 1, "outcome": "awaiting_reply", "note": "已联系，尚无回复"}
    res = client.post(path + "/result", json=body, headers=header(11, "result-001"))
    assert res.status_code == 200
    assert client.post(path + "/result", json=body, headers=header(11, "result-001")).json() == res.json()
    assert client.get(path, headers=header(11)).json()["status"] == "awaiting_reply"
    assert client.get(T + "?due_only=true", headers=header(11)).json()["items"] == []
    stale = client.post(path + "/result", json={**body, "outcome":"replied"}, headers=header(11, "stale-result"))
    assert stale.status_code == 409
    future = (now() + timedelta(hours=3)).isoformat()
    again = {"version": 2, "outcome": "replied", "note": "顾客有回复，并另约时间", "next_at": future}
    assert client.post(path + "/result", json=again, headers=header(11, "result-002")).status_code == 200
    detail = client.get(path, headers=header(11)).json()
    assert detail["status"] == "pending" and detail["history"][-1]["kind"] == "replied"
    assert send(env) == {"not_due_or_stopped": 1}
    last = {"version": 3, "outcome": "closed", "note": "无需继续"}
    assert client.post(path + "/result", json=last, headers=header(11, "result-003")).status_code == 200
    assert "contact" not in client.get(path, headers=header(11)).json()
    assert client.get(M + "/" + task, headers=header(1)).json()["status"] == "closed"
    with sessions() as db:
        assert db.scalar(select(func.count(Task.id))) == 1


@pytest.mark.parametrize("shop,employee,other,grant_id", [(1, 11, 12, 101), (2, 21, 22, 201)])
def test_transfer_or_departure_goes_once_to_original_manager(env, shop, employee, other, grant_id):
    client, sessions, provider = env
    task = make(env, grant_id, shop)
    assert send(env) == {"accepted": 1}
    notice = provider.calls[0][3].split("=")[-1]
    with sessions.begin() as db:
        staff = db.get(Staff, employee)
        if shop == 1:
            staff.store_id = 2
            db.get(Technician, employee).store_id = 2
        else:
            staff.status = "disabled"
    assert client.get(T + "/notices/" + notice, headers=header(employee, wecom=True)).status_code in (401, 404)
    assert client.get(T + "/" + task, headers=header(employee)).status_code in (401, 404)
    assert client.get(M + "/" + task, headers=header(3 - shop)).status_code == 404
    assert send(env) == {"accepted": 1}
    assert send(env) == {"already_claimed": 1}
    received = provider.calls[-1]
    assert received[0] == [f"fake-{shop}"] and "/store/wecom?" in received[3]
    manager_notice = received[3].split("=")[-1]
    assert client.get(M + "/notices/" + manager_notice, headers=header(shop, wecom=True)).json()["id"] == task
    detail = client.get(M + "/" + task, headers=header(shop)).json()
    assert detail["owner_role"] == "manager" and detail["owned"]
    assert [e["kind"] for e in detail["history"]].count("returned_to_manager") == 1
    assert client.post(M + "/" + task + "/assign", headers=header(shop, "assign-other-shop"),
                       json={"version": 2, "staff_id": 22 if shop == 1 else 12, "reason":"换人"}).status_code == 422
    assert client.post(M + "/" + task + "/assign", headers=header(shop, "assign-in-shop"),
                       json={"version": 2, "staff_id": other, "reason":"同店同事接手"}).status_code == 200
    assert client.get(M + "/notices/" + manager_notice, headers=header(shop, wecom=True)).status_code == 404
    assert client.get(T + "/" + task, headers=header(other)).json()["owned"]


@pytest.mark.parametrize("failure", ["revoked", "expired", "phone_changed", "binding_changed"])
def test_withdrawal_or_changed_recipient_between_claim_and_send(env, failure):
    client, sessions, provider = env
    task = make(env)
    with sessions.begin() as db:
        notice, status = claim(db, task)
        assert notice and status == "claimed"
    with sessions.begin() as db:
        g = db.get(Grant, 101)
        if failure == "revoked":
            g.revoked_at = now()
        elif failure == "expired":
            g.followup_expires_at = now() - timedelta(seconds=1)
        elif failure == "phone_changed":
            db.get(User, 1).phone = "13900000032"
        else:
            db.get(Binding, 11).userid = "changed-person"
    with sessions.begin() as db:
        assert send_claim(db, task, notice, provider) == "suppressed"
    assert provider.calls == []
    if failure != "binding_changed":
        assert client.get(T + "/" + task, headers=header(11)).status_code == 410
        assert PHONE not in client.get(M, headers=header(1)).text
        assert client.post(T + "/" + task + "/result", headers=header(11, "stopped-result"),
                           json={"version": 1, "outcome":"replied"}).status_code == 409
    assert client.get(T + "/notices/" + notice, headers=header(11, wecom=True)).status_code in (401, 404)


def test_dnd_stops_only_this_store_and_review_number_never_authorizes_contact(env):
    client, _, provider = env
    task, sibling, other = make(env), make(env, 102), make(env, 201, 2)
    body = {"version": 1, "outcome": "do_not_contact"}
    assert client.post(T + "/" + task + "/result", headers=header(11, "dnd-request"), json=body).status_code == 200
    assert client.post(T + "/" + task + "/result", headers=header(11, "dnd-request"), json=body).status_code == 200
    assert client.get(T + "/" + sibling, headers=header(12)).status_code == 410
    assert client.get(T + "/" + other, headers=header(21)).status_code == 200
    assert client.post(M, headers=header(1, "dnd-create"), json=promise(101)).status_code == 409
    assert client.post(M, headers=header(1, "review-is-not-a-grant"), json=promise(301)).status_code == 404
    response = client.get(M + "/options", params={"keyword": REVIEW_PHONE}, headers=header(1))
    assert response.json()["grants"] == [] and REVIEW_PHONE not in response.text
    assert client.get(T + "/options", headers=header(11)).json()["grants"] == []
    send(env)
    assert [x[0] for x in provider.calls] == [["fake-21"]]


def test_positive_service_evidence_and_safe_opening(env):
    client, sessions, _ = env
    with sessions.begin() as db:
        for grant_id in (103, 104):
            g = grant(db, grant_id, 1, 11, phase="before")
            g.source = "formal"
        db.add(Room(id=9, store_id=1, code="fake-room", name="合成位置"))
        db.flush()
        db.add(SelectionSession(id="synthetic-session", access_token_hash="synthetic", store_id=1, customer_id=1,
                                status="confirmed", expires_at=now() + timedelta(days=1)))
        db.flush()
        db.add(PositionOccupancy(id=9, room_id=9, store_id=1, selection_session_id="synthetic-session",
                                 serviced_by_technician_id=11, actual_service_end_at=now(), status="released"))
        db.flush()
        db.get(Grant, 104).occupancy_id = 9
        db.add(AuditLog(actor_type="staff", actor_id="11", store_id=1, action="technician_finish_service",
                        entity_type="position_occupancy", entity_id="9", detail={}))
        db.add(TechnicianServiceHandoff(store_id=1, customer_id=1, grant_id=104, dimension="pressure", value="lighter",
                                      confirmed_at=now() - timedelta(hours=1), expires_at=now() + timedelta(days=2)))
    unknown = make(env, 103)
    direct = make(env, 104)
    assert client.get(M + "/" + unknown, headers=header(1)).json()["owner_role"] == "manager"
    assert client.get(T + "/" + direct, headers=header(11)).json()["opening"].find("力度") >= 0
    ordinary = make(env, 101)
    assert "力度" not in client.get(T + "/" + ordinary, headers=header(11)).json()["opening"]
    move = {"version": 1, "reason": "顾客希望店长处理"}
    path = T + "/" + ordinary + "/handoff"
    response = client.post(path, json=move, headers=header(11, "hand-off-1"))
    assert response.status_code == 200
    assert client.post(path, json=move, headers=header(11, "hand-off-1")).json() == response.json()
    assert client.get(T + "/" + ordinary, headers=header(11)).status_code == 404


def test_uncertain_receipt_and_unverified_identity_do_not_retry_or_broadcast(env, monkeypatch):
    client, sessions, provider = env
    make(env)
    with sessions.begin() as db:
        db.get(Binding, 11).provider_verified_at = None
    assert send(env) == {"no_verified_binding": 1}
    assert provider.calls == []
    with sessions.begin() as db:
        db.get(Binding, 11).provider_verified_at = now()
    def timeout(*args):
        provider.calls.append(args)
        raise TimeoutError()
    monkeypatch.setattr(provider, "send_textcard", timeout)
    assert send(env) == {"unknown": 1}
    assert send(env) == {"already_claimed": 1}
    assert len(provider.calls) == 1 and provider.calls[0][0] == ["fake-11"]


def test_postgres_concurrent_promise_result_and_worker(env):
    if not os.environ.get("FOLLOWUP_TEST_DATABASE_URL"):
        pytest.skip("Run on the dedicated PostgreSQL fixture to exercise row locks")
    client, sessions, provider = env
    def concurrent(a, b):
        barrier = Barrier(2)
        def start(fn):
            barrier.wait(timeout=10)
            return fn()
        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(start, a)
            second = pool.submit(start, b)
            return first.result(timeout=15), second.result(timeout=15)
    body = promise(101)
    def post(key):
        return client.post(M, json=body, headers=header(1, key))
    first, second = concurrent(lambda: post("concurrent-one"), lambda: post("concurrent-two"))
    assert [first.status_code, second.status_code] == [200, 200]
    assert first.json() == second.json()
    task = first.json()["id"]
    concurrent(lambda: send(env), lambda: send(env))
    assert len(provider.calls) == 1
    path = T + "/" + task + "/result"
    result = {"version": 1, "outcome": "replied"}
    save = lambda: client.post(path, json=result, headers=header(11, "same-result"))
    left, right = concurrent(save, save)
    assert left.status_code == right.status_code == 200 and left.json() == right.json()
    with sessions() as db:
        assert db.scalar(select(func.count(Task.id))) == db.scalar(select(func.count(Delivery.id))) == 1
        assert list(db.scalars(select(Event.kind).order_by(Event.id))) == ["created", "matched", "replied"]


def test_store_and_delivery_switches_preserve_open_work_without_sending(env, monkeypatch):
    client, sessions, provider = env
    task = make(env)
    assert client.get(M, headers=header(3)).status_code == 403
    monkeypatch.setattr(settings, "member_followup_delivery_enabled", False)
    assert send(env) == {"disabled": 1}
    assert client.get(T + "/" + task, headers=header(11)).status_code == 200
    monkeypatch.setattr(settings, "member_followup_delivery_enabled", True)
    with sessions.begin() as db:
        notice, _ = claim(db, task)
    monkeypatch.setattr(settings, "technician_followup_stores", "")
    assert client.get(T + "/" + task, headers=header(11)).status_code == 403
    assert client.post(M, headers=header(1, "pilot-closed"), json=promise(102)).status_code == 403
    assert send(env) == {"disabled": 1}
    with sessions.begin() as db:
        assert send_claim(db, task, notice, provider) == "suppressed"
        assert db.get(Task, task).status == "pending"
    assert provider.calls == []
    monkeypatch.setattr(settings, "technician_followup_stores", "1,2")
    assert send(env) == {"accepted": 1}
    assert send(env) == {"already_claimed": 1}


def test_migration_adds_only_empty_followup_tables_and_protects_recorded_history(env):
    _, sessions, _ = env
    script = Path(__file__).resolve().parents[1] / "alembic/versions/20261201_member_followups.py"
    spec = importlib.util.spec_from_file_location("followup_migration", script)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = sessions.kw["bind"]
    names = {m.__table__.name for m in (Task, Event, Delivery)}
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            baseline = set(inspect(connection).get_table_names())
            migration.downgrade()
            assert set(inspect(connection).get_table_names()) == baseline - names
            migration.upgrade()
            assert set(inspect(connection).get_table_names()) == baseline
            for model in (Task, Event, Delivery):
                columns = inspect(connection).get_columns(model.__tablename__)
                assert {c["name"]: c["nullable"] for c in columns} == {c.name: c.nullable for c in model.__table__.columns}
    task = make(env)
    with pytest.raises(RuntimeError, match="Refusing to remove"):
        with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
    with sessions() as db:
        assert db.get(Task, task) and db.get(VisitFeedback, 301).callback_phone == REVIEW_PHONE


@pytest.mark.parametrize("absent", ["channel", "customer_confirmation", "status"])
def test_a_service_record_alone_does_not_authorize_contact(env, absent):
    client, sessions, _ = env
    with sessions.begin() as db:
        g = db.get(Grant, 101)
        if absent == "channel":
            g.followup_channel = None
        elif absent == "customer_confirmation":
            g.customer_confirmed_at = None
        else:
            g.status = "pending"
    assert client.post(M, headers=header(1, "explicit-consent"), json=promise(101)).status_code == 409
    assert 101 not in [x["id"] for x in client.get(M + "/options", headers=header(1)).json()["grants"]]


def test_temporary_rest_preserves_original_promise_and_rebinding_invalidates_old_link(env):
    client, sessions, provider = env
    task = make(env)
    with sessions.begin() as db:
        db.get(Technician, 11).status = "off"
    detail = client.get(M + "/" + task, headers=header(1)).json()
    assert detail["owner_role"] == "technician" and detail["version"] == 1
    assert send(env) == {"no_verified_binding": 1}
    with sessions.begin() as db:
        db.get(Technician, 11).status = "available"
    assert send(env) == {"accepted": 1}
    notice = provider.calls[0][3].split("=")[-1]
    with sessions.begin() as db:
        db.get(Binding, 11).userid = "replacement"
    with sessions.begin() as db:
        binding = db.get(Binding, 11)
        binding.provider_verified_at = now()
        version = binding.binding_version
    assert version > 1
    path = T + "/notices/" + notice
    assert client.get(path, headers=header(11, wecom=True)).status_code == 401
    assert client.get(path, headers=header(11, wecom=True, binding_version=version)).status_code == 404
    with sessions() as db:
        assert db.get(Delivery, notice).opened_at is None


def test_loopback_http_postgres_contact_and_reply(env):
    if not os.environ.get("FOLLOWUP_TEST_DATABASE_URL"):
        pytest.skip("Use the dedicated PostgreSQL fixture for the network smoke")
    import socket
    from threading import Thread
    from time import monotonic, sleep
    import httpx
    import uvicorn

    app_client, sessions, provider = env
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app_client.app, host="127.0.0.1", log_level="error", lifespan="off"))
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = monotonic() + 8
            while not server.started and monotonic() < deadline:
                sleep(0.01)
            assert server.started
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as http:
                assert {g["id"] for g in http.get(M + "/options", headers=header(1)).json()["grants"]} == {101, 102}
                new = http.post(M, headers=header(1, "network-promise"), json=promise(101))
                new.raise_for_status()
                task = new.json()["id"]
                assert send(env) == {"accepted": 1}
                notice = provider.calls[0][3].split("=")[-1]
                opened = http.get(T + "/notices/" + notice, headers=header(11, wecom=True))
                assert opened.status_code == 200 and opened.json()["contact"] == PHONE
                done = http.post(T + "/" + task + "/result", json={"version": 1, "outcome": "replied"},
                                 headers=header(11, "network-reply"))
                assert done.status_code == 200
                assert http.get(M + "/" + task, headers=header(1)).json()["status"] == "replied"
                assert http.get(T + "/" + task, headers=header(21)).status_code == 404
            with sessions() as db:
                assert db.get(Task, task).status == "replied" and db.get(Delivery, notice).opened_at is not None
        finally:
            server.should_exit = True
            worker.join(timeout=8)
            assert not worker.is_alive()
