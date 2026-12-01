import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.api import learning_cycle as cycle_api
from app.api.staff_learning import content_hash
from app.core.config import settings
from app.domain.learning_daily import SHANGHAI
from app.models import AuditLog, LearningPracticeEvent, Staff, StaffScopeAssignment, Technician
from app.models.staff_learning import LearningCourseVersion, StaffLearningEvent
from app.services import daily_learning as scheduler
from app.services.daily_learning import POLICY_ACTION, assign_today
from test_learning_cycle import CONTENT, COURSE, DRILL_KEYS, RETEST_KEYS, first_attempt
from test_staff_learning_api import PREFIX, learning

ENDPOINT = PREFIX + "/daily-automation"
TODAY = datetime.now(SHANGHAI).replace(hour=12, minute=0, second=0, microsecond=0)


def publish(db, course):
    db.add(LearningCourseVersion(id=str(uuid4()), code=course["id"], version=course["version"], status="published",
                                 content=course, content_sha256=content_hash(course), approval_reference="isolated-test"))


@pytest.fixture
def stores(learning, monkeypatch):
    client, factory, ids, headers, *_ = learning
    monkeypatch.setattr(settings, "technician_training_stores", "1,2")
    with factory.begin() as db:
        for name in ("manager", "manager2", "other_manager"):
            staff = db.get(Staff, ids[name])
            db.add(StaffScopeAssignment(staff_id=staff.id, role="store_manager", scope_type="store", scope_id=staff.store_id))
        publish(db, COURSE)
    return learning


def save(stores, people, revision=0, *, manager="manager", enabled=True):
    client, _, ids, headers, *_ = stores
    return client.put(ENDPOINT, headers=headers[manager], json={
        "expected_revision": revision, "staff_ids": [ids[key] for key in people], "enabled": enabled,
    })


def tick(stores, now=TODAY, shop=1):
    with stores[1].begin() as db:
        return assign_today(db, shop, now)


def tasks(stores, who="a"):
    result = stores[0].get(PREFIX + "/bootstrap", headers=stores[3][who])
    assert result.status_code == 200, result.text
    return result.json()["dailyTasks"]


def test_one_time_enrollment_is_opt_in_scoped_and_replay_safe(stores, monkeypatch):
    client, factory, ids, headers, *_ = stores
    assert tick(stores) == 0
    initial = client.get(ENDPOINT, headers=headers["manager"]).json()
    assert initial["selected"] == [] and initial["revision"] == 0 and not initial["enabled"]
    assert {row["id"] for row in initial["roster"]} == {ids["a"], ids["b"]}
    assert save(stores, ["other"]).status_code == 422
    assert save(stores, ["manager"]).status_code == 422
    assert save(stores, ["a","a"]).status_code == 422
    assert save(stores, ["a"], manager="a").status_code == 403
    assert client.get(ENDPOINT + "?store_id=2", headers=headers["manager"]).status_code == 422
    active = save(stores, ["a"]).json()
    assert save(stores, ["a"]).json() == active
    assert save(stores, ["a","b"], manager="manager2").status_code == 409
    assert len(tasks(stores)) == 1
    assert tick(stores) == tick(stores) == 0
    assert len(tasks(stores)) == 1 and tasks(stores, "b") == [] and tasks(stores, "other") == []
    assert client.get(ENDPOINT, headers=headers["other_manager"]).json()["revision"] == 0
    assert save(stores, [], active["revision"], enabled=False).status_code == 200
    assert tick(stores, TODAY + timedelta(days=1)) == 0
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == POLICY_ACTION)) == 2
        events = db.scalars(select(StaffLearningEvent)).all()
        assert len(events) == 1 and events[0].kind == "assign"
        assert events[0].payload["automatic_policy_id"] == active["revision"]
    monkeypatch.setattr(settings, "technician_training_stores", "2")
    assert client.get(ENDPOINT, headers=headers["manager"]).status_code == 404


def test_manual_plan_wins_and_absence_rebinding_and_revocation_skip(stores):
    client, factory, ids, headers, *_ = stores
    brand = json.loads((CONTENT / "culture-and-menu-20261102-v1.json").read_text())[0]
    with factory.begin() as db:
        publish(db, brand)
    manual = client.post(PREFIX + "/assignments", headers=headers["manager"], json={
        "staff_id":ids["a"], "course_id":COURSE["id"], "course_version":COURSE["version"],
        "request_id":str(uuid4()), "learning_date":TODAY.date().isoformat(), "due_time":"23:59",
    })
    assert manual.status_code == 200, manual.text
    assert save(stores, ["a","b"]).status_code == 200
    assert tick(stores) == 0
    assert [t["courseId"] for t in tasks(stores, "b")] == [brand["id"]]
    assert [t["courseId"] for t in tasks(stores)] == [COURSE["id"]]
    with factory.begin() as db:
        learner = db.get(Staff, ids["b"])
        db.get(Technician, learner.technician_id).status = "off"
    assert tick(stores, TODAY + timedelta(days=1)) == 1
    assert {t["courseId"] for t in tasks(stores)} == {brand["id"], COURSE["id"]}
    assert client.get(ENDPOINT, headers=headers["manager"]).json()["unavailableCount"] == 1
    with factory.begin() as db:
        db.get(Staff, ids["a"]).temporary_expires_at = TODAY + timedelta(days=10)
        learner = db.get(Staff, ids["b"])
        replacement = Technician(store_id=1, code="new-binding", name="Replacement", status="available")
        db.add(replacement); db.flush()
        learner.technician_id = replacement.id
    assert tick(stores, TODAY + timedelta(days=2)) == 0
    with factory.begin() as db:
        db.get(Staff, ids["a"]).temporary_expires_at = None
        db.get(Staff, ids["manager"]).status = "disabled"
    assert tick(stores, TODAY + timedelta(days=3)) == 0


def test_wrong_first_auto_practice_then_new_figure_and_human_observation(stores, monkeypatch):
    client, factory, _, headers, *_ = stores
    assert save(stores, ["a"]).status_code == 200
    assert tick(stores) == 0
    task = tasks(stores)[0]
    first_at = first_attempt((stores, task), mistakes={"foot-q01","foot-q02"})
    root = PREFIX + "/plans/" + task["dailyPlanId"]
    now = [first_at + timedelta(seconds=2)]
    monkeypatch.setattr(cycle_api, "server_now", lambda: now[0])
    def progress():
        return client.get(root + "/progress", headers=headers["a"]).json()
    def action(kind, who="a", **fields):
        response = client.post(root + "/practice", headers=headers[who], json={
            "kind":kind, "request_id":str(uuid4()), "expected_stage_token":progress()["stage_token"], **fields,
        })
        return response
    initial = progress()
    assert initial["stage"] == "practice" and initial["first"] == {"correct":4, "total":6}
    assert len(initial["drills"]) == 2 and initial["recommendation_source"] == "course"
    answers = {d["id"]:DRILL_KEYS[d["id"]] for d in initial["drills"]}
    assert action("practice", answers=answers).json()["stage"] == "waiting"
    now[0] = TODAY + timedelta(days=1)
    assert tick(stores, now[0]) == 0 and progress()["stage"] == "retest"
    wrong = dict(RETEST_KEYS)
    key = next(iter(wrong))
    wrong[key] = (wrong[key] + 1) % len(next(q for q in progress()["questions"] if q["id"] == key)["choices"])
    retry = action("retest", answers=wrong).json()
    assert retry["stage"] == "practice" and len(retry["drills"]) == 1
    assert tick(stores, now[0]) == 0
    assert action("practice", answers={q["id"]:DRILL_KEYS[q["id"]] for q in retry["drills"]}).json()["stage"] == "waiting"
    now[0] += timedelta(days=1)
    assert action("retest", answers=RETEST_KEYS).json()["stage"] == "onsite"
    assert tick(stores, now[0]) == 0
    assert action("onsite", passed=True, note="Synthetic observation").status_code == 403
    assert action("onsite", "manager", passed=False, note="Repeat the landmark check.").json()["stage"] == "practice"
    with factory() as db:
        system = db.scalars(select(LearningPracticeEvent).where(LearningPracticeEvent.kind == "recommend")).all()
        assert len(system) == 3 and all(e.payload["origin"] == "daily_automation" for e in system)
        assert all(e.actor_id == stores[2]["manager"] for e in system)
    assert progress()["first"] == initial["first"]


def test_postgres_concurrent_workers_create_one_plan(stores):
    if not stores[-1]:
        pytest.skip("requires isolated PostgreSQL row locks")
    assert save(stores, ["a","b"]).status_code == 200
    with ThreadPoolExecutor(max_workers=3) as executor:
        counts = list(executor.map(lambda _: tick(stores, TODAY + timedelta(days=1)), range(3)))
    assert sorted(counts) == [0,0,2]
    assert len(tasks(stores)) == len(tasks(stores, "b")) == 2


def test_added_member_only_and_atomic_save(stores, monkeypatch):
    _, factory, _, _, *_ = stores
    calls = []
    original = scheduler.assign_today

    def observed(db, store_id, now, *, staff_ids):
        calls.append(set(staff_ids))
        return original(db, store_id, now, staff_ids=staff_ids)

    monkeypatch.setattr(scheduler, "assign_today", observed)
    rev = save(stores, ["a"]).json()["revision"]
    rev = save(stores, ["a", "b"], rev).json()["revision"]
    assert save(stores, ["b", "a"], rev).json()["revision"] == rev
    assert save(stores, ["b"], rev).status_code == 200
    assert calls == [{stores[2]["a"]}, {stores[2]["b"]}]
    assert len(tasks(stores)) == len(tasks(stores, "b")) == 1
    with factory.begin() as db:
        c = db.scalar(select(LearningCourseVersion).where(LearningCourseVersion.code == COURSE["id"]))
        c.content_sha256 = "0" * 64
    state = stores[0].get(ENDPOINT, headers=stores[3]["manager"]).json()
    bad = save(stores, ["a","b"], state["revision"])
    assert bad.status_code == 409
    assert stores[0].get(ENDPOINT, headers=stores[3]["manager"]).json() == state


def test_returning_tech_catches_up_only_self_from_real_entry(stores, monkeypatch):
    client, factory, ids, headers, *_ = stores
    yesterday = TODAY - timedelta(days=1)
    monkeypatch.setattr(scheduler, "utc_now", lambda: yesterday)
    assert save(stores, ["a", "b"]).status_code == 200
    with factory.begin() as db:
        for key in ("a", "b"):
            db.get(Technician, db.get(Staff, ids[key]).technician_id).status = "off"
    assert tick(stores) == 0
    with factory.begin() as db:
        for key in ("a", "b"):
            db.get(Technician, db.get(Staff, ids[key]).technician_id).status = "available"
    monkeypatch.setattr(scheduler, "utc_now", lambda: TODAY)
    def open_day(who, body=None, suffix=""):
        return client.post(PREFIX + "/today/open" + suffix, headers=headers[who], json=body or {})

    assert [t["learningDate"] for t in tasks(stores)] == [yesterday.date().isoformat()]
    assert open_day("manager").status_code == 403
    assert open_day("other").json()["dailyTasks"] == []
    assert open_day("a", {"staff_id": ids["b"]}).status_code == 422
    assert open_day("a", suffix="?store_id=2").status_code == 422
    today = TODAY.date().isoformat()
    for _ in range(2):
        result = open_day("a")
        assert result.status_code == 200, result.text
        assert [t["learningDate"] for t in result.json()["dailyTasks"]].count(today) == 1
    assert not any(t["learningDate"] == today for t in tasks(stores, "b"))
    revision = client.get(ENDPOINT, headers=headers["manager"]).json()["revision"]
    assert save(stores, [], revision, enabled=False).status_code == 200
    assert not any(t["learningDate"] == today for t in open_day("b").json()["dailyTasks"])


def test_healthy_worker_sleeps_to_beijing_midnight_and_then_a_full_day(monkeypatch):
    clock = [datetime(2026, 11, 30, 23, 57, tzinfo=SHANGHAI)]
    stop = asyncio.Event()
    started = []
    delays = []

    def run(stores):
        assert stores is None
        started.append(clock[0].isoformat())
        return set()

    async def advance(waiter, timeout):
        waiter.close()
        delays.append(timeout)
        if len(started) == 3:
            stop.set()
            return
        clock[0] += timedelta(seconds=timeout)
        raise TimeoutError

    monkeypatch.setattr(scheduler, "utc_now", lambda: clock[0])
    monkeypatch.setattr(scheduler, "run_once", run)
    monkeypatch.setattr(asyncio, "wait_for", advance)
    asyncio.run(scheduler.run_worker(stop))
    assert started == ["2026-11-30T23:57:00+08:00", "2026-12-01T00:00:00+08:00", "2026-12-02T00:00:00+08:00"]
    assert delays == [180, 86400, 86400]


def test_failure_retries_only_failed_stores_and_stops_at_midnight(monkeypatch):
    start = datetime(2026, 11, 30, 23, 40, tzinfo=SHANGHAI)
    clock, calls = [start], []
    stop = asyncio.Event()

    def run(stores):
        calls.append((clock[0], stores))
        if len(calls) == 3:
            stop.set()
        return {2}

    async def advance(stop_event, end):
        clock[0] = end

    monkeypatch.setattr(scheduler, "utc_now", lambda: clock[0])
    monkeypatch.setattr(scheduler, "run_once", run)
    monkeypatch.setattr(scheduler, "wait_until", advance)
    asyncio.run(scheduler.run_worker(stop))
    assert calls == [(start, None), (start + timedelta(minutes=10), {2}), (start + timedelta(minutes=20), None)]


def test_restart_catches_up_today_only_and_restarts_are_idempotent(stores, monkeypatch):
    before = TODAY - timedelta(days=3)
    monkeypatch.setattr(scheduler, "utc_now", lambda: before)
    assert save(stores, ["a"]).status_code == 200
    monkeypatch.setattr(scheduler, "utc_now", lambda: TODAY)
    assert scheduler.run_once(factory=stores[1]) == set()
    assert scheduler.run_once(factory=stores[1]) == set()
    assert sorted(t["learningDate"] for t in tasks(stores)) == [before.date().isoformat(), TODAY.date().isoformat()]
    assert tasks(stores, "b") == []
