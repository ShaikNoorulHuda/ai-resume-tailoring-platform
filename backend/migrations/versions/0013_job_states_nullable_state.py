"""make job_states.state nullable (application tracking without save/hide)

Revision ID: d5a9c31f7b64
Revises: c4f8b21e6a93
Create Date: 2026-09-15 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd5a9c31f7b64'
down_revision: Union[str, None] = 'c4f8b21e6a93'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # A JobState row can now exist purely to carry application_status (a
    # job the user applied to but never saved/hid), so `state` can no
    # longer be NOT NULL. batch_alter_table does the correct
    # copy-and-move rewrite on SQLite, which cannot ALTER COLUMN directly.
    with op.batch_alter_table('job_states') as batch_op:
        batch_op.alter_column('state', existing_type=sa.String(length=10), nullable=True)


def downgrade() -> None:
    with op.batch_alter_table('job_states') as batch_op:
        batch_op.alter_column('state', existing_type=sa.String(length=10), nullable=False)
