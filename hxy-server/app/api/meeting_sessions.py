from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Path, Query, UploadFile
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.admin import _current_staff
from app.api.admin_v2 import _audit, _require_admin
from app.api import meeting_actions
from app.core.config import settings
from app.db.session import get_db
from app.models import DailyMeetingPart, DailyMeetingRecording, DailyMeetingSession, DailyStoreCheckin, MediaAsset, Staff
from app.services.media_storage import MediaStorageError, get_media_storage
from app.services.meeting_sessions import (
    audio_fingerprint, block_hashes, day_complete, error, parts_query, pcm_samples, process_meeting, record_issue, set_assessment, view,
)

router = APIRouter(prefix="/recordings")
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Owner = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class MeetingStrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MeetingStart(MeetingStrictInput):
    capture_id: UUID
    parent_id: UUID | None = None


class MeetingFinish(MeetingStrictInput):
    part_count: int = Field(gt=0)
    interrupted: bool = False


class MeetingTechnicalIssue(MeetingStrictInput):
    code: Literal["microphone_unavailable", "local_storage", "interrupted"]


class MeetingAppeal(MeetingStrictInput):
    note: Note


class MeetingReview(MeetingAppeal):
    decision: Literal["valid", "invalid"]
    part_index: int = Field(ge=0)
    start_seconds: float = Field(ge=0, allow_inf_nan=False)
    end_seconds: float = Field(gt=0, allow_inf_nan=False)


class MeetingDecision(MeetingAppeal):
    owner: Owner
    due: date


def manager(db: Session = Depends(get_db), authorization: str | None = Header(None)) -> Staff:
    staff = _current_staff(authorization, db)
    _require_admin(staff)
    if staff.store_id is None:
        raise error(403, "MEETING_STORE_REQUIRED", "请使用本店店长账号")
    return staff


Manager = Annotated[Staff, Depends(manager)]
Database = Annotated[Session, Depends(get_db)]


def load(db, staff, capture_id, *, lock=False, own=False):
    query = select(DailyMeetingSession).where(
        DailyMeetingSession.capture_id == str(capture_id), DailyMeetingSession.store_id == staff.store_id,
        DailyMeetingSession.retention_until > datetime.now(UTC))
    if own:
        query = query.where(DailyMeetingSession.staff_id == staff.id)
    item = db.scalar(query.with_for_update() if lock else query)
    if not item:
        raise error(404, "MEETING_NOT_FOUND", "找不到可访问的会议记录")
    return item


def business_date(now: datetime):
    return now.astimezone(ZoneInfo("Asia/Shanghai")).date()


def stamp(staff):
    return {"staff_id": staff.id, "at": datetime.now(UTC).isoformat()}


def audit(db, staff, item, action):
    _audit(db, staff, "manager_meeting_" + action, "meeting_session", item.capture_id, {"store_id": item.store_id})


@router.post("/start")
def start(body: MeetingStart, staff: Manager, db: Database):
    now = datetime.now(UTC)
    if body.parent_id:
        parent = load(db, staff, body.parent_id)
        if parent.status != "saved":
            raise error(409, "MEETING_PARENT_OPEN", "原会议尚未保存")
    parent_id = str(body.parent_id) if body.parent_id else None
    key = str(body.capture_id)
    if db.get(DailyMeetingSession, key) is None:
        try:
            with db.begin_nested():
                item = DailyMeetingSession(capture_id=key, staff_id=staff.id, store_id=staff.store_id,
                    created_at=now, retention_until=now + timedelta(days=90), business_date=business_date(now),
                    parent_id=parent_id, decision={"work_version": 1, "links": []})
                db.add(item)
                db.flush()
            audit(db, staff, item, "start")
            db.commit()
        except IntegrityError:
            db.rollback()
    item = load(db, staff, key, own=True)
    if item.parent_id != parent_id:
        raise error(409, "MEETING_START_CONFLICT", "录音标识已关联其他原会议")
    return view(db, item, staff.id)


@router.post("/{capture_id}/technical-issue")
def report_issue(capture_id: UUID, body: MeetingTechnicalIssue, staff: Manager, db: Database):
    item = load(db, staff, capture_id, lock=True, own=True)
    if item.status == "open":
        record_issue(item, body.code, "client")
        db.commit()
    return view(db, item, staff.id)


def note_failure(db, item, code):
    if item.status == "open":
        record_issue(item, code, "server")
        db.commit()


@router.put("/{capture_id}/parts/{index}")
def upload(capture_id: UUID, index: Annotated[int, Path(ge=0, le=2147483647)], file: UploadFile, staff: Manager, db: Database):
    item = load(db, staff, capture_id, lock=True, own=True)
    content = file.file.read(settings.media_audio_max_size_bytes + 1)
    if len(content) > settings.media_audio_max_size_bytes:
        note_failure(db, item, "part_too_large")
        raise error(413, "MEETING_PART_TOO_LARGE", "片段超出单次上传上限")
    try:
        samples = pcm_samples(content)
    except HTTPException:
        note_failure(db, item, "undecodable_audio")
        raise
    fingerprint = sha256(samples).hexdigest()
    existing = db.get(DailyMeetingPart, (item.capture_id, index))
    if existing:
        if existing.pcm_hash != fingerprint:
            raise error(409, "MEETING_PART_CONFLICT", "这个序号已经签收了不同的原声")
        return view(db, item, staff.id)
    if item.status != "open":
        raise error(409, "MEETING_ALREADY_SAVED", "会议已保存，不能追加片段")
    if settings.environment == "production" and settings.media_storage_backend.strip().lower() != "qiniu":
        note_failure(db, item, "storage_unavailable")
        raise error(503, "MEETING_STORAGE_UNAVAILABLE", "录音存储暂不可用")
    key = f"stores/{staff.store_id}/media/{uuid4().hex}.wav"
    try:
        storage = get_media_storage(settings)
        storage.put(key, content, "audio/wav")
    except (MediaStorageError, OSError):
        note_failure(db, item, "storage_unavailable")
        raise error(503, "MEETING_UPLOAD_FAILED", "片段未签收，请保留草稿后重试") from None
    try:
        media = MediaAsset(store_id=staff.store_id, object_key=key, original_name="meeting.wav",
            content_type="audio/wav", media_type="audio", size_bytes=len(content), purpose="meeting_part",
            created_by_staff_id=staff.id)
        db.add(media)
        db.flush()
        silent = not samples.strip(b"\x00")
        db.add(DailyMeetingPart(capture_id=item.capture_id, index=index, media_id=media.id,
            duration_seconds=len(samples) / 32000, pcm_hash=fingerprint, block_hashes=block_hashes(samples).hex(), silent=silent,
            asr_status="silent" if silent else "pending"))
        db.commit()
    except Exception:
        db.rollback()
        # A connection loss on COMMIT is ambiguous. Check the stable receipt
        # in a fresh transaction before compensating the object write.
        if db.scalar(select(MediaAsset.id).where(MediaAsset.object_key == key)) is None:
            storage.delete(key)
        raise
    return view(db, item, staff.id)


@router.post("/{capture_id}/finish")
def finish(capture_id: UUID, body: MeetingFinish, background: BackgroundTasks, staff: Manager, db: Database):
    item = load(db, staff, capture_id, lock=True, own=True)
    rows = db.execute(parts_query(item)).all()
    if len(rows) != body.part_count or any(part.index != i or media.deleted_at for i, (part, media) in enumerate(rows)):
        note_failure(db, item, "missing_parts")
        raise error(409, "MEETING_PARTS_INCOMPLETE", "片段数量或顺序不完整，请补传缺失片段")
    if item.status == "saved":
        if item.interrupted != body.interrupted:
            raise error(409, "MEETING_FINISH_CONFLICT", "会议已按原状态保存")
        if item.quality == "pending":
            background.add_task(process_meeting, item.capture_id)
        return view(db, item, staff.id)
    try:
        digest = audio_fingerprint(rows, get_media_storage(settings))
    except HTTPException:
        note_failure(db, item, "part_unavailable")
        raise
    except (MediaStorageError, OSError):
        note_failure(db, item, "storage_unavailable")
        raise error(503, "MEETING_STORAGE_UNAVAILABLE", "录音存储暂不可用") from None
    # The unique constraint also arbitrates two different sessions finishing
    # concurrently, even in different stores and with different part sizes.
    try:
        with db.begin_nested():
            item.audio_hash = digest
            db.flush()
    except IntegrityError:
        original = db.scalar(select(DailyMeetingSession).where(DailyMeetingSession.audio_hash == digest))
        if not original:
            raise
        item.duplicate_of = original.capture_id
    item.status = "saved"
    item.saved_at = datetime.now(UTC)
    item.interrupted = body.interrupted
    if item.duplicate_of or all(part.silent for part, _ in rows):
        item.hard_failure = True
        reason = "原声已签收过，副本不重复计入" if item.duplicate_of else "原声全程静音，请补录"
        set_assessment(item, {"verdict": "invalid", "reason": reason, "evidence": []})
    elif not settings.asr_ready:
        record_issue(item, "transcription_unavailable", "server")
        for part, _ in rows:
            if not part.silent:
                part.asr_status = "failed"
        set_assessment(item, {"verdict": "review", "reason": "转写服务未配置，请回听原声", "evidence": []})
    else:
        item.reason = "原声已签收，等待转写核验"
        background.add_task(process_meeting, item.capture_id)
    audit(db, staff, item, "save")
    db.commit()
    return view(db, item, staff.id)


@router.get("")
def recordings(background: BackgroundTasks, staff: Manager, db: Database,
               day: Annotated[date | None, Query(alias="date")] = None):
    day = day or business_date(datetime.now(UTC))
    items = list(db.scalars(select(DailyMeetingSession).where(
        DailyMeetingSession.store_id == staff.store_id, DailyMeetingSession.business_date == day,
        DailyMeetingSession.retention_until > datetime.now(UTC)).order_by(DailyMeetingSession.created_at.desc())))
    for item in items:
        if item.status == "saved" and item.quality == "pending":
            background.add_task(process_meeting, item.capture_id)
    # Legacy representation is shared with the old daily form but requires no check-in writes.
    from app.api.manager_daily import _meeting_view

    legacy = db.scalars(select(DailyMeetingRecording).join(DailyStoreCheckin)
        .join(MediaAsset, MediaAsset.id == DailyMeetingRecording.media_id)
        .where(DailyStoreCheckin.store_id == staff.store_id, DailyStoreCheckin.business_date == day,
               MediaAsset.store_id == staff.store_id, MediaAsset.deleted_at.is_(None),
               DailyMeetingRecording.retention_until > datetime.now(UTC))
        .order_by(DailyMeetingRecording.created_at, DailyMeetingRecording.id)).all()
    return {"business_date": day, "store_id": staff.store_id, "legacy_count": len(legacy),
            "legacy_recordings": [_meeting_view(db, row) for row in legacy],
            "day_complete": day_complete(db, staff.store_id, day),
            "items": [view(db, item, staff.id) for item in items]}


@router.get("/{capture_id}")
def receipt(capture_id: UUID, background: BackgroundTasks, staff: Manager, db: Database):
    item = load(db, staff, capture_id)
    if item.status == "saved" and item.quality == "pending":
        background.add_task(process_meeting, item.capture_id)
    return view(db, item, staff.id)


def editable(db, staff, capture_id):
    item = load(db, staff, capture_id, lock=True)
    if item.status != "saved" or item.quality == "pending":
        raise error(409, "MEETING_RESULT_PENDING", "请等原声签收和核验完成")
    return item


@router.post("/{capture_id}/review")
def review(capture_id: UUID, body: MeetingReview, staff: Manager, db: Database):
    item = editable(db, staff, capture_id)
    if item.hard_failure:
        raise error(409, "MEETING_ORIGINAL_REQUIRED", "此原声需另行补录")
    if item.quality != "review" and not (item.appeal and not item.appeal.get("resolved_at")):
        if item.reviews and all(item.reviews[-1].get(k) == v for k, v in body.model_dump().items()) and item.reviews[-1].get("staff_id") == staff.id:
            return view(db, item, staff.id)
        raise error(409, "MEETING_APPEAL_REQUIRED", "修改已有结论前请登记复核申请")
    part = db.get(DailyMeetingPart, (item.capture_id, body.part_index))
    if not part or part.silent or not (body.start_seconds < body.end_seconds <= part.duration_seconds):
        raise error(422, "MEETING_RANGE_INVALID", "请选择可回听的原声时间段")
    evidence = {"part_index": part.index, "start_seconds": body.start_seconds, "end_seconds": body.end_seconds, "quote": ""}
    entry = {**body.model_dump(), **stamp(staff), "source": "manager", "evidence": [evidence]}
    if item.appeal and not item.appeal.get("resolved_at"):
        item.appeal = {**item.appeal, "resolved_at": entry["at"]}
        entry["appeal"] = item.appeal
    item.reviews = [*item.reviews, entry]
    item.quality, item.reason = body.decision, body.note
    audit(db, staff, item, "review")
    db.commit()
    return view(db, item, staff.id)


@router.post("/{capture_id}/appeal")
def appeal(capture_id: UUID, body: MeetingAppeal, staff: Manager, db: Database):
    item = editable(db, staff, capture_id)
    if item.hard_failure:
        raise error(409, "MEETING_ORIGINAL_REQUIRED", "此原声需另行补录")
    if item.appeal and not item.appeal.get("resolved_at"):
        if item.appeal["note"] == body.note and item.appeal["staff_id"] == staff.id:
            return view(db, item, staff.id)
        raise error(409, "MEETING_APPEAL_OPEN", "该条复核申请尚未处理")
    item.appeal = {"note": body.note, **stamp(staff)}
    audit(db, staff, item, "appeal")
    db.commit()
    return view(db, item, staff.id)


@router.post("/{capture_id}/decision")
def decision(capture_id: UUID, body: MeetingDecision, staff: Manager, db: Database):
    item = editable(db, staff, capture_id)
    if item.quality != "valid":
        raise error(409, "MEETING_VALID_REQUIRED", "会议计入后可登记约定")
    data = body.model_dump(mode="json")
    if item.decision and all(item.decision.get(k) == v for k, v in data.items()):
        return view(db, item, staff.id)
    item.decision = {**(item.decision or {}), **data, **stamp(staff)}
    audit(db, staff, item, "decision")
    db.commit()
    return view(db, item, staff.id)


@router.post("/{capture_id}/retry-transcribe")
def retry(capture_id: UUID, background: BackgroundTasks, staff: Manager, db: Database):
    item = load(db, staff, capture_id, lock=True)
    if not settings.asr_ready:
        raise error(409, "ASR_NOT_CONFIGURED", "转写服务暂不可用")
    if item.status != "saved" or item.hard_failure or item.quality not in ("review", "pending"):
        raise error(409, "MEETING_RETRY_UNAVAILABLE", "该原声当前无需重试转写")
    rows = db.execute(parts_query(item)).all()
    for part, _ in rows:
        if part.asr_status == "failed":
            part.asr_status = "pending"
    if not any(part.asr_status in ("pending", "running") for part, _ in rows):
        raise error(409, "MEETING_REVIEW_REQUIRED", "转写已完成，请回听内容")
    if item.quality != "pending":
        item.reviews = [*item.reviews, {"verdict":"pending", "source":"retry", "at":datetime.now(UTC).isoformat(),
                                        "reason":"等待重新转写", "evidence":[], "staff_id":staff.id}]
    item.quality, item.reason = "pending", "等待重新转写"
    db.commit()
    background.add_task(process_meeting, item.capture_id)
    return view(db, item, staff.id)


class ActionLink(MeetingStrictInput):
    kind: Literal["issue", "cycle", "stock"]
    ref: str = Field(min_length=1, max_length=100)


@router.get("/work/actions")
def actions(staff: Manager, db: Database):
    return meeting_actions.project(db, staff)


@router.get("/{capture_id}/actions")
def action_list(capture_id: UUID, staff: Manager, db: Database):
    item = load(db, staff, capture_id)
    if not meeting_actions.eligible(item):
        raise error(409, "MEETING_ACTIONS_UNAVAILABLE", "本次会议不能关联事项")
    return meeting_actions.project(db, staff, item)


@router.post("/{capture_id}/actions")
def link_action(capture_id: UUID, body: ActionLink, staff: Manager, db: Database):
    item = editable(db, staff, capture_id)
    if not meeting_actions.eligible(item):
        raise error(409, "MEETING_ACTIONS_UNAVAILABLE", "本次会议不能关联事项")
    links = item.decision["links"]
    if not any((link["kind"], link["ref"]) == (body.kind, body.ref) for link in links):
        target = meeting_actions.candidates(db, staff, {body.kind}).get((body.kind, body.ref))
        if not target or target["done"]:
            raise error(409, "MEETING_TARGET_UNAVAILABLE", "本店事项已变化，请重新查看")
        link = {**body.model_dump(), "title": target["title"], **stamp(staff)}
        item.decision = {**item.decision, "links": [*links, link]}
        audit(db, staff, item, "link_" + body.kind)
        db.commit()
    return view(db, item, staff.id)
