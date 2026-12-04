"""Immutable branch handoffs and independently evidenced warehouse receipts."""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class StoreReturnEvent(Base):
    __tablename__ = "store_return_events"
    __table_args__ = (
        CheckConstraint("packs > 0 AND stock_quantity > 0", name="ck_store_return_quantity"),
        CheckConstraint(
            "(kind = 'handoff' AND staff_id IS NOT NULL AND document_id IS NULL AND document_no IS NULL) OR "
            "(kind = 'warehouse' AND staff_id IS NULL AND document_id IS NOT NULL AND document_no IS NOT NULL)",
            name="ck_store_return_evidence",
        ),
        UniqueConstraint("store_id", "document_id", "sku", name="uq_store_return_document_sku"),
        Index("ix_store_return_purchase", "store_id", "purchase_id", "shipment_id"),
    )
    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    kind: Mapped[str] = mapped_column(String(12))
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    purchase_id: Mapped[str] = mapped_column(ForeignKey("manager_purchase_requests.request_id"))
    order_no: Mapped[str] = mapped_column(String(120))
    shipment_id: Mapped[str] = mapped_column(String(120))
    sku: Mapped[str] = mapped_column(String(100))
    unit: Mapped[str] = mapped_column(String(50))
    packs: Mapped[Decimal] = mapped_column(Numeric(16, 4))
    stock_unit: Mapped[str] = mapped_column(String(50))
    stock_quantity: Mapped[Decimal] = mapped_column(Numeric(16, 4))
    document_id: Mapped[str | None] = mapped_column(String(120))
    document_no: Mapped[str | None] = mapped_column(String(120))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
