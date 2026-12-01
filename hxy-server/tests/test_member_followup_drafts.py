"""Real HTTP adapter and store/consent boundaries for on-demand follow-up drafts."""

from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
from threading import Event as Signal, Thread

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import func, select

from app.core.config import settings
from app.models.member_followup import MemberFollowupEvent as Event, MemberFollowupTask as Task
from app.models.technician_service_feedback import TechnicianServiceGrant as Grant, TechnicianServiceHandoff as Handoff
from app.services import member_followup_draft as drafts
from app.services.learning_ai import LearningAIReply, LearningAIUnavailable
from test_member_followups import M, T, PHONE, REVIEW_PHONE, env, header, make, now, promise, send


OPENING = "您好，上次和您约好再聊聊力度。"
QUESTION = "您觉得上次服务时的力度怎么样？"


def authored(env, *, topic="pressure"):
    client, _, _ = env
    body = promise(101, "私有诊断词 " + REVIEW_PHONE + "，约好确认力度。")
    if topic:
        body["reason_topic"] = topic
    result = client.post(T, headers=header(11, "draft-promise"), json=body)
    assert result.status_code == 200, result.text
    return result.json()["id"]


@pytest.fixture
def model_http(monkeypatch):
    class ModelHandler(BaseHTTPRequestHandler):
        calls = []

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.calls.append({"path": self.path, "payload": payload})
            content = json.dumps({"opening": OPENING, "question": QUESTION}, ensure_ascii=False)
            body = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            return

    with ThreadingHTTPServer(("127.0.0.1", 0), ModelHandler) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        monkeypatch.setattr(settings, "learning_ai_enabled", True)
        monkeypatch.setattr(settings, "learning_ai_model", "synthetic-text")
        monkeypatch.setattr(settings, "learning_ai_base_url", f"http://127.0.0.1:{server.server_port}")
        monkeypatch.setattr(settings, "learning_ai_api_key", "synthetic-loopback")
        try:
            yield ModelHandler.calls
        finally:
            server.shutdown()
            worker.join(timeout=3)


def test_grant_to_promise_and_model_is_explicit_scoped_and_cached(env, model_http):
    client, sessions, _ = env
    # Run the new event index from the actual migration, not only the ORM schema.
    script = Path(__file__).resolve().parents[1] / "alembic/versions/20261201_member_followups.py"
    spec = importlib.util.spec_from_file_location("followup_draft_migration", script)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with sessions.kw["bind"].begin() as connection, Operations.context(MigrationContext.configure(connection)):
        migration.downgrade()
        migration.upgrade()
    entry = T + "/grants/101"
    assert client.get(entry, headers=header(12)).status_code == 404
    offered = client.get(entry, headers=header(11)).json()
    assert offered["state"] == "available" and offered["grant"]["id"] == 101 and PHONE not in str(offered)
    task = authored(env)
    assert client.get(entry, headers=header(11)).json() == {"state":"existing", "task_id":task}
    path = T + "/" + task
    for endpoint in (T, path, path):
        assert client.get(endpoint, headers=header(11)).status_code == 200
    assert send(env) == {"accepted":1}
    assert model_http == []
    assert client.post(M + "/" + task + "/draft", headers=header(1), json={"version":1}).status_code == 404
    assert client.post(path + "/draft", headers=header(21), json={"version":1}).status_code == 404
    expected = {"source":"ai", "opening":OPENING, "question":QUESTION}
    for _ in range(2):
        result = client.post(path + "/draft", headers=header(11), json={"version":1})
        assert result.status_code == 200 and result.json() == expected
    assert len(model_http) == 1 and model_http[0]["path"] == "/chat/completions"
    payload = model_http[0]["payload"]
    assert payload["model"] == "synthetic-text" and json.loads(payload["messages"][1]["content"]) == {"回访主题":"力度"}
    raw = json.dumps(payload, ensure_ascii=False)
    assert all(value not in raw for value in (PHONE, REVIEW_PHONE, "私有诊断词", "合成会员", task, "员工11"))
    detail = client.get(path, headers=header(11)).json()
    assert detail["version"] == 1 and [e["kind"] for e in detail["history"]] == ["created"]
    assert send(env) == {"already_claimed":1}
    with sessions() as db:
        assert db.scalar(select(func.count(Event.id)).where(Event.kind == "opening_draft")) == 1
    transfer = client.post(path + "/handoff", headers=header(11, "draft-handoff"),
                           json={"version":1, "reason":"由店长接手"})
    assert transfer.status_code == 200
    assert client.get(entry, headers=header(11)).json() == {"state":"assigned"}
    assert client.post(path + "/draft", headers=header(11), json={"version":2}).status_code == 404
    assert client.post(M + "/" + task + "/draft", headers=header(1), json={"version":2}).json() == expected
    assert len(model_http) == 2


@pytest.mark.parametrize("failure", ["offline", "invented_reply", "private_phone"])
def test_model_failure_or_unfounded_claim_falls_back_once(env, monkeypatch, failure):
    client, sessions, _ = env
    task = authored(env)
    calls = []
    class Model:
        def chat(self, messages, **_kwargs):
            calls.append(messages)
            if failure == "offline":
                raise LearningAIUnavailable()
            text = "您好，上次力度合适。" if failure == "invented_reply" else "您好，请拨打" + PHONE
            return LearningAIReply(json.dumps({"opening":text, "question":QUESTION}), {})
    monkeypatch.setattr(drafts, "provider", Model)
    for _ in range(2):
        result = client.post(T + "/" + task + "/draft", headers=header(11), json={"version":1})
        assert result.json() == drafts.NEUTRAL
    assert len(calls) == 1
    with sessions() as db:
        record = db.scalar(select(Event).where(Event.kind == "opening_draft"))
        assert json.loads(record.note) == drafts.NEUTRAL and PHONE not in record.note


def test_only_current_same_service_confirmed_evidence_can_refine_older_promises(env, model_http):
    from datetime import timedelta
    client, sessions, _ = env
    task = authored(env, topic=None)
    path = T + "/" + task + "/draft"
    with sessions.begin() as db:
        db.add(Handoff(store_id=1, customer_id=1, grant_id=102, dimension="pressure", value="lighter",
                       confirmed_at=now() - timedelta(hours=1), expires_at=now() + timedelta(days=1)))
    assert client.post(path, headers=header(11), json={"version":1}).json() == drafts.NEUTRAL
    assert model_http == []
    with sessions.begin() as db:
        db.scalar(select(Handoff)).grant_id = 101
    assert client.post(path, headers=header(11), json={"version":1}).json()["source"] == "ai"
    context = json.loads(model_http[0]["payload"]["messages"][1]["content"])
    assert context == {"回访主题":"力度", "顾客已确认的下次服务要点":"下次从较轻力度开始确认"}
    with sessions.begin() as db:
        db.scalar(select(Handoff)).value = None
    assert client.post(path, headers=header(11), json={"version":1}).json() == drafts.NEUTRAL
    assert len(model_http) == 1


def test_withdrawal_while_model_runs_discards_generated_text(env, monkeypatch):
    client, sessions, _ = env
    task = authored(env)
    class Model:
        def chat(self, *_args, **_kwargs):
            with sessions.begin() as db:
                db.get(Grant, 101).revoked_at = now()
            return LearningAIReply(json.dumps({"opening":OPENING, "question":QUESTION}), {})
    monkeypatch.setattr(drafts, "provider", Model)
    result = client.post(T + "/" + task + "/draft", headers=header(11), json={"version":1})
    assert result.status_code == 409 and OPENING not in result.text
    assert client.get(T + "/grants/101", headers=header(11)).status_code == 409
    with sessions() as db:
        assert not db.scalar(select(Event.note).where(Event.kind == "opening_draft"))


def test_concurrent_same_evidence_reserves_only_one_model_request(env, monkeypatch):
    if not os.environ.get("FOLLOWUP_TEST_DATABASE_URL"):
        pytest.skip("Exercise independent PostgreSQL connections")
    client, sessions, _ = env
    task = authored(env)
    started, release = Signal(), Signal()
    calls = []
    class Model:
        def chat(self, messages, **kwargs):
            calls.append(messages)
            started.set()
            assert release.wait(timeout=8)
            return LearningAIReply(json.dumps({"opening":OPENING, "question":QUESTION}), {})
    monkeypatch.setattr(drafts, "provider", Model)
    def request():
        return client.post(T + "/" + task + "/draft", headers=header(11), json={"version":1})
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(request)
        try:
            assert started.wait(timeout=6)
            other = pool.submit(request).result(timeout=5)
            assert other.json()["source"] == "pending"
        finally:
            release.set()
        assert first.result(timeout=5).json()["source"] == "ai"
    assert request().json()["source"] == "ai" and len(calls) == 1
    with sessions() as db:
        assert db.get(Task, task).version == 1
