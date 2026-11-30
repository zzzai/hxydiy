from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, JSON, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class TechnicianServiceGrant(Base):
    __tablename__ = "technician_service_grants"
    __table_args__ = (UniqueConstraint("store_id", "staff_id", "issue_key", name="uq_tech_grant_issue"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"), index=True)
    technician_id: Mapped[int] = mapped_column(ForeignKey("technicians.id"))
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    occupancy_id: Mapped[int | None] = mapped_column(ForeignKey("position_occupancies.id"), unique=True)
    source: Mapped[str] = mapped_column(String(12))
    phase: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(12), default="pending")
    issue_key: Mapped[str | None] = mapped_column(String(96))
    token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    record_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    customer_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    followup_channel: Mapped[str | None] = mapped_column(String(16))
    followup_contact: Mapped[str | None] = mapped_column(String(24))
    followup_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TechnicianServiceNote(Base):
    __tablename__ = "technician_service_notes"
    __table_args__ = (UniqueConstraint("store_id", "staff_id", "request_key", name="uq_tech_feedback_request"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"), index=True)
    technician_id: Mapped[int] = mapped_column(ForeignKey("technicians.id"))
    grant_id: Mapped[int | None] = mapped_column(ForeignKey("technician_service_grants.id"), unique=True)
    review_id: Mapped[int | None] = mapped_column(ForeignKey("service_feedback.id"))
    request_key: Mapped[str] = mapped_column(String(96))
    request_hash: Mapped[str] = mapped_column(String(64))
    customer_request: Mapped[str] = mapped_column(String(200), default="")
    action: Mapped[str] = mapped_column(String(200), default="")
    response: Mapped[str] = mapped_column(String(200), default="")
    private_note: Mapped[str] = mapped_column(String(200), default="")
    proposed: Mapped[list] = mapped_column(JSON, default=list)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TechnicianServiceHandoff(Base):
    __tablename__ = "technician_service_handoffs"
    __table_args__ = (UniqueConstraint("store_id", "customer_id", "dimension", name="uq_tech_handoff_dimension"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    customer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    grant_id: Mapped[int] = mapped_column(ForeignKey("technician_service_grants.id"), index=True)
    dimension: Mapped[str] = mapped_column(String(32))
    value: Mapped[str | None] = mapped_column(String(32))
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
