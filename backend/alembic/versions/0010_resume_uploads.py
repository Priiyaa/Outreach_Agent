"""a record of each resume uploaded on the Profile page (name, size, what was read from it), not the file itself

Revision ID: 0010
Revises: 0009
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0010"
down_revision: Union[str, Sequence[str], None] = "0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "resume_uploads",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("profile", sa.Text(), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False, server_default=""),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pages", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sha256", sa.Text(), nullable=False, server_default=""),
        sa.Column("skills", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("years_experience", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("uploaded_at", sa.Text(), nullable=False),
    )
    op.create_index("idx_resume_uploads_profile", "resume_uploads", ["profile", "uploaded_at"])


def downgrade() -> None:
    op.drop_index("idx_resume_uploads_profile", table_name="resume_uploads")
    op.drop_table("resume_uploads")
