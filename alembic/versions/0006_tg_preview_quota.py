"""track free telegram video previews per user

Revision ID: 0006_tg_preview_quota
Revises: 0005_add_photo_path_to_video_orders
Create Date: 2026-12-26
"""

from alembic import op
import sqlalchemy as sa


revision = "0006_tg_preview_quota"
down_revision = "0005_add_photo_path_to_video_orders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column("free_preview_count", sa.Integer(), nullable=False, server_default="0")
        )


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("free_preview_count")
