from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import learning_tryouts as trial
from app.api import wecom_staff
from app.api.admin import create_staff_token
from app.api.staff_learning import router as daily
from app.core.config import settings
from app.db.session import Base, get_db
from app.models import AuditLog, Staff, StaffExternalIdentity, StaffScopeAssignment, Store, Technician
from app.models.staff_learning import LearningCourseVersion, StaffLearningAssignment, StaffLearningEvent
from app.services import wecom_staff as auth
from scripts.issue_staff_learning_tryout import issue
from scripts.publish_staff_learning import reconcile_courses


class SyntheticDirectory:
    def exchange_code(self, code):
        assert code in {"recipient", "peer", "other-store", "tech"}
        return code

    def verify_member(self, userid, expected_name=None):
        assert userid in {"recipient", "peer", "other-store", "tech"}


@pytest.fixture
def scenario(monkeypatch):
    config = dict(environment="test", wecom_staff_enabled=True, wecom_corp_id="trial-test-corp",
                  wecom_agent_id="100008", wecom_agent_secret="synthetic", staff_learning_enabled=True,
                  h5_public_base_url="https://testserver/", wecom_callback_url="https://testserver/api/v1/auth/wecom/callback")
    for key, value in config.items(): monkeypatch.setattr(settings, key, value)
    engine = create_engine("sqlite://", connect_args={"check_same_thread":False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    app = FastAPI()
    for router in (wecom_staff.router,trial.router,daily):
        app.include_router(router, prefix="/api/v1")
    provider = SyntheticDirectory()
    def db_scope():
        with sessions() as db: yield db
    app.dependency_overrides[get_db] = db_scope
    app.dependency_overrides[auth.get_wecom_provider] = lambda: provider
    monkeypatch.setattr(auth,"get_wecom_provider", lambda: provider)
    key = str(uuid4())
    with sessions.begin() as db:
        db.add_all([Store(id=i,store_code={1:"hxy-anyang-ziwei-001",2:"hxy-anyang-huafu-002"}[i],name=f"Store {i}",address="Synthetic") for i in (1,2)])
        db.flush()
        ids={}
        for idx, (subject,sid,role) in enumerate([("recipient",2,"manager"),("peer",2,"manager"),("other-store",1,"manager"),("tech",2,"technician")],10):
            tech=Technician(id=idx,code=subject,store_id=sid,name=subject,status="available")
            db.add(tech);db.flush()
            staff=Staff(id=idx,username=subject,name=subject,role=role,status="active",password_hash="unused",store_id=sid,technician_id=tech.id)
            db.add(staff);db.flush()
            if role=="manager":
                db.add(StaffScopeAssignment(staff_id=idx,role="store_manager",scope_type="store",scope_id=sid,status="active"))
            identity=StaffExternalIdentity(provider="wecom",corp_id=settings.wecom_corp_id,userid=subject,staff_id=idx,store_id=sid,technician_id=idx,status="active")
            db.add(identity);db.flush()
            ids[subject]=(idx, identity.id)
        pack=Path(__file__).resolve().parents[1]/"content/staff-learning/foot-landmarks-20261201-manifest.json"
        preview=reconcile_courses(db,pack)
        reconcile_courses(db,pack,apply=True,expected_hash=preview["preview_hash"])
        course=db.scalar(select(LearningCourseVersion))
        staff_id,binding=ids["recipient"]
        db.add(AuditLog(entity_type=trial.ENTITY,entity_id=key,action=trial.INVITATION,actor_type="system",store_id=2,
                        detail=dict(staff_id=staff_id,technician_id=staff_id,wecom_binding=[binding,1],course_version_id=course.id,
                                    content_sha256=course.content_sha256,expires_at=(datetime.now(UTC)+timedelta(days=7)).isoformat())))
        content=course.content

    with TestClient(app,base_url="https://testserver") as client:
        def login(subject):
            nonce=uuid4().hex
            init=client.post("/api/v1/auth/wecom/authorize",json={"entry_nonce":nonce})
            assert init.status_code==200
            state=parse_qs(urlparse(init.json()["authorization_url"]).query)["state"][0]
            assert client.get("/api/v1/auth/wecom/callback",params={"state":state,"code":subject},follow_redirects=False).status_code==303
            exchange=client.post("/api/v1/auth/wecom/exchange",json={"attempt_id":init.json()["attempt_id"],"entry_nonce":nonce})
            assert exchange.status_code==200,exchange.text
            return {"Authorization":"Bearer "+exchange.json()["token"]}
        yield client,sessions,ids,login,"/api/v1/staff-learning/tryouts/"+key,content
    engine.dispose()


def test_real_oauth_subject_can_practice_without_an_assignment(scenario):
    client,sessions,ids,login,path,content=scenario
    person=login("recipient")
    before=client.get("/api/v1/staff-learning/bootstrap",headers=person).json()
    initial=client.get(path,headers=person).json()
    assert initial["participant"]["staffId"]==ids["recipient"][0]
    assert all(q.get("figure") and "answer" not in q and "explanation" not in q for q in initial["course"]["questions"])
    def post(kind,rev,**extra):
        return dict(kind=kind,request_id=str(uuid4()),expected_revision=rev,**extra)
    def action(body): return client.post(path+"/actions",json=body,headers=person)
    answers={q["id"]:q["answer"] for q in content["questions"]}
    assert action(post("submit",0,answers=answers)).status_code==422
    assert action(post("mark_section",0,section_id=content["sections"][1]["id"])).status_code==422
    assert action(post("follow_up",0,note="Example")).status_code==422
    for idx,s in enumerate(content["sections"]):
        cmd=post("mark_section",idx,section_id=s["id"])
        result=action(cmd)
        assert result.status_code==200 and result.json()["item"]["revision"]==idx+1
        assert action(cmd).json()==result.json()
        assert action({**cmd,"section_id":"changed"}).status_code==409
    assert action(post("submit",0,answers=answers)).status_code==409
    first=content["questions"][0]
    wrong={**answers,first["id"]:(first["answer"]+1)%len(first["choices"])}
    cmd=post("submit",3,answers=wrong)
    finished=action(cmd)
    assert finished.status_code==200
    result=finished.json()["item"]["attempts"][-1]
    assert (result["correct"],result["total"],len(result["review"]))==(5,6,6)
    assert action(cmd).json()==finished.json()
    assert action(post("submit",4,answers=answers)).json()["item"]["attempts"][-1]["correct"]==6
    assert len(client.get(path,headers=person).json()["item"]["attempts"])==2
    after=client.get("/api/v1/staff-learning/bootstrap",headers=person).json()
    assert after.pop("serverNow") and before.pop("serverNow")
    assert after==before
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(StaffLearningAssignment))==0
        assert db.scalar(select(func.count()).select_from(StaffLearningEvent))==0
        assert db.scalar(select(func.count(AuditLog.id)).where(AuditLog.action==trial.ACTION))==5
        assert db.get(Staff,ids["recipient"][0]).role=="manager"


def test_forwarding_expiry_binding_change_and_password_login(scenario):
    client,sessions,ids,login,path,content=scenario
    assert client.get(path).status_code==401
    person=login("recipient")
    for subject in ("peer","other-store","tech"):
        other=login(subject)
        assert client.get(path,headers=other).status_code==404
        body=dict(kind="mark_section",expected_revision=0,request_id=str(uuid4()),section_id=content["sections"][0]["id"])
        assert client.post(path+"/actions",headers=other,json=body).status_code==404
    password={"Authorization":"Bearer "+create_staff_token(ids["recipient"][0],"manager")}
    assert client.get(path,headers=password).status_code==404
    with sessions.begin() as db:
        grant=db.scalar(select(AuditLog).where(AuditLog.action==trial.INVITATION))
        original=grant.detail
        grant.detail={**original,"expires_at":(datetime.now(UTC)-timedelta(hours=1)).isoformat()}
    assert client.get(path,headers=person).status_code==410
    with sessions.begin() as db:
        g=db.scalar(select(AuditLog).where(AuditLog.action==trial.INVITATION))
        g.detail=original
        binding=db.get(StaffExternalIdentity,ids["recipient"][1])
        binding.status="disabled"
    assert client.get(path,headers=person).status_code in (401,403)


def test_operator_freezes_subject_and_repeated_invite_is_read_only(scenario):
    _, sessions, ids, _, _, _ = scenario
    with sessions.begin() as db:
        recipient = db.get(Staff, ids["recipient"][0])
        args = dict(key=uuid4(), store_id=2, name=recipient.name, course_code="foot-landmarks-reflex-01",
                    version="20261201-v1", expires_at=datetime.now(UTC) + timedelta(days=2))
        pre = issue(db, **args)
        assert pre["status"] == "preview" and pre["questions"] == 6
        with pytest.raises(ValueError, match="differs"):
            issue(db, **args, expected="0" * 64)
        assert issue(db, **args, expected=pre["preview_sha256"])["status"] == "issued"
        assert issue(db, **args, expected=pre["preview_sha256"])["status"] == "already_issued"
        assert db.scalar(select(func.count(AuditLog.id)).where(AuditLog.entity_id == str(args["key"]))) == 1
        with pytest.raises(ValueError, match="Expiry"):
            issue(db, **{**args, "expires_at": datetime.now(UTC) + timedelta(days=8)})
