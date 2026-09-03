"""add resume_versions table

Revision ID: 9d2b6f14e7a3
Revises: 3f91c2a8d4e7
Create Date: 2026-09-02 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '9d2b6f14e7a3'
down_revision: Union[str, None] = '3f91c2a8d4e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('resume_versions',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('job_description_id', sa.String(length=36), nullable=False),
    sa.Column('version_number', sa.Integer(), nullable=False),
    sa.Column('structured_profile', sa.JSON(), nullable=False),
    sa.Column('ats_score', sa.JSON(), nullable=False),
    sa.Column('match_result', sa.JSON(), nullable=False),
    sa.Column('pdf_storage_path', sa.String(length=500), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['job_description_id'], ['job_descriptions.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_resume_versions_user_id', 'resume_versions', ['user_id'])
    op.create_index('ix_resume_versions_job_description_id', 'resume_versions', ['job_description_id'])


def downgrade() -> None:
    op.drop_index('ix_resume_versions_job_description_id', table_name='resume_versions')
    op.drop_index('ix_resume_versions_user_id', table_name='resume_versions')
    op.drop_table('resume_versions')
