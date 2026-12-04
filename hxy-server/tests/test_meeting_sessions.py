import io
import os
import uuid
import wave
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.api import meeting_sessions as routes
from app.api.admin import create_staff_token
from app.core.config import settings
from app.db.session import Base, get_db
from app.main import app
from app.models import DailyMeetingPart, DailyMeetingSession, MediaAsset, Staff, Store
from app.services import daily_ops_retention as retention, meeting_sessions as service
from app.services.media_storage import LocalMediaStorage, MediaStorageError
from test_manager_daily import daily, BASE

URL = BASE + "/recordings"


def wav(samples=b"\x01\x00" * 1600):
    output = io.BytesIO()
    with wave.open(output, "wb") as writer:
        writer.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        writer.writeframes(samples)
    return output.getvalue()


def start(c, auth, **fields):
    key = fields.pop("capture_id", str(uuid.uuid4()))
    result = c.post(URL + "/start", headers=auth, json={"capture_id": key, **fields})
    assert result.status_code == 200, result.text
    return key


def put(c, auth, key, index, data):
    return c.put(f"{URL}/{key}/parts/{index}", headers=auth, files={"file": ("test.wav", data, "audio/wav")})


def finish(c, auth, key, count=1):
    return c.post(f"{URL}/{key}/finish", headers=auth, json={"part_count": count})


def checked(response):
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def room(daily, monkeypatch, tmp_path):
    c, factory, ids, headers = daily
    monkeypatch.setattr(settings, "media_storage_root", str(tmp_path))
    monkeypatch.setattr(settings, "tencent_asr_secret_id", "")
    monkeypatch.setattr(service, "SessionLocal", factory)
    with factory() as db:
        other = Store(store_code="other-meetings", name="Other", address="Synthetic")
        db.add(other)
        db.flush()
        for role, store in (("peer", ids["store"]), ("other", other.id)):
            staff = Staff(username=role, store_id=store, role="manager", name=role, password_hash="unused")
            db.add(staff)
            db.flush()
            headers[role] = {"Authorization": "Bearer " + create_staff_token(staff.id, "manager")}
        db.commit()
    headers["tech"] = {"Authorization": "Bearer " + create_staff_token(ids["tech_staff"], "technician")}
    return c, factory, headers


def test_receipts_auth_original_review_and_handoff(room):
    c, factory, h = room
    a = h["manager"]
    key = start(c, a)
    assert start(c, a, capture_id=key) == key
    trouble = f"{URL}/{key}/technical-issue"
    for _ in range(2):
        reported = checked(c.post(trouble, headers=a, json={"code":"microphone_unavailable"}))
        assert len(reported["technical_issues"]) == 1 and not reported["saved_at"]
    assert c.post(trouble, headers=h["peer"], json={"code":"local_storage"}).status_code == 404
    assert c.get(URL, headers=h["tech"]).status_code == 403
    assert c.get(URL, headers=h["admin"]).status_code == 403
    assert c.post(URL + "/start", headers=a, json={"capture_id": str(uuid.uuid4()), "business_date":"2000-01-01"}).status_code == 422
    assert c.post(URL + "/start", headers=h["other"], json={"capture_id":key}).status_code == 404
    assert c.get(f"{URL}/{key}", headers=h["other"]).status_code == 404
    assert put(c, h["peer"], key, 0, wav()).status_code == 404
    assert put(c, a, key, 0, wav(b"")).status_code == 422
    assert put(c, a, key, 0, wav()[:-2]).status_code == 422
    assert put(c, a, key, 0, b"broken").status_code == 422
    data = wav()
    part = checked(put(c, a, key, 1, data))["parts"][0]
    assert checked(put(c, a, key, 1, data))["parts"][0] == part
    assert put(c, a, key, 1, wav(b"\x02\x00"*10)).status_code == 409
    assert finish(c, a, key, 2).status_code == 409
    checked(put(c, a, key, 0, wav(b"\x00\x00"*160)))
    assert finish(c, h["other"], key, 2).status_code == 404
    receipt = checked(finish(c, a, key, 2))
    assert receipt["quality"] == "review" and receipt["duration_seconds"] == pytest.approx(.11)
    assert receipt["saved_at"] and {i["code"] for i in receipt["technical_issues"]} >= {
        "undecodable_audio", "missing_parts", "transcription_unavailable"}
    assert checked(finish(c, a, key, 2)) == receipt
    assert put(c, a, key, 2, data).status_code == 409
    assert c.get(part["url"], headers=h["peer"]).content == data
    assert c.get(part["url"], headers=h["tech"]).status_code == 403
    assert c.get(part["url"], headers=h["other"]).status_code == 404
    assert c.get(part["url"], headers=h["admin"]).status_code == 404
    assert c.delete(part["url"].removesuffix("/content"), headers=a).status_code == 409
    assert c.get("/api/v1/admin/media", headers=a).json()["items"] == []
    assert not c.get(URL, headers=a).json()["day_complete"]
    assert not c.post(BASE + "/submit", headers=a).json()["detail"]["has_meeting"]
    body = {"part_index": 1, "start_seconds": 0, "end_seconds": .1, "note": "已回听门店安排", "decision": "valid"}
    review_url = f"{URL}/{key}/review"
    assert c.post(review_url, headers=a, json={**body,"part_index":0}).status_code == 422
    assert c.post(review_url, headers=a, json={**body,"end_seconds":.2}).status_code == 422
    assert c.post(review_url, headers=h["other"], json=body).status_code == 404
    corrected = checked(c.post(review_url, headers=h["peer"], json=body))
    assert checked(c.post(review_url, headers=h["peer"], json=body)) == corrected
    assert corrected["original_result"] == receipt["original_result"]
    assert corrected["evidence"][0]["part_index"] == 1 and corrected["reviews"][0]["staff_id"]
    assert c.get(URL, headers=a).json()["day_complete"]
    assert c.get(BASE, headers=a).json()["completion"]["has_meeting"]
    handoff = {"note":"午班检查通道","owner":"当班店长","due":receipt["business_date"]}
    assert checked(c.post(f"{URL}/{key}/decision", headers=a, json=handoff))["decision"]["note"] == handoff["note"]
    assert c.post(review_url, headers=a, json={**body,"decision":"invalid"}).status_code == 409
    appealed = checked(c.post(f"{URL}/{key}/appeal", headers=a, json={"note":"请核对第二段原声"}))
    assert appealed["quality"] == "valid"
    reversed_view = checked(c.post(review_url, headers=a, json={**body,"decision":"invalid"}))
    assert len(reversed_view["reviews"]) == 2 and reversed_view["appeal"]["resolved_at"]
    assert not c.get(URL, headers=a).json()["day_complete"]
    assert start(c, a, parent_id=key) != key
    assert c.post(URL + "/start", headers=h["other"], json={"capture_id":str(uuid.uuid4()),"parent_id":key}).status_code == 404


def test_frozen_day_duplicate_and_preserved_original(room, monkeypatch):
    c, db, h = room
    a = h["manager"]
    today = routes.business_date(datetime.now(UTC))
    yesterday = today - timedelta(days=1)
    monkeypatch.setattr(routes, "business_date", lambda _: yesterday)
    key = start(c, a)
    monkeypatch.setattr(routes, "business_date", lambda _: today)
    pcm = b"\x02\x01"*8000
    checked(put(c, a, key, 0, wav(pcm)))
    assert checked(finish(c, a, key))["business_date"] == str(yesterday)
    body = {"part_index":0,"start_seconds":0,"end_seconds":.5,"decision":"valid","note":"已回听"}
    checked(c.post(f"{URL}/{key}/review", headers=a, json=body))
    assert c.get(URL, headers=a, params={"date":str(yesterday)}).json()["day_complete"]
    assert not c.get(URL, headers=a).json()["day_complete"]
    assert c.get(BASE, headers=a, params={"date":str(yesterday)}).json()["completion"]["has_meeting"]
    for auth, visible in ((a, key), (h["other"], None)):
        duplicate = start(c, auth)
        checked(put(c, auth, duplicate, 0, wav(pcm[:900])))
        checked(put(c, auth, duplicate, 1, wav(pcm[900:])))
        copy = checked(finish(c, auth, duplicate, 2))
        assert copy["hard_failure"] and copy["duplicate_of"] == visible and copy["quality"] == "invalid"
        assert c.post(f"{URL}/{duplicate}/review", headers=auth, json=body).status_code == 409
        assert not c.get(URL, headers=auth).json()["day_complete"]


def test_silence_and_retention_with_storage_retry(room, monkeypatch):
    c, factory, h = room
    a = h["manager"]
    key = start(c, a)
    for i in range(2):
        checked(put(c, a, key, i, wav(b"\x00\x00"*160)))
    captured = checked(finish(c, a, key, 2))
    assert captured["quality"] == "invalid" and captured["hard_failure"]
    now = datetime.now(UTC)
    with factory() as db:
        row = db.get(DailyMeetingSession, key)
        row.retention_until = now - timedelta(seconds=1)
        db.commit()
    assert c.get(f"{URL}/{key}", headers=a).status_code == 404
    assert c.get(captured["parts"][0]["url"], headers=a).status_code == 404
    local = LocalMediaStorage(settings.media_storage_root)
    original = local.delete
    first = True
    def fails_once(object_key):
        nonlocal first
        if first:
            first = False
            raise MediaStorageError("synthetic")
        original(object_key)
    monkeypatch.setattr(local, "delete", fails_once)
    monkeypatch.setattr(retention, "get_media_storage", lambda _: local)
    with factory() as db:
        assert retention.purge_recording_parts(db, now) == 1
        assert not db.get(DailyMeetingSession, key).purged
        assert retention.purge_recording_parts(db, now) == 1
        row = db.get(DailyMeetingSession, key)
        assert row.purged and row.original_result is None and row.audio_hash
        assert db.query(DailyMeetingPart).count() == 0
        assert all(m.deleted_at and not local.path(m.object_key).exists() for m in db.scalars(select(MediaAsset)))


def test_asr_retry_and_restart_use_actual_transcript(room, monkeypatch):
    c, factory, h = room
    a = h["manager"]
    key = start(c, a)
    checked(put(c, a, key, 0, wav()))
    first = checked(finish(c, a, key))
    assert first["quality"] == "review"
    monkeypatch.setattr(settings, "tencent_asr_secret_id", "synthetic")
    monkeypatch.setattr(settings, "tencent_asr_secret_key", "synthetic")
    monkeypatch.setattr(LocalMediaStorage, "url", lambda self, key: "https://synthetic.invalid/audio")
    sentence = "打水房通道被纸箱挡住，今天由店长移到仓库。"
    monkeypatch.setattr(service, "transcribe_audio", lambda _: sentence)
    checked(c.post(f"{URL}/{key}/retry-transcribe", headers=a))
    updated = checked(c.get(f"{URL}/{key}", headers=a))
    assert updated["quality"] == "valid" and updated["evidence"][0]["quote"] in sentence
    assert [(r["source"],r["verdict"]) for r in updated["reviews"]] == [("retry","pending"),("system","valid")]
    assert updated["parts"][0]["transcript"] == sentence and updated["original_result"] == first["original_result"]
    broken = start(c, a)
    checked(put(c, a, broken, 0, wav(b"\x06\x00"*160)))
    def failed(_):
        raise RuntimeError("private provider path")
    monkeypatch.setattr(service, "transcribe_audio", failed)
    checked(finish(c, a, broken))
    failed_view = checked(c.get(f"{URL}/{broken}", headers=a))
    assert failed_view["quality"] == "review" and failed_view["parts"][0]["transcript"] is None
    assert "private provider" not in str(failed_view)
    with factory() as db:
        item = db.get(DailyMeetingSession, broken)
        part = db.get(DailyMeetingPart, (broken, 0))
        item.quality = "pending"
        part.asr_status = "running"
        part.asr_started_at = datetime.now(UTC) - timedelta(minutes=10)
        db.commit()
    monkeypatch.setattr(service, "transcribe_audio", lambda _: sentence)
    checked(c.get(f"{URL}/{broken}", headers=a))
    assert checked(c.get(f"{URL}/{broken}", headers=a))["quality"] == "valid"


def test_postgres_migration_and_recording_races(monkeypatch, tmp_path):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect, text
    from app.models import DailyMeetingRecording, DailyStoreCheckin
    from test_manager_daily import _legacy_meeting, _media

    target = os.environ.get("MEETING_TEST_POSTGRES_URL")
    if not target:
        pytest.skip("Set MEETING_TEST_POSTGRES_URL for isolated PostgreSQL")
    url = make_url(target)
    assert url.get_backend_name() == "postgresql" and url.database == "qa_meetings" and url.host == "127.0.0.1"
    control = create_engine(url)
    schema = "meeting_" + uuid.uuid4().hex
    with control.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    monkeypatch.setenv("PGOPTIONS", "-csearch_path=" + schema)
    monkeypatch.setattr(settings, "database_url", target)
    monkeypatch.setattr(settings, "media_storage_root", str(tmp_path))
    monkeypatch.setattr(settings, "tencent_asr_secret_id", "")
    engine = create_engine(url)
    factory = sessionmaker(engine, expire_on_commit=False)
    cfg = Config("alembic.ini")

    def override():
        with factory() as db:
            yield db

    def parallel(actions):
        gate = Barrier(len(actions))
        def perform(action):
            gate.wait(15)
            return action()
        with ThreadPoolExecutor(max_workers=len(actions)) as workers:
            return list(workers.map(perform, actions))

    try:
        # The project baseline is a stamp for a preexisting schema.
        old = [table for table in Base.metadata.sorted_tables
               if table.name not in {"daily_meeting_parts", "daily_meeting_sessions"}]
        Base.metadata.create_all(engine, tables=old)
        command.stamp(cfg, "20261201_learning_cycle")
        old_tables = set(inspect(engine).get_table_names())
        with factory() as db:
            store = Store(store_code="legacy", name="Synthetic", address="Test")
            live = Store(store_code="meeting", name="Synthetic", address="Test")
            db.add_all([store, live])
            db.flush()
            manager = Staff(store_id=store.id, username="before", role="manager", name="Manager", password_hash="unused")
            actor = Staff(store_id=live.id, username="during", role="manager", name="Manager", password_hash="unused")
            db.add_all([manager, actor])
            db.flush()
            old_id = _media(db, store.id, manager.id, "audio")
            _legacy_meeting(db, {"store":store.id,"manager":manager.id}, old_id)
            old_day = db.scalar(select(DailyStoreCheckin))
            old_day.status, old_day.submitted_at = "submitted", datetime.now(UTC)
            db.commit()
            old_token = {"Authorization":"Bearer " + create_staff_token(manager.id, "manager")}
            auth = {"Authorization":"Bearer " + create_staff_token(actor.id, "manager")}
            def snapshot():
                return [db.execute(text("SELECT * FROM " + table + " ORDER BY id")).all()
                        for table in ("daily_store_checkins", "daily_meeting_recordings", "media_assets")]
            before = snapshot()
            db.rollback()
            command.upgrade(cfg, "20261204_meeting_sessions")
            assert set(inspect(engine).get_table_names()) - old_tables == {"daily_meeting_sessions", "daily_meeting_parts"}
            assert snapshot() == before

        app.dependency_overrides[get_db] = override
        with TestClient(app) as c:
            history = checked(c.get(URL, headers=old_token))
            assert history["legacy_count"] == 1 and history["day_complete"] and not history["items"]
            assert [row["media"]["id"] for row in history["legacy_recordings"]] == [old_id]
            original = checked(c.get(BASE, headers=old_token))
            assert checked(c.post(BASE + "/submit", headers=old_token))["submitted_at"] == original["submitted_at"]
            legacy = checked(c.post(BASE + "/meeting", headers=old_token, json={"media_id":old_id,"duration_seconds":100}))
            assert legacy["meetings"][0]["duration_seconds"] == 600
            assert legacy["meetings"][0]["media"]["id"] == old_id
            key = str(uuid.uuid4())
            assert parallel([lambda: start(c, auth, capture_id=key)] * 4) == [key] * 4
            sound = wav()
            parts = parallel([lambda: checked(put(c, auth, key, 0, sound))] * 4)
            assert len({row["parts"][0]["media_id"] for row in parts}) == 1
            receipts = parallel([lambda: checked(finish(c, auth, key))] * 3)
            assert all(row == receipts[0] for row in receipts)

            keys = [start(c, auth) for _ in range(2)]
            for k in keys:
                checked(put(c, auth, k, 0, wav(b"\x03\x00"*320)))
            results = parallel([lambda k=k: checked(finish(c, auth, k)) for k in keys])
            assert sorted(r["quality"] for r in results) == ["invalid", "review"]
            winner = next(row for row in results if row["quality"] == "review")
            assert next(row for row in results if row["quality"] == "invalid")["duplicate_of"] == winner["capture_id"]
        with factory() as db:
            assert db.scalar(select(func.count()).select_from(DailyMeetingPart)) == 3
            assert db.scalar(select(func.count()).select_from(DailyMeetingSession)) == 3
            assert db.scalar(select(func.count()).select_from(DailyMeetingRecording)) == 1
        with pytest.raises(RuntimeError, match="Refusing to remove meeting receipts"):
            command.downgrade(cfg, "20261201_learning_cycle")
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()
        with control.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        control.dispose()


def test_long_meeting_never_downloads_aligned_originals_to_finalize(room, monkeypatch):
    c, factory, h = room
    auth = h["manager"]
    key = start(c, auth)
    minute = wav(b"\x01\x00" * (16000 * 60))
    assert len(minute) * 23 > settings.media_audio_max_size_bytes
    def unexpected_download(*args):
        pytest.fail("Aligned receipts must finalize without downloading all 23 minutes")
    monkeypatch.setattr(LocalMediaStorage, "read", unexpected_download)
    for index in range(23):
        checked(put(c, auth, key, index, minute))
    receipt = checked(finish(c, auth, key, 23))
    assert receipt["duration_seconds"] == 23 * 60 and len(receipt["parts"]) == 23


def test_restore_pending_without_manager_visiting_and_skip_active_lease(room, monkeypatch):
    c, factory, h = room
    monkeypatch.setattr(settings, "tencent_asr_secret_id", "isolated")
    monkeypatch.setattr(settings, "tencent_asr_secret_key", "isolated")
    monkeypatch.setattr(service, "transcribe_audio", lambda _: "")
    key = start(c, h["manager"])
    checked(put(c, h["manager"], key, 0, wav()))
    monkeypatch.setattr(routes, "process_meeting", lambda _: None)
    checked(finish(c, h["manager"], key))
    now = datetime.now(UTC)
    assert service.pending_recordings(now) == [key]
    with factory.begin() as db:
        part = db.get(DailyMeetingPart, (key, 0))
        part.asr_status, part.asr_started_at = "running", now
    assert service.pending_recordings(now) == []
    with factory.begin() as db:
        db.get(DailyMeetingPart, (key, 0)).asr_started_at = now - timedelta(minutes=7)
    assert service.pending_recordings(now) == [key]
    import asyncio
    async def recover():
        stop = asyncio.Event()
        original = service.process_meeting
        def run(capture_id):
            original(capture_id)
            stop.set()
        monkeypatch.setattr(service, "process_meeting", run)
        await asyncio.wait_for(service.run_meeting_recovery(stop), timeout=5)
    asyncio.run(recover())
    with factory() as db:
        assert db.get(DailyMeetingSession, key).quality == "review"


def test_current_and_expired_legacy_survive_opening_recording_room(daily):
    from app.models import DailyMeetingRecording, DailyStoreCheckin
    from test_manager_daily import _legacy_meeting, _media

    c, factory, ids, headers = daily
    now = datetime.now(UTC)
    with factory.begin() as db:
        live_media = _media(db, ids["store"], ids["manager"], "audio")
        _legacy_meeting(db, ids, live_media)
        expired_day = DailyStoreCheckin(store_id=ids["store"], manager_staff_id=ids["manager"],
            business_date=(now - timedelta(days=92)).date(), created_at=now - timedelta(days=92))
        db.add(expired_day)
        db.flush()
        old_media = _media(db, ids["store"], ids["manager"], "audio")
        db.add(DailyMeetingRecording(checkin_id=expired_day.id, media_id=old_media,
            duration_seconds=1, created_by_staff_id=ids["manager"], retention_until=now-timedelta(days=2)))
    data = checked(c.get(URL, headers=headers["manager"]))
    assert [r["media"]["id"] for r in data["legacy_recordings"]] == [live_media]
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(DailyStoreCheckin)) == 2
        assert db.scalar(select(func.count()).select_from(DailyMeetingRecording)) == 2
        assert db.get(MediaAsset, old_media).deleted_at is None
