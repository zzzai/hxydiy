"""Record new branch handoffs and warehouse returns linked to original purchases."""
from alembic import op
import sqlalchemy as sa

revision = "20261204_store_returns"
down_revision = "20261204_branch_inventory"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "store_return_events",
        sa.Column("event_id", sa.String(36), primary_key=True),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("store_id", sa.Integer(), sa.ForeignKey("stores.id"), nullable=False),
        sa.Column("staff_id", sa.Integer(), sa.ForeignKey("staff.id")),
        sa.Column("purchase_id", sa.String(36), sa.ForeignKey("manager_purchase_requests.request_id"), nullable=False),
        sa.Column("order_no", sa.String(120), nullable=False),
        sa.Column("shipment_id", sa.String(120), nullable=False),
        sa.Column("sku", sa.String(100), nullable=False),
        sa.Column("unit", sa.String(50), nullable=False),
        sa.Column("packs", sa.Numeric(16, 4), nullable=False),
        sa.Column("stock_unit", sa.String(50), nullable=False),
        sa.Column("stock_quantity", sa.Numeric(16, 4), nullable=False),
        sa.Column("document_id", sa.String(120)),
        sa.Column("document_no", sa.String(120)),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("packs > 0 AND stock_quantity > 0", name="ck_store_return_quantity"),
        sa.CheckConstraint(
            "(kind = 'handoff' AND staff_id IS NOT NULL AND document_id IS NULL AND document_no IS NULL) OR "
            "(kind = 'warehouse' AND staff_id IS NULL AND document_id IS NOT NULL AND document_no IS NOT NULL)",
            name="ck_store_return_evidence",
        ),
        sa.UniqueConstraint("store_id", "document_id", "sku", name="uq_store_return_document_sku"),
    )
    op.create_index("ix_store_return_purchase", "store_return_events", ["store_id", "purchase_id", "shipment_id"])


def downgrade():
    db = op.get_bind()
    if db.dialect.name == "postgresql":
        db.execute(sa.text("LOCK TABLE store_return_events IN ACCESS EXCLUSIVE MODE"))
    elif db.dialect.name == "sqlite":
        db.execute(sa.text("UPDATE store_return_events SET event_id = event_id WHERE 0"))
    if db.execute(sa.text("SELECT 1 FROM store_return_events LIMIT 1")).first():
        raise RuntimeError("Refusing to remove recorded branch returns")
    op.drop_table("store_return_events")
