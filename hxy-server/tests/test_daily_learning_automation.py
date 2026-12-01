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
    assert tick(stores) == 1 and tick(stores) == 0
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
    assert save(stores, ["a","b"]).status_code == 200
    manual = client.post(PREFIX + "/assignments", headers=headers["manager"], json={
        "staff_id":ids["a"], "course_id":COURSE["id"], "course_version":COURSE["version"],
        "request_id":str(uuid4()), "learning_date":TODAY.date().isoformat(), "due_time":"23:59",
    })
    assert manual.status_code == 200, manual.text
    assert tick(stores) == 1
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
    assert tick(stores) == 1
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
        counts = list(executor.map(lambda _: tick(stores), range(3)))
    assert sorted(counts) == [0,0,2]
    assert len(tasks(stores)) == len(tasks(stores, "b")) == 1
