"""add edit tracking to resume_versions

Revision ID: f7c2e8a9d104
Revises: e6b1d45a8c32
Create Date: 2026-09-30 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f7c2e8a9d104'
down_revision: Union[str, None] = 'e6b1d45a8c32'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('resume_versions', sa.Column('generated_profile', sa.JSON(), nullable=True))
    op.add_column('resume_versions', sa.Column('edited_at', sa.DateTime(), nullable=True))
    op.add_column('resume_versions', sa.Column('page_count', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('resume_versions', 'page_count')
    op.drop_column('resume_versions', 'edited_at')
    op.drop_column('resume_versions', 'generated_profile')
