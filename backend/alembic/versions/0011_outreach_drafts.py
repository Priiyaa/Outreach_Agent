"""drafted outreach messages (LinkedIn notes, emails) per job, and the resume's text for writing them

Revision ID: 0011
Revises: 0010
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0011"
down_revision: Union[str, Sequence[str], None] = "0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # the extracted text only (never the PDF), read on the server to write drafts; no API returns it
    with op.batch_alter_table("resume_uploads") as batch_op:
        batch_op.add_column(sa.Column("text", sa.Text(), nullable=False, server_default=""))
    op.create_table(
        "outreach_drafts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("profile", sa.Text(), nullable=False),
        sa.Column("job_id", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),  # "linkedin" | "email"
        sa.Column("recipient_name", sa.Text(), nullable=False, server_default=""),
        sa.Column("recipient_role", sa.Text(), nullable=False, server_default=""),
        sa.Column("context", sa.Text(), nullable=False, server_default=""),
        sa.Column("subject", sa.Text(), nullable=False, server_default=""),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.Text(), nullable=False),
    )
    op.create_index("idx_outreach_drafts_job", "outreach_drafts", ["profile", "job_id", "kind", "created_at"])


def downgrade() -> None:
    op.drop_index("idx_outreach_drafts_job", table_name="outreach_drafts")
    op.drop_table("outreach_drafts")
    with op.batch_alter_table("resume_uploads") as batch_op:
        batch_op.drop_column("text")
