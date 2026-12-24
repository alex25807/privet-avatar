"""add preview text and attempts

Revision ID: 0003_add_preview_limits_fields
Revises: 0002_add_voice_to_video_orders
Create Date: 2026-03-16
"""

from alembic import op
import sqlalchemy as sa


revision = "0003_add_preview_limits_fields"
down_revision = "0002_add_voice_to_video_orders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("video_orders", sa.Column("preview_text", sa.Text(), nullable=True))
    op.add_column("video_orders", sa.Column("preview_attempts", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("video_orders", "preview_attempts")
    op.drop_column("video_orders", "preview_text")
