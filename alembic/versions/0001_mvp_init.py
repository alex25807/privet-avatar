"""mvp init

Revision ID: 0001_mvp_init
Revises:
Create Date: 2026-03-16
"""

from alembic import op
import sqlalchemy as sa


revision = "0001_mvp_init"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("telegram_user_id", sa.BigInteger(), nullable=False, unique=True),
        sa.Column("username", sa.String(length=128), nullable=True),
        sa.Column("first_name", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_users_telegram_user_id", "users", ["telegram_user_id"], unique=True)

    op.create_table(
        "video_orders",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("correlation_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("recipient", sa.String(length=128), nullable=True),
        sa.Column("occasion", sa.String(length=128), nullable=True),
        sa.Column("style", sa.String(length=128), nullable=True),
        sa.Column("avatar", sa.String(length=128), nullable=True),
        sa.Column("description_raw", sa.Text(), nullable=True),
        sa.Column("description_final", sa.Text(), nullable=True),
        sa.Column("preview_job_id", sa.String(length=64), nullable=True),
        sa.Column("preview_status", sa.String(length=16), nullable=True),
        sa.Column("preview_url", sa.String(length=512), nullable=True),
        sa.Column("full_job_id", sa.String(length=64), nullable=True),
        sa.Column("full_status", sa.String(length=16), nullable=True),
        sa.Column("full_url", sa.String(length=512), nullable=True),
        sa.Column("telegram_chat_id", sa.BigInteger(), nullable=True),
        sa.Column("telegram_invoice_payload", sa.String(length=256), nullable=True),
        sa.Column("payment_event_idempotency", sa.String(length=128), nullable=True, unique=True),
        sa.Column("price_minor_units", sa.Integer(), nullable=False, server_default="29900"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_video_orders_user_id", "video_orders", ["user_id"], unique=False)
    op.create_index("ix_video_orders_status", "video_orders", ["status"], unique=False)
    op.create_index("ix_video_orders_created_at", "video_orders", ["created_at"], unique=False)
    op.create_index("ix_video_orders_status_created_at", "video_orders", ["status", "created_at"], unique=False)
    op.create_index("ix_video_orders_user_id_created_at", "video_orders", ["user_id", "created_at"], unique=False)
    op.create_index("ix_video_orders_correlation_id", "video_orders", ["correlation_id"], unique=False)

    op.create_table(
        "user_states",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False, unique=True),
        sa.Column("state", sa.String(length=64), nullable=False),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("video_orders.id"), nullable=True),
        sa.Column("state_payload", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_user_states_state", "user_states", ["state"], unique=False)
    op.create_index("ix_user_states_state_updated_at", "user_states", ["state", "updated_at"], unique=False)
    op.create_index("ix_user_states_user_id_updated_at", "user_states", ["user_id", "updated_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_user_states_user_id_updated_at", table_name="user_states")
    op.drop_index("ix_user_states_state_updated_at", table_name="user_states")
    op.drop_index("ix_user_states_state", table_name="user_states")
    op.drop_table("user_states")

    op.drop_index("ix_video_orders_correlation_id", table_name="video_orders")
    op.drop_index("ix_video_orders_user_id_created_at", table_name="video_orders")
    op.drop_index("ix_video_orders_status_created_at", table_name="video_orders")
    op.drop_index("ix_video_orders_created_at", table_name="video_orders")
    op.drop_index("ix_video_orders_status", table_name="video_orders")
    op.drop_index("ix_video_orders_user_id", table_name="video_orders")
    op.drop_table("video_orders")

    op.drop_index("ix_users_telegram_user_id", table_name="users")
    op.drop_table("users")
