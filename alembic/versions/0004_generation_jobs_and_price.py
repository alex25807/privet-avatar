"""generation jobs table and unified order price default

Revision ID: 0004_generation_jobs_and_price
Revises: 0003_add_preview_limits_fields
Create Date: 2026-12-24
"""

from alembic import op
import sqlalchemy as sa


revision = "0004_generation_jobs_and_price"
down_revision = "0003_add_preview_limits_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "generation_jobs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("video_orders.id"), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="queued"),
        sa.Column("provider", sa.String(length=32), nullable=False, server_default="mock"),
        sa.Column("provider_job_id", sa.String(length=128), nullable=True),
        sa.Column("result_url", sa.String(length=1024), nullable=True),
        sa.Column("local_path", sa.String(length=512), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("avatar_id", sa.String(length=128), nullable=True),
        sa.Column("voice_id", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_generation_jobs_order_id", "generation_jobs", ["order_id"], unique=False)
    op.create_index("ix_generation_jobs_status", "generation_jobs", ["status"], unique=False)
    op.create_index(
        "ix_generation_jobs_order_id_created_at",
        "generation_jobs",
        ["order_id", "created_at"],
        unique=False,
    )

    with op.batch_alter_table("video_orders") as batch_op:
        batch_op.alter_column(
            "price_minor_units",
            existing_type=sa.Integer(),
            server_default="49000",
            existing_nullable=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("video_orders") as batch_op:
        batch_op.alter_column(
            "price_minor_units",
            existing_type=sa.Integer(),
            server_default="29900",
            existing_nullable=False,
        )

    op.drop_index("ix_generation_jobs_order_id_created_at", table_name="generation_jobs")
    op.drop_index("ix_generation_jobs_status", table_name="generation_jobs")
    op.drop_index("ix_generation_jobs_order_id", table_name="generation_jobs")
    op.drop_table("generation_jobs")
