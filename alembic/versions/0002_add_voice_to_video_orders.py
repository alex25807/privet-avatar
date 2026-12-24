"""add voice to video_orders

Revision ID: 0002_add_voice_to_video_orders
Revises: 0001_mvp_init
Create Date: 2026-03-16
"""

from alembic import op
import sqlalchemy as sa


revision = "0002_add_voice_to_video_orders"
down_revision = "0001_mvp_init"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("video_orders", sa.Column("voice", sa.String(length=128), nullable=True))


def downgrade() -> None:
    op.drop_column("video_orders", "voice")
