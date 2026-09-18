"""add tailoring_report to resume_versions

Revision ID: e6b1d45a8c32
Revises: d5a9c34f7b21
Create Date: 2026-09-18 00:00:01.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e6b1d45a8c32'
down_revision: Union[str, None] = 'd5a9c34f7b21'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('resume_versions', sa.Column('tailoring_report', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('resume_versions', 'tailoring_report')
