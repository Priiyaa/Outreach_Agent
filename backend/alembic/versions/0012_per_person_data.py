"""per-person data for sign-in: each person's job statuses, sponsorship answers and notes (user_job_state), and
companies they applied to (watched_companies gains `profile`). The board owner's existing data moves to profile "me".

Revision ID: 0012
Revises: 0011
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0012"
down_revision: Union[str, Sequence[str], None] = "0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OWNER = "me"


def upgrade() -> None:
    op.create_table(
        "user_job_state",
        sa.Column("profile", sa.Text(), primary_key=True),
        sa.Column("job_id", sa.Text(), primary_key=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="new"),
        sa.Column("sponsorship", sa.Text(), nullable=True),  # this person's answer; NULL = the job's own label
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("updated_at", sa.Text(), nullable=False),
    )
    op.create_index("idx_user_job_state_job", "user_job_state", ["job_id"])
    op.create_index("idx_user_job_state_status", "user_job_state", ["profile", "status"])
    # the owner's statuses and notes, until now stored on the shared job rows
    op.execute(
        "INSERT INTO user_job_state (profile, job_id, status, sponsorship, note, updated_at) "
        f"SELECT '{OWNER}', id, status, NULL, sponsorship_note, COALESCE(last_seen, first_seen) FROM jobs "
        "WHERE status != 'new' OR sponsorship_note != ''"
    )

    op.create_table(
        "watched_companies_v2",
        sa.Column("profile", sa.Text(), primary_key=True),
        sa.Column("company_key", sa.Text(), primary_key=True),
        sa.Column("source", sa.Text(), primary_key=True, server_default=""),
        sa.Column("board", sa.Text(), primary_key=True, server_default=""),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default="applied"),
        sa.Column("added_at", sa.Text(), nullable=False),
    )
    op.execute(
        "INSERT INTO watched_companies_v2 (profile, company_key, source, board, name, reason, added_at) "
        f"SELECT '{OWNER}', company_key, source, board, name, reason, added_at FROM watched_companies"
    )
    op.drop_table("watched_companies")
    op.rename_table("watched_companies_v2", "watched_companies")


def downgrade() -> None:
    op.create_table(
        "watched_companies_v1",
        sa.Column("company_key", sa.Text(), primary_key=True),
        sa.Column("source", sa.Text(), primary_key=True, server_default=""),
        sa.Column("board", sa.Text(), primary_key=True, server_default=""),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default="applied"),
        sa.Column("added_at", sa.Text(), nullable=False),
    )
    op.execute(
        "INSERT INTO watched_companies_v1 (company_key, source, board, name, reason, added_at) "
        f"SELECT company_key, source, board, name, reason, added_at FROM watched_companies WHERE profile = '{OWNER}'"
    )
    op.drop_table("watched_companies")
    op.rename_table("watched_companies_v1", "watched_companies")
    op.drop_index("idx_user_job_state_status", table_name="user_job_state")
    op.drop_index("idx_user_job_state_job", table_name="user_job_state")
    op.drop_table("user_job_state")
