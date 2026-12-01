"""Authenticated activity and follow-through for explicitly tracked daily plans."""
from collections import defaultdict
from datetime import UTC, datetime, time
from typing import Literal
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from sqlalchemy.orm import Session

from app.api.staff_learning import actor, available, checked_content, content_hash, error
from app.domain.learning_content import applies_to_store
from app.core.workbench_scope import store_enabled
from app.db.session import get_db
from app.domain import foot_practice_bank as bank
from app.domain.learning_cycle import cycle_state
from app.domain.learning_daily import SHANGHAI, aware
from app.models import Staff
from app.models.learning_cycle import LearningActivitySpan as Span, LearningPracticeEvent as Practice
from app.models.staff_learning import LearningCourseVersion as Course, StaffLearningAssignment as Assignment, StaffLearningEvent as Event
from app.services.learning_cycle_coach import METHODS, recommend_order

router = APIRouter(prefix="/staff-learning", tags=["staff-learning"])
MAX_INTERVAL_SECONDS = 35


def server_now():
    return datetime.now(UTC)


class Beat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: UUID
    sequence: StrictInt = Field(ge=1, le=2_147_483_647)
    kind: Literal["start", "pulse", "stop"]


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["recommend", "practice", "retest", "onsite"]
    expected_stage_token: str = Field(pattern=r"^[0-9a-f]{64}$")
    request_id: str = Field(min_length=8, max_length=100, pattern=r"^[a-zA-Z0-9._:-]+$")
    answers: dict[str, StrictInt] | None = Field(default=None, max_length=20)
    passed: StrictBool | None = None
    note: str | None = Field(default=None, max_length=300)


def visible_plans(staff, role):
    statement = (sa.select(Event, Assignment, Course)
        .join(Assignment, Assignment.id == Event.assignment_id)
        .join(Course, Course.id == Assignment.course_version_id)
        .where(Event.store_id == staff.store_id, Assignment.store_id == staff.store_id, Event.kind == "assign",
               Event.payload["activity_version"].as_integer() == 1))
    if role == "technician":
        statement = statement.where(Assignment.staff_id == staff.id)
    return statement


def access(request, authorization, db):
    staff, role = actor(authorization, db, request)
    if not store_enabled("training", staff.store_id):
        raise error(404, "LEARNING_CYCLE_DISABLED", "本店暂未开放学习进度记录")
    return staff, role


def load_plan(db, staff, role, plan_id, *, lock=False):
    statement = visible_plans(staff, role).where(Event.id == plan_id)
    if lock:
        statement = statement.with_for_update(of=Event, key_share=True)
    row = db.execute(statement).first()
    if row is None:
        raise error(404, "LEARNING_PLAN_UNAVAILABLE", "未找到可查看的每日学习安排")
    return row


def plan_history(db, plans):
    first, practice = {}, defaultdict(list)
    if not plans:
        return first, practice
    plan_owners = {plan.id: (assignment.id, assignment.staff_id, assignment.store_id) for plan, assignment, _ in plans}
    assignments = {a.id for _, a, _ in plans}
    for event in db.scalars(sa.select(Event).where(Event.assignment_id.in_(assignments), Event.kind == "submit")
                             .order_by(Event.assignment_revision, Event.id)):
        key = event.payload.get("daily_plan_id")
        if plan_owners.get(key) == (event.assignment_id, event.actor_id, event.store_id):
            first.setdefault(key, event)
    for event in db.scalars(sa.select(Practice).where(Practice.plan_id.in_(plan_owners)).order_by(Practice.id)):
        if (event.staff_id, event.store_id) == plan_owners[event.plan_id][1:]:
            practice[event.plan_id].append(event)
    return first, practice


def measured_seconds(db, plans, now):
    owners = {plan.id: (assignment.store_id, assignment.staff_id) for plan, assignment, _ in plans}
    all_seconds, today_seconds = defaultdict(float), defaultdict(float)
    if owners:
        midnight = datetime.combine(now.astimezone(SHANGHAI).date(), time.min, SHANGHAI)
        query = sa.select(Span.plan_id, Span.store_id, Span.staff_id, Span.started_at, Span.observed_at).where(
            Span.plan_id.in_(owners), Span.observed_at <= now, Span.started_at < Span.observed_at)
        for plan_id, store_id, staff_id, start, end in db.execute(query):
            if (store_id, staff_id) != owners[plan_id]:
                continue
            start, end = aware(start), aware(end)
            all_seconds[plan_id] += (end - start).total_seconds()
            today_seconds[plan_id] += max(0, (end - max(start, midnight)).total_seconds())
    return all_seconds, today_seconds


def state_for(plan, first, history, now):
    state = cycle_state(first, history, now)
    if plan.payload.get("practice_version") != bank.PRACTICE_VERSION:
        state.update(stage="tracked_only", due_date=None)
    state["token"] = content_hash([plan.id, first.id if first else None, history[-1].id if history else None, state["stage"]])
    return state


def writable(course, store_id):
    return available(course) and applies_to_store(course.content, store_id)


def require_writable(course, store_id):
    if not writable(course, store_id):
        raise error(409, "LEARNING_COURSE_UNAVAILABLE", "这版课程已停止学习，可查看原有记录")


def view(plan, assignment, course, first, state, active_seconds):
    drills = bank.drills_for(state["skills"]) if state["stage"] == "practice" else []
    for skill, drill in zip(state["skills"], drills):
        tip = METHODS.get(state["methods"].get(skill))
        if tip:
            drill["instruction"] = drill["instruction"] + " " + tip
    return {"plan_id": plan.id, "staff_id": assignment.staff_id, "tracked": True, "active_seconds": int(active_seconds),
            "read_only": not writable(course, assignment.store_id), "stage_token": state["token"],
            "first": {k: first.payload[k] for k in ("correct", "total")} if first else None,
            **{k: state[k] for k in ("stage", "due_date", "recommendation_source", "last_drill", "last_retest", "observation")},
            "drills": drills,
            "questions": bank.retest_questions() if state["stage"] == "retest" else []}


@router.get("/plans/{plan_id}/progress")
def progress(plan_id: str, request: Request, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, role = access(request, authorization, db)
    row = load_plan(db, staff, role, plan_id)
    now = server_now()
    first, practice = plan_history(db, [row])
    state = state_for(row[0], first.get(plan_id), practice[plan_id], now)
    totals, _ = measured_seconds(db, [row], now)
    return view(row[0], row[1], row[2], first.get(plan_id), state, totals[plan_id])


@router.get("/progress-board")
def board(request: Request, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, role = access(request, authorization, db)
    plans = db.execute(visible_plans(staff, role).order_by(Event.created_at.desc(), Event.id)).all()
    now = server_now()
    first, practice = plan_history(db, plans)
    totals, today = measured_seconds(db, plans, now)
    rows = []
    for plan, assignment, course in plans:
        state = state_for(plan, first.get(plan.id), practice[plan.id], now)
        rows.append({"plan_id": plan.id, "staff_id": assignment.staff_id, "staff_name": assignment.staff_name,
                     "learning_date": plan.payload["daily_plan"]["learning_date"], "title": course.content["title"],
                     "stage": state["stage"], "due_date": state["due_date"], "read_only": not writable(course, assignment.store_id),
                     "active_seconds": int(totals[plan.id]),
                     "today_seconds": int(today[plan.id])})
    return {"rows": rows}


@router.post("/plans/{plan_id}/activity")
def activity(plan_id: str, body: Beat, request: Request, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, role = access(request, authorization, db)
    if role != "technician":
        raise error(403, "LEARNING_SELF_REQUIRED", "仅技师本人可记录有效学习时段")
    db.scalar(sa.select(Staff.id).where(Staff.id == staff.id).with_for_update(key_share=True))
    plan, assignment, course = load_plan(db, staff, role, plan_id)
    session_id = str(body.session_id)
    own = sa.select(Span).where(Span.staff_id == staff.id, Span.store_id == staff.store_id)
    duplicate = db.scalar(own.where(Span.session_id == session_id, Span.sequence == body.sequence))
    if duplicate:
        if (duplicate.plan_id, duplicate.kind) != (plan_id, body.kind):
            raise error(409, "LEARNING_ACTIVITY_REUSED", "该时段记录与上次提交不一致")
        return {"credited_seconds": int((aware(duplicate.observed_at)-aware(duplicate.started_at)).total_seconds())}
    require_writable(course, staff.store_id)
    now = server_now()
    if now.astimezone(SHANGHAI).date().isoformat() < plan.payload["daily_plan"]["learning_date"]:
        raise error(409, "LEARNING_DATE_NOT_STARTED", "请在安排的学习日期开始学习")
    latest = db.scalar(own.order_by(Span.id.desc()).limit(1))
    start = now
    if body.kind == "start":
        if body.sequence != 1 or db.scalar(own.where(Span.session_id == session_id).limit(1)):
            raise error(409, "LEARNING_ACTIVITY_RESTART", "请重新开始本次计时")
    else:
        if (not latest or latest.session_id != session_id or latest.plan_id != plan_id or latest.kind == "stop"
                or latest.sequence + 1 != body.sequence):
            raise error(409, "LEARNING_ACTIVITY_RESTART", "请重新开始本次计时")
        start = aware(latest.observed_at)
        if not 0 <= (now-start).total_seconds() <= MAX_INTERVAL_SECONDS:
            raise error(409, "LEARNING_ACTIVITY_RESTART", "时段已中断，继续学习后重新计时")
    db.add(Span(store_id=staff.store_id, staff_id=assignment.staff_id, plan_id=plan.id, session_id=session_id,
                sequence=body.sequence, kind=body.kind, started_at=start, observed_at=now))
    db.commit()
    return {"credited_seconds": int((now-start).total_seconds())}


@router.post("/plans/{plan_id}/practice")
def practice_action(plan_id: str, body: Action, request: Request, authorization: str | None = Header(None),
                    db: Session = Depends(get_db)):
    staff, role = access(request, authorization, db)
    required_role = "manager" if body.kind == "onsite" else "technician"
    if role != required_role:
        raise error(403, "LEARNING_CYCLE_ROLE", "请使用本店店长账号现场复评" if body.kind == "onsite" else "请由技师本人完成")
    row = load_plan(db, staff, role, plan_id, lock=True)
    plan, assignment, course = row
    if (plan.payload.get("practice_version") != bank.PRACTICE_VERSION or course.content_sha256 != bank.COURSE_SHA
            or course.code != "foot-landmarks-reflex-01" or course.version != "20261201-v1"):
        raise error(409, "LEARNING_CYCLE_UNAVAILABLE", "这次安排没有足部识图复练")
    content = checked_content(course)
    fingerprint = content_hash(body.model_dump(exclude={"request_id", "expected_stage_token"}, exclude_none=True))
    firsts, histories = plan_history(db, [row])
    first, history = firsts.get(plan_id), histories[plan_id]
    now = server_now()
    previous = next((e for e in history if (e.actor_id, e.request_id) == (staff.id, body.request_id)), None)
    state = state_for(plan, first, history, now)
    if previous and previous.fingerprint != fingerprint:
        raise error(409, "LEARNING_REQUEST_REUSED", "同一提交编号与先前内容不一致")
    if not previous:
        require_writable(course, staff.store_id)
        if body.expected_stage_token != state["token"]:
            raise error(409, "LEARNING_CYCLE_STALE", "这轮记录已更新，请查看最新进度后再提交")
        if state["stage"] != body.kind:
            raise error(409, "LEARNING_CYCLE_STAGE", "学习进度已更新，请重新查看当前步骤")
        allowed_fields = {"recommend": set(), "practice": {"answers"}, "retest": {"answers"}, "onsite": {"passed", "note"}}
        if body.model_fields_set - {"kind", "request_id", "expected_stage_token"} != allowed_fields[body.kind]:
            raise error(422, "LEARNING_CYCLE_FIELDS", "请按当前步骤填写完整信息")
        if body.kind == "recommend":
            if state["trigger"] == "first":
                skills = bank.wrong_skills(content["questions"], first.payload["answers"])
            elif state["trigger"] == "onsite":
                skills = bank.all_skill_ids()
            else:
                skills = state["skills"]
            payload = recommend_order(skills, allow_ai=state["trigger"] != "onsite")
        elif body.kind in {"practice", "retest"}:
            try:
                if body.kind == "practice":
                    correct, total = bank.grade_drills(state["skills"], body.answers or {})
                    payload = {"correct": correct, "total": total}
                else:
                    correct, total, wrong = bank.grade_retest(body.answers or {})
                    payload = {"correct": correct, "total": total, "wrong_skills": wrong}
            except ValueError as exc:
                raise error(422, "LEARNING_CYCLE_ANSWERS", "请完整作答，每题选择一个有效选项") from exc
            payload["answers"] = body.answers
        else:
            note = (body.note or "").strip()
            if body.passed is None or len(note) < 4:
                raise error(422, "LEARNING_OBSERVATION_REQUIRED", "请记录现场看到的具体表现，至少写四个字")
            payload = {"passed": body.passed, "note": note}
        payload.update(version=bank.PRACTICE_VERSION, first_attempt_id=first.id)
        event = Practice(store_id=assignment.store_id, staff_id=assignment.staff_id, plan_id=plan.id, actor_id=staff.id,
                         request_id=body.request_id, fingerprint=fingerprint, kind=body.kind, payload=payload,
                         created_at=now)
        db.add(event)
        db.flush()
        history.append(event)
        state = state_for(plan, first, history, now)
    totals, _ = measured_seconds(db, [row], now)
    result = view(plan, assignment, course, first, state, totals[plan_id])
    db.commit()
    return result
