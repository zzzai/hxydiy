from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models import AuditLog, InspectionDelivery, Staff, Store
from app.models.learning_cycle import LearningActivitySpan, LearningPracticeEvent
from app.models.staff_learning import StaffLearningAssignment, StaffLearningEvent
from app.services.inspection_dispatch import deliver_next, enqueue
from app.services.inspection_weekly import SHANGHAI, summarize_week, weekly_excerpt, weekly_text
from test_inspection_workflow import SyntheticWecom, bind
from test_staff_learning_api import learning

WEEK = date(2026, 11, 30)
START = datetime(2026, 11, 30, tzinfo=SHANGHAI).astimezone(UTC)
STOP = START + timedelta(days=7)
ZIWEI, HUAFU = "hxy-anyang-ziwei-001", "hxy-anyang-huafu-002"


@pytest.fixture
def weekly(learning):
    _, factory, ids, _, course_id, _ = learning
    with factory.begin() as db:
        tasks = {}
        for learner, manager, code, name in (("a", "manager", ZIWEI, "紫薇"),
                ("b", "manager", ZIWEI, "紫薇"), ("other", "other_manager", HUAFU, "华富")):
            staff = db.get(Staff, ids[learner])
            store = db.get(Store, staff.store_id)
            store.name, store.store_code = name, code
            item = StaffLearningAssignment(id=str(uuid4()), store_id=store.id, staff_id=staff.id,
                staff_name="Private learner", course_version_id=course_id, assigned_by=ids[manager])
            db.add(item)
            tasks[learner] = item
    return factory, tasks


def original(db, task, kind, payload, stamp):
    task.revision += 1
    event = StaffLearningEvent(id=str(uuid4()), assignment_id=task.id, store_id=task.store_id,
        actor_id=task.assigned_by if kind == "assign" else task.staff_id, actor_name="Private actor",
        request_id=str(uuid4()), fingerprint="0" * 64, assignment_revision=task.revision,
        kind=kind, payload=payload, created_at=stamp)
    db.add(event)
    db.flush()
    return event


def plan(db, task, day, *, timed=False, foot=False, created=None):
    payload = {"daily_plan": {"learning_date": (WEEK + timedelta(days=day)).isoformat(),
                              "due_at": (START + timedelta(days=day, hours=23)).isoformat()}}
    if timed or foot:
        payload["activity_version"] = 1
    if foot:
        payload["practice_version"] = "foot-figures-v1"
    return original(db, task, "assign", payload, created or START + timedelta(days=day - 1))


def submit(db, task, daily, correct, stamp):
    return original(db, task, "submit", {"daily_plan_id": daily.id, "correct": correct, "total": 2}, stamp)


def interval(db, task, daily, start, end):
    db.add(LearningActivitySpan(store_id=task.store_id, staff_id=task.staff_id, plan_id=daily.id,
        session_id=str(uuid4()), sequence=1, kind="pulse", started_at=start, observed_at=end))


def action(db, task, daily, kind, stamp, **payload):
    db.add(LearningPracticeEvent(store_id=task.store_id, staff_id=task.staff_id, plan_id=daily.id,
        actor_id=task.assigned_by if kind == "onsite" else task.staff_id, request_id=str(uuid4()),
        fingerprint="1" * 64, kind=kind, payload=payload, created_at=stamp))


def test_scheduled_cohort_first_answers_and_observed_week_intervals(weekly):
    factory, tasks = weekly
    a, b, other = (tasks[key] for key in ("a", "b", "other"))
    with factory.begin() as db:
        previous = plan(db, a, -1, timed=True)
        monday = plan(db, a, 0, timed=True)
        tuesday = plan(db, a, 1)
        wednesday = plan(db, b, 2)
        plan(db, a, 7, timed=True, created=START)
        plan(db, b, 3, timed=True, created=STOP)
        original(db, a, "assign", {"daily_plan_replay": monday.id}, START)
        original(db, a, "assign", {}, START)
        original(db, a, "submit", {"correct": 2, "total": 2}, START)
        submit(db, a, previous, 2, START + timedelta(hours=4))
        submit(db, a, monday, 1, START + timedelta(hours=5))
        submit(db, a, monday, 2, START + timedelta(hours=6))
        submit(db, a, tuesday, 2, START + timedelta(days=1, hours=6))
        submit(db, b, wednesday, 2, STOP)
        submit(db, other, monday, 2, START)
        db.add(AuditLog(store_id=other.store_id, actor_type="staff", actor_id=str(other.staff_id),
            entity_type="staff_learning_tryout", entity_id=str(uuid4()), action="learning_tryout_action",
            detail={"kind": "submit", "result": {"correct": 2, "total": 2}}, created_at=START))

        interval(db, a, previous, START - timedelta(seconds=30), START + timedelta(seconds=30))
        for _ in range(2):
            interval(db, a, monday, START + timedelta(seconds=20), START + timedelta(seconds=72))
        interval(db, a, monday, STOP - timedelta(seconds=10), STOP)
        interval(db, a, monday, STOP - timedelta(seconds=30), STOP + timedelta(seconds=5))
        interval(db, a, monday, START, START)
        interval(db, a, tuesday, START + timedelta(days=1), START + timedelta(days=1, minutes=10))
        interval(db, b, monday, START, START + timedelta(minutes=5))
        interval(db, other, monday, START, START + timedelta(minutes=5))

    with factory() as db:
        reports = summarize_week(db, WEEK, as_of=STOP + timedelta(hours=9))
        ziwei, huafu = reports[ZIWEI]["learning"], reports[HUAFU]["learning"]
        assert (ziwei["scheduled"], ziwei["learners"], ziwei["first_submitted"], ziwei["first_passed"]) == (3, 2, 2, 1)
        assert (ziwei["correct"], ziwei["questions"], ziwei["carryover_first"]) == (3, 4, 1)
        assert (ziwei["timed_plans"], ziwei["active_seconds"], ziwei["active_learners"]) == (1, 82, 1)
        assert (huafu["scheduled"], huafu["first_submitted"], huafu["active_seconds"]) == (0, 0, 0)
        early = summarize_week(db, WEEK, as_of=START + timedelta(days=1))[ZIWEI]["learning"]
        assert (early["scheduled"], early["first_submitted"], early["active_seconds"]) == (1, 1, 72)
        body = weekly_text(db, WEEK, as_of=STOP)
        assert "技师学习 · 华富，本周无正式排课，无实测时长记录" in body
        assert "首答 2/3 项" in body and "实测 1 分 22 秒（1 人）" in body
        assert "首答全对 1/2 项，答对 3/4 题" in body and "本周排课 1/3 项支持计时" in body
        assert "往期排课 1 项在本周首次交卷" in body and "Private" not in body


def test_foot_practice_carryover_latest_weekly_result_and_cutoff(weekly):
    factory, tasks = weekly
    a, b, other = (tasks[key] for key in ("a", "b", "other"))

    def day(offset):
        return START + timedelta(days=offset, hours=1)

    with factory.begin() as db:
        old = plan(db, a, -3, foot=True)
        submit(db, a, old, 0, day(-3))
        action(db, a, old, "recommend", day(-3), skills=["heel"], source="rules")
        action(db, a, old, "practice", day(-2), correct=2, total=2)
        action(db, a, old, "retest", day(0), correct=2, total=2, wrong_skills=[])
        action(db, a, old, "onsite", day(1), passed=False, note="Private observation")
        action(db, a, old, "recommend", day(1), skills=["heel"], source="rules")
        action(db, a, old, "practice", day(1), correct=1, total=2)
        action(db, a, old, "practice", day(1), correct=2, total=2)
        action(db, a, old, "retest", day(2), correct=1, total=2, wrong_skills=["heel"])
        action(db, a, old, "recommend", STOP, skills=["heel"], source="rules")
        action(db, a, old, "onsite", STOP + timedelta(days=3), passed=True, note="Private future")
        current = plan(db, a, 0, foot=True)
        submit(db, a, current, 2, day(0))
        action(db, a, current, "retest", day(1), correct=2, total=2, wrong_skills=[])
        action(db, a, current, "onsite", day(2), passed=True, note="Private passed")
        closed = plan(db, b, -7, foot=True)
        submit(db, b, closed, 2, day(-7))
        action(db, b, closed, "retest", day(-6), correct=2, total=2, wrong_skills=[])
        action(db, b, closed, "onsite", day(-5), passed=True, note="Private last week")
        late_first = plan(db, b, -1, foot=True)
        submit(db, b, late_first, 2, STOP - timedelta(minutes=1))
        # Events with a different owner or store cannot affect another plan's status.
        action(db, a, late_first, "onsite", day(3), passed=True, note="Private wrong owner")
        action(db, other, late_first, "onsite", day(3), passed=True, note="Private wrong store")
        plan(db, other, 3, foot=True)
    with factory() as db:
        rows = summarize_week(db, WEEK, as_of=STOP)
        score = rows[ZIWEI]["learning"]
        assert (score["scheduled"], score["learners"], score["first_submitted"], score["carryover_first"]) == (1, 1, 1, 1)
        assert (score["recommended"], score["practiced"], score["retested"], score["retest_passed"]) == (1, 1, 2, 1)
        assert (score["onsite"], score["onsite_passed"]) == (2, 1)
        assert score["pending"] == {"recommend": 1, "waiting": 1}
        huafu = rows[HUAFU]["learning"]
        assert (huafu["scheduled"], huafu["retested"], huafu["onsite"], huafu["pending"]) == (1, 0, 0, {"first": 1})
        body = weekly_text(db, WEEK, as_of=STOP + timedelta(days=4))
        assert "复测全对 1/2 项，实操通过 1/2 项，期末待跟进 2 项" in body
        assert "待练习建议 1 项、待次日复测 1 项" in body and "Private" not in body


def test_queued_receipts_frozen_and_long_private_message_retains_both_stores(weekly, monkeypatch):
    factory, tasks = weekly
    monkeypatch.setattr(settings, "inspection_workflow_from", START - timedelta(days=15))
    monkeypatch.setattr(settings, "inspection_wecom_enabled", True)
    monkeypatch.setattr(settings, "wecom_staff_enabled", True)
    monkeypatch.setattr(settings, "wecom_corp_id", "synthetic-corp")
    old_week = WEEK - timedelta(days=7)
    old_text = "荷小悦巡检周报 · 历史回执\n" + "原有的巡检记录。" * 150
    with factory.begin() as db:
        learner = tasks["a"]
        weekly_binding = bind(db, db.get(Staff, learner.assigned_by), "weekly-only")
        bind(db, db.get(Staff, tasks["other"].assigned_by), "store-only")
        monkeypatch.setattr(settings, "inspection_weekly_binding_id", weekly_binding.id)
        monkeypatch.setattr(settings, "inspection_weekly_binding_version", weekly_binding.binding_version)
        db.add(InspectionDelivery(event_key=f"weekly/{old_week.isoformat()}", binding_id=weekly_binding.id,
            binding_version=weekly_binding.binding_version, week_start=old_week, summary_text=old_text, state="accepted"))
        for key in ("a", "other"):
            task = tasks[key]
            store = db.get(Store, task.store_id)
            store.name += "合成测试门店" * 17
            current = plan(db, task, 0, foot=True)
            submit(db, task, current, 2, START + timedelta(hours=2))
    enqueue(factory, now=START + timedelta(hours=9))
    enqueue(factory, now=STOP + timedelta(hours=9))
    with factory.begin() as db:
        receipt = db.scalar(select(InspectionDelivery).where(InspectionDelivery.week_start == WEEK))
        frozen = receipt.summary_text
        assert len(frozen.encode()) > 2000
        assert frozen.count("技师学习 · ") == 2
        late = plan(db, tasks["b"], 3, foot=True)
        submit(db, tasks["b"], late, 2, STOP - timedelta(hours=1))
        assert weekly_text(db, WEEK, as_of=STOP) != frozen
    enqueue(factory, now=STOP + timedelta(hours=10))
    provider = SyntheticWecom()
    assert deliver_next(factory, provider=provider, now=STOP + timedelta(hours=10))
    assert not deliver_next(factory, provider=provider, now=STOP + timedelta(hours=10))
    assert len(provider.calls) == 1
    kind, recipients, message = provider.calls[0]
    assert (kind, recipients) == ("weekly", ["weekly-only"])
    assert message.count("技师学习 · ") == 2 and message.count("首答 1/1 项") == 2
    assert "查看完整周报：" in message and len(message.encode()) <= 2000
    assert weekly_excerpt(old_text) == "荷小悦巡检周报 · 历史回执\n两店巡检覆盖、整改和下周重点见完整周报。"
    with factory() as db:
        receipts = {r.week_start: r for r in db.scalars(select(InspectionDelivery))}
        assert set(receipts) == {old_week, WEEK}
        assert receipts[WEEK].state == "accepted" and receipts[WEEK].summary_text == frozen
        assert receipts[old_week].summary_text == old_text and receipts[old_week].state == "accepted"
