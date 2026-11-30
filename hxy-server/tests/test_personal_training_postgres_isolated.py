"""Concurrency tests use only an isolated synthetic PostgreSQL schema."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import threading
import uuid
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from app.db.session import Base
from app.core.config import settings
from app.models import Staff, Store, Technician
from app.models.staff_external_identity import StaffExternalIdentity
from app.models.staff_learning import LearningCourseVersion, StaffLearningAssignment, StaffLearningEvent
from app.models.personal_training import PersonalTrainingGoal, TrainingNotification, TrainingObservation
from app.services import personal_training_delivery as delivery
from app.api.staff_learning import content_hash
from app.services.wecom_staff import WecomMessageReceipt, WecomProviderError

def isolated_database_url():
    url = os.environ.get('PERSONAL_TRAINING_TEST_DATABASE_URL')
    if not url:
        pytest.skip('Set PERSONAL_TRAINING_TEST_DATABASE_URL for isolated PostgreSQL tests')
    try:
        target = make_url(url)
    except Exception:
        raise ValueError('Invalid dedicated PostgreSQL URL') from None
    if target.get_backend_name() != 'postgresql' or target.database != 'qa_training' or target.host not in ('localhost', '127.0.0.1', '::1'):
        raise ValueError('Dedicated loopback qa_training PostgreSQL database is required')
    return url


def test_database_guard_requires_explicit_isolated_loopback(monkeypatch):
    monkeypatch.delenv('PERSONAL_TRAINING_TEST_DATABASE_URL', raising=False)
    with pytest.raises(pytest.skip.Exception):
        isolated_database_url()
    for url in ('sqlite:///qa_training', 'postgresql://example.invalid/qa_training', 'postgresql://127.0.0.1/production'):
        monkeypatch.setenv('PERSONAL_TRAINING_TEST_DATABASE_URL', url)
        with pytest.raises(ValueError):
            isolated_database_url()


@pytest.fixture
def env(monkeypatch):
    url=isolated_database_url()
    schema='pt_'+uuid.uuid4().hex
    control=create_engine(url)
    with control.begin() as conn: conn.execute(text('CREATE SCHEMA "'+schema+'"'))
    engine=create_engine(url,connect_args={'options':'-csearch_path='+schema})
    Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine,expire_on_commit=False)
    monkeypatch.setattr(delivery,'SessionLocal',factory)
    monkeypatch.setattr(settings,'technician_training_stores','1,2')
    monkeypatch.setattr(settings,'personal_training_delivery_enabled',True)
    monkeypatch.setattr(settings,'wecom_corp_id','synthetic-corp')
    monkeypatch.setattr(settings,'wecom_staff_enabled',True)
    monkeypatch.setattr(settings,'wecom_agent_id','1')
    monkeypatch.setattr(settings,'wecom_agent_secret','synthetic')
    monkeypatch.setattr(settings,'h5_public_base_url','https://synthetic.invalid')
    monkeypatch.setattr(settings,'wecom_callback_url','https://synthetic.invalid/api/v1/auth/wecom/callback')
    with factory() as db:
        db.add_all([Store(id=1,store_code='test-a',name='Synthetic A',address='Synthetic'),Store(id=2,store_code='test-b',name='Synthetic B',address='Synthetic')]);db.flush()
        db.add_all([Technician(id=1,store_id=1,code='a-09',name='09',status='available'),Technician(id=2,store_id=2,code='b-09',name='09',status='available')]);db.flush()
        db.add_all([Staff(id=1,username='manager-a',name='Manager',password_hash='unused',role='manager',store_id=1), Staff(id=2,username='tech-a',name='09',password_hash='unused',role='technician',store_id=1,technician_id=1), Staff(id=3,username='tech-b',name='09',password_hash='unused',role='technician',store_id=2,technician_id=2)]);db.flush()
        db.add(StaffExternalIdentity(id=1,provider='wecom',corp_id='synthetic-corp',userid='synthetic-id',staff_id=2,technician_id=1,store_id=1,status='active',binding_version=1));db.flush()
        db.add(LearningCourseVersion(id='c1',code='C',version='v1',status='published',content={'id':'C','version':'v1','title':'Synthetic','category':'Service','minutes':'1','intro':'Synthetic','sections':[],'questions':[],'sources':[]},content_sha256=content_hash({'id':'C','version':'v1','title':'Synthetic','category':'Service','minutes':'1','intro':'Synthetic','sections':[],'questions':[],'sources':[]}),approval_reference='synthetic'))
        db.add(TrainingObservation(id='o1',store_id=1,staff_id=2,actor_id=1,request_id='observe-1',fingerprint='a'*64,kind='initial',context='synthetic',strength='',action='synthetic action',observed_on='2026-12-01'));db.flush()
        db.add(StaffLearningAssignment(id='a1',store_id=1,staff_id=2,staff_name='09',course_version_id='c1',assigned_by=1,revision=1,sections_read=[]));db.flush()
        db.add(StaffLearningEvent(id='e1',store_id=1,assignment_id='a1',actor_id=1,actor_name='manager',request_id='assign-1',assignment_revision=1,fingerprint='a'*64,kind='assign',payload={'daily_plan':{'learning_date':'2026-12-01','due_at':'2026-12-01T12:00:00+00:00'}}));db.flush()
        db.add(PersonalTrainingGoal(id='g1',store_id=1,staff_id=2,actor_id=1,request_id='goal-001',fingerprint='a'*64,observation_id='o1',course_version_id='c1',assignment_id='a1',daily_plan_id='e1',action='synthetic action',status='active'));db.flush()
        db.add(TrainingNotification(id='n1',store_id=1,staff_id=2,goal_id='g1',status='pending',receipt={}));db.commit()
    try:
        yield factory
    finally:
        engine.dispose()
        assert schema.startswith('pt_') and len(schema)==35
        with control.begin() as conn: conn.execute(text('DROP SCHEMA "'+schema+'" CASCADE'))
        control.dispose()

class Provider:
    def __init__(self): self.started=threading.Event();self.release=threading.Event();self.calls=0;self.ambiguous=False
    def verify_member(self, userid): pass
    def send_textcard(self,*args):
        self.calls+=1;self.started.set()
        assert self.release.wait(10)
        if self.ambiguous: raise WecomProviderError()
        return WecomMessageReceipt('accepted',1,0)

def test_two_workers_transfer_and_ambiguous(monkeypatch,env):
    provider=Provider();monkeypatch.setattr(delivery,'get_wecom_provider',lambda:provider)
    moved=threading.Event()
    def transfer():
        with env() as db:
            person=db.get(Staff,2);person.store_id=2;db.commit();moved.set()
    with ThreadPoolExecutor(max_workers=3) as pool:
        first=pool.submit(delivery.dispatch_one,True)
        assert provider.started.wait(10)
        second=pool.submit(delivery.dispatch_one,True)
        assert second.result(timeout=10)=='empty'
        changing=pool.submit(transfer)
        assert not moved.wait(1)
        provider.release.set()
        assert first.result(timeout=10)=='accepted'
        changing.result(timeout=10)
    assert provider.calls==1
    with env() as db:
        row=db.get(TrainingNotification,'n1');assert row.status=='accepted';row.status='pending';db.commit()
    assert delivery.dispatch_one(True)=='blocked'
    assert provider.calls==1
    with env() as db:
        person=db.get(Staff,2);person.store_id=1;row=db.get(TrainingNotification,'n1');row.status='pending';db.commit()
    provider.ambiguous=True
    assert delivery.dispatch_one(True)=='unknown'
    assert delivery.dispatch_one(True)=='empty'
    assert provider.calls==2
    with env() as db:
        row=db.get(TrainingNotification,'n1');row.status='pending';db.commit()
    monkeypatch.setattr(settings,'personal_training_delivery_enabled',False)
    assert delivery.dispatch_one(True)=='disabled'
    monkeypatch.setattr(settings,'personal_training_delivery_enabled',True)
    monkeypatch.setattr(settings,'technician_training_stores','2')
    assert delivery.dispatch_one(True)=='blocked'
    assert provider.calls==2


def test_migration_creates_and_drops_empty_training_tables():
    import importlib.util
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    url=isolated_database_url()
    schema='pm_'+uuid.uuid4().hex
    control=create_engine(url)
    with control.begin() as conn: conn.execute(text('CREATE SCHEMA "'+schema+'"'))
    engine=create_engine(url,connect_args={'options':'-csearch_path='+schema})
    try:
        targets={'training_observations','personal_training_goals','training_notification_outbox'}
        Base.metadata.create_all(engine,tables=[table for table in Base.metadata.sorted_tables if table.name not in targets])
        spec=importlib.util.spec_from_file_location('training_migration',Path('alembic/versions/20261201_personal_training.py'));module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        assert module.down_revision=='20261127_visit_callback_phone'
        with engine.begin() as conn:
            with Operations.context(MigrationContext.configure(conn)): module.upgrade()
            names={row[0] for row in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()"))}
            assert targets.issubset(names)
            with Operations.context(MigrationContext.configure(conn)): module.downgrade()
    finally:
        engine.dispose()
        assert schema.startswith('pm_') and len(schema)==35
        with control.begin() as conn: conn.execute(text('DROP SCHEMA "'+schema+'" CASCADE'))
        control.dispose()


def test_two_stores_same_display_name_scope_and_daily_training(env,monkeypatch):
    from datetime import timedelta,datetime
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.admin import create_staff_token
    from app.api.personal_training import router as training_router
    from app.api.staff_learning import router as learning_router
    from app.db.session import get_db
    from app.domain.learning_daily import SHANGHAI
    monkeypatch.setattr(settings,'staff_learning_enabled',True);monkeypatch.setattr(settings,'environment','test')
    app=FastAPI();app.include_router(training_router,prefix='/api/v1');app.include_router(learning_router,prefix='/api/v1')
    def session():
        with env() as db: yield db
    app.dependency_overrides[get_db]=session
    content=lambda code,store:{'id':code,'version':'v1','title':'Synthetic','category':'Service','minutes':'1','intro':'Synthetic','sections':[{'id':'s','title':'Synthetic','paragraphs':['Synthetic']}],'questions':[{'id':'q','prompt':'Synthetic?','choices':['A','B'],'answer':1,'explanation':'Synthetic'}],'sources':[],'storeIds':[store]}
    with env() as db:
        course=db.get(LearningCourseVersion,'c1');course.content=content('C',1);course.content_sha256=content_hash(course.content)
        second=content('D',2);db.add(LearningCourseVersion(id='c2',code='D',version='v1',status='published',content=second,content_sha256=content_hash(second),approval_reference='synthetic'))
        db.get(PersonalTrainingGoal,'g1').status='cancelled'
        old=db.get(StaffLearningEvent,'e1');old.payload={'daily_plan':{'learning_date':'2020-01-01','due_at':'2020-01-01T12:00:00+00:00'}}
        db.add(Staff(id=4,username='manager-b',name='Manager B',password_hash='unused',role='manager',store_id=2));db.commit()
    auth=lambda i,r:{'Authorization':'Bearer '+create_staff_token(i,r)}
    with TestClient(app) as client:
        deadline=datetime.now(SHANGHAI)+timedelta(minutes=15)
        ids=[]
        for manager,tech,code,wrong_code in [(1,2,'C','D'),(4,3,'D','C')]:
            observation=client.post('/api/v1/personal-training/observations',headers=auth(manager,'manager'),json={'request_id':str(uuid.uuid4()),'staff_id':tech,'observed_on':str(datetime.now(SHANGHAI).date()),'context':'Synthetic scene','strength':'','action':'Confirm comfort after change'})
            assert observation.status_code==200
            plan={'request_id':str(uuid.uuid4()),'observation_id':observation.json()['id'],'course_id':code,'course_version':'v1','learning_date':str(deadline.date()),'due_time':deadline.strftime('%H:%M')}
            assert client.post('/api/v1/personal-training/goals',headers=auth(manager,'manager'),json={**plan,'course_id':wrong_code}).status_code==409
            made=client.post('/api/v1/personal-training/goals',headers=auth(manager,'manager'),json=plan)
            assert made.status_code==200
            goal_id=made.json()['id'];ids.append(goal_id)
            my=client.get('/api/v1/personal-training/goals',headers=auth(tech,'technician')).json()['goals']
            goal=next(g for g in my if g['id']==goal_id)
            assignment=goal['assignment_id'];daily=goal['daily_plan_id']
            def current():return next(x for x in client.get('/api/v1/staff-learning/bootstrap',headers=auth(tech,'technician')).json()['dailyTasks'] if x.get('dailyPlanId')==daily)
            def act(role,who,kind,**payload):return client.post(f'/api/v1/staff-learning/assignments/{assignment}/actions',headers=auth(who,role),json={'request_id':str(uuid.uuid4()),'expected_revision':current()['revision'],'daily_plan_id':daily,'kind':kind,**payload})
            assert act('technician',tech,'mark_section',section_id='s').status_code==200
            assert act('technician',tech,'submit',answers={'q':0}).status_code==200
            assert current()['dailyStatus']=='needs_coaching'
            assert act('manager',manager,'follow_up',note='Practice again together').status_code==200
            assert current()['dailyStatus']=='needs_retry'
            assert act('technician',tech,'submit',answers={'q':1}).status_code==200
            assert current()['dailyStatus']=='completed'
            observed=client.post(f'/api/v1/personal-training/goals/{goal_id}/observations',headers=auth(manager,'manager'),json={'request_id':str(uuid.uuid4()),'kind':'achieved','detail':'Observed the agreed action in practice','observed_on':str(datetime.now(SHANGHAI).date())})
            assert observed.status_code==200
            assert client.post(f'/api/v1/personal-training/goals/{goal_id}/close',headers=auth(manager,'manager'),json={'action':'complete'}).status_code==200
        other=client.get('/api/v1/personal-training/goals',headers=auth(3,'technician')).json()['goals']
        assert all(g['id']!=ids[0] for g in other)


def test_two_managers_same_goal_deduplicated(env,monkeypatch):
    from datetime import datetime, timedelta
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.admin import create_staff_token
    from app.api.personal_training import router
    from app.db.session import get_db
    from app.domain.learning_daily import SHANGHAI
    monkeypatch.setattr(settings,'staff_learning_enabled',True);monkeypatch.setattr(settings,'environment','test')
    app=FastAPI();app.include_router(router,prefix='/api/v1')
    def session():
        with env() as db: yield db
    app.dependency_overrides[get_db]=session
    with env() as db:
        db.get(PersonalTrainingGoal,'g1').status='cancelled'
        old=db.get(StaffLearningEvent,'e1');old.payload={'daily_plan':{'learning_date':'2020-01-01','due_at':'2020-01-01T12:00:00+00:00'}}
        db.add(Staff(id=4,username='manager-extra',name='Manager extra',password_hash='unused',role='manager',store_id=1));db.commit()
    headers=lambda actor:{'Authorization':'Bearer '+create_staff_token(actor,'manager')}
    deadline=datetime.now(SHANGHAI)+timedelta(minutes=15)
    data={'observation_id':'o1','course_id':'C','course_version':'v1','learning_date':str(deadline.date()),'due_time':deadline.strftime('%H:%M')}
    def make(actor):
        with TestClient(app) as client:return client.post('/api/v1/personal-training/goals',headers=headers(actor),json={**data,'request_id':str(uuid.uuid4())})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(make,[1,4]))
    assert [r.status_code for r in results]==[200,200]
    assert results[0].json()['id']==results[1].json()['id']
    with env() as db:
        active=list(db.scalars(select(PersonalTrainingGoal).where(PersonalTrainingGoal.store_id==1,PersonalTrainingGoal.staff_id==2,PersonalTrainingGoal.status=='active')))
        assert len(active)==1
        assert len(list(db.scalars(select(TrainingNotification).where(TrainingNotification.goal_id==active[0].id))))==1
