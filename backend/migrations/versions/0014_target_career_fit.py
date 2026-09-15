"""add target_career_fit_score/computed_at to user_profiles

Revision ID: d5a9c34f7b21
Revises: d5a9c31f7b64
Create Date: 2026-09-14 00:00:01.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd5a9c34f7b21'
down_revision: Union[str, None] = 'd5a9c31f7b64'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('user_profiles', sa.Column('target_career_fit_score', sa.Integer(), nullable=True))
    op.add_column('user_profiles', sa.Column('target_career_fit_computed_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('user_profiles', 'target_career_fit_computed_at')
    op.drop_column('user_profiles', 'target_career_fit_score')
