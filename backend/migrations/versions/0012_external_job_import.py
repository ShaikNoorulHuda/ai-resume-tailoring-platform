"""add external job import (Job/JobState/JobDescription columns, ImportBatch, BulkOperation)

Revision ID: c4f8b21e6a93
Revises: b8e4f2a91d05
Create Date: 2026-09-14 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c4f8b21e6a93'
down_revision: Union[str, None] = 'b8e4f2a91d05'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('import_batches',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('original_filename', sa.String(length=255), nullable=False),
        sa.Column('uploaded_at', sa.DateTime(), nullable=False),
        sa.Column('column_mapping', sa.JSON(), nullable=False),
        sa.Column('total_rows', sa.Integer(), nullable=False),
        sa.Column('valid_rows', sa.Integer(), nullable=False),
        sa.Column('duplicate_rows', sa.Integer(), nullable=False),
        sa.Column('missing_description_rows', sa.Integer(), nullable=False),
        sa.Column('invalid_rows', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_import_batches_user_id'), 'import_batches', ['user_id'], unique=False)

    op.create_table('bulk_operations',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('op_type', sa.String(length=20), nullable=False),
        sa.Column('job_ids', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('processed_count', sa.Integer(), nullable=False),
        sa.Column('failed_count', sa.Integer(), nullable=False),
        sa.Column('failed_job_ids', sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_bulk_operations_user_id'), 'bulk_operations', ['user_id'], unique=False)

    op.add_column('jobs', sa.Column('source_type', sa.String(length=20), nullable=False, server_default='native_provider'))
    op.add_column('jobs', sa.Column('imported_by_user_id', sa.String(length=36), nullable=True))
    op.add_column('jobs', sa.Column('import_batch_id', sa.String(length=36), nullable=True))
    op.add_column('jobs', sa.Column('original_source_label', sa.String(length=255), nullable=True))
    op.add_column('jobs', sa.Column('import_raw', sa.JSON(), nullable=True))
    # batch_alter_table is a no-op passthrough on Postgres and does the
    # correct copy-and-move rewrite on SQLite, which cannot ALTER TABLE to
    # add/drop constraints directly.
    with op.batch_alter_table('jobs') as batch_op:
        batch_op.create_index('ix_jobs_imported_by_user_id', ['imported_by_user_id'])
        batch_op.create_index('ix_jobs_import_batch_id', ['import_batch_id'])
        batch_op.create_foreign_key('fk_jobs_imported_by_user_id', 'users', ['imported_by_user_id'], ['id'])
        batch_op.create_foreign_key('fk_jobs_import_batch_id', 'import_batches', ['import_batch_id'], ['id'])

    op.add_column('job_states', sa.Column('application_status', sa.String(length=20), nullable=True))
    op.add_column('job_states', sa.Column('applied_at', sa.DateTime(), nullable=True))

    op.add_column('job_descriptions', sa.Column('job_id', sa.String(length=36), nullable=True))
    with op.batch_alter_table('job_descriptions') as batch_op:
        batch_op.create_index('ix_job_descriptions_job_id', ['job_id'])
        batch_op.create_foreign_key('fk_job_descriptions_job_id', 'jobs', ['job_id'], ['id'])


def downgrade() -> None:
    with op.batch_alter_table('job_descriptions') as batch_op:
        batch_op.drop_constraint('fk_job_descriptions_job_id', type_='foreignkey')
        batch_op.drop_index('ix_job_descriptions_job_id')
    op.drop_column('job_descriptions', 'job_id')

    op.drop_column('job_states', 'applied_at')
    op.drop_column('job_states', 'application_status')

    with op.batch_alter_table('jobs') as batch_op:
        batch_op.drop_constraint('fk_jobs_import_batch_id', type_='foreignkey')
        batch_op.drop_constraint('fk_jobs_imported_by_user_id', type_='foreignkey')
        batch_op.drop_index('ix_jobs_import_batch_id')
        batch_op.drop_index('ix_jobs_imported_by_user_id')
    op.drop_column('jobs', 'import_raw')
    op.drop_column('jobs', 'original_source_label')
    op.drop_column('jobs', 'import_batch_id')
    op.drop_column('jobs', 'imported_by_user_id')
    op.drop_column('jobs', 'source_type')

    op.drop_index(op.f('ix_bulk_operations_user_id'), table_name='bulk_operations')
    op.drop_table('bulk_operations')

    op.drop_index(op.f('ix_import_batches_user_id'), table_name='import_batches')
    op.drop_table('import_batches')
