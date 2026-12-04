from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class ManagerPurchaseRequest(Base):
    __tablename__ = "manager_purchase_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','quoted','pending','ordered','rejected')",
            name="ck_manager_purchase_status",
        ),
        Index("ix_manager_purchase_owner", "store_id", "staff_id", "created_at"),
    )

    request_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    status: Mapped[str] = mapped_column(String(12))
    items: Mapped[list] = mapped_column(JSON)
    quote: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    receipt: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
