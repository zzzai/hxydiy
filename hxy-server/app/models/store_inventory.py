"""Append-only stock observations in each branch's physical counting unit."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class StoreStockRule(Base):
    __tablename__ = "store_stock_rules"
    __table_args__ = (
        UniqueConstraint("store_id", "sku", "effective_on", "revision", name="uq_stock_rule_revision"),
        CheckConstraint("basis IN ('guest','manual') AND pack_size > 0 AND per_guest >= 0 AND safety >= 0 AND target >= safety", name="ck_stock_rule_values"),
    )

    request_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    sku: Mapped[str] = mapped_column(String(100))
    effective_on: Mapped[date]
    revision: Mapped[int]
    area: Mapped[str] = mapped_column(String(64))
    basis: Mapped[str] = mapped_column(String(12))
    stock_unit: Mapped[str] = mapped_column(String(32))
    purchase_unit: Mapped[str] = mapped_column(String(50))
    pack_size: Mapped[Decimal] = mapped_column(Numeric(16, 4))
    per_guest: Mapped[Decimal] = mapped_column(Numeric(16, 4))
    safety: Mapped[Decimal] = mapped_column(Numeric(16, 4))
    target: Mapped[Decimal] = mapped_column(Numeric(16, 4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StoreStockEvent(Base):
    __tablename__ = "store_stock_events"
    __table_args__ = (
        CheckConstraint("kind IN ('count','receipt','issue','loss','receive_try','difference','covered') AND quantity >= 0", name="ck_stock_event_value"),
        CheckConstraint("kind NOT IN ('receipt','receive_try','difference','covered') OR (source_order IS NOT NULL AND source_purchase IS NOT NULL AND source_shipment IS NOT NULL AND source_unit IS NOT NULL AND receipt_request_id IS NOT NULL AND expected_packs IS NOT NULL AND received_packs IS NOT NULL)", name="ck_stock_shipment_evidence"),
        CheckConstraint("kind NOT IN ('receipt','covered') OR (source_received_at IS NOT NULL AND quantity > 0 AND received_packs = expected_packs)", name="ck_stock_signed_quantity"),
        Index("uq_stock_received_shipment_sku", "store_id", "source_shipment", "sku", unique=True,
              postgresql_where=text("kind IN ('receipt','covered')"), sqlite_where=text("kind IN ('receipt','covered')")),
        UniqueConstraint("receipt_request_id", "kind", "sku", name="uq_stock_receipt_request_line"),
        Index("ix_stock_event_store_sku_day", "store_id", "sku", "business_day", "created_at"),
    )

    request_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    sku: Mapped[str] = mapped_column(String(100))
    business_day: Mapped[date]
    kind: Mapped[str] = mapped_column(String(12))
    quantity: Mapped[Decimal] = mapped_column(Numeric(16, 4))
    stock_unit: Mapped[str] = mapped_column(String(32))
    source_order: Mapped[str | None] = mapped_column(String(120))
    source_purchase: Mapped[str | None] = mapped_column(String(36))
    source_unit: Mapped[str | None] = mapped_column(String(50))
    source_shipment: Mapped[str | None] = mapped_column(String(120))
    receipt_request_id: Mapped[str | None] = mapped_column(String(36))
    source_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expected_packs: Mapped[Decimal | None] = mapped_column(Numeric(16, 4))
    received_packs: Mapped[Decimal | None] = mapped_column(Numeric(16, 4))
    note: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StoreTrafficDay(Base):
    __tablename__ = "store_traffic_days"
    __table_args__ = (
        UniqueConstraint("store_id", "business_day", "revision", name="uq_traffic_day_revision"),
        CheckConstraint("guests >= 0 AND revision > 0", name="ck_traffic_day_value"),
    )

    request_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))
    business_day: Mapped[date]
    revision: Mapped[int]
    guests: Mapped[int]
    source: Mapped[str] = mapped_column(String(32))
    evidence: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
