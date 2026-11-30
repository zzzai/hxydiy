"""Add isolated personal training records and notification outbox."""
from alembic import op
import sqlalchemy as sa

revision = '20261201_personal_training'
down_revision = '20261127_visit_callback_phone'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('training_observations',
        sa.Column('id', sa.String(36), primary_key=True), sa.Column('store_id', sa.Integer, sa.ForeignKey('stores.id'), nullable=False),
        sa.Column('staff_id', sa.Integer, sa.ForeignKey('staff.id'), nullable=False), sa.Column('actor_id', sa.Integer, sa.ForeignKey('staff.id'), nullable=False),
        sa.Column('request_id', sa.String(100), nullable=False), sa.Column('fingerprint', sa.String(64), nullable=False),
        sa.Column('goal_id', sa.String(36), nullable=True), sa.Column('kind', sa.String(32), nullable=False),
        sa.Column('context', sa.String(200), nullable=False), sa.Column('strength', sa.String(500), nullable=False), sa.Column('action', sa.String(500), nullable=False),
        sa.Column('observed_on', sa.String(10), nullable=False), sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('store_id', 'actor_id', 'request_id', name='uq_training_observation_request'))
    op.create_table('personal_training_goals',
        sa.Column('id', sa.String(36), primary_key=True), sa.Column('store_id', sa.Integer, sa.ForeignKey('stores.id'), nullable=False),
        sa.Column('staff_id', sa.Integer, sa.ForeignKey('staff.id'), nullable=False), sa.Column('actor_id', sa.Integer, sa.ForeignKey('staff.id'), nullable=False),
        sa.Column('request_id', sa.String(100), nullable=False), sa.Column('fingerprint', sa.String(64), nullable=False),
        sa.Column('observation_id', sa.String(36), sa.ForeignKey('training_observations.id'), nullable=False),
        sa.Column('course_version_id', sa.String(36), sa.ForeignKey('learning_course_versions.id'), nullable=False),
        sa.Column('assignment_id', sa.String(36), sa.ForeignKey('staff_learning_assignments.id'), nullable=False),
        sa.Column('daily_plan_id', sa.String(36), sa.ForeignKey('staff_learning_events.id'), nullable=False),
        sa.Column('action', sa.String(500), nullable=False), sa.Column('status', sa.String(16), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('store_id', 'actor_id', 'request_id', name='uq_personal_training_request'),
        sa.CheckConstraint("status IN ('active','complete','cancelled')", name='ck_personal_training_status'))
    op.create_index('uq_personal_training_active', 'personal_training_goals', ['store_id', 'staff_id'], unique=True,
        postgresql_where=sa.text("status = 'active'"), sqlite_where=sa.text("status = 'active'"))
    op.create_table('training_notification_outbox',
        sa.Column('id', sa.String(36), primary_key=True), sa.Column('store_id', sa.Integer, sa.ForeignKey('stores.id'), nullable=False),
        sa.Column('staff_id', sa.Integer, sa.ForeignKey('staff.id'), nullable=False), sa.Column('goal_id', sa.String(36), sa.ForeignKey('personal_training_goals.id'), nullable=False),
        sa.Column('status', sa.String(16), nullable=False), sa.Column('identity_id', sa.Integer, sa.ForeignKey('staff_external_identities.id'), nullable=True),
        sa.Column('binding_version', sa.Integer, nullable=True), sa.Column('receipt', sa.JSON, nullable=False),
        sa.Column('claimed_at', sa.DateTime(timezone=True), nullable=True), sa.Column('opened_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('goal_id', 'staff_id', name='uq_training_notification_goal_staff'),
        sa.CheckConstraint("status IN ('pending','sending','accepted','rejected','unknown','blocked','cancelled')", name='ck_training_notification_status'))
    for table, columns in [('training_observations', ['store_id', 'staff_id']), ('personal_training_goals', ['store_id', 'staff_id']), ('training_notification_outbox', ['store_id', 'staff_id'])]:
        for column in columns:
            op.create_index('ix_' + table + '_' + column, table, [column])


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        bind.execute(sa.text('LOCK TABLE training_observations, personal_training_goals, training_notification_outbox IN ACCESS EXCLUSIVE MODE'))
    for table in ['training_notification_outbox', 'personal_training_goals', 'training_observations']:
        if bind.scalar(sa.text('SELECT 1 FROM ' + table + ' LIMIT 1')):
            raise RuntimeError('Cannot drop personal training records while data exists')
    for table in ['training_notification_outbox', 'personal_training_goals', 'training_observations']:
        op.drop_table(table)
