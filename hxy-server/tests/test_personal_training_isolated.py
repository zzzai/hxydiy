"""Synthetic route tests against an isolated SQLite database."""
from datetime import date, datetime, timedelta
from app.domain.learning_daily import SHANGHAI
import uuid
from sqlalchemy import select
from fastapi import FastAPI
from app.api.personal_training import router
from app.api.staff_learning import router as learning_router
import test_staff_learning_api as learning_module
from app.models.staff_learning import LearningCourseVersion
from test_staff_learning_api import learning, PREFIX

app=FastAPI()
app.include_router(router, prefix='/api/v1')
app.include_router(learning_router, prefix='/api/v1')
P='/api/v1/personal-training'

import pytest
from app.core.config import settings
@pytest.fixture(autouse=True)
def training_scope(monkeypatch):
    monkeypatch.setattr(learning_module, 'app', app)
    monkeypatch.setattr(settings,'technician_training_stores','1,2')

def test_personal_training_scope_idempotency_and_observations(learning):
    client, factory, ids, headers, course_id, _ = learning
    with factory() as db:
        course=db.get(LearningCourseVersion,course_id); course.status='published'; course.approval_reference='synthetic-approved'; db.commit()
    observe={'request_id':str(uuid.uuid4()), 'staff_id':ids['a'], 'observed_on':str(date.today()), 'context':'Synthetic service situation', 'action':'Ask again after adjusting pressure', 'strength':'Listened to request'}
    first=client.post(P+'/observations',headers=headers['manager'],json=observe)
    assert first.status_code==200, first.text
    assert client.post(P+'/observations',headers=headers['manager'],json=observe).json()==first.json()
    assert client.post(P+'/observations',headers=headers['other_manager'],json=observe).status_code==404
    deadline=datetime.now(SHANGHAI)+timedelta(minutes=10)
    plan={'request_id':str(uuid.uuid4()),'observation_id':first.json()['id'],'course_id':'S01','course_version':'test-v1','learning_date':str(deadline.date()),'due_time':deadline.strftime('%H:%M')}
    created=client.post(P+'/goals',headers=headers['manager'],json=plan)
    assert created.status_code==200, created.text
    assert client.post(P+'/goals',headers=headers['manager'],json=plan).json()==created.json()
    assert len(client.get(P+'/goals',headers=headers['a']).json()['goals'])==1
    assert not client.get(P+'/goals',headers=headers['other']).json()['goals']
    goal=created.json()['id']
    event={'request_id':str(uuid.uuid4()),'kind':'achieved','detail':'Synthetic observation: asked after change','observed_on':str(date.today())}
    assert client.post(P+'/goals/'+goal+'/observations',headers=headers['other_manager'],json=event).status_code==404
    assert client.post(P+'/goals/'+goal+'/observations',headers=headers['a'],json=event).status_code==403
    assert client.post(P+'/goals/'+goal+'/observations',headers=headers['manager'],json=event).status_code==200
    assert client.post(P+'/goals/'+goal+'/observations',headers=headers['manager'],json=event).status_code==200
    result=client.get(P+'/goals',headers=headers['a']).json()['goals'][0]
    assert result['status']=='active' and result['practice_status']=='achieved' and result['knowledge_status'] != 'completed' and len(result['observations'])==1
    assert result['check_action']==observe['action']
    assert result['context']==observe['context'] and result['observed_on']==observe['observed_on']
    assert result['source_name']=='Manager 0'
    assert client.post(P+'/goals/'+goal+'/close',headers=headers['manager'],json={'action':'complete'}).status_code==409
    assignment=result['assignment_id'];daily=result['daily_plan_id']
    def snapshot():
        return client.get(PREFIX+'/bootstrap',headers=headers['a']).json()
    def current():
        return next(task for task in snapshot()['dailyTasks'] if task.get('dailyPlanId')==daily)
    def act(role,kind,**data):
        task=current();return client.post(PREFIX+f'/assignments/{assignment}/actions',headers=headers[role],json={'request_id':str(uuid.uuid4()),'kind':kind,'daily_plan_id':daily,'expected_revision':task['revision'],**data})
    assert act('a','mark_section',section_id='one').status_code==200
    assert act('a','mark_section',section_id='two').status_code==200
    assert act('a','submit',answers={'q1':0,'q2':0}).status_code==200
    assert current()['dailyStatus']=='needs_coaching'
    assert act('manager','follow_up',note='Practice this once together.').status_code==200
    assert current()['dailyStatus']=='needs_retry'
    assert act('a','submit',answers={'q1':1,'q2':0}).status_code==200
    assert current()['dailyStatus']=='completed'
    assert len(current()['attempts'])==2
    assert client.post(P+'/goals/'+goal+'/close',headers=headers['manager'],json={'action':'complete'}).status_code==200



def test_ai_is_scoped_sanitized_cached_and_manual_fallback(learning,monkeypatch):
    from app.core.config import settings
    from app.api import personal_training as api
    from app.services.learning_ai import LearningAIReply, LearningAIUnavailable
    client, factory, ids, headers, course_id, _ = learning
    with factory() as db:
        course=db.get(LearningCourseVersion,course_id); course.status='published';course.approval_reference='synthetic-approved';db.commit()
    data={'request_id':str(uuid.uuid4()),'staff_id':ids['a'],'observed_on':str(date.today()),'context':'PRIVATE-SENTINEL context','action':'PRIVATE-SENTINEL detailed action','strength':''}
    observed=client.post(P+'/observations',headers=headers['manager'],json=data).json()['id']
    path=P+'/observations/'+observed+'/suggest'; body={'signal':'quiet_service'}
    assert client.post(path,headers=headers['other_manager'],json=body).status_code==404
    for name,value in [('learning_ai_enabled',True),('learning_ai_base_url','https://synthetic.invalid'),('learning_ai_api_key','synthetic'),('learning_ai_model','test')]: monkeypatch.setattr(settings,name,value)
    calls=[]
    class Fake:
        def chat(self,messages,**kwargs):
            calls.append(messages)
            return LearningAIReply(content='{"course_id":"S01","course_version":"test-v1"}',usage={})
    monkeypatch.setattr(api,'LearningAIProvider',Fake)
    assert client.post(path,headers=headers['manager'],json=body).json()['suggestion']['course_id']=='S01'
    assert client.post(path,headers=headers['manager'],json=body).json()['suggestion']['course_id']=='S01'
    assert len(calls)==1 and 'PRIVATE-SENTINEL' not in str(calls)
    import json
    assert json.loads(calls[0][1]['content'])['recent_topic_wrong_count'] is None
    class Unavailable:
        def chat(self,*args,**kwargs): raise LearningAIUnavailable()
    monkeypatch.setattr(api,'LearningAIProvider',Unavailable)
    result=client.post(path,headers=headers['manager'],json={'signal':'explain_price'})
    assert result.status_code==200 and result.json()['suggestion'] is None


def test_notice_open_checks_wecom_recipient_binding_version_and_store(learning,monkeypatch):
    from datetime import UTC, datetime
    from jose import jwt
    from app.core.config import settings
    from app.models import Staff
    from app.models.staff_external_identity import StaffExternalIdentity
    from app.models.personal_training import TrainingNotification
    client, factory, ids, headers, course_id, _ = learning
    with factory() as db:
        course=db.get(LearningCourseVersion,course_id);course.status='published';course.approval_reference='synthetic';db.commit()
    body={'request_id':str(uuid.uuid4()),'staff_id':ids['a'],'observed_on':str(date.today()),'context':'Synthetic scene','action':'Ask again after adjusting pressure','strength':''}
    obs=client.post(P+'/observations',headers=headers['manager'],json=body).json()['id']
    plan={'request_id':str(uuid.uuid4()),'observation_id':obs,'course_id':'S01','course_version':'test-v1','learning_date':str(date.today()+timedelta(days=1)),'due_time':'21:00'}
    goal=client.post(P+'/goals',headers=headers['manager'],json=plan).json()['id']
    for name,value in [('wecom_staff_enabled',True),('wecom_corp_id','synthetic-corp'),('wecom_agent_id','1'),('wecom_agent_secret','synthetic'),('h5_public_base_url','https://synthetic.invalid'),('wecom_callback_url','https://synthetic.invalid/api/v1/auth/wecom/callback')]: monkeypatch.setattr(settings,name,value)
    with factory() as db:
        person=db.get(Staff,ids['a']);identity=StaffExternalIdentity(provider='wecom',corp_id='synthetic-corp',userid='synthetic',staff_id=person.id,technician_id=person.technician_id,store_id=person.store_id,status='active',binding_version=1,provider_verified_at=datetime.now(UTC));db.add(identity);db.flush()
        notice=db.scalar(select(TrainingNotification).where(TrainingNotification.goal_id==goal));notice.status='accepted';notice.identity_id=identity.id;notice.binding_version=identity.binding_version;notice_id=notice.id;identity_id=identity.id;db.commit()
    claims={'sub':str(ids['a']),'token_type':'staff','role':'technician','auth_method':'wecom','external_identity_id':identity_id,'binding_version':1,'credentials_version':1,'exp':datetime.now(UTC)+timedelta(hours=1)}
    wecom={'Authorization':'Bearer '+jwt.encode(claims,settings.jwt_secret,algorithm=settings.jwt_algorithm)}
    path=P+'/notices/'+notice_id+'/open'
    assert client.post(path,headers=headers['a']).status_code==403
    assert client.post(path,headers=headers['other']).status_code==403
    opened=client.post(path,headers=wecom)
    assert opened.status_code==200
    assert client.post(path,headers=wecom).json()==opened.json()
    with factory() as db:
        identity=db.get(StaffExternalIdentity,identity_id);identity.status='disabled';db.commit()
    assert client.post(path,headers=wecom).status_code in (401,403,404)


def test_store_switch_denies_read_and_writes(learning,monkeypatch):
    client, factory, ids, headers, _, _ = learning
    monkeypatch.setattr(settings,'technician_training_stores','2')
    assert client.get(P+'/goals',headers=headers['a']).status_code==404
    assert client.post(P+'/observations',headers=headers['manager'],json={'request_id':str(uuid.uuid4()),'staff_id':ids['a'],'observed_on':str(date.today()),'context':'Synthetic scene','action':'Ask again after adjustment','strength':''}).status_code==404


def test_one_request_ai_assigns_once_and_unavailable_keeps_manual(learning,monkeypatch):
    from app.api import personal_training as api
    from app.models.personal_training import PersonalTrainingGoal,TrainingNotification
    from app.services.learning_ai import LearningAIReply, LearningAIUnavailable
    client, factory, ids, headers, course_id, _=learning
    with factory() as db:
        course=db.get(LearningCourseVersion,course_id);course.status='published';course.approval_reference='synthetic';db.commit()
    for name,value in [('learning_ai_enabled',True),('learning_ai_base_url','https://synthetic.invalid'),('learning_ai_api_key','synthetic'),('learning_ai_model','test')]:monkeypatch.setattr(settings,name,value)
    calls=[]
    class Fake:
        def chat(self,messages,**kwargs):calls.append(messages);return LearningAIReply(content='{"course_id":"S01","course_version":"test-v1"}',usage={})
    monkeypatch.setattr(api,'LearningAIProvider',Fake)
    deadline=datetime.now(SHANGHAI)+timedelta(minutes=15)
    body={'request_id':str(uuid.uuid4()),'staff_id':ids['a'],'observed_on':str(datetime.now(SHANGHAI).date()),'context':'Synthetic example','action':'Confirm comfort after adjusting','strength':'','signal':'confirm_after_adjustment','learning_date':str(deadline.date()),'due_time':deadline.strftime('%H:%M')}
    first=client.post(P+'/automatic',headers=headers['manager'],json=body);assert first.status_code==200 and first.json()['outcome']=='assigned'
    again=client.post(P+'/automatic',headers=headers['manager'],json=body);assert again.status_code==200 and again.json()['outcome']=='existing_goal'
    assert first.json()['goal_id']==again.json()['goal_id'] and len(calls)==1
    assert client.post(P+'/automatic',headers=headers['manager'],json={**body,'signal':'quiet_service'}).status_code==409
    extra=client.post(P+'/automatic',headers=headers['manager'],json={**body,'request_id':str(uuid.uuid4()),'action':'Follow up after changing pressure'})
    assert extra.status_code==200 and extra.json()['outcome']=='existing_goal'
    visible=client.get(P+'/goals',headers=headers['a']).json()['goals'][0]
    assert any(item['detail']=='Follow up after changing pressure' for item in visible['observations'])
    with factory() as db:
        assert len(list(db.scalars(select(PersonalTrainingGoal))))==1
        assert len(list(db.scalars(select(TrainingNotification))))==1
    class Unavailable:
        def chat(self,*args,**kwargs):raise LearningAIUnavailable()
    monkeypatch.setattr(api,'LearningAIProvider',Unavailable)
    next_body={**body,'request_id':str(uuid.uuid4()),'staff_id':ids['b']}
    fallback=client.post(P+'/automatic',headers=headers['manager'],json=next_body)
    assert fallback.status_code==200 and fallback.json()['outcome']=='manual_required' and fallback.json()['observation_id']


def test_ai_counts_only_mapped_topic_and_only_same_staff(learning,monkeypatch):
    import copy,json
    from app.api import personal_training as api
    from app.models.staff_learning import StaffLearningAssignment,StaffLearningEvent
    from app.api.staff_learning import content_hash
    from app.services.learning_ai import LearningAIReply
    client,factory,ids,headers,course_id,_=learning
    with factory() as db:
        course=db.get(LearningCourseVersion,course_id);course.status='published';course.approval_reference='synthetic'
        content=copy.deepcopy(course.content);content['questions'][0]['trainingSignals']=['quiet_service'];course.content=content;course.content_sha256=content_hash(content)
        for i,staff in enumerate([ids['a'],ids['b']]):
            assignment=StaffLearningAssignment(id='wrong-a'+str(i),store_id=1,staff_id=staff,staff_name='synthetic',course_version_id=course_id,assigned_by=ids['manager'],revision=1,sections_read=[]);db.add(assignment);db.flush()
            db.add(StaffLearningEvent(id='wrong-e'+str(i),store_id=1,assignment_id=assignment.id,actor_id=staff,actor_name='synthetic',request_id='wrong-key-'+str(i),assignment_revision=1,fingerprint='a'*64,kind='submit',payload={'answers':{'q1':0,'q2':1},'correct':0,'total':2}))
        db.commit()
    for name,value in [('learning_ai_enabled',True),('learning_ai_base_url','https://synthetic.invalid'),('learning_ai_api_key','synthetic'),('learning_ai_model','test')]:monkeypatch.setattr(settings,name,value)
    calls=[]
    class Fake:
        def chat(self,messages,**kwargs):calls.append(json.loads(messages[1]['content']));return LearningAIReply(content='{"course_id":"S01","course_version":"test-v1"}',usage={})
    monkeypatch.setattr(api,'LearningAIProvider',Fake)
    observed=client.post(P+'/observations',headers=headers['manager'],json={'request_id':str(uuid.uuid4()),'staff_id':ids['a'],'observed_on':str(date.today()),'context':'Synthetic','action':'Synthetic action with enough detail','strength':''}).json()['id']
    assert client.post(P+'/observations/'+observed+'/suggest',headers=headers['manager'],json={'signal':'quiet_service'}).status_code==200
    assert calls[0]['recent_topic_wrong_count']==1
