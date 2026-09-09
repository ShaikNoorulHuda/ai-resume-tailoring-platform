"""add job matching + dedup fields

Revision ID: c6925c2f96c4
Revises: a3f8c91e5b2d
Create Date: 2026-09-09 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c6925c2f96c4'
down_revision: Union[str, None] = 'a3f8c91e5b2d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('jobs', sa.Column('experience_level', sa.String(length=20), nullable=True))
    op.add_column('jobs', sa.Column('duplicate_of_job_id', sa.String(length=36), nullable=True))
    op.add_column('jobs', sa.Column('analysis', sa.JSON(), nullable=True))
    op.add_column('jobs', sa.Column('analyzed_at', sa.DateTime(), nullable=True))
    op.create_foreign_key(
        'fk_jobs_duplicate_of_job_id', 'jobs', 'jobs', ['duplicate_of_job_id'], ['id']
    )


def downgrade() -> None:
    op.drop_constraint('fk_jobs_duplicate_of_job_id', 'jobs', type_='foreignkey')
    op.drop_column('jobs', 'analyzed_at')
    op.drop_column('jobs', 'analysis')
    op.drop_column('jobs', 'duplicate_of_job_id')
    op.drop_column('jobs', 'experience_level')
