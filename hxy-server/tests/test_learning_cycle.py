import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.api import learning_cycle as api
from app.api.staff_learning import content_hash
from app.core.config import settings
from app.domain import foot_practice_bank as bank
from app.domain.learning_daily import SHANGHAI
from app.models import LearningActivitySpan, LearningPracticeEvent
from app.models.staff_learning import LearningCourseVersion, StaffLearningEvent
from app.services import learning_cycle_coach as coach
from app.services.learning_ai import LearningAIReply, LearningAIUnavailable
from test_staff_learning_api import PREFIX, learning


CONTENT = Path(__file__).resolve().parents[1] / "content/staff-learning"
COURSE = json.loads((CONTENT / "foot-landmarks-20261201-v1.json").read_text())[0]
BANK = json.loads((CONTENT / "practice/foot-figures-v1.json").read_text())
DRILL_KEYS = {s["drill"]["id"]: s["drill"]["answer"] for s in BANK["skills"]}
RETEST_KEYS = {s["retest"]["id"]: s["retest"]["answer"] for s in BANK["skills"]}


@pytest.fixture
def enrolled(learning, monkeypatch):
    client, factory, ids, headers, *_ = learning
    monkeypatch.setattr(settings, "technician_training_stores", "1,2")
    with factory() as db:
        db.add(LearningCourseVersion(id=str(uuid4()), code=COURSE["id"], version=COURSE["version"], status="published",
               content=COURSE, content_sha256=content_hash(COURSE), approval_reference="isolated release test"))
        db.commit()
    today = datetime.now(SHANGHAI).date()
    body = {"staff_id": ids["a"], "course_id": COURSE["id"], "course_version": COURSE["version"],
            "request_id": str(uuid4()), "learning_date": today.isoformat(), "due_time": "23:59"}
    response = client.post(PREFIX + "/assignments", json=body, headers=headers["manager"])
    assert response.status_code == 200, response.text
    task = response.json()["dailyTasks"][0]
    assert task["activityTracked"] and task["practiceVersion"] == bank.PRACTICE_VERSION
    return learning, task


def first_attempt(enrolled, *, mistakes):
    (client, _, _, headers, *_), task = enrolled
    url = PREFIX + "/assignments/" + task["assignmentId"] + "/actions"
    def action(kind, **data):
        response = client.post(url, headers=headers["a"], json={"kind": kind, "expected_revision": task["revision"],
            "daily_plan_id": task["dailyPlanId"], "request_id": str(uuid4()), **data})
        assert response.status_code == 200, response.text
        task.update(next(p for p in response.json()["dailyTasks"] if p["id"] == task["id"]))
    for section in COURSE["sections"]:
        action("mark_section", section_id=section["id"])
    answers = {q["id"]: (q["answer"] + (q["id"] in mistakes)) % len(q["choices"]) for q in COURSE["questions"]}
    action("submit", answers=answers)
    return datetime.fromisoformat(task["attempts"][0]["createdAt"])


def test_authentic_journey_and_immutable_first(enrolled, monkeypatch):
    (client, factory, _, headers, *_), task = enrolled
    root = PREFIX + "/plans/" + task["dailyPlanId"]
    first_at = first_attempt(enrolled, mistakes={"foot-q01", "foot-q02"})
    now = [first_at + timedelta(seconds=2)]
    monkeypatch.setattr(api, "server_now", lambda: now[0])
    monkeypatch.setattr(settings, "learning_ai_enabled", True)
    monkeypatch.setattr(settings, "learning_ai_api_key", "synthetic")
    calls = []
    def order(self, messages, **kwargs):
        received = json.loads(messages[1]["content"])["missed"]
        calls.append(received)
        return LearningAIReply(json.dumps({"drills": [{"skill": x["skill"], "method": "contrast"} for x in reversed(received)]}), {})
    monkeypatch.setattr(coach.LearningAIProvider, "chat", order)

    def get(who="a"):
        return client.get(root + "/progress", headers=headers[who])
    def act(kind, who="a", key=None, **data):
        return client.post(root + "/practice", headers=headers[who], json={
            "kind": kind, "request_id": key or str(uuid4()), "expected_stage_token": get().json()["stage_token"], **data})
    def next_midnight():
        return datetime.combine(now[0].astimezone(SHANGHAI).date() + timedelta(days=1), time.min, SHANGHAI)
    assert get().json()["stage"] == "recommend"
    for who in ("b", "other", "other_manager"):
        assert get(who).status_code == 404
    assert client.get(root + "/progress?store_id=2", headers=headers["manager"]).status_code == 422
    assert get("manager").status_code == 200
    assert act("recommend", "manager").status_code == 403
    key = str(uuid4())
    plan = act("recommend", key=key).json()
    assert plan["stage"] == "practice" and plan["recommendation_source"] == "ai" and len(plan["drills"]) == 2
    assert len(calls) == 1 and len(calls[0]) == 2 and all(set(s) == {"skill", "title", "approved_step"} for s in calls[0])
    assert act("recommend", key=key).status_code == 200 and len(calls) == 1
    assert act("practice", key=key, answers={}).status_code == 409
    drill = {q["id"]: DRILL_KEYS[q["id"]] for q in plan["drills"]}
    assert act("practice", answers={}).status_code == 422
    wrong = dict(drill)
    k = next(iter(wrong)); wrong[k] = (wrong[k]+1) % len(plan["drills"][0]["choices"])
    assert act("practice", answers=wrong).json()["stage"] == "practice"
    assert act("practice", answers=drill).json()["stage"] == "waiting"
    boundary = next_midnight()
    now[0] = boundary - timedelta(microseconds=1)
    assert act("retest", answers=RETEST_KEYS).status_code == 409 and not get().json()["questions"]
    now[0] = boundary
    test = get().json()
    assert test["stage"] == "retest" and len(test["questions"]) == 6
    originals = {q.get("figure", {}).get("asset") for q in COURSE["questions"]}
    assert all(q["asset"] not in originals and "answer" not in q for q in test["questions"])
    assert act("retest", answers={**RETEST_KEYS, next(iter(RETEST_KEYS)): True}).status_code == 422
    assert act("retest", answers=RETEST_KEYS).json()["stage"] == "onsite"
    assert act("onsite", passed=True, note="Observed in the store").status_code == 403
    assert act("onsite", who="other_manager", passed=True, note="Cross store").status_code == 404
    assert act("onsite", who="manager", passed=True, note=" ").status_code == 422
    onsite_key = str(uuid4())
    final = act("onsite", who="manager", key=onsite_key, passed=True, note="现场指认准确，能解释两个位置的区别。").json()
    assert final["stage"] == "complete" and final["observation"]["passed"] and final["first"] == {"correct": 4, "total": 6}
    assert act("onsite", who="manager", key=onsite_key, passed=True, note=final["observation"]["note"]).status_code == 200
    assert act("onsite", who="manager", passed=True, note="Duplicate assessment").status_code == 409
    assert client.get(PREFIX + "/progress-board", headers=headers["other_manager"]).json()["rows"] == []
    board = client.get(PREFIX + "/progress-board", headers=headers["manager"]).json()
    assert len(board["rows"]) == 1 and board["rows"][0]["stage"] == "complete"
    with factory() as db:
        original = db.scalar(select(LearningCourseVersion).where(LearningCourseVersion.code == COURSE["id"]))
        assert original.content == COURSE and original.content_sha256 == bank.COURSE_SHA
        first = db.scalar(select(StaffLearningEvent).where(StaffLearningEvent.kind == "submit"))
        assert first.payload["correct"] == 4
        assert db.scalar(select(func.count()).select_from(LearningPracticeEvent)) == 5


def test_foreground_time_is_serialized_and_bounded(enrolled, monkeypatch):
    (client, _, _, headers, *_), task = enrolled
    now = [datetime.now(UTC)]
    monkeypatch.setattr(api, "server_now", lambda: now[0])
    url = PREFIX + "/plans/" + task["dailyPlanId"]
    def beat(key, seq, kind, who="a"):
        return client.post(url+"/activity", headers=headers[who], json={"session_id":key, "sequence":seq, "kind":kind})
    a, b, c = (str(uuid4()) for _ in range(3))
    assert beat(a, 1, "start", "manager").status_code == 403
    assert beat(a, 1, "start", "other").status_code == 404
    assert beat(a, 1, "start").json()["credited_seconds"] == 0
    now[0] += timedelta(seconds=15)
    assert beat(a, 2, "pulse").json()["credited_seconds"] == 15
    assert beat(a, 2, "pulse").json()["credited_seconds"] == 15
    assert beat(a, 2, "stop").status_code == 409
    now[0] += timedelta(seconds=2)
    assert beat(b, 1, "start").status_code == 200
    assert beat(a, 3, "pulse").status_code == 409
    now[0] += timedelta(seconds=10)
    assert beat(b, 2, "stop").json()["credited_seconds"] == 10
    assert beat(b, 3, "pulse").status_code == 409
    assert beat(c, 1, "start").status_code == 200
    now[0] += timedelta(hours=1)
    assert beat(c, 2, "pulse").status_code == 409
    assert client.get(url+"/progress", headers=headers["a"]).json()["active_seconds"] == 25


def test_pg_concurrent_same_session_and_duplicate_control(enrolled, monkeypatch):
    (client, factory, _, headers, _, postgres), task = enrolled
    if not postgres:
        pytest.skip("dedicated PostgreSQL required")
    root = PREFIX+"/plans/"+task["dailyPlanId"]
    s = str(uuid4())
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda _: client.post(root+"/activity", headers=headers["a"],
                     json={"kind":"start","session_id":s,"sequence":1}).status_code, range(3)))
    assert results == [200, 200, 200]
    first_attempt(enrolled, mistakes={"foot-q03"})
    key = str(uuid4())
    token = client.get(root+"/progress", headers=headers["a"]).json()["stage_token"]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda _: client.post(root+"/practice", headers=headers["a"],
                      json={"kind":"recommend","request_id":key,"expected_stage_token":token}).status_code, range(3)))
    assert results == [200, 200, 200]
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(LearningActivitySpan)) == 1
        assert db.scalar(select(func.count()).select_from(LearningPracticeEvent)) == 1


def test_perfect_first_still_requires_retest_and_observation(enrolled, monkeypatch):
    (client, _, _, headers, *_), task = enrolled
    url = PREFIX + "/plans/" + task["dailyPlanId"]
    at = first_attempt(enrolled, mistakes=set())
    clock = [at + timedelta(seconds=1)]
    monkeypatch.setattr(api, "server_now", lambda: clock[0])
    monkeypatch.setattr(settings, "learning_ai_enabled", False)
    def send(kind, who="a", **kwargs):
        res = client.post(url + "/practice", headers=headers[who], json={"kind":kind, "request_id":str(uuid4()), "expected_stage_token":client.get(url+"/progress",headers=headers["a"]).json()["stage_token"], **kwargs})
        assert res.status_code == 200, res.text
        return res.json()
    assert client.get(url+"/progress", headers=headers["a"]).json()["stage"] == "waiting"
    clock[0] += timedelta(days=1)
    wrong = dict(RETEST_KEYS)
    key = next(iter(wrong)); wrong[key] = (wrong[key]+1)%3
    retry = send("retest", answers=wrong)
    assert retry["stage"] == "recommend" and retry["last_retest"]["correct"] == 5
    plan = send("recommend")
    assert plan["recommendation_source"] == "course" and len(plan["drills"]) == 1
    assert send("practice", answers={d["id"]: DRILL_KEYS[d["id"]] for d in plan["drills"]})["stage"] == "waiting"
    clock[0] += timedelta(days=1)
    assert send("retest", answers=RETEST_KEYS)["stage"] == "onsite"
    result = send("onsite", "manager", passed=False, note="现场踝部指认不稳定，需要再次练习。")
    assert result["stage"] == "recommend" and result["observation"]["passed"] is False
    plan = send("recommend")
    assert len(plan["drills"]) == 6 and plan["recommendation_source"] == "course"
    assert send("practice", answers=DRILL_KEYS)["stage"] == "waiting"
    clock[0] += timedelta(days=1)
    assert send("retest", answers=RETEST_KEYS)["stage"] == "onsite"
    result = send("onsite", "manager", passed=True, note="再次实操能够独立完成。")
    assert result["stage"] == "complete" and result["first"]["correct"] == 6


def test_disabled_or_invalid_ai_never_drops_wrong_skills(monkeypatch):
    skills = bank.all_skill_ids()[:2]
    monkeypatch.setattr(settings, "learning_ai_enabled", True)
    monkeypatch.setattr(settings, "learning_ai_api_key", "synthetic")
    for response in ('{"drills":[]}', '{"drills":[{"skill":[],"method":"locate"}]}', 'unusable'):
        monkeypatch.setattr(coach.LearningAIProvider, "chat", lambda *a, **k: LearningAIReply(response,{}))
        assert coach.recommend_order(skills) == {"source":"course","skills":skills,"methods":{}}
    def unavailable(*args, **kwargs):
        raise LearningAIUnavailable()
    monkeypatch.setattr(coach.LearningAIProvider, "chat", unavailable)
    assert coach.recommend_order(skills)["source"] == "course"


def test_retired_course_is_readonly_after_first_submission(enrolled):
    (client, factory, _, headers, *_), task = enrolled
    first_attempt(enrolled, mistakes={"foot-q01"})
    root = PREFIX+"/plans/"+task["dailyPlanId"]
    with factory.begin() as db:
        course = db.scalar(select(LearningCourseVersion).where(LearningCourseVersion.code == COURSE["id"]))
        course.status = "retired"
    assert client.get(root+"/progress", headers=headers["a"]).json()["read_only"] is True
    assert client.post(root+"/practice", headers=headers["a"], json={"kind":"recommend","request_id":str(uuid4()),"expected_stage_token":"0"*64}).status_code == 409
    assert client.post(root+"/activity", headers=headers["a"], json={"kind":"start","session_id":str(uuid4()),"sequence":1}).status_code == 409
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(LearningPracticeEvent)) == 0
        assert db.scalar(select(func.count()).select_from(LearningActivitySpan)) == 0


def test_late_remediation_restarts_next_day_and_stale_manager_note_is_rejected(enrolled, monkeypatch):
    (client, _, _, headers, *_), task = enrolled
    url = PREFIX+"/plans/"+task["dailyPlanId"]
    at = first_attempt(enrolled, mistakes={"foot-q01"})
    clock = [at + timedelta(days=2)]
    monkeypatch.setattr(api, "server_now", lambda: clock[0])
    monkeypatch.setattr(settings, "learning_ai_enabled", False)
    def current():
        return client.get(url+"/progress", headers=headers["a"]).json()
    def act(kind, who="a", token=None, **args):
        return client.post(url+"/practice", headers=headers[who], json={
            "kind":kind,"request_id":str(uuid4()),"expected_stage_token":token or current()["stage_token"],**args})
    drills = act("recommend").json()["drills"]
    late = act("practice", answers={d["id"]:DRILL_KEYS[d["id"]] for d in drills}).json()
    assert late["stage"] == "waiting" and late["due_date"] == (clock[0].astimezone(SHANGHAI).date() + timedelta(days=1)).isoformat()
    clock[0] += timedelta(days=1)
    old = act("retest", answers=RETEST_KEYS).json()["stage_token"]
    assert act("onsite","manager",token=old,passed=False,note="Continue supervised practice").status_code == 200
    act("recommend")
    act("practice", answers=DRILL_KEYS)
    clock[0] += timedelta(days=1)
    assert act("retest", answers=RETEST_KEYS).json()["stage"] == "onsite"
    stale = act("onsite","manager2",token=old,passed=True,note="First round observation")
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "LEARNING_CYCLE_STALE"
    assert current()["stage"] == "onsite"


def test_pg_heartbeat_overlaps_first_recommendation(enrolled, monkeypatch):
    from threading import Barrier
    from sqlalchemy import event

    (client, factory, _, headers, _, postgres), task = enrolled
    if not postgres:
        pytest.skip("dedicated PostgreSQL required")
    url = PREFIX+"/plans/"+task["dailyPlanId"]
    at = first_attempt(enrolled, mistakes={"foot-q01"})
    clock = [at + timedelta(seconds=1)]
    monkeypatch.setattr(api, "server_now", lambda: clock[0])
    monkeypatch.setattr(settings, "learning_ai_enabled", False)
    token = client.get(url+"/progress", headers=headers["a"]).json()["stage_token"]
    session = str(uuid4())
    def post(path, body):
        return client.post(url+path, headers=headers["a"], json=body).status_code
    assert post("/activity",{"kind":"start","sequence":1,"session_id":session}) == 200
    clock[0] += timedelta(seconds=15)
    barrier = Barrier(2, timeout=15)
    def both_hold_parent_locks(conn, cursor, statement, params, context, multi):
        if statement.startswith(("INSERT INTO learning_activity_spans", "INSERT INTO learning_practice_events")):
            barrier.wait()
    engine = factory.kw["bind"]
    event.listen(engine, "before_cursor_execute", both_hold_parent_locks)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            ops = [pool.submit(post,"/activity",{"kind":"pulse","sequence":2,"session_id":session}),
                   pool.submit(post,"/practice",{"kind":"recommend","request_id":str(uuid4()),"expected_stage_token":token})]
            assert [f.result(timeout=25) for f in ops] == [200, 200]
    finally:
        event.remove(engine, "before_cursor_execute", both_hold_parent_locks)
    assert client.get(url+"/progress",headers=headers["a"]).json()["active_seconds"] == 15
