"""Add role/last_read_at to room_members, bio to users, user_message_deletes table

Revision ID: 002_roles_bio_unread
Revises: 001_initial
Create Date: 2024-01-02 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa

revision = "002_roles_bio_unread"
down_revision = "001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add bio to users
    op.add_column("users", sa.Column("bio", sa.String(300), nullable=True))

    # Add role (admin/member) and last_read_at to room_members
    op.add_column(
        "room_members",
        sa.Column("role", sa.String(20), nullable=False, server_default="member"),
    )
    op.add_column(
        "room_members",
        sa.Column("last_read_at", sa.DateTime(timezone=True), nullable=True),
    )

    # New table: per-user soft deletes ("delete for me")
    op.create_table(
        "user_message_deletes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("message_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "message_id"),
    )
    op.create_index("ix_user_message_deletes_user_id", "user_message_deletes", ["user_id"])
    op.create_index("ix_user_message_deletes_message_id", "user_message_deletes", ["message_id"])


def downgrade() -> None:
    op.drop_table("user_message_deletes")
    op.drop_column("room_members", "last_read_at")
    op.drop_column("room_members", "role")
    op.drop_column("users", "bio")
