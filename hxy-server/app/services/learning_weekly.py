"""Aggregate formal daily learning and supervised practice without identifying learners."""
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select

from app.domain.foot_practice_bank import PRACTICE_VERSION
from app.domain.learning_cycle import cycle_state, passed
from app.domain.learning_daily import SHANGHAI, aware
from app.models.learning_cycle import LearningActivitySpan, LearningPracticeEvent
from app.models.staff_learning import StaffLearningAssignment, StaffLearningEvent

LEARNING_LINE = "技师学习 · "


def _active_time(db, store_id, beginning, cutoff, last_day):
    span = LearningActivitySpan
    plan = StaffLearningEvent
    assignment = StaffLearningAssignment
    intervals = db.execute(select(span.staff_id, span.started_at, span.observed_at)
        .join(plan, plan.id == span.plan_id).join(assignment, assignment.id == plan.assignment_id)
        .where(span.store_id == store_id, plan.store_id == store_id, assignment.store_id == store_id,
               span.staff_id == assignment.staff_id, plan.kind == "assign", plan.created_at < cutoff,
               plan.payload["daily_plan"]["learning_date"].as_string() <= last_day,
               plan.payload["activity_version"].as_integer() == 1,
               span.started_at >= plan.created_at, span.started_at < cutoff,
               span.observed_at > beginning, span.observed_at <= cutoff, span.observed_at > span.started_at)
        .order_by(span.staff_id, span.started_at, span.observed_at))
    duration = timedelta()
    people = 0
    previous_staff = None
    last_end = beginning
    for staff_id, started_at, observed_at in intervals:
        if staff_id != previous_staff:
            people += 1
            previous_staff, last_end = staff_id, beginning
        left, right = max(aware(started_at), last_end), aware(observed_at)
        if right > left:
            duration += right - left
            last_end = right
    return duration.total_seconds(), people


def summarize_learning_week(db, store_id, beginning: datetime, cutoff: datetime):
    """Report the week's scheduled cohort, actions during the week, and open cases at cutoff."""
    event, assignment, practice = StaffLearningEvent, StaffLearningAssignment, LearningPracticeEvent
    start_day = beginning.astimezone(SHANGHAI).date().isoformat()
    last_instant = cutoff - timedelta(microseconds=1)
    last_day = last_instant.astimezone(SHANGHAI).date().isoformat()
    beginning, cutoff = beginning.astimezone(UTC), cutoff.astimezone(UTC)
    row = dict(scheduled=0, learners=0, first_submitted=0, first_passed=0, correct=0, questions=0,
               carryover_first=0, timed_plans=0, active_seconds=0, active_learners=0,
               recommended=0, practiced=0, retested=0, retest_passed=0, onsite=0, onsite_passed=0,
               pending={})
    if cutoff <= beginning:
        return row

    day = event.payload["daily_plan"]["learning_date"].as_string()
    version = event.payload["practice_version"].as_string()
    week_submits = select(event.payload["daily_plan_id"].as_string()).where(
        event.store_id == store_id, event.kind == "submit", event.created_at >= beginning, event.created_at < cutoff)
    previously_closed = select(practice.id).where(practice.plan_id == event.id, practice.store_id == store_id,
        practice.staff_id == assignment.staff_id, practice.kind == "onsite", practice.payload["passed"].as_boolean().is_(True),
        practice.created_at < beginning).exists()
    plans = (select(event.id.label("plan_id"), event.assignment_id, assignment.staff_id, day.label("day"),
                    event.payload["activity_version"].as_integer().label("activity"), version.label("version"))
        .join(assignment, assignment.id == event.assignment_id)
        .where(event.store_id == store_id, assignment.store_id == store_id, event.kind == "assign",
               event.created_at < cutoff, day <= last_day, or_(day >= start_day, event.id.in_(week_submits),
                   (version == PRACTICE_VERSION) & ~previously_closed))
        .cte("learning_week_plans"))
    first = {}
    attempts = db.execute(select(plans.c.plan_id, event).select_from(plans)
        .join(event, (event.payload["daily_plan_id"].as_string() == plans.c.plan_id)
              & (event.assignment_id == plans.c.assignment_id) & (event.actor_id == plans.c.staff_id))
        .where(event.store_id == store_id, event.kind == "submit", event.created_at < cutoff)
        .order_by(event.assignment_revision, event.created_at, event.id))
    for plan_id, attempt in attempts:
        first.setdefault(plan_id, attempt)
    histories = defaultdict(list)
    actions = db.scalars(select(practice).join(plans, (practice.plan_id == plans.c.plan_id)
            & (practice.staff_id == plans.c.staff_id))
        .where(practice.store_id == store_id, plans.c.version == PRACTICE_VERSION, practice.created_at < cutoff)
        .order_by(practice.id))
    for action in actions:
        histories[action.plan_id].append(action)

    learners, pending = set(), Counter()
    for plan in db.execute(select(plans)):
        attempt = first.get(plan.plan_id)
        if plan.day >= start_day:
            row["scheduled"] += 1
            learners.add(plan.staff_id)
            row["timed_plans"] += int(plan.activity == 1)
            if attempt:
                row["first_submitted"] += 1
                row["first_passed"] += int(passed(attempt.payload))
                row["correct"] += attempt.payload["correct"]
                row["questions"] += attempt.payload["total"]
        elif attempt and aware(attempt.created_at) >= beginning:
            row["carryover_first"] += 1
        if plan.version != PRACTICE_VERSION:
            continue
        history = histories[plan.plan_id]
        latest = {a.kind: a for a in history if aware(a.created_at) >= beginning}
        row["recommended"] += int("recommend" in latest)
        row["practiced"] += int("practice" in latest)
        if "retest" in latest:
            row["retested"] += 1
            row["retest_passed"] += int(passed(latest["retest"].payload))
        if "onsite" in latest:
            row["onsite"] += 1
            row["onsite_passed"] += int(latest["onsite"].payload["passed"])
        stage = cycle_state(attempt, history, last_instant)["stage"]
        if stage != "complete":
            pending[stage] += 1
    row["learners"], row["pending"] = len(learners), dict(pending)
    row["active_seconds"], row["active_learners"] = _active_time(db, store_id, beginning, cutoff, last_day)
    return row


def learning_lines(store, row):
    scheduled, first = row["scheduled"], row["first_submitted"]
    pieces = [f"排课 {scheduled} 项（{row['learners']} 人），首答 {first}/{scheduled} 项" if scheduled else "本周无正式排课"]
    if row["active_learners"]:
        minutes, seconds = divmod(int(row["active_seconds"]), 60)
        elapsed = " ".join(f"{value} {unit}" for value, unit in ((minutes, "分"), (seconds, "秒")) if value)
        pieces.append(f"实测 {elapsed or '不足 1 秒'}（{row['active_learners']} 人）")
    else:
        pieces.append("无实测时长记录")
    if row["retested"] or row["onsite"]:
        pieces.append(f"复测全对 {row['retest_passed']}/{row['retested']} 项" if row["retested"] else "无复测记录")
        pieces.append(f"实操通过 {row['onsite_passed']}/{row['onsite']} 项" if row["onsite"] else "无实操记录")
    else:
        pieces.append("本周无复测或实操记录")
    pending = row["pending"]
    if pending:
        pieces.append(f"期末待跟进 {sum(pending.values())} 项")
    summary = LEARNING_LINE + store + "，" + "，".join(pieces) + "。"

    details = []
    if first:
        grade = f"，答对 {row['correct']}/{row['questions']} 题" if row["questions"] else ""
        details.append(f"本周排课中，首答全对 {row['first_passed']}/{first} 项{grade}。")
    if row["carryover_first"]:
        details.append(f"另有往期排课 {row['carryover_first']} 项在本周首次交卷。")
    if scheduled and row["timed_plans"] < scheduled:
        details.append(f"本周排课 {row['timed_plans']}/{scheduled} 项支持计时。")
    if row["recommended"] or row["practiced"]:
        details.append(f"足部专项本周已给出练习建议 {row['recommended']} 项，已做针对练习 {row['practiced']} 项。")
    if row["retested"] or row["onsite"]:
        details.append("足部专项按排课任务计数，同一任务取本周最后一次复测和实操结果。")
    if pending:
        labels = (("first", "待首答"), ("recommend", "待练习建议"), ("practice", "待针对练习"),
                  ("waiting", "待次日复测"), ("retest", "已到复测日"), ("onsite", "待店长实操验收"))
        details.append("期末足部专项中，" + "、".join(f"{label} {pending[key]} 项" for key, label in labels if pending.get(key)) + "。")
    return summary, details
