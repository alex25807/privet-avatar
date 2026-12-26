from uuid import uuid4

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import User, UserStateModel, VideoOrder
from app.state_machine import OrderStatus, UserState


def get_or_create_user(
    db: Session, telegram_user_id: int, username: str | None = None, first_name: str | None = None
) -> User:
    user = db.execute(select(User).where(User.telegram_user_id == telegram_user_id)).scalar_one_or_none()
    if user:
        if username is not None:
            user.username = username
        if first_name is not None:
            user.first_name = first_name
        db.commit()
        db.refresh(user)
        return user

    user = User(telegram_user_id=telegram_user_id, username=username, first_name=first_name)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def ensure_user_state(db: Session, user_id: int) -> UserStateModel:
    state = db.execute(select(UserStateModel).where(UserStateModel.user_id == user_id)).scalar_one_or_none()
    if state:
        return state
    state = UserStateModel(user_id=user_id, state=UserState.START.value)
    db.add(state)
    db.commit()
    db.refresh(state)
    return state


def create_order(db: Session, user_id: int, telegram_chat_id: int) -> VideoOrder:
    order = VideoOrder(
        user_id=user_id,
        telegram_chat_id=telegram_chat_id,
        correlation_id=str(uuid4()),
        status=OrderStatus.DRAFT.value,
        price_minor_units=settings.order_price_minor_units,
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return order


def get_latest_order(db: Session, user_id: int) -> VideoOrder | None:
    return (
        db.execute(
            select(VideoOrder)
            .where(VideoOrder.user_id == user_id)
            .order_by(desc(VideoOrder.created_at), desc(VideoOrder.id))
            .limit(1)
        )
        .scalar_one_or_none()
    )


def get_active_or_create_order(
    db: Session, user_id: int, telegram_chat_id: int, force_new: bool = False
) -> VideoOrder:
    if not force_new:
        order = get_latest_order(db, user_id)
        if order and order.status not in {OrderStatus.FULL_DONE.value, OrderStatus.CANCELLED.value}:
            return order
    return create_order(db, user_id, telegram_chat_id)


def set_user_state(db: Session, user_id: int, state: UserState, order_id: int | None = None) -> UserStateModel:
    model = ensure_user_state(db, user_id)
    model.state = state.value
    if order_id is not None:
        model.order_id = order_id
    db.commit()
    db.refresh(model)
    return model
