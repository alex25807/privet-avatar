from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.state_machine import OrderStatus, UserState


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True, nullable=False)
    username: Mapped[str | None] = mapped_column(String(128), nullable=True)
    first_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    free_preview_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    orders: Mapped[list["VideoOrder"]] = relationship("VideoOrder", back_populates="user")


class VideoOrder(Base):
    __tablename__ = "video_orders"
    __table_args__ = (
        Index("ix_video_orders_status_created_at", "status", "created_at"),
        Index("ix_video_orders_user_id_created_at", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(64), index=True, default=OrderStatus.DRAFT.value, nullable=False)
    recipient: Mapped[str | None] = mapped_column(String(128), nullable=True)
    occasion: Mapped[str | None] = mapped_column(String(128), nullable=True)
    style: Mapped[str | None] = mapped_column(String(128), nullable=True)
    avatar: Mapped[str | None] = mapped_column(String(128), nullable=True)
    voice: Mapped[str | None] = mapped_column(String(128), nullable=True)
    photo_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    description_raw: Mapped[str | None] = mapped_column(Text, nullable=True)
    description_final: Mapped[str | None] = mapped_column(Text, nullable=True)
    preview_job_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    preview_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    preview_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    preview_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    preview_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    full_job_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    full_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    full_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    telegram_invoice_payload: Mapped[str | None] = mapped_column(String(256), nullable=True)
    payment_event_idempotency: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    price_minor_units: Mapped[int] = mapped_column(Integer, default=49000, nullable=False)
    generation_jobs: Mapped[list["GenerationJob"]] = relationship("GenerationJob", back_populates="order")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    user: Mapped[User] = relationship("User", back_populates="orders")


class GenerationJob(Base):
    __tablename__ = "generation_jobs"
    __table_args__ = (Index("ix_generation_jobs_order_id_created_at", "order_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("video_orders.id"), index=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), index=True, default="queued", nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="mock")
    provider_job_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    result_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    local_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    avatar_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    voice_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    order: Mapped["VideoOrder"] = relationship("VideoOrder", back_populates="generation_jobs")


class UserStateModel(Base):
    __tablename__ = "user_states"
    __table_args__ = (
        Index("ix_user_states_state_updated_at", "state", "updated_at"),
        Index("ix_user_states_user_id_updated_at", "user_id", "updated_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True, nullable=False)
    state: Mapped[str] = mapped_column(String(64), default=UserState.START.value, nullable=False, index=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("video_orders.id"), nullable=True)
    state_payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
