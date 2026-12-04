"""Contracts used by the manager tab that was open when the recorder was upgraded."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.models import DailyMeetingPart, DailyMeetingRecording, DailyMeetingSession, DailyStoreCheckin, MediaAsset
from app.services import legacy_meeting_upload as bridge
from app.services.media_storage import LocalMediaStorage
from test_manager_daily import BASE, _legacy_meeting, _media, daily
from test_meeting_sessions import URL, room, wav


def upload(c, auth, body):
    return c.post("/api/v1/admin/media", headers=auth, data={"purpose":"meeting_audio"},
                  files={"file":("meeting.wav", body, "audio/wav")})


def bind(c, auth, key):
    return c.post(BASE+"/meeting", json={"media_id":key,"duration_seconds":730,"title":"晨会"}, headers=auth)


def test_old_page_can_finish_retry_view_and_never_count_uncertain_day(room):
    c, factory, headers = room
    auth = headers["manager"]
    data = wav(b"\x06\x01"*16000)
    first = upload(c, auth, data)
    assert first.status_code == 201, first.text
    media_id = first.json()["id"]
    assert first.json()["url"] == f"/api/v1/admin/media/{media_id}/content"
    assert upload(c, auth, data).json()["id"] == media_id
    for _ in range(2):
        saved = bind(c, auth, media_id)
        assert saved.status_code == 200, saved.text
        assert not saved.json()["completion"]["has_meeting"]
        [record] = saved.json()["meetings"]
        assert record["media"]["id"] == media_id and record["duration_seconds"] == 1
    today = c.get(BASE+"?read_only=true",headers=auth).json()
    assert today["meetings"][0]["media"]["id"] == media_id
    assert c.get(first.json()["url"], headers=auth).content == data
    assert upload(c, headers["tech"], data).status_code == 403
    for other in ["peer","other"]:
        assert bind(c, headers[other],media_id).status_code == 404
    assert c.get(first.json()["url"], headers=headers["other"]).status_code == 404
    assert c.get("/api/v1/admin/media",headers=auth).json()["total"] == 0
    assert upload(c, headers["other"],data).status_code == 201
    other = c.get(URL,headers=headers["other"]).json()["items"][0]
    assert other["hard_failure"] and other["quality"] == "invalid" and not other["duplicate_of"]
    with factory() as db:
        meetings = list(db.scalars(select(DailyMeetingSession).order_by(DailyMeetingSession.created_at)))
        assert len(meetings)==2 and meetings[0].quality == "review"
        assert meetings[0].original_result["day_basis"] == "upload_receipt"
        assert db.scalar(select(func.count()).select_from(DailyMeetingRecording)) == 0
        assert db.scalar(select(func.count()).select_from(DailyStoreCheckin)) == 0


def test_upload_that_preceded_cutover_and_existing_historical_receipt(daily, tmp_path, monkeypatch):
    from app.core.config import settings
    c, factory, ids, h = daily
    monkeypatch.setattr(settings, "media_storage_root", str(tmp_path))
    storage = LocalMediaStorage(str(tmp_path))
    with factory.begin() as db:
        old_id = _media(db, ids["store"], ids["manager"], "audio")
        archived_id = _media(db, ids["store"], ids["manager"], "audio")
        _legacy_meeting(db, ids, archived_id)
        old = db.get(MediaAsset,old_id)
        old.created_at = datetime.now(UTC)-timedelta(days=1)
        original_key = old.object_key
        storage.put(original_key,wav(),"audio/wav")
    for _ in range(2):
        r = bind(c,h["manager"],old_id)
        assert r.status_code == 200, r.text
        assert not r.json()["completion"]["has_meeting"] and r.json()["meetings"][0]["duration_seconds"] == 0
    historical = bind(c,h["manager"],archived_id)
    assert historical.status_code == 200 and historical.json()["completion"]["has_meeting"]
    # Even if the pre-cutover staging file disappears, the signed copy is reusable.
    def staging_unavailable(*args):
        raise OSError("gone")
    with monkeypatch.context() as patch:
        patch.setattr(LocalMediaStorage, "read", staging_unavailable)
        assert bind(c, h["manager"], old_id).status_code == 200
    with factory.begin() as db:
        db.scalar(select(DailyMeetingRecording)).retention_until = datetime.now(UTC) - timedelta(seconds=1)
    assert bind(c, h["manager"], archived_id).status_code == 410
    with factory() as db:
        assert db.get(MediaAsset,old_id).object_key == original_key
        assert db.get(MediaAsset,old_id).purpose == "meeting_audio" and db.get(MediaAsset,old_id).deleted_at is None
        assert storage.read(original_key, 300000)==wav()
        assert db.scalar(select(func.count()).select_from(DailyMeetingSession)) == 1
        assert db.scalar(select(func.count()).select_from(DailyMeetingRecording)) == 1


def test_invalid_silence_and_failed_storage_leave_safe_receipts(room, monkeypatch):
    c, factory, h = room
    assert upload(c,h["manager"],b"bad").status_code == 422
    saved=upload(c,h["manager"],wav(b"\x00\x00"*200))
    assert saved.status_code==201
    assert c.get(URL,headers=h["manager"]).json()["items"][0]["quality"] == "invalid"
    def unavailable(*args):
        raise OSError("isolated fault")
    monkeypatch.setattr(LocalMediaStorage,"put",unavailable)
    assert upload(c,h["manager"],wav()).status_code==503
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(DailyMeetingSession)) == 1
        assert db.scalar(select(func.count()).select_from(DailyMeetingPart)) == 1

def test_retries_share_one_receipt_in_postgres(tmp_path):
    import os
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from uuid import uuid4

    import pytest
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url
    from sqlalchemy.orm import sessionmaker

    from app.db.session import Base
    from app.models import Staff, Store

    target = os.getenv("MEETING_TEST_POSTGRES_URL")
    if not target:
        pytest.skip("Set MEETING_TEST_POSTGRES_URL to the isolated meetings database")
    url = make_url(target)
    assert url.host == "127.0.0.1" and url.database == "qa_meetings"
    schema = "legacy_" + uuid4().hex
    control = create_engine(url)
    engine = create_engine(url, connect_args={"options":"-csearch_path=" + schema})
    factory = sessionmaker(engine, expire_on_commit=False)
    storage = LocalMediaStorage(str(tmp_path))
    gate = Barrier(4)
    def push(_):
        with factory() as db:
            staff = db.scalar(select(Staff))
            gate.wait(timeout=10)
            return bridge.save_clip(db, staff, wav(), storage).id
    try:
        with control.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        Base.metadata.create_all(engine)
        with factory.begin() as db:
            store = Store(store_code="legacy-test", name="Synthetic", address="Test")
            db.add(store)
            db.flush()
            db.add(Staff(store_id=store.id, username="synthetic", role="manager",
                         name="Test",password_hash="unused"))
        with ThreadPoolExecutor(max_workers=4) as pool:
            assert len(set(pool.map(push, range(4)))) == 1
        with factory() as db:
            assert db.scalar(select(func.count()).select_from(DailyMeetingSession)) == 1
            assert db.scalar(select(func.count()).select_from(MediaAsset)) == 1
        assert len(list(tmp_path.rglob("*.wav"))) == 1
    finally:
        engine.dispose()
        with control.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        control.dispose()
