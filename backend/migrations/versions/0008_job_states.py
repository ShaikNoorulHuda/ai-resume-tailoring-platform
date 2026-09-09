"""add job_states table

Revision ID: e1b4a7f92c3d
Revises: c6925c2f96c4
Create Date: 2026-09-09 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e1b4a7f92c3d'
down_revision: Union[str, None] = 'c6925c2f96c4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('job_states',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('job_id', sa.String(length=36), nullable=False),
    sa.Column('state', sa.String(length=10), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'job_id', name='uq_job_states_user_job')
    )
    op.create_index('ix_job_states_user_id', 'job_states', ['user_id'])
    op.create_index('ix_job_states_job_id', 'job_states', ['job_id'])


def downgrade() -> None:
    op.drop_index('ix_job_states_job_id', table_name='job_states')
    op.drop_index('ix_job_states_user_id', table_name='job_states')
    op.drop_table('job_states')
