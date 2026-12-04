from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class DailyMeetingSession(Base):
    __tablename__ = "daily_meeting_sessions"
    __table_args__ = (
        CheckConstraint("status IN ('open','saved') AND quality IN ('pending','review','valid','invalid')", name="ck_meeting_session_state"),
        Index("ix_meeting_store_day", "store_id", "business_date"),
        Index("ix_meeting_expiry", "retention_until"),
    )

    capture_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    business_date: Mapped[date]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retention_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    purged: Mapped[bool] = mapped_column(Boolean, default=False)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("daily_meeting_sessions.capture_id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(12), default="open")
    quality: Mapped[str] = mapped_column(String(12), default="pending")
    reason: Mapped[str] = mapped_column(String(400), default="")
    interrupted: Mapped[bool] = mapped_column(Boolean, default=False)
    hard_failure: Mapped[bool] = mapped_column(Boolean, default=False)
    audio_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    duplicate_of: Mapped[str | None] = mapped_column(ForeignKey("daily_meeting_sessions.capture_id", ondelete="SET NULL"))
    technical_issues: Mapped[list] = mapped_column(JSON, default=list)
    original_result: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    reviews: Mapped[list] = mapped_column(JSON, default=list)
    appeal: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    decision: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class DailyMeetingPart(Base):
    __tablename__ = "daily_meeting_parts"
    __table_args__ = (
        CheckConstraint('"index" >= 0 AND duration_seconds > 0', name="ck_meeting_part_samples"),
    )

    capture_id: Mapped[str] = mapped_column(ForeignKey("daily_meeting_sessions.capture_id", ondelete="CASCADE"), primary_key=True)
    index: Mapped[int] = mapped_column(primary_key=True)
    media_id: Mapped[int] = mapped_column(ForeignKey("media_assets.id"), unique=True)
    duration_seconds: Mapped[float] = mapped_column(Float)
    pcm_hash: Mapped[str] = mapped_column(String(64))
    block_hashes: Mapped[str]
    silent: Mapped[bool]
    asr_status: Mapped[str] = mapped_column(String(16), default="pending")
    asr_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    transcript: Mapped[str | None]
