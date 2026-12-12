"""Receipt projection, PCM validation, and resumable per-part transcription."""

import asyncio
import logging
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from io import BytesIO
from struct import error as StructError
import wave

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.domain.meeting_evidence import judge_transcribed_parts
from app.models import DailyMeetingPart, DailyMeetingRecording, DailyMeetingSession, DailyStoreCheckin, MediaAsset
from app.services.asr import transcribe_audio
from app.services.media_storage import MediaStorageError, get_media_storage


def error(status: int, code: str, message: str):
    return HTTPException(status, detail={"code": code, "message": message})


def pcm_samples(content: bytes) -> bytes:
    # The mobile recorder emits lossless PCM in exactly this format. Different
    # header metadata and different part boundaries must hash to the same audio.
    try:
        with wave.open(BytesIO(content), "rb") as source:
            if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, 16000):
                raise ValueError
            n = source.getnframes()
            samples = source.readframes(n + 1)
            if n <= 0 or len(samples) != n * 2:
                raise ValueError
    except (wave.Error, EOFError, ValueError, StructError):
        raise error(422, "MEETING_WAV_INVALID", "没有可解码的 16 kHz 单声道 WAV 样本，请重录这一段") from None
    return samples


def parts_query(item: DailyMeetingSession):
    return (select(DailyMeetingPart, MediaAsset).join(MediaAsset, MediaAsset.id == DailyMeetingPart.media_id)
            .where(DailyMeetingPart.capture_id == item.capture_id, MediaAsset.store_id == item.store_id)
            .order_by(DailyMeetingPart.index))


def day_complete(db: Session, store_id: int, day: date) -> bool:
    # The former write endpoint is retired. Every remaining legacy row was
    # accepted under the prior rules, including same-day pre-cutover rows.
    checkin = db.scalar(select(DailyStoreCheckin).where(
        DailyStoreCheckin.store_id == store_id, DailyStoreCheckin.business_date == day))
    if checkin and db.scalar(select(DailyMeetingRecording.id)
            .where(DailyMeetingRecording.checkin_id == checkin.id).limit(1)) is not None:
        return True
    return db.scalar(select(DailyMeetingSession.capture_id).where(
        DailyMeetingSession.store_id == store_id, DailyMeetingSession.business_date == day,
        DailyMeetingSession.status == "saved", DailyMeetingSession.quality == "valid").limit(1)) is not None


def utc(value: datetime):
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


def view(db: Session, item: DailyMeetingSession, staff_id: int):
    parts = []
    start = 0.0
    for part, media in db.execute(parts_query(item)):
        parts.append({"index": part.index, "media_id": media.id, "start_seconds": start,
                      "duration_seconds": part.duration_seconds, "asr_status": part.asr_status,
                      "transcript": part.transcript,
                      "url": None if media.deleted_at else f"/api/v1/admin/media/{media.id}/content"})
        start += part.duration_seconds
    last = item.reviews[-1] if item.reviews else (item.original_result or {})
    original = db.get(DailyMeetingSession, item.duplicate_of) if item.duplicate_of else None
    return {"capture_id": item.capture_id, "store_id": item.store_id, "staff_id": item.staff_id,
            "business_date": item.business_date, "created_at": utc(item.created_at),
            "saved_at": utc(item.saved_at) if item.saved_at else None,
            "retention_until": utc(item.retention_until),
            "status": item.status, "quality": item.quality, "reason": item.reason,
            "duration_seconds": start, "parts": parts, "evidence": last.get("evidence", []),
            "technical_issues": item.technical_issues, "interrupted": item.interrupted, "parent_id": item.parent_id, "hard_failure": item.hard_failure,
            "duplicate_of": original.capture_id if original and original.store_id == item.store_id else None,
            "review_note": last.get("note"), "reviews": item.reviews, "appeal": item.appeal,
            "original_result": item.original_result, "decision": ({k: v for k, v in item.decision.items()
                if k not in ("work_version", "links")} if (item.decision or {}).get("note") else None),
            "supports_actions": (item.decision or {}).get("work_version") == 1,
            "can_edit_capture": item.staff_id == staff_id}


# Five-second PCM blocks match recorder checkpoints. The fingerprint is
# independent of WAV headers and upload boundaries. Normal long meetings
# can finalize entirely from their receipts without re-downloading audio.
BLOCK_BYTES = 5 * 32000


def block_hashes(samples):
    return b"".join(sha256(samples[i:i + BLOCK_BYTES]).digest() for i in range(0, len(samples), BLOCK_BYTES))


def audio_fingerprint(rows, storage):
    digest = sha256()
    carry = b""
    for i, (part, media) in enumerate(rows):
        size = round(part.duration_seconds * 32000)
        if not carry and (size % BLOCK_BYTES == 0 or i == len(rows) - 1):
            digest.update(bytes.fromhex(part.block_hashes))
            continue
        try:
            content = storage.read(media.object_key, settings.media_audio_max_size_bytes)
        except (MediaStorageError, OSError):
            raise error(503, "MEETING_PART_UNAVAILABLE", "片段暂时无法读取，请稍后重试") from None
        samples = pcm_samples(content)
        if sha256(samples).hexdigest() != part.pcm_hash:
            raise error(409, "MEETING_PART_CHANGED", "原声片段与签收记录不一致")
        data = carry + samples
        end = len(data) - len(data) % BLOCK_BYTES
        digest.update(block_hashes(data[:end]))
        carry = data[end:]
    digest.update(block_hashes(carry))
    return digest.hexdigest()


def record_issue(item, code, source):
    if not any(issue["code"] == code for issue in item.technical_issues):
        item.technical_issues = [*item.technical_issues, {"code": code, "source": source, "at": datetime.now(UTC).isoformat()}]


def set_assessment(item, result):
    item.quality = result["verdict"]
    item.reason = result["reason"]
    entry = {**result, "at": datetime.now(UTC).isoformat(), "source": "system"}
    if item.original_result is None:
        item.original_result = entry
    else:
        item.reviews = [*item.reviews, entry]


def process_meeting(capture_id: str):
    # Claim only one bounded part at a time. A crashed worker's lease expires
    # after the provider's polling deadline. No SQL lock surrounds network ASR.
    while True:
        now = datetime.now(UTC)
        with SessionLocal() as db:
            item = db.scalar(select(DailyMeetingSession).where(
                DailyMeetingSession.capture_id == capture_id, DailyMeetingSession.retention_until > now
            ).with_for_update())
            if not item or item.status != "saved" or item.quality != "pending":
                return
            rows = db.execute(parts_query(item)).all()
            target = None
            offset = 0.0
            segments = []
            for part, media in rows:
                if part.asr_status == "running" and utc(part.asr_started_at) > now - timedelta(minutes=5):
                    return
                if part.asr_status in ("pending", "running") and not target:
                    target = (part, media)
                segments.append({"index": part.index, "start_seconds": offset, "duration_seconds": part.duration_seconds,
                                 "text": part.transcript or "", "asr_status": part.asr_status})
                offset += part.duration_seconds
            if target is None:
                result = judge_transcribed_parts([s for s in segments if s["asr_status"] != "silent"])
                set_assessment(item, result)
                db.commit()
                return
            part, media = target
            index, key = part.index, media.object_key
            part.asr_started_at = now
            part.asr_status = "running"
            db.commit()
        try:
            url = get_media_storage(settings).url(key)
            text = transcribe_audio(url) if url and settings.asr_ready else ""
        except Exception:
            # Provider failures may carry signed URLs or transcript details.
            text = ""
        with SessionLocal() as db:
            item = db.scalar(select(DailyMeetingSession).where(
                DailyMeetingSession.capture_id == capture_id, DailyMeetingSession.retention_until > datetime.now(UTC)
            ).with_for_update())
            if not item or item.quality != "pending":
                return
            part = db.scalar(select(DailyMeetingPart).where(
                DailyMeetingPart.capture_id == capture_id, DailyMeetingPart.index == index,
                DailyMeetingPart.asr_started_at == now, DailyMeetingPart.asr_status == "running").with_for_update())
            if not part:
                return
            part.asr_status = "transcribed" if text.strip() else "failed"
            part.transcript = text.strip() or None
            if part.asr_status == "failed":
                record_issue(item, "transcription_failed", "server")
            db.commit()


def pending_recordings(now):
    # Active part leases protect a recording that another worker is processing.
    active_part = select(DailyMeetingPart.capture_id).where(
        DailyMeetingPart.capture_id == DailyMeetingSession.capture_id,
        DailyMeetingPart.asr_status == "running",
        DailyMeetingPart.asr_started_at > now - timedelta(minutes=5),
    ).exists()
    with SessionLocal() as db:
        return list(db.scalars(select(DailyMeetingSession.capture_id).where(
            DailyMeetingSession.status == "saved",
            DailyMeetingSession.quality == "pending",
            DailyMeetingSession.retention_until > now,
            ~active_part,
        ).order_by(DailyMeetingSession.saved_at, DailyMeetingSession.capture_id).limit(4)))


async def run_meeting_recovery(stop):
    """Resume signed recordings after process restarts, using the same part leases."""
    while not stop.is_set():
        try:
            pending = await asyncio.to_thread(pending_recordings, datetime.now(UTC))
            for capture_id in pending:
                if stop.is_set():
                    return
                await asyncio.to_thread(process_meeting, capture_id)
        except Exception:
            logging.getLogger(__name__).warning("Meeting assessment recovery deferred")
        try:
            await asyncio.wait_for(stop.wait(), timeout=900)
        except TimeoutError:
            pass
