"""Two-store integration with isolated audio, camera, clock and course providers."""
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.api import learning_cycle, meeting_actions
from app.core.config import settings
from app.domain.learning_daily import SHANGHAI
from app.models import DailyAreaPhotoReview, DailyMeetingSession, DailyStoreCheckin
from app.models.staff_learning import LearningCourseVersion, StaffLearningAssignment
from app.models.store_inventory import StoreStockEvent
from app.services import meeting_sessions
from app.services.media_storage import LocalMediaStorage
from test_inspection_workflow import BASE, FIX, PASS, capture, make_case, process_next
from test_learning_cycle import COURSE, DRILL_KEYS, PREFIX, RETEST_KEYS, content_hash, first_attempt
from test_manager_daily import daily
from test_meeting_sessions import URL, checked, finish, put, room, start, wav


@pytest.mark.parametrize("code", ["hxy-anyang-ziwei-001", "hxy-anyang-huafu-002"])
def test_store_links_follow_real_records_without_rewriting_evidence(code, daily, room, monkeypatch):
    client, factory, ids, headers = daily
    manager = headers["manager"]
    monkeypatch.setattr(settings, "staff_learning_enabled", True)
    monkeypatch.setattr(settings, "technician_training_stores", "1,2")
    monkeypatch.setattr(settings, "learning_ai_enabled", False)
    monkeypatch.setattr(settings, "tencent_asr_secret_id", "synthetic")
    monkeypatch.setattr(settings, "tencent_asr_secret_key", "synthetic")
    monkeypatch.setattr(LocalMediaStorage, "url", lambda self, key: "https://synthetic.invalid/audio")
    sentence = "打水房通道被纸箱挡住，今天由店长移到仓库。收银台复拍，技师甲复练，盘点泡脚袋。"
    monkeypatch.setattr(meeting_sessions, "transcribe_audio", lambda _: sentence)
    monkeypatch.setattr(meeting_actions, "shelf_for_store", lambda store: {
        "available": True, "stale": False, "products": [{"code": "Q1", "name": "泡脚袋"}]})
    issue = make_case(daily, monkeypatch, code)
    today = datetime.now(SHANGHAI).date()
    def count(at):
        with factory.begin() as db:
            db.add(StoreStockEvent(request_id=str(uuid4()), store_id=ids["store"], staff_id=ids["manager"],
                   kind="count", request_hash="x"*64, business_day=today, sku="Q1", stock_unit="个",
                   quantity=3, note="test", created_at=at))
    count(datetime.now(UTC) - timedelta(hours=2))
    with factory.begin() as db:
        # The shared daily fixture includes a non-publishable stub course.
        db.delete(db.get(StaffLearningAssignment, ids["assignment"]))
        db.flush()
        day = db.query(DailyStoreCheckin).one()
        day.business_date = today - timedelta(days=1)
        day.status, day.submitted_at = "submitted", datetime.now(UTC) - timedelta(hours=5)
        db.add(LearningCourseVersion(id=str(uuid4()), code=COURSE["id"], version=COURSE["version"], status="published",
            content=COURSE, content_sha256=content_hash(COURSE), approval_reference="isolated test"))
    task = checked(client.post(PREFIX + "/assignments", headers=manager, json={
        "staff_id":ids["tech_staff"], "course_id":COURSE["id"], "course_version":COURSE["version"],
        "request_id":str(uuid4()), "learning_date":today.isoformat(), "due_time":"23:59"}))["dailyTasks"][0]
    headers["a"] = headers["tech"]
    at = first_attempt((daily, task), mistakes=set())
    now = [at + timedelta(days=1)]
    monkeypatch.setattr(learning_cycle, "server_now", lambda: now[0])
    plan = task["dailyPlanId"]
    path = PREFIX + "/plans/" + plan
    def send(kind, who="tech", **kwargs):
        token = checked(client.get(path + "/progress", headers=headers[who]))["stage_token"]
        return checked(client.post(path + "/practice", headers=headers[who], json={
            "kind":kind, "expected_stage_token":token, "request_id":str(uuid4()), **kwargs}))
    assert send("retest", answers=RETEST_KEYS)["stage"] == "onsite"

    key = start(client, manager)
    action = f"{URL}/{key}/actions"
    assert client.get(action, headers=manager).status_code == 409
    checked(put(client, manager, key, 0, wav()))
    checked(finish(client, manager, key))
    receipt = checked(client.get(f"{URL}/{key}", headers=manager))
    assert receipt["supports_actions"] and receipt["quality"] == "valid"
    assert receipt["parts"][0]["transcript"] == sentence
    assert client.get(action, headers=headers["other"]).status_code == 404
    assert client.get(action, headers=headers["tech"]).status_code == 403
    assert checked(client.get(URL + "/work/actions", headers=headers["other"]))["items"] == []
    choices = checked(client.get(action, headers=manager))["choices"]
    targets = {"issue":str(issue["id"]), "stock":"Q1", "cycle":plan}
    assert {v["kind"]:v["ref"] for v in choices} == targets
    for kind, ref in targets.items():
        body = {"kind": kind, "ref": ref}
        assert client.post(action, headers=manager, json={**body, "ref":"unknown"}).status_code == 409
        assert client.post(action, headers=headers["other"], json=body).status_code == 404
        assert client.post(action, headers=manager, json={**body, "store_id":2}).status_code == 422
        for _ in range(2):
            checked(client.post(action, headers=manager, json=body))
    def states():
        items = checked(client.get(URL + "/work/actions", headers=headers["peer"]))["items"]
        assert len(items) == 3 and all(v["capture_id"] == key for v in items)
        return {v["kind"]:v["state"] for v in items}
    assert states() == {"issue":"fix", "stock":"count", "cycle":"onsite"}
    frame = capture(client, manager, issue, issue=issue["id"])
    assert frame.status_code == 201
    ticket = frame.json()
    checked(client.post(BASE + f"/issues/{issue['id']}/followups", headers=manager,
                        json={**ticket, "expected_review_id":issue["id"]}))
    assert states()["issue"] == "reviewing"
    assert process_next(factory, provider=lambda *a, **k: PASS)
    assert states()["issue"] == "closed"
    closed = checked(client.get(BASE + "?read_only=true", headers=manager))["closed_issues"]
    assert closed[0]["id"] == issue["id"] and closed[0]["last_media"] and closed[0]["original_media"]
    assert send("onsite", "manager", passed=False, note="定位不熟练，需要复练。")["stage"] == "recommend"
    assert states()["cycle"] == "recommend"
    assert send("recommend")["stage"] == "practice"
    assert states()["cycle"] == "practice"
    assert send("practice", answers=DRILL_KEYS)["stage"] == "waiting"
    now[0] += timedelta(days=1)
    assert send("retest", answers=RETEST_KEYS)["stage"] == "onsite"
    result = send("onsite", "manager", passed=True, note="能独立完成现场指认。")
    assert result["stage"] == "complete" and result["first"]["correct"] == 6
    count(datetime.now(UTC))
    assert states() == {"issue":"closed", "cycle":"complete", "stock":"counted"}
    assert all(v["done"] for v in checked(client.get(action, headers=manager))["items"])
    assert checked(client.get(f"{URL}/{key}", headers=manager))["original_result"] == receipt["original_result"]
    with factory.begin() as db:
        assert db.get(DailyAreaPhotoReview, issue["id"]).result == FIX
        assert db.query(DailyStoreCheckin).one().status == "submitted"
        db.get(DailyMeetingSession, key).decision = {"note": "legacy"}
    assert client.get(action, headers=manager).status_code == 409
    assert client.post(action, headers=manager, json={"kind":"stock", "ref":"Q1"}).status_code == 409
    assert checked(client.get(f"{URL}/{key}", headers=manager))["decision"] == {"note":"legacy"}
