import hashlib
import json
import uuid
from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.learning_cycle import new_daily_payload
from app.api.staff_learning import actor as learning_actor, assignable_courses, checked_content, content_hash, lock_actor, roster_query, snapshot
from jose import jwt
from app.core.config import settings
from app.core.workbench_scope import store_enabled
from app.models.staff_external_identity import StaffExternalIdentity
from app.db.session import get_db
from app.domain.learning_daily import SHANGHAI, normalize_plan, daily_projection
from app.models import Staff
from app.models.staff_learning import LearningCourseVersion, StaffLearningAssignment, StaffLearningEvent
from app.models.personal_training import PersonalTrainingGoal, TrainingNotification, TrainingObservation
from app.services.learning_ai import LearningAIError, LearningAIProvider

router = APIRouter(prefix='/personal-training', tags=['personal-training'])


class ObservationIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: str = Field(min_length=8, max_length=100)
    staff_id: int = Field(gt=0)
    observed_on: date
    context: str = Field(min_length=2, max_length=200)
    strength: str = Field(default='', max_length=500)
    action: str = Field(min_length=8, max_length=500)


class SuggestIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    signal: Literal['quiet_service', 'confirm_after_adjustment', 'explain_price']


class AutoIn(ObservationIn):
    signal: Literal['quiet_service', 'confirm_after_adjustment', 'explain_price']
    learning_date: date
    due_time: str = Field(pattern=r'^(?:[01][0-9]|2[0-3]):[0-5][0-9]$')


class PlanIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: str = Field(min_length=8, max_length=100)
    observation_id: str = Field(min_length=1, max_length=36)
    course_id: str = Field(min_length=1, max_length=48)
    course_version: str = Field(min_length=1, max_length=48)
    learning_date: date
    due_time: str = Field(pattern=r'^(?:[01][0-9]|2[0-3]):[0-5][0-9]$')


class EventIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: str = Field(min_length=8, max_length=100)
    kind: Literal['clarification', 'achieved', 'continue']
    detail: str = Field(min_length=8, max_length=500)
    observed_on: date


def fail(status, code, message):
    raise HTTPException(status, detail={'code': code, 'message': message})


def actor(authorization, db, request):
    staff, role = learning_actor(authorization, db, request)
    if not store_enabled('training', staff.store_id):
        fail(404, 'TRAINING_DISABLED', '本店暂未启用个人训练')
    return staff, role


def manager(auth, db, request):
    staff, role = actor(auth, db, request)
    if role != 'manager':
        fail(403, 'MANAGER_REQUIRED', '仅店长可执行此操作')
    return staff


def eligible(db, store_id, staff_id):
    person = db.scalar(roster_query(store_id).where(Staff.id == staff_id))
    if not person:
        fail(404, 'STAFF_UNAVAILABLE', '技师不在本店或已停用')
    return person


def available_course(db, store_id, code, version):
    candidates = list(db.scalars(select(LearningCourseVersion).where(LearningCourseVersion.code == code)))
    course = next((c for c in assignable_courses(candidates, store_id) if c.version == version and c.status == 'published' and c.approval_reference.strip()), None)
    if not course:
        fail(409, 'COURSE_UNAVAILABLE', '该课程未在本店发布或不可安排')
    checked_content(course)
    return course


def find_receipt(db, model, staff, request_id, fingerprint):
    prior = db.scalar(select(model).where(model.store_id == staff.store_id, model.actor_id == staff.id, model.request_id == request_id))
    if prior and prior.fingerprint != fingerprint:
        fail(409, 'REQUEST_REUSED', '提交内容改变，请重新提交')
    return prior


@router.post('/observations')
def observe(body: ObservationIn, request: Request, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff = manager(authorization, db, request)
    lock_actor(db, staff)
    values = body.model_dump(mode='json')
    fp = content_hash({'kind': 'initial', **values})
    previous = find_receipt(db, TrainingObservation, staff, body.request_id, fp)
    if previous:
        previous_id = previous.id
        db.commit()
        return {'id': previous_id}
    eligible(db, staff.store_id, body.staff_id)
    if body.observed_on > datetime.now(SHANGHAI).date() or not body.action.strip() or not body.context.strip():
        fail(422, 'OBSERVATION_REQUIRED', '请填写实际场景与具体动作')
    item = TrainingObservation(id=str(uuid.uuid4()), store_id=staff.store_id, staff_id=body.staff_id,
        actor_id=staff.id, request_id=body.request_id, fingerprint=fp, kind='initial', context=body.context.strip(),
        strength=body.strength.strip(), action=body.action.strip(), observed_on=body.observed_on.isoformat())
    db.add(item); db.commit()
    return {'id': item.id}


@router.post('/observations/{observation_id}/suggest')
def suggest(observation_id: str, body: SuggestIn, request: Request, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff = manager(authorization, db, request)
    obs = db.scalar(select(TrainingObservation).where(TrainingObservation.id == observation_id, TrainingObservation.store_id == staff.store_id, TrainingObservation.kind == 'initial'))
    if not obs:
        fail(404, 'OBSERVATION_NOT_FOUND', '未找到观察记录')
    eligible(db, staff.store_id, obs.staff_id)
    courses = assignable_courses(list(db.scalars(select(LearningCourseVersion))), staff.store_id)
    courses = [c for c in courses if c.status == 'published' and c.approval_reference.strip()]
    for c in courses: checked_content(c)
    if not courses:
        return {'suggestion': None, 'reason': '本店暂无可安排的已发布课程'}
    catalog = [{'id': c.code, 'version': c.version, 'title': c.content['title'], 'intro': c.content['intro']} for c in courses]
    recent = db.execute(select(StaffLearningEvent, LearningCourseVersion).join(StaffLearningAssignment, StaffLearningAssignment.id == StaffLearningEvent.assignment_id).join(LearningCourseVersion, LearningCourseVersion.id == StaffLearningAssignment.course_version_id).where(StaffLearningAssignment.store_id == staff.store_id, StaffLearningAssignment.staff_id == obs.staff_id, StaffLearningEvent.store_id == staff.store_id, StaffLearningEvent.kind == 'submit').order_by(StaffLearningEvent.created_at.desc()).limit(10)).all()
    topic_seen = False
    wrong_count = 0
    for event, previous_course in recent:
        if previous_course.status != 'published' or not previous_course.approval_reference.strip():
            continue
        answers = event.payload.get('answers', {})
        if not isinstance(answers, dict):
            continue
        content = checked_content(previous_course)
        for question in content.get('questions', []):
            if not isinstance(question, dict):
                continue
            signals = question.get('trainingSignals')
            if not isinstance(signals, list) or body.signal not in signals or question.get('id') not in answers:
                continue
            topic_seen = True
            wrong_count += answers[question['id']] != question.get('answer')
    topic_wrong_count = wrong_count if topic_seen else None
    cache_fp = content_hash({'observation_id': obs.id, 'signal': body.signal, 'recent_topic_wrong_count': topic_wrong_count, 'catalog': catalog, 'model': settings.learning_ai_model})
    cache_key = 'ai-' + cache_fp
    db.scalar(select(TrainingObservation).where(TrainingObservation.id == obs.id).with_for_update())
    cached = find_receipt(db, TrainingObservation, staff, cache_key, cache_fp)
    if cached:
        selected = next((c for c in courses if c.code == cached.action and c.version == cached.strength), None)
        if selected: return {'suggestion': {'course_id': selected.code, 'course_version': selected.version, 'title': selected.content['title'], 'basis': obs.action}}
    if not settings.learning_ai_ready:
        return {'suggestion': None, 'reason': 'AI 暂不可用，可手动选择课程'}
    messages = [{'role': 'system', 'content': '依据观察动作，从列表选择一门课，只输出 JSON：{"course_id":"...","course_version":"..."}。没有匹配时返回 null。不得发明课程、诊断或改写观察事实。'},
                {'role': 'user', 'content': json.dumps({'signal': body.signal, 'recent_topic_wrong_count': topic_wrong_count, 'courses': catalog}, ensure_ascii=False)}]
    try:
        reply = LearningAIProvider().chat(messages, response_format={'type': 'json_object'})
        choice = json.loads(reply.content)
    except (LearningAIError, ValueError):
        return {'suggestion': None, 'reason': 'AI 暂不可用，可手动选择课程'}
    if not isinstance(choice, dict):
        return {'suggestion': None, 'reason': 'AI 建议无效，可手动选择课程'}
    selected = next((c for c in courses if c.code == choice.get('course_id') and c.version == choice.get('course_version')), None)
    if not selected:
        return {'suggestion': None, 'reason': '没有可验证的匹配课程，请手动选择'}
    db.add(TrainingObservation(id=str(uuid.uuid4()), store_id=staff.store_id, staff_id=obs.staff_id, actor_id=staff.id, request_id=cache_key, fingerprint=cache_fp, kind='ai_suggestion', context=body.signal, strength=selected.version, action=selected.code, observed_on=obs.observed_on))
    db.commit()
    return {'suggestion': {'course_id': selected.code, 'course_version': selected.version, 'title': selected.content['title'], 'basis': obs.action}}


@router.post('/goals')
def create_goal(body: PlanIn, request: Request, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff = manager(authorization, db, request)
    lock_actor(db, staff)
    fp = content_hash(body.model_dump(mode='json'))
    previous = find_receipt(db, PersonalTrainingGoal, staff, body.request_id, fp)
    if previous:
        return {'id': previous.id, 'assignment_id': previous.assignment_id}
    obs = db.scalar(select(TrainingObservation).where(TrainingObservation.id == body.observation_id, TrainingObservation.store_id == staff.store_id, TrainingObservation.kind == 'initial'))
    if not obs:
        fail(404, 'OBSERVATION_NOT_FOUND', '未找到观察记录')
    learner = eligible(db, staff.store_id, obs.staff_id)
    db.scalar(select(Staff).where(Staff.id == learner.id).with_for_update())
    learner = eligible(db, staff.store_id, obs.staff_id)
    course = available_course(db, staff.store_id, body.course_id, body.course_version)
    active = db.scalar(select(PersonalTrainingGoal).where(PersonalTrainingGoal.store_id == staff.store_id, PersonalTrainingGoal.staff_id == learner.id, PersonalTrainingGoal.status == 'active').with_for_update())
    if active:
        if active.observation_id == obs.id and active.course_version_id == course.id:
            return {'id': active.id, 'assignment_id': active.assignment_id}
        fail(409, 'ACTIVE_GOAL_EXISTS', '已有进行中的训练目标，请先处理原目标')
    current_tasks = [t for t in snapshot(db, staff, 'manager')['dailyTasks'] if t['staffId'] == learner.id and t.get('learningDate') == body.learning_date.isoformat() and t.get('dailyStatus') != 'completed']
    if any(t['courseId'] != course.code or t['courseVersion'] != course.version for t in current_tasks):
        fail(409, 'EXISTING_DAILY_PLAN', '该技师当天已有其他学习安排，请先处理原安排')
    try:
        plan = normalize_plan(body.learning_date, body.due_time, datetime.now(UTC))
    except ValueError as exc:
        fail(422, 'DATE_INVALID', str(exc))
    item = db.scalar(select(StaffLearningAssignment).where(StaffLearningAssignment.store_id == staff.store_id, StaffLearningAssignment.staff_id == learner.id, StaffLearningAssignment.course_version_id == course.id).with_for_update())
    if not item:
        item = StaffLearningAssignment(id=str(uuid.uuid4()), store_id=staff.store_id, staff_id=learner.id, staff_name=learner.name, course_version_id=course.id, assigned_by=staff.id, revision=0, sections_read=[])
        db.add(item); db.flush()
    existing = next((event for event in db.scalars(select(StaffLearningEvent).where(StaffLearningEvent.assignment_id == item.id, StaffLearningEvent.kind == 'assign')) if event.payload.get('daily_plan', {}).get('learning_date') == plan['learning_date']), None)
    if existing:
        if existing.payload['daily_plan'] != plan:
            fail(409, 'PLAN_EXISTS', '该课程当天已有安排，请保留原截止时间')
        already = list(db.scalars(select(StaffLearningEvent).where(StaffLearningEvent.assignment_id == item.id, StaffLearningEvent.kind == 'submit')))
        if any(e.payload.get('daily_plan_id') == existing.id and e.payload.get('total',0)>0 and e.payload.get('correct') == e.payload.get('total') for e in already):
            fail(409, 'PLAN_ALREADY_COMPLETED', '当天这门课已完成，请安排新的学习日期')
        plan_event = existing
    else:
        item.revision += 1
        learning_key = 'pt-' + hashlib.sha256((str(staff.id)+body.request_id).encode()).hexdigest()
        plan_event = StaffLearningEvent(id=str(uuid.uuid4()), store_id=staff.store_id, assignment_id=item.id, actor_id=staff.id,
            actor_name=staff.name, request_id=learning_key, assignment_revision=item.revision, fingerprint=content_hash({'training_goal': fp}), kind='assign', payload=new_daily_payload(plan, course, staff.store_id))
        db.add(plan_event); db.flush()
    goal = PersonalTrainingGoal(id=str(uuid.uuid4()), store_id=staff.store_id, staff_id=learner.id, actor_id=staff.id,
        request_id=body.request_id, fingerprint=fp, observation_id=obs.id, course_version_id=course.id, assignment_id=item.id, daily_plan_id=plan_event.id, action=obs.action, status='active')
    try:
        db.add(goal); db.flush()
        db.add(TrainingNotification(id=str(uuid.uuid4()), store_id=staff.store_id, staff_id=learner.id, goal_id=goal.id, status='pending', receipt={}))
        db.commit()
    except IntegrityError:
        db.rollback()
        fail(409, 'CONCURRENT_GOAL', '训练目标已更新，请刷新查看')
    return {'id': goal.id, 'assignment_id': item.id}



@router.post('/automatic')
def automatic(body: AutoIn, request: Request, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff = manager(authorization, db, request)
    lock_actor(db, staff)
    eligible(db, staff.store_id, body.staff_id)
    request_fp = content_hash(body.model_dump(mode='json'))
    request_key = 'auto-' + hashlib.sha256(body.request_id.encode()).hexdigest()
    prior_request = find_receipt(db, TrainingObservation, staff, request_key, request_fp)
    if not prior_request:
        db.add(TrainingObservation(id=str(uuid.uuid4()), store_id=staff.store_id, staff_id=body.staff_id, actor_id=staff.id,
            request_id=request_key, fingerprint=request_fp, kind='auto_request', context=body.signal, strength='', action='', observed_on=body.observed_on.isoformat()))
    db.commit()
    observation = ObservationIn(**body.model_dump(exclude={'signal', 'learning_date', 'due_time'}))
    result = observe(observation, request, authorization, db)
    replay = db.scalar(select(PersonalTrainingGoal).where(PersonalTrainingGoal.store_id == staff.store_id, PersonalTrainingGoal.actor_id == staff.id, PersonalTrainingGoal.request_id == body.request_id))
    if replay:
        return {'outcome': 'existing_goal', 'goal_id': replay.id, 'assignment_id': replay.assignment_id, 'observation_id': result['id']}
    prior = db.scalar(select(PersonalTrainingGoal).where(PersonalTrainingGoal.store_id == staff.store_id, PersonalTrainingGoal.staff_id == body.staff_id, PersonalTrainingGoal.status == 'active'))
    if prior:
        if result['id'] != prior.observation_id:
            current = db.get(TrainingObservation, result['id'])
            current.goal_id = prior.id; db.commit()
        return {'outcome': 'existing_goal', 'goal_id': prior.id, 'assignment_id': prior.assignment_id, 'observation_id': result['id']}
    tasks = [t for t in snapshot(db, staff, 'manager')['dailyTasks'] if t['staffId'] == body.staff_id and t.get('learningDate') == body.learning_date.isoformat() and t.get('dailyStatus') != 'completed']
    if tasks:
        return {'outcome': 'existing_plan', 'observation_id': result['id'], 'message': '当天已有学习安排，请先查看原任务'}
    advice = suggest(result['id'], SuggestIn(signal=body.signal), request, authorization, db)
    if not advice.get('suggestion'):
        return {'outcome': 'manual_required', 'observation_id': result['id'], 'message': advice.get('reason', '请手动选择本店课程')}
    selected=advice['suggestion']
    try:
        goal = create_goal(PlanIn(request_id=body.request_id, observation_id=result['id'], course_id=selected['course_id'], course_version=selected['course_version'], learning_date=body.learning_date, due_time=body.due_time), request, authorization, db)
    except HTTPException as exc:
        if exc.status_code == 409:
            db.rollback()
            return {'outcome': 'manual_required', 'observation_id': result['id'], 'message': '人员、课程或已有安排发生变化，请核对后手动安排'}
        raise
    return {'outcome': 'assigned', 'observation_id': result['id'], 'goal_id': goal['id'], 'assignment_id': goal['assignment_id'], 'basis': selected['basis']}

def goal_for_actor(db, staff, role, goal_id):
    goal = db.scalar(select(PersonalTrainingGoal).where(PersonalTrainingGoal.id == goal_id, PersonalTrainingGoal.store_id == staff.store_id))
    if not goal or role == 'technician' and goal.staff_id != staff.id:
        fail(404, 'GOAL_NOT_FOUND', '当前门店没有该训练')
    if role == 'technician': eligible(db, goal.store_id, goal.staff_id)
    return goal


@router.get('/goals')
def list_goals(request: Request, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, role = actor(authorization, db, request)
    query = select(PersonalTrainingGoal).where(PersonalTrainingGoal.store_id == staff.store_id)
    if role == 'technician': query = query.where(PersonalTrainingGoal.staff_id == staff.id)
    result = []
    for goal in db.scalars(query.order_by(PersonalTrainingGoal.created_at.desc())):
        active_here = bool(db.scalar(roster_query(staff.store_id).where(Staff.id == goal.staff_id)))
        if role == 'technician' and not active_here:
            continue
        course = db.get(LearningCourseVersion, goal.course_version_id)
        observation = db.get(TrainingObservation, goal.observation_id)
        observer = db.get(Staff, observation.actor_id)
        notes = list(db.scalars(select(TrainingObservation).where(TrainingObservation.goal_id == goal.id, TrainingObservation.store_id == goal.store_id).order_by(TrainingObservation.created_at)))
        notification = db.scalar(select(TrainingNotification).where(TrainingNotification.goal_id == goal.id))
        plan = db.get(StaffLearningEvent, goal.daily_plan_id)
        history = list(db.scalars(select(StaffLearningEvent).where(StaffLearningEvent.assignment_id == goal.assignment_id)))
        knowledge = daily_projection(plan, history, [section['id'] for section in checked_content(course)['sections']], datetime.now(UTC))['dailyStatus']
        practical = next((n.kind for n in reversed(notes) if n.kind in ('achieved', 'continue')), 'unobserved')
        result.append({'id': goal.id, 'staff_id': goal.staff_id, 'action': goal.action, 'status': goal.status,
            'assignment_id': goal.assignment_id, 'daily_plan_id': goal.daily_plan_id, 'course_title': checked_content(course)['title'], 'observed_on': observation.observed_on,
            'strength': observation.strength, 'context': observation.context, 'source_name': observer.name if observer else '',
            'check_action': observation.action,
            'observations': [{'kind': n.kind, 'detail': n.action, 'observed_on': n.observed_on} for n in notes],
            'knowledge_status': knowledge, 'practice_status': practical, 'active_here': active_here, 'notice_id': notification.id if notification else None,
            'notification': notification.status if notification else 'unavailable'})
    return {'goals': result}


@router.post('/goals/{goal_id}/observations')
def append_observation(goal_id: str, body: EventIn, request: Request, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, role = actor(authorization, db, request)
    if (body.kind == 'clarification') != (role == 'technician'):
        fail(403, 'ROLE_FORBIDDEN', '当前身份不能记录此类观察')
    lock_actor(db, staff)
    fp = content_hash({'goal_id': goal_id, **body.model_dump(mode='json')})
    previous = find_receipt(db, TrainingObservation, staff, body.request_id, fp)
    if previous: return {'id': previous.id}
    goal_for_actor(db, staff, role, goal_id)
    goal = db.scalar(select(PersonalTrainingGoal).where(PersonalTrainingGoal.id == goal_id, PersonalTrainingGoal.store_id == staff.store_id).with_for_update().execution_options(populate_existing=True))
    if goal.status != 'active': fail(409, 'GOAL_CLOSED', '训练已结束')
    if body.observed_on > datetime.now(SHANGHAI).date() or not body.detail.strip(): fail(422, 'OBSERVATION_REQUIRED', '请填写实际观察')
    item = TrainingObservation(id=str(uuid.uuid4()), store_id=goal.store_id, staff_id=goal.staff_id, actor_id=staff.id,
        request_id=body.request_id, fingerprint=fp, goal_id=goal.id, kind=body.kind, context='', strength='', action=body.detail.strip(), observed_on=body.observed_on.isoformat(), created_at=datetime.now(UTC))
    db.add(item)
    db.commit()
    return {'id': item.id}


@router.post('/notices/{notice_id}/open')
def open_notice(notice_id: str, request: Request, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, role = actor(authorization, db, request)
    if role != 'technician': fail(404, 'NOTICE_NOT_FOUND', '没有可查看的学习提醒')
    try:
        claims = jwt.decode(authorization[7:], settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except Exception:
        fail(401, 'AUTH_REQUIRED', '请从企业微信重新进入')
    if claims.get('auth_method') != 'wecom': fail(403, 'WECOM_REQUIRED', '请从企业微信打开提醒')
    locked_staff = db.scalar(select(Staff).where(Staff.id == staff.id).with_for_update().execution_options(populate_existing=True))
    if not locked_staff or locked_staff.status != 'active' or locked_staff.store_id != staff.store_id or locked_staff.credentials_version != claims.get('credentials_version'):
        fail(404, 'NOTICE_NOT_FOUND', '没有可查看的学习提醒')
    notice = db.scalar(select(TrainingNotification).where(TrainingNotification.id == notice_id, TrainingNotification.store_id == staff.store_id, TrainingNotification.staff_id == staff.id).with_for_update())
    if not notice or notice.status != 'accepted': fail(404, 'NOTICE_NOT_FOUND', '没有可查看的学习提醒')
    binding = db.scalar(select(StaffExternalIdentity).where(StaffExternalIdentity.id == notice.identity_id).with_for_update())
    if not binding or binding.status != 'active' or binding.staff_id != staff.id or binding.store_id != staff.store_id or binding.binding_version != notice.binding_version or claims.get('external_identity_id') != binding.id or claims.get('binding_version') != binding.binding_version:
        fail(404, 'NOTICE_NOT_FOUND', '没有可查看的学习提醒')
    goal = goal_for_actor(db, staff, role, notice.goal_id)
    if goal.status != 'active': fail(404, 'NOTICE_NOT_FOUND', '没有可查看的学习提醒')
    if not notice.opened_at: notice.opened_at = datetime.now(UTC); db.commit()
    return {'goal_id': goal.id, 'assignment_id': goal.assignment_id, 'daily_plan_id': goal.daily_plan_id}


@router.post('/notices/{notice_id}/resume')
def resume_notice(notice_id: str, request: Request, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff = manager(authorization, db, request)
    notice = db.scalar(select(TrainingNotification).where(TrainingNotification.id == notice_id, TrainingNotification.store_id == staff.store_id).with_for_update())
    if not notice: fail(404, 'NOTICE_NOT_FOUND', '没有可处理的提醒')
    goal_for_actor(db, staff, 'manager', notice.goal_id)
    if notice.status not in ('blocked', 'rejected'): fail(409, 'NOTICE_NOT_RETRYABLE', '当前状态不能自动重发，请先核查')
    notice.status = 'pending'; notice.receipt = {}; notice.identity_id = None; notice.binding_version = None; notice.claimed_at = None
    db.commit()
    return {'status': notice.status}


class CloseIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['complete', 'cancel']
    reason: str = Field(default='', max_length=500)


@router.post('/goals/{goal_id}/close')
def close_goal(goal_id: str, body: CloseIn, request: Request, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff = manager(authorization, db, request)
    goal = db.scalar(select(PersonalTrainingGoal).where(PersonalTrainingGoal.id == goal_id, PersonalTrainingGoal.store_id == staff.store_id).with_for_update())
    if not goal: fail(404, 'GOAL_NOT_FOUND', '当前门店没有该训练')
    desired = 'complete' if body.action == 'complete' else 'cancelled'
    if goal.status == desired: return {'status': goal.status}
    if goal.status != 'active': fail(409, 'GOAL_CLOSED', '训练已经结束')
    if body.action == 'complete':
        eligible(db, goal.store_id, goal.staff_id)
        observations = list(db.scalars(select(TrainingObservation).where(TrainingObservation.goal_id == goal.id, TrainingObservation.kind.in_(['achieved', 'continue'])).order_by(TrainingObservation.created_at, TrainingObservation.id)))
        if not observations or observations[-1].kind != 'achieved': fail(409, 'PRACTICE_UNCONFIRMED', '请先记录现场观察已做到')
        course = db.get(LearningCourseVersion, goal.course_version_id)
        plan = db.get(StaffLearningEvent, goal.daily_plan_id)
        history = list(db.scalars(select(StaffLearningEvent).where(StaffLearningEvent.assignment_id == goal.assignment_id)))
        result = daily_projection(plan, history, [section['id'] for section in checked_content(course)['sections']], datetime.now(UTC))
        if result['dailyStatus'] != 'completed': fail(409, 'KNOWLEDGE_INCOMPLETE', '课程练习尚未完成')
    if body.action == 'cancel' and len(body.reason.strip()) < 4:
        fail(422, 'CANCEL_REASON_REQUIRED', '请填写结束原因')
    goal.status = desired
    db.add(TrainingObservation(id=str(uuid.uuid4()), store_id=goal.store_id, staff_id=goal.staff_id, actor_id=staff.id,
        request_id='close-'+goal.id, fingerprint=content_hash({'goal_id': goal.id, **body.model_dump()}), goal_id=goal.id,
        kind='closed', context=body.action, strength='', action=body.reason.strip() or '现场与知识已完成', observed_on=datetime.now(SHANGHAI).date().isoformat()))
    delivery = db.scalar(select(TrainingNotification).where(TrainingNotification.goal_id == goal.id).with_for_update())
    if delivery and delivery.status in ('pending', 'blocked', 'rejected'): delivery.status = 'cancelled'
    db.commit()
    return {'status': goal.status}
