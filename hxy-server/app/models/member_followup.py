"""One store-owned service promise, its history and personal staff notices."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class MemberFollowupTask(Base):
    __tablename__ = "member_followup_tasks"
    __table_args__ = (
        UniqueConstraint("store_id", "grant_id", name="uq_followup_store_grant"),
        CheckConstraint("status IN ('pending','awaiting_reply','replied','closed','stopped')", name="ck_followup_status"),
        CheckConstraint("owner_role IN ('technician','manager')", name="ck_followup_owner_role"),
        Index("ix_followup_due", "status", "due_at"),
        Index("ix_followup_owner", "store_id", "owner_staff_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    grant_id: Mapped[int] = mapped_column(ForeignKey("technician_service_grants.id"))
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    customer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(200))
    channel: Mapped[str] = mapped_column(String(16))
    created_by: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    owner_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    owner_technician_id: Mapped[int | None] = mapped_column(ForeignKey("technicians.id"))
    owner_role: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    original_due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MemberFollowupEvent(Base):
    __tablename__ = "member_followup_events"
    __table_args__ = (
        UniqueConstraint("store_id", "actor_id", "request_key", name="uq_followup_actor_request"),
        Index("uq_followup_event_version", "task_id", "version", unique=True,
              postgresql_where=text("kind NOT IN ('matched','opening_draft')"), sqlite_where=text("kind NOT IN ('matched','opening_draft')")),
        Index("ix_followup_stop", "store_id", "customer_id", "kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("member_followup_tasks.id"))
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    customer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    owner_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    kind: Mapped[str] = mapped_column(String(24))
    note: Mapped[str] = mapped_column(String(500), default="")
    next_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column()
    request_key: Mapped[str | None] = mapped_column(String(96))
    request_hash: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MemberFollowupDelivery(Base):
    __tablename__ = "member_followup_deliveries"
    __table_args__ = (
        UniqueConstraint("task_id", "task_version", name="uq_followup_delivery_cycle"),
        CheckConstraint("state IN ('claimed','accepted','rejected','unknown','suppressed')", name="ck_followup_delivery_state"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("member_followup_tasks.id"))
    task_version: Mapped[int] = mapped_column()
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    binding_id: Mapped[int] = mapped_column(ForeignKey("staff_external_identities.id"))
    binding_version: Mapped[int] = mapped_column()
    state: Mapped[str] = mapped_column(String(16))
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
