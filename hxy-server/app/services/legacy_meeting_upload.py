"""Receive the single WAV held by an already-open pre-cutover recorder."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid4, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.admin_v2 import _audit
from app.core.config import settings
from app.models import DailyMeetingPart, DailyMeetingRecording, DailyMeetingSession, DailyStoreCheckin, MediaAsset
from app.services.media_storage import MediaStorageError
from app.services.meeting_sessions import block_hashes, error, pcm_samples, utc

SOURCE = "legacy_recorder"
REASON = "旧版开录时没有营业日回执。已按原音接收日保留，请回听并核对是否为当天会议。"
SHANGHAI = ZoneInfo("Asia/Shanghai")


def find_media(db, capture_id):
    return db.scalar(select(MediaAsset).join(DailyMeetingPart).where(
        DailyMeetingPart.capture_id == capture_id, DailyMeetingPart.index == 0, MediaAsset.deleted_at.is_(None)))


def save_clip(db, staff, content, storage, *, uploaded_at=None, source_media_id=None):
    now = datetime.now(UTC)
    received = utc(uploaded_at) if uploaded_at else now
    if received + timedelta(days=90) <= now:
        raise error(410, "MEETING_EXPIRED", "原声已超过留存期")
    samples = pcm_samples(content)
    fingerprint = sha256(samples).hexdigest()
    blocks = block_hashes(samples)
    digest = sha256(blocks).hexdigest()
    key = str(uuid5(NAMESPACE_URL, f"hxy/legacy-meeting/{staff.store_id}/{staff.id}/{fingerprint}"))
    item = DailyMeetingSession(capture_id=key, store_id=staff.store_id, staff_id=staff.id,
        business_date=received.astimezone(SHANGHAI).date(), created_at=received,
        saved_at=now, retention_until=received + timedelta(days=90), status="saved", quality="review")
    try:
        db.add(item)
        db.flush()
    except IntegrityError:
        db.rollback()
        old = db.get(DailyMeetingSession, key)
        if not old or old.store_id != staff.store_id or old.staff_id != staff.id or (old.original_result or {}).get("source") != SOURCE:
            raise
        media = find_media(db, key)
        if old.purged or utc(old.retention_until) <= now or media is None:
            raise error(410, "MEETING_EXPIRED", "原声已超过留存期")
        return media
    try:
        with db.begin_nested():
            item.audio_hash = digest
            db.flush()
    except IntegrityError:
        original = db.scalar(select(DailyMeetingSession).where(DailyMeetingSession.audio_hash == digest))
        if not original:
            raise
        item.duplicate_of = original.capture_id
    silent = not samples.strip(b"\x00")
    item.hard_failure = bool(item.duplicate_of) or silent
    item.quality = "invalid" if item.hard_failure else "review"
    item.reason = ("原声已签收过，副本不重复计入" if item.duplicate_of else
                   "原声全程静音，请补录" if silent else REASON)
    item.original_result = {"verdict": item.quality, "reason": item.reason, "evidence": [],
                            "source": SOURCE, "day_basis": "upload_receipt", "at": now.isoformat(),
                            "source_media_id": source_media_id}
    object_key = f"stores/{staff.store_id}/media/{uuid4().hex}.wav"
    try:
        storage.put(object_key, content, "audio/wav")
    except (MediaStorageError, OSError):
        db.rollback()
        raise error(503, "MEETING_UPLOAD_FAILED", "录音未签收，请保留本页后重试") from None
    try:
        media = MediaAsset(store_id=staff.store_id, object_key=object_key, original_name="meeting.wav",
            content_type="audio/wav", media_type="audio", size_bytes=len(content), purpose="meeting_part",
            created_by_staff_id=staff.id)
        db.add(media)
        db.flush()
        db.add(DailyMeetingPart(capture_id=key, index=0, media_id=media.id, duration_seconds=len(samples)/32000,
            pcm_hash=fingerprint, block_hashes=blocks.hex(), silent=silent,
            asr_status="silent" if silent else "manual_review"))
        _audit(db, staff, "manager_meeting_legacy_save", "meeting_session", key, {"store_id": staff.store_id})
        db.commit()
    except Exception:
        db.rollback()
        if db.scalar(select(MediaAsset.id).where(MediaAsset.object_key == object_key)) is None:
            storage.delete(object_key)
        raise
    return media


def receipt_day(db, staff, media_id, storage_factory):
    media = db.scalar(select(MediaAsset).where(MediaAsset.id == media_id, MediaAsset.store_id == staff.store_id,
        MediaAsset.created_by_staff_id == staff.id, MediaAsset.media_type == "audio", MediaAsset.deleted_at.is_(None)))
    if not media:
        raise error(404, "MEETING_NOT_FOUND", "找不到本人的会议原声")
    if media.purpose == "meeting_audio":
        old = db.execute(select(DailyStoreCheckin.business_date, DailyMeetingRecording.retention_until)
            .join(DailyMeetingRecording).where(DailyMeetingRecording.media_id == media.id,
                DailyStoreCheckin.store_id == staff.store_id)).first()
        if old is not None:
            if utc(old.retention_until) <= datetime.now(UTC):
                raise error(410, "MEETING_EXPIRED", "原声已超过留存期")
            return old.business_date
        prior = db.scalar(select(DailyMeetingSession.business_date).where(
            DailyMeetingSession.store_id == staff.store_id, DailyMeetingSession.staff_id == staff.id,
            DailyMeetingSession.original_result["source"].as_string() == SOURCE,
            DailyMeetingSession.original_result["source_media_id"].as_integer() == media.id,
            DailyMeetingSession.retention_until > datetime.now(UTC)))
        if prior:
            return prior
        if utc(media.created_at) + timedelta(days=90) <= datetime.now(UTC):
            raise error(410, "MEETING_EXPIRED", "原声已超过留存期")
        # The original upload can precede the switch while its save request follows it.
        try:
            storage = storage_factory()
            data = storage.read(media.object_key, settings.media_audio_max_size_bytes)
        except (MediaStorageError, OSError):
            raise error(503, "MEETING_ORIGINAL_UNAVAILABLE", "原声暂时无法读取，请保留本页重试") from None
        media = save_clip(db, staff, data, storage, uploaded_at=media.created_at, source_media_id=media.id)
    row = db.scalar(select(DailyMeetingSession).join(DailyMeetingPart).where(
        DailyMeetingPart.media_id == media.id, DailyMeetingSession.staff_id == staff.id,
        DailyMeetingSession.store_id == staff.store_id, DailyMeetingSession.retention_until > datetime.now(UTC)))
    if not row or (row.original_result or {}).get("source") != SOURCE:
        raise error(404, "MEETING_NOT_FOUND", "找不到本人的旧版录音回执")
    return row.business_date


def day_rows(db, store_id, day):
    if store_id is None:
        return []
    records = db.execute(select(DailyMeetingSession, DailyMeetingPart, MediaAsset).select_from(DailyMeetingSession)
        .join(DailyMeetingPart, DailyMeetingPart.capture_id == DailyMeetingSession.capture_id)
        .join(MediaAsset, MediaAsset.id == DailyMeetingPart.media_id)
        .where(DailyMeetingSession.store_id == store_id, DailyMeetingSession.business_date == day,
            DailyMeetingSession.original_result["source"].as_string() == SOURCE,
            DailyMeetingSession.retention_until > datetime.now(UTC), MediaAsset.store_id == store_id,
            MediaAsset.deleted_at.is_(None)).order_by(DailyMeetingSession.created_at.desc()))
    return [{"id": row.capture_id, "title": "每日会议 · 旧版原音", "duration_seconds": int(part.duration_seconds),
        "created_at": utc(row.created_at).isoformat(), "retention_until": utc(row.retention_until).isoformat(),
        "media": {"id": media.id, "url": f"/api/v1/admin/media/{media.id}/content"},
        "attendees": "", "transcript_status": "uploaded", "transcript_text": "", "summary_text": "",
        "error_message": ""} for row, part, media in records]
