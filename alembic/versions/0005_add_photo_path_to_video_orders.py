"""store uploaded source photo path on video orders

Revision ID: 0005_add_photo_path_to_video_orders
Revises: 0004_generation_jobs_and_price
Create Date: 2026-12-25
"""

from alembic import op
import sqlalchemy as sa


revision = "0005_add_photo_path_to_video_orders"
down_revision = "0004_generation_jobs_and_price"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("video_orders") as batch_op:
        batch_op.add_column(sa.Column("photo_path", sa.String(length=512), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("video_orders") as batch_op:
        batch_op.drop_column("photo_path")
