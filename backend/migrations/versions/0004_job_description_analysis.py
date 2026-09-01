"""add job_description analysis columns

Revision ID: 3f91c2a8d4e7
Revises: 2a70ddeb3f6b
Create Date: 2026-09-01 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '3f91c2a8d4e7'
down_revision: Union[str, None] = '2a70ddeb3f6b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('job_descriptions', sa.Column('analysis', sa.JSON(), nullable=True))
    op.add_column('job_descriptions', sa.Column('analyzed_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('job_descriptions', 'analyzed_at')
    op.drop_column('job_descriptions', 'analysis')
