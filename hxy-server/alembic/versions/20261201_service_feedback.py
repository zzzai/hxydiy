"""Once-per-encounter consent, private feedback, and customer-confirmed handoffs."""

import sqlalchemy as sa
from alembic import op

revision = "20261201_service_feedback"
down_revision = "20261201_personal_training"
branch_labels = None
depends_on = None

GRANTS = "technician_service_grants"
NOTES = "technician_service_notes"
HANDOFFS = "technician_service_handoffs"


def fk(name, table, *, nullable=False, **kw):
    return sa.Column(name, sa.Integer(), sa.ForeignKey(table + ".id"), nullable=nullable, **kw)


def stamp(name, *, required=False):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=not required)


def created():
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade():
    op.create_table(GRANTS,
        sa.Column("id", sa.Integer(), primary_key=True),
        fk("store_id", "stores", index=True), fk("staff_id", "staff", index=True),
        fk("technician_id", "technicians"), fk("customer_id", "users", nullable=True, index=True),
        fk("occupancy_id", "position_occupancies", unique=True, nullable=True),
        sa.Column("source", sa.String(12), nullable=False), sa.Column("phase", sa.String(8), nullable=False),
        sa.Column("status", sa.String(12), nullable=False), sa.Column("issue_key", sa.String(96)),
        sa.Column("token_hash", sa.String(64), unique=True), stamp("token_expires_at"), stamp("record_expires_at"),
        stamp("customer_confirmed_at"), sa.Column("followup_channel", sa.String(16)),
        sa.Column("followup_contact", sa.String(24)), stamp("followup_expires_at"), stamp("revoked_at"), created(),
        sa.UniqueConstraint("store_id", "staff_id", "issue_key", name="uq_tech_grant_issue"),
    )
    op.create_table(NOTES,
        sa.Column("id", sa.Integer(), primary_key=True),
        fk("store_id", "stores", index=True), fk("staff_id", "staff", index=True),
        fk("technician_id", "technicians"), fk("grant_id", GRANTS, nullable=True, unique=True), fk("review_id", "service_feedback", nullable=True), sa.Column("request_key", sa.String(96), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        *[sa.Column(name, sa.String(200), nullable=False) for name in ("customer_request", "action", "response", "private_note")],
        sa.Column("proposed", sa.JSON(), nullable=False), stamp("reviewed_at"), created(),
        sa.UniqueConstraint("store_id", "staff_id", "request_key", name="uq_tech_feedback_request"),
    )
    op.create_table(HANDOFFS,
        sa.Column("id", sa.Integer(), primary_key=True), fk("store_id", "stores"),
        fk("customer_id", "users"), fk("grant_id", GRANTS, index=True),
        sa.Column("dimension", sa.String(32), nullable=False), sa.Column("value", sa.String(32)),
        stamp("confirmed_at", required=True), stamp("expires_at", required=True),
        sa.UniqueConstraint("store_id", "customer_id", "dimension", name="uq_tech_handoff_dimension"),
    )


def downgrade():
    connection = op.get_bind()
    if connection.dialect.name == "postgresql":
        connection.execute(sa.text(f"LOCK TABLE {HANDOFFS}, {NOTES}, {GRANTS} IN ACCESS EXCLUSIVE MODE"))
    if any(connection.scalar(sa.text(f"SELECT 1 FROM {name} LIMIT 1")) for name in (HANDOFFS, NOTES, GRANTS)):
        raise RuntimeError("Cannot drop service feedback while encounter records are present")
    for name in (HANDOFFS, NOTES, GRANTS):
        op.drop_table(name)
