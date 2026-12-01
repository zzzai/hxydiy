from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class LearningActivitySpan(Base):
    __tablename__ = "learning_activity_spans"
    __table_args__ = (
        UniqueConstraint("staff_id", "session_id", "sequence", name="uq_learning_span_sequence"),
        CheckConstraint("kind IN ('start','pulse','stop') AND sequence >= 0 AND started_at <= observed_at", name="ck_learning_span"),
        Index("ix_learning_span_latest", "store_id", "staff_id", "id"),
        Index("ix_learning_span_plan_time", "plan_id", "observed_at"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    plan_id: Mapped[str] = mapped_column(ForeignKey("staff_learning_events.id"))
    session_id: Mapped[str] = mapped_column(String(36))
    sequence: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(12))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LearningPracticeEvent(Base):
    __tablename__ = "learning_practice_events"
    __table_args__ = (
        UniqueConstraint("plan_id", "actor_id", "request_id", name="uq_learning_practice_request"),
        CheckConstraint("kind IN ('recommend','practice','retest','onsite')", name="ck_learning_practice_kind"),
        Index("ix_learning_practice_plan", "plan_id", "id"),
        Index("ix_learning_practice_store_time", "store_id", "created_at"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    plan_id: Mapped[str] = mapped_column(ForeignKey("staff_learning_events.id"))
    actor_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    kind: Mapped[str] = mapped_column(String(16))
    request_id: Mapped[str] = mapped_column(String(100))
    fingerprint: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
