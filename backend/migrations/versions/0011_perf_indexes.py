"""add perf indexes on admin-dashboard-scanned columns

Revision ID: b8e4f2a91d05
Revises: a7d3e5f19c02
Create Date: 2026-09-13 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


revision: str = 'b8e4f2a91d05'
down_revision: Union[str, None] = 'a7d3e5f19c02'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index('ix_users_created_at', 'users', ['created_at'])
    op.create_index('ix_users_last_login_at', 'users', ['last_login_at'])
    op.create_index('ix_resumes_uploaded_at', 'resumes', ['uploaded_at'])
    op.create_index('ix_resume_versions_created_at', 'resume_versions', ['created_at'])
    op.create_index('ix_jobs_first_seen_at', 'jobs', ['first_seen_at'])
    op.create_index('ix_audit_log_user_id', 'audit_log', ['user_id'])
    op.create_index('ix_audit_log_action', 'audit_log', ['action'])
    op.create_index('ix_audit_log_created_at', 'audit_log', ['created_at'])
    op.create_index('ix_usage_events_provider_created', 'usage_events', ['provider', 'created_at'])


def downgrade() -> None:
    op.drop_index('ix_usage_events_provider_created', table_name='usage_events')
    op.drop_index('ix_audit_log_created_at', table_name='audit_log')
    op.drop_index('ix_audit_log_action', table_name='audit_log')
    op.drop_index('ix_audit_log_user_id', table_name='audit_log')
    op.drop_index('ix_jobs_first_seen_at', table_name='jobs')
    op.drop_index('ix_resume_versions_created_at', table_name='resume_versions')
    op.drop_index('ix_resumes_uploaded_at', table_name='resumes')
    op.drop_index('ix_users_last_login_at', table_name='users')
    op.drop_index('ix_users_created_at', table_name='users')
