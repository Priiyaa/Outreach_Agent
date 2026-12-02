"""the same role posted in several cities: a fingerprint per job, and which job each copy is folded under

Revision ID: 0009
Revises: 0008
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0009"
down_revision: Union[str, Sequence[str], None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("jobs") as batch_op:
        batch_op.add_column(sa.Column("role_key", sa.Text(), nullable=True))  # NULL = not worked out yet, '' = none
        batch_op.add_column(sa.Column("dup_of", sa.Text(), nullable=True))  # id of the row shown for this role
        batch_op.add_column(sa.Column("also_in", sa.Text(), server_default="", nullable=False))  # its other cities
        batch_op.create_index("idx_jobs_role_key", ["role_key"], unique=False)
        batch_op.create_index("idx_jobs_dup_of", ["dup_of"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("jobs") as batch_op:
        batch_op.drop_index("idx_jobs_dup_of")
        batch_op.drop_index("idx_jobs_role_key")
        batch_op.drop_column("also_in")
        batch_op.drop_column("dup_of")
        batch_op.drop_column("role_key")
