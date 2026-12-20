"""Store explicit commercial commitments without recording payments."""
from alembic import op
import sqlalchemy as sa

revision = 'a6c39182d740'
down_revision = 'f23a9c418d20'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'commercial_subscriptions',
        sa.Column('user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='RESTRICT'), primary_key=True),
        sa.Column('plan_id', sa.String(32), nullable=False),
        sa.Column('amount_clp', sa.Integer(), nullable=False),
        sa.Column('starts_on', sa.Date(), nullable=False),
        sa.Column('ends_on', sa.Date(), nullable=False),
        sa.Column('next_due_on', sa.Date(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_by', sa.Uuid(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.CheckConstraint('amount_clp > 0', name='ck_commercial_amount_positive'),
        sa.CheckConstraint('ends_on >= starts_on', name='ck_commercial_period'),
        sa.CheckConstraint('next_due_on >= starts_on AND next_due_on <= ends_on', name='ck_commercial_due_date'),
        sa.CheckConstraint("plan_id IN ('pro', 'premium')", name='ck_commercial_plan'),
    )
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('ALTER TABLE commercial_subscriptions ENABLE ROW LEVEL SECURITY')
        op.execute('REVOKE ALL ON commercial_subscriptions FROM PUBLIC')


def downgrade():
    op.drop_table('commercial_subscriptions')
