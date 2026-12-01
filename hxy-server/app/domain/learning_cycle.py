"""Forward-only reporting of formal daily study and supervised practice."""
from datetime import timedelta

from app.core.workbench_scope import store_enabled
from app.domain.foot_practice_bank import COURSE_SHA, PRACTICE_VERSION
from app.domain.learning_daily import SHANGHAI, aware


def new_daily_payload(plan, course, store_id):
    payload = {"daily_plan": plan}
    if store_enabled("training", store_id):
        payload["activity_version"] = 1
        if (course.code, course.version, course.content_sha256) == (
            "foot-landmarks-reflex-01", "20261201-v1", COURSE_SHA
        ):
            payload["practice_version"] = PRACTICE_VERSION
    return payload


def next_day(stamp):
    return aware(stamp).astimezone(SHANGHAI).date() + timedelta(days=1)


def passed(score):
    return score.get("total", 0) > 0 and score["correct"] == score["total"]


def cycle_state(first, events, now):
    state = {"stage": "first", "due_date": None, "skills": [], "recommendation_source": None,
             "methods": {}, "last_retest": None, "last_drill": None, "observation": None, "trigger": "first"}
    if first is None:
        return state
    due = next_day(first.created_at)
    state["stage"] = "waiting" if passed(first.payload) else "recommend"
    for event in events:
        p = event.payload
        if event.kind == "recommend":
            state.update(stage="practice", skills=p["skills"], recommendation_source=p["source"], methods=p.get("methods", {}), last_drill=None)
        elif event.kind == "practice":
            state["last_drill"] = {"correct": p["correct"], "total": p["total"]}
            state["stage"] = "waiting" if passed(p) else "practice"
            if passed(p):
                due = max(due, next_day(event.created_at))
        elif event.kind == "retest":
            state["last_retest"] = {"correct": p["correct"], "total": p["total"]}
            if passed(p):
                state["stage"] = "onsite"
            else:
                state.update(stage="recommend", skills=p["wrong_skills"], trigger="retest", recommendation_source=None)
                due = next_day(event.created_at)
        elif event.kind == "onsite":
            state["observation"] = {"passed": p["passed"], "note": p["note"]}
            if p["passed"]:
                state["stage"] = "complete"
            else:
                state.update(stage="recommend", skills=[], trigger="onsite", recommendation_source=None)
                due = next_day(event.created_at)
    if state["stage"] in {"recommend", "practice", "waiting"}:
        state["due_date"] = due.isoformat()
    if state["stage"] == "waiting" and aware(now).astimezone(SHANGHAI).date() >= due:
        state["stage"] = "retest"
    return state
