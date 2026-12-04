"""Count observed store days and reconstruct each judgment at the weekly cutoff."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models import DailyAreaPhoto, DailyMeetingRecording, DailyMeetingSession, DailyStoreCheckin


def _utc(value):
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


def _before(stamp, cutoff):
    return bool(stamp and _utc(datetime.fromisoformat(stamp)) < cutoff)


def _quality_at(item, cutoff):
    if not item.saved_at or _utc(item.saved_at) >= cutoff:
        return "open"
    quality = "pending"
    for entry in [item.original_result or {}, *(item.reviews or [])]:
        if _before(entry.get("at"), cutoff):
            quality = entry.get("decision") or entry.get("verdict") or quality
    return quality


def summarize_meeting_week(db, store_id, start, cutoff):
    stop = start + timedelta(days=7)
    if cutoff <= datetime(2026, 12, 4, tzinfo=ZoneInfo("Asia/Shanghai")):
        return None
    rows = db.scalars(select(DailyMeetingSession).where(
        DailyMeetingSession.store_id == store_id, DailyMeetingSession.business_date >= start,
        DailyMeetingSession.business_date < stop, DailyMeetingSession.created_at < cutoff,
    )).all()
    conditions = (DailyStoreCheckin.store_id == store_id, DailyStoreCheckin.business_date >= start,
                  DailyStoreCheckin.business_date < stop)
    days = defaultdict(set)
    submitted = db.scalars(select(DailyStoreCheckin.business_date).where(
        *conditions, DailyStoreCheckin.submitted_at < cutoff)).all()
    photographed = db.scalars(select(DailyStoreCheckin.business_date).join(DailyAreaPhoto)
        .where(*conditions, DailyAreaPhoto.created_at < cutoff).distinct()).all()
    for day in {*submitted, *photographed}:
        days[day].add("observed")
    legacy = db.scalars(select(DailyStoreCheckin.business_date).join(DailyMeetingRecording)
        .where(*conditions, DailyMeetingRecording.created_at < cutoff).distinct()).all()
    for day in legacy:
        days[day].add("valid")
    issue_records = 0
    for item in rows:
        state = _quality_at(item, cutoff)
        issue = any(_before(event.get("at"), cutoff) for event in item.technical_issues or [])
        if issue:
            issue_records += 1
        transcription_issue = any(
            e.get("code") in {"transcription_failed", "transcription_unavailable"} and _before(e.get("at"), cutoff)
            for e in item.technical_issues or []
        )
        if (state == "open" and issue) or (state == "review" and transcription_issue):
            state = "technical"
        elif state == "pending":
            state = "review"
        days[item.business_date].add(state)
    result = dict(observed=len(days), valid=0, review=0, technical=0, other=0, issue_records=issue_records)
    for states in days.values():
        if "valid" in states:
            result["valid"] += 1
        elif "review" in states:
            result["review"] += 1
        elif "technical" in states and not states.intersection({"invalid", "open"}):
            result["technical"] += 1
        else:
            result["other"] += 1
    return result


def meeting_line(summary):
    return (f"例会 · 有营业记录 {summary['observed']} 天，有效 {summary['valid']} 天，"
            f"待回听或处理中 {summary['review']} 天，仅技术异常 {summary['technical']} 天，"
            f"其他未完成 {summary['other']} 天。技术异常录音 {summary['issue_records']} 条。")
