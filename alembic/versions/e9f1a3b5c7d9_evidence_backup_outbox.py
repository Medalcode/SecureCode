"""Add transactional outbox table for GCS evidence backup delivery."""

from alembic import op
import sqlalchemy as sa

revision = 'e9f1a3b5c7d9'
down_revision = 'd8e2f4a91c30'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'evidence_backup_outbox',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('evidence_id', sa.Uuid(), nullable=False),
        sa.Column('evaluation_id', sa.Uuid(), nullable=False),
        sa.Column('control_id', sa.String(length=50), nullable=False),
        sa.Column('evidence_hash', sa.String(length=64), nullable=False),
        sa.Column('payload_sha256', sa.String(length=64), nullable=True),
        sa.Column('bucket_name', sa.String(length=128), nullable=True),
        sa.Column('object_key', sa.String(length=512), nullable=True),
        sa.Column('status', sa.String(length=24), server_default='pending', nullable=False),
        sa.Column('attempts', sa.Integer(), server_default='0', nullable=False),
        sa.Column('next_attempt_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_attempt_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('delivered_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_error', sa.String(length=500), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['evaluation_id'], ['evaluation_records.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['evidence_id'], ['evidence_records.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('evidence_id', name='uq_evidence_backup_outbox_evidence_id'),
    )
    op.create_index('ix_evidence_backup_outbox_status_next_attempt', 'evidence_backup_outbox', ['status', 'next_attempt_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_evidence_backup_outbox_status_next_attempt', table_name='evidence_backup_outbox')
    op.drop_table('evidence_backup_outbox')
