from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.admin import create_staff_token
from app.api.technician_customers import router as dossier_router
from app.api.technician_service_feedback import router
from app.core.config import settings
from app.core.security import create_access_token
from app.db.session import Base, get_db
from app.models import AuditLog, CustomerProfileRecord, PositionOccupancy, Project, Room, SelectionSession, ServiceFeedback, Staff, Store, Technician, User
from app.models.technician_service_feedback import TechnicianServiceGrant as Grant, TechnicianServiceHandoff as Handoff, TechnicianServiceNote as Note
from app.services.technician_feedback_draft import provider
from app.services.technician_service_feedback import authorized_followup, now

STAFF = "/api/v1/technician/service-workbench"
CUSTOMER = "/api/v1/service-confirm"
MANAGER = "/api/v1/manager/service-feedback"


@pytest.fixture(scope="module")
def database(request):
    path = os.environ.get("WORKBENCH_TEST_DB_FILE")
    if path:
        url = make_url(Path(path).read_text().strip())
        assert url.get_backend_name() == "postgresql"
        schema = "service_feedback_qa_" + uuid4().hex
        setup = create_engine(url)
        with setup.begin() as c:
            c.execute(text(f"CREATE SCHEMA {schema}"))
        engine = create_engine(url, connect_args={"options": "-csearch_path=" + schema})
    else:
        engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    def cleanup():
        engine.dispose()
        if path:
            with setup.begin() as c:
                c.execute(text(f"DROP SCHEMA {schema} CASCADE"))
            setup.dispose()
    request.addfinalizer(cleanup)
    names = {"users", "stores", "staff", "technicians", "rooms", "projects", "selection_sessions", "position_occupancies",
             "service_feedback", "customer_profile_records", "audit_logs", "technician_service_grants", "technician_service_notes",
             "technician_service_handoffs", "membership_cards", "staff_scope_assignments", "state_transitions", "customer_verification_codes"}
    tables = Base.metadata.tables
    while True:
        required = names | {key.column.table.name for name in names for key in tables[name].foreign_keys}
        if required == names:
            break
        names = required
    Base.metadata.create_all(engine, tables=[tables[name] for name in sorted(names)])
    return engine, sorted(names)


@pytest.fixture
def env(request, database):
    engine, names = database
    with engine.begin() as conn:
        if engine.dialect.name == "postgresql":
            conn.execute(text("TRUNCATE " + ", ".join(names) + " RESTART IDENTITY"))
        else:
            for name in names:
                conn.execute(text("DELETE FROM " + name))
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    api = FastAPI()
    api.include_router(router, prefix="/api/v1")
    api.include_router(dossier_router, prefix="/api/v1")

    def session():
        with factory() as db:
            yield db

    api.dependency_overrides[get_db] = session
    api.dependency_overrides[provider] = lambda: None
    with factory.begin() as db:
        ls = [Store(store_code="feedback-z", name="合成紫薇", address="合成地址一", status="open"),
              Store(store_code="feedback-h", name="合成华富", address="合成地址二", status="open")]
        db.add_all(ls); db.flush()
        techs = [Technician(store_id=ls[i].id, code=code, name=label, status="available")
                 for i, code, label in ((0, "Z09", "09号"), (1, "H09", "09号"), (0, "Z10", "10号"))]
        db.add_all(techs); db.flush()
        staff = [Staff(technician_id=t.id, store_id=t.store_id, name=t.name, username=t.code, password_hash="synthetic", role="technician") for t in techs]
        managers = [Staff(store_id=s.id, username=s.store_code, name="合成店长", password_hash="synthetic", role="manager") for s in ls]
        customers = [User(openid="synthetic-" + str(i), nickname="同名会员", phone=phone, is_member=True, membership_store_id=ls[0].id)
                     for i, phone in enumerate(("13800000011", "13800000022"))]
        db.add_all([*staff, *managers, *customers]); db.flush()
        ids = SimpleNamespace(stores=[s.id for s in ls], techs=[t.id for t in techs], staff=[s.id for s in staff],
            customers=[u.id for u in customers], users=[{"Authorization": "Bearer " + create_access_token(str(u.id), u.openid, verified_phone=u.phone)} for u in customers],
            tech=[{"Authorization": "Bearer " + create_staff_token(s.id, "technician")} for s in staff],
            managers=[{"Authorization": "Bearer " + create_staff_token(s.id, "manager")} for s in managers])
    old_stores = settings.technician_feedback_stores
    settings.technician_feedback_stores = ",".join(map(str, ids.stores))
    request.addfinalizer(lambda: setattr(settings, "technician_feedback_stores", old_stores))
    with TestClient(api) as client:
        yield SimpleNamespace(**vars(ids), api=api, http=client, session=factory, engine=engine)


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def issue(e, tech=0, phase="before", oid=None):
    return ok(e.http.post(STAFF + "/grants", headers=e.tech[tech], json={"request_key": uuid4().hex, "phase": phase, "occupancy_id": oid}))


def accept(e, g, person=0, channel=None, phase="before"):
    return ok(e.http.post(CUSTOMER + "/code/" + g["token"], headers=e.users[person],
        json={"decision": "accept", "phase": phase, "followup_channel": channel}))


def save(e, g, tech=0, proposed=None):
    return ok(e.http.post(STAFF + "/notes", headers=e.tech[tech], json={"grant_id": g["id"], "request_key": uuid4().hex,
        "customer_request": "今天想安静", "action": "已经调轻力度", "response": "没有得到回答",
        "private_note": "只供本人回看", "proposed": proposed or []}))


def review(e, g, values):
    return ok(e.http.put(CUSTOMER + f"/mine/{g['id']}/handoff", headers=e.users[0], json={"values": values}))


def context(e, g, tech):
    return ok(e.http.get(STAFF + f"/grants/{g['id']}", headers=e.tech[tech]))


def formal(e, *, ended=True, proof=True):
    with e.session.begin() as db:
        room = Room(store_id=e.stores[0], code="room-" + uuid4().hex[:6], name="合成服务位")
        project = Project(store_id=e.stores[0], code="proj-" + uuid4().hex[:6], category="bath", name="合成足部服务")
        db.add_all([room, project]); db.flush()
        s = SelectionSession(id=str(uuid4()), store_id=e.stores[0], customer_id=e.customers[0], access_token_hash="synthetic",
                             status="completed" if ended else "confirmed", items=[{"project_id": project.id, "name": project.name}])
        db.add(s); db.flush()
        o = PositionOccupancy(store_id=e.stores[0], room_id=room.id, selection_session_id=s.id, serviced_by_technician_id=e.techs[0],
            active_room_id=None if ended else room.id, active_session_id=None if ended else s.id,
            status="released" if ended else "in_service", actual_start_at=now(), actual_service_end_at=now() if ended else None)
        db.add(o); db.flush()
        if proof:
            db.add(AuditLog(actor_type="staff", actor_id=str(e.staff[0]), store_id=e.stores[0], action="technician_finish_service",
                entity_type="position_occupancy", entity_id=str(o.id), detail={}))
        return o.id, s.id


def test_offline_handoff_correction_withdrawal_and_two_store_isolation(env):
    e = env; g = issue(e); after = issue(e, 2, "after")
    ok(e.http.get(CUSTOMER + "/code/" + g["token"]))
    assert e.http.post(CUSTOMER + "/code/" + g["token"], json={"decision": "accept"}).status_code == 401
    accept(e, g); accept(e, after, phase="after")
    assert e.http.post(CUSTOMER + "/code/" + g["token"], headers=e.users[1], json={"decision": "accept"}).status_code == 404
    save(e, g, proposed=["quiet", "lighter"])
    second = issue(e, 2); accept(e, second)
    assert context(e, second, 2)["handoffs"] == []
    review(e, g, ["quiet"])
    facts = context(e, second, 2)["handoffs"]
    assert [x["label"] for x in facts] == ["下次先问是否想安静"]
    assert all(s not in str(facts) for s in ("今天想安静", "只供本人回看", "没有得到回答", "力度"))
    assert context(e, after, 2)["handoffs"] == []
    other = issue(e, 1); accept(e, other)
    assert context(e, other, 1)["handoffs"] == []
    assert e.http.get(STAFF + f"/grants/{g['id']}", headers=e.tech[1]).status_code == 404
    assert e.http.get(STAFF + f"/grants/{g['id']}", headers=e.tech[2]).status_code == 404
    same_name = issue(e, 2); accept(e, same_name, person=1)
    assert context(e, same_name, 2)["handoffs"] == []
    review(e, g, ["chat"])
    assert context(e, second, 2)["handoffs"][0]["label"] == "下次先问是否想聊天"
    assert e.http.post(CUSTOMER + f"/mine/{g['id']}/revoke", headers=e.users[1]).status_code == 404
    ok(e.http.post(CUSTOMER + f"/mine/{g['id']}/revoke", headers=e.users[0]))
    assert context(e, second, 2)["handoffs"] == []
    assert context(e, g, 0)["note"] is None
    assert not ok(e.http.get(STAFF, headers=e.tech[0]))["notes"]
    with e.session() as db:
        assert not db.scalar(select(func.count()).select_from(SelectionSession))
        assert not db.scalar(select(func.count()).select_from(PositionOccupancy))


def test_current_formal_ownership_and_existing_confirmed_handoff(env):
    e = env; bad, _ = formal(e, proof=False); good, _ = formal(e); live, _ = formal(e, ended=False)
    assert {s["occupancy_id"] for s in ok(e.http.get(STAFF, headers=e.tech[0]))["services"]} == {good, live}
    assert e.http.post(STAFF + "/grants", headers=e.tech[0], json={"request_key": uuid4().hex, "occupancy_id": bad}).status_code == 404
    with e.session.begin() as db:
        db.add(CustomerProfileRecord(store_id=e.stores[0], user_id=e.customers[0], created_by_staff_id=e.staff[0],
            technician_id=e.techs[0], schema_version=7, taxonomy_version="service_handoff_v1", customer_confirmed=True,
            confirmed_at=now(), profile={"schema_version": 7, "taxonomy_version": "service_handoff_v1", "communication": "quiet",
                "body_focus": [{"region": "foot", "next_action": "lighter"}], "session_changes": ["temperature_lower"], "private_note": "旧私记"}))
    active = issue(e, oid=live); complete = issue(e, oid=good)
    assert context(e, active, 0)["handoffs"][0]["label"] == "本次先确认足部的力度"
    assert "旧私记" not in str(context(e, active, 0)) and "安静" not in str(context(e, active, 0))
    assert not context(e, complete, 0)["handoffs"]
    assert e.http.post(CUSTOMER + "/code/" + complete["token"], headers=e.users[1], json={"decision": "accept"}).status_code == 404
    save(e, complete)
    with e.session() as db:
        assert authorized_followup(db, grant_id=complete["id"], customer_id=e.customers[0], store_id=e.stores[0]) is None


def test_decline_expire_private_and_closed_staff(env):
    e = env; g = issue(e)
    ok(e.http.post(CUSTOMER + "/code/" + g["token"], headers=e.users[0], json={"decision": "decline"}))
    assert context(e, g, 0)["status"] == "declined"
    assert e.http.post(STAFF + "/notes", headers=e.tech[0], json={"grant_id": g["id"], "request_key": uuid4().hex, "action": "非法关联"}).status_code == 409
    anon = {"private_note": "本人提醒", "request_key": uuid4().hex}
    one = ok(e.http.post(STAFF + "/notes", headers=e.tech[0], json=anon))
    assert ok(e.http.post(STAFF + "/notes", headers=e.tech[0], json=anon))["id"] == one["id"]
    assert e.http.post(STAFF + "/notes", headers=e.tech[0], json={**anon, "customer_id": e.customers[0]}).status_code == 422
    assert not ok(e.http.get(STAFF, headers=e.tech[2]))["notes"]
    expires = issue(e)
    with e.session.begin() as db:
        db.get(Grant, expires["id"]).token_expires_at = now() - timedelta(seconds=1)
    assert e.http.post(CUSTOMER + "/code/" + expires["token"], headers=e.users[0], json={"decision": "accept"}).status_code == 410
    moved = issue(e)
    with e.session.begin() as db:
        db.get(Staff, e.staff[0]).store_id = e.stores[1]
    assert e.http.get(CUSTOMER + "/code/" + moved["token"]).status_code == 410
    assert e.http.get(STAFF + f"/grants/{moved['id']}", headers=e.tech[0]).status_code in (401, 403, 404)


def test_followup_channel_verified_by_customer_and_revoked_independently(env):
    e = env; g = issue(e); accept(e, g, channel="phone")
    def auth(db, **kwargs):
        return authorized_followup(db, **{"grant_id": g["id"], "store_id": e.stores[0], "customer_id": e.customers[0], **kwargs})
    with e.session() as db:
        assert auth(db).followup_contact == "13800000011"
        assert auth(db, store_id=e.stores[1]) is None
        assert auth(db, customer_id=e.customers[1]) is None
    assert "13800000011" not in str(context(e, g, 0))
    ok(e.http.delete(CUSTOMER + f"/mine/{g['id']}/followup", headers=e.users[0]))
    with e.session() as db:
        assert auth(db) is None
    assert context(e, g, 0)["status"] == "authorized"


def test_manager_shares_only_verified_action_with_actual_performer(env):
    e = env; _, session_id = formal(e)
    with e.session.begin() as db:
        item = ServiceFeedback(store_id=e.stores[0], selection_session_id=session_id, customer_id=e.customers[0],
            note="力度太重，私人内容，13800000011", rating=2)
        db.add(item); db.flush(); review_id = item.id
    path = f"{MANAGER}/{review_id}/sharing"
    assert e.http.get(path, headers=e.tech[0]).status_code == 403
    assert e.http.get(path, headers=e.managers[1]).status_code == 404
    options = ok(e.http.get(path, headers=e.managers[0]))
    assert set(options["codes"]) == {"pressure"}
    ok(e.http.put(path, headers=e.managers[0], json={"project_key": "legacy", "code": "pressure"}))
    live, _ = formal(e, ended=False)
    dossier = f"/api/v1/technician/occupancies/{live}/customer-reviews"
    safe = ok(e.http.get(dossier, headers=e.tech[0]))["items"]
    assert safe[0]["source"] == "manager_shared" and safe[0]["rating"] is None
    assert "私人内容" not in str(safe) and "13800000011" not in str(safe)
    share = ok(e.http.get(STAFF + "/review-excerpts", headers=e.tech[0]))["items"]
    assert share[0]["action"] == "先询问力度是否要轻一点"
    for private in ("私人内容", "力度太重", "13800000011"):
        assert private not in str(share)
    assert not ok(e.http.get(STAFF + "/review-excerpts", headers=e.tech[1]))["items"]
    assert not ok(e.http.get(STAFF + "/review-excerpts", headers=e.tech[2]))["items"]
    action = {"review_id": review_id, "private_note": "进入项目前先确认力度", "request_key": uuid4().hex}
    assert ok(e.http.post(STAFF + "/notes", headers=e.tech[0], json=action))["review_id"] == review_id
    assert e.http.post(STAFF + "/notes", headers=e.tech[1], json={**action, "request_key": uuid4().hex}).status_code == 404
    ok(e.http.delete(path, headers=e.managers[0]))
    assert not ok(e.http.get(STAFF + "/review-excerpts", headers=e.tech[0]))["items"]
    assert not ok(e.http.get(dossier, headers=e.tech[0]))["items"]


def test_ai_uses_only_approved_clauses_and_never_saves_or_contacts(env):
    e = env; g = issue(e); accept(e, g)
    calls = []
    class Fake:
        def chat(self, messages, **kwargs):
            calls.append(messages)
            return SimpleNamespace(content='{"items":["今天想安静","没有得到回答"]}')
    e.api.dependency_overrides[provider] = lambda: Fake()
    context(e, g, 0); ok(e.http.get(STAFF, headers=e.tech[0])); assert calls == []
    body = {"grant_id": g["id"], "text": "13800000011，合成客人，今天想安静，没有得到回答"}
    data = ok(e.http.post(STAFF + "/draft", headers=e.tech[0], json=body))
    assert [i["field"] for i in data["items"]] == ["customer_request", "response"]
    assert "13800000011" not in str(calls) and "客人" not in str(calls)
    assert e.http.post(STAFF + "/draft", headers=e.tech[1], json=body).status_code == 404
    e.api.dependency_overrides[provider] = lambda: None
    assert not ok(e.http.post(STAFF + "/draft", headers=e.tech[0], json=body))["available"]
    with e.session() as db:
        assert db.scalar(select(func.count()).select_from(Note)) == 0
        assert db.scalar(select(func.count()).select_from(Handoff)) == 0
    save(e, g)


def test_followup_entry_requires_live_contact_and_both_store_features(env, monkeypatch):
    e = env
    monkeypatch.setattr(settings, "technician_followup_stores", str(e.stores[1]))
    g = issue(e); accept(e, g, channel="in_person")
    assert context(e, g, 0)["can_schedule_followup"] is False
    monkeypatch.setattr(settings, "technician_followup_stores", str(e.stores[0]))
    assert context(e, g, 0)["can_schedule_followup"] is True
    save(e, g)
    assert context(e, g, 0)["can_schedule_followup"] is True
    assert e.http.get(STAFF + f"/grants/{g['id']}", headers=e.tech[1]).status_code == 404
    with e.session.begin() as db:
        db.get(Grant, g["id"]).followup_expires_at = now() - timedelta(seconds=1)
    assert context(e, g, 0)["can_schedule_followup"] is False
    silent = issue(e); accept(e, silent)
    assert context(e, silent, 0)["can_schedule_followup"] is False
    stopped = issue(e); accept(e, stopped, channel="phone")
    ok(e.http.delete(CUSTOMER + f"/mine/{stopped['id']}/followup", headers=e.users[0]))
    assert context(e, stopped, 0)["can_schedule_followup"] is False


def test_disabled_store_has_only_personal_withdrawal(env):
    e = env; g = issue(e); accept(e, g, channel="in_person"); save(e, g, proposed=["quiet"])
    pending = issue(e)
    settings.technician_feedback_stores = str(e.stores[1])
    assert e.http.get(STAFF, headers=e.tech[0]).status_code == 404
    assert e.http.post(STAFF + "/grants", headers=e.tech[0], json={"request_key": uuid4().hex}).status_code == 404
    assert e.http.get(STAFF + "/review-excerpts", headers=e.tech[0]).status_code == 404
    assert e.http.get(CUSTOMER + "/code/" + pending["token"]).status_code == 404
    assert e.http.post(CUSTOMER + "/code/" + pending["token"], headers=e.users[0], json={"decision": "accept"}).status_code == 404
    assert e.http.put(CUSTOMER + f"/mine/{g['id']}/handoff", headers=e.users[0], json={"values": ["quiet"]}).status_code == 404
    restricted = ok(e.http.get(CUSTOMER + "/mine", headers=e.users[0]))["items"][0]
    assert restricted["status"] == "withdrawal_only" and "store_name" not in restricted and not restricted["proposed"]
    with e.session() as db:
        assert not authorized_followup(db, grant_id=g["id"], customer_id=e.customers[0], store_id=e.stores[0])
    assert ok(e.http.post(CUSTOMER + f"/mine/{g['id']}/revoke", headers=e.users[0]))["status"] == "revoked"
    with e.session.begin() as db:
        third = Store(store_code="feedback-new", name="未启用合成第三店", address="合成地址三", status="open")
        db.add(third); db.flush()
        db.get(Staff, e.staff[0]).store_id = third.id
        db.get(Technician, e.techs[0]).store_id = third.id
    assert e.http.get(STAFF, headers=e.tech[0]).status_code == 404


def test_postgres_concurrent_once_only_and_note_replay(env):
    e = env
    if e.engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL row locks require the isolated QA database")
    g = issue(e)
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(lambda h: e.http.post(CUSTOMER + "/code/" + g["token"], headers=h, json={"decision": "accept"}).status_code, e.users))
    assert sorted(result) == [200, 404]
    body = {"grant_id": g["id"], "request_key": uuid4().hex, "action": "调轻力度"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        notes = list(pool.map(lambda _: ok(e.http.post(STAFF + "/notes", headers=e.tech[0], json=body))["id"], range(2)))
    assert len(set(notes)) == 1
    with e.session() as db:
        assert db.scalar(select(func.count()).select_from(Note)) == 1


def test_migration_empty_round_trip_and_data_protection(env):
    e = env
    name = Path(__file__).parent.parent / "alembic/versions/20261201_service_feedback.py"
    spec = importlib.util.spec_from_file_location("feedback_migration", name)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    with e.engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        m.downgrade(); m.upgrade()
        assert m.NOTES in inspect(conn).get_table_names()
    issue(e)
    with e.engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        with pytest.raises(RuntimeError, match="encounter records"):
            m.downgrade()
