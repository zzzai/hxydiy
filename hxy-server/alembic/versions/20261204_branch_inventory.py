"""Add branch stock observations, confirmed attendance and store purchase receipts."""
from alembic import op
import sqlalchemy as sa

revision = "20261204_branch_inventory"
down_revision = "20261204_meeting_sessions"
branch_labels = None
depends_on = None


def _observation(*, automatic=False):
    return [
        sa.Column("request_id", sa.String(36), primary_key=True),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("store_id", sa.Integer(), sa.ForeignKey("stores.id"), nullable=False),
        sa.Column("staff_id", sa.Integer(), sa.ForeignKey("staff.id"), nullable=automatic),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade():
    amount = sa.Numeric(16, 4)
    op.create_table(
        "store_stock_rules", *_observation(),
        sa.Column("sku", sa.String(100), nullable=False),
        sa.Column("effective_on", sa.Date(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("area", sa.String(64), nullable=False),
        sa.Column("basis", sa.String(12), nullable=False),
        sa.Column("stock_unit", sa.String(32), nullable=False),
        sa.Column("purchase_unit", sa.String(50), nullable=False),
        sa.Column("pack_size", amount, nullable=False),
        sa.Column("per_guest", amount, nullable=False),
        sa.Column("safety", amount, nullable=False),
        sa.Column("target", amount, nullable=False),
        sa.UniqueConstraint("store_id", "sku", "effective_on", "revision", name="uq_stock_rule_revision"),
        sa.CheckConstraint("basis IN ('guest','manual') AND pack_size > 0 AND per_guest >= 0 AND safety >= 0 AND target >= safety", name="ck_stock_rule_values"),
    )
    op.create_table(
        "store_stock_events", *_observation(),
        sa.Column("sku", sa.String(100), nullable=False),
        sa.Column("business_day", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("quantity", amount, nullable=False),
        sa.Column("stock_unit", sa.String(32), nullable=False),
        sa.Column("source_order", sa.String(120)),
        sa.Column("source_purchase", sa.String(36)),
        sa.Column("source_unit", sa.String(50)),
        sa.Column("source_shipment", sa.String(120)),
        sa.Column("receipt_request_id", sa.String(36)),
        sa.Column("source_received_at", sa.DateTime(timezone=True)),
        sa.Column("expected_packs", amount),
        sa.Column("received_packs", amount),
        sa.UniqueConstraint("receipt_request_id","kind","sku",name="uq_stock_receipt_request_line"),
        sa.CheckConstraint("kind NOT IN ('receipt','receive_try','difference','covered') OR (source_order IS NOT NULL AND source_purchase IS NOT NULL AND source_shipment IS NOT NULL AND source_unit IS NOT NULL AND receipt_request_id IS NOT NULL AND expected_packs IS NOT NULL AND received_packs IS NOT NULL)", name="ck_stock_shipment_evidence"),
        sa.CheckConstraint("kind NOT IN ('receipt','covered') OR (source_received_at IS NOT NULL AND quantity > 0 AND received_packs = expected_packs)", name="ck_stock_signed_quantity"),
        sa.Column("note", sa.String(200), nullable=False),
        sa.CheckConstraint("kind IN ('count','receipt','issue','loss','receive_try','difference','covered') AND quantity >= 0", name="ck_stock_event_value"),
    )
    op.create_index("uq_stock_received_shipment_sku", "store_stock_events", ["store_id","source_shipment","sku"],
                    unique=True, postgresql_where=sa.text("kind IN ('receipt','covered')"), sqlite_where=sa.text("kind IN ('receipt','covered')"))
    op.create_index("ix_stock_event_store_sku_day", "store_stock_events", ["store_id","sku","business_day","created_at"])
    op.create_table(
        "store_traffic_days", *_observation(automatic=True),
        sa.Column("business_day", sa.Date(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("guests", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("evidence", sa.String(200), nullable=False),
        sa.UniqueConstraint("store_id","business_day","revision",name="uq_traffic_day_revision"),
        sa.CheckConstraint("guests >= 0 AND revision > 0",name="ck_traffic_day_value"),
    )
    op.create_table(
        "manager_purchase_requests",
        sa.Column("request_id", sa.String(36), primary_key=True),
        sa.Column("store_id", sa.Integer(), sa.ForeignKey("stores.id"), nullable=False),
        sa.Column("staff_id", sa.Integer(), sa.ForeignKey("staff.id"), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column("quote", sa.JSON(none_as_null=True)),
        sa.Column("receipt", sa.JSON(none_as_null=True)),
        sa.Column("created_at",sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at",sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('draft','quoted','pending','ordered','rejected')",name="ck_manager_purchase_status"),
    )
    op.create_index("ix_manager_purchase_owner","manager_purchase_requests",["store_id","staff_id","created_at"])


def downgrade():
    db = op.get_bind()
    tables = ("manager_purchase_requests","store_traffic_days","store_stock_events","store_stock_rules")
    if db.dialect.name == "postgresql":
        db.execute(sa.text("LOCK TABLE manager_purchase_requests, store_traffic_days, store_stock_events, store_stock_rules IN ACCESS EXCLUSIVE MODE"))
    elif db.dialect.name == "sqlite":
        db.execute(sa.text("UPDATE store_stock_rules SET revision = revision WHERE 0"))
    for table in tables:
        if db.execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first():
            raise RuntimeError("Refusing to remove branch stock or purchasing records")
    for table in tables:
        op.drop_table(table)
