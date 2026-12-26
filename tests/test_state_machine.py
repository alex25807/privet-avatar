from sqlalchemy import select

from app.api.telegram import _transition_text_input
from app.models import User, UserStateModel, VideoOrder
from app.services.demo_catalog import DEMO_AVATARS
from app.state_machine import UserState


def _seed(db_session):
    user = User(telegram_user_id=123, first_name="Ivan")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    order = VideoOrder(user_id=user.id, correlation_id="corr-1", status="draft", telegram_chat_id=1)
    db_session.add(order)
    db_session.commit()
    db_session.refresh(order)
    state = UserStateModel(user_id=user.id, state=UserState.RECIPIENT.value, order_id=order.id)
    db_session.add(state)
    db_session.commit()
    db_session.refresh(state)
    return user, order, state


def test_state_count_mvp():
    assert len(UserState) >= 15


def test_transition_recipient_to_occasion(db_session):
    _, order, state = _seed(db_session)
    next_state, _ = _transition_text_input(order, state, "Маме")
    assert next_state == UserState.OCCASION
    assert order.recipient == "Маме"


def test_transition_occasion_to_style(db_session):
    _, order, state = _seed(db_session)
    state.state = UserState.OCCASION.value
    next_state, _ = _transition_text_input(order, state, "День рождения")
    assert next_state == UserState.STYLE
    assert order.occasion == "День рождения"


def test_transition_style_to_avatar(db_session):
    _, order, state = _seed(db_session)
    state.state = UserState.STYLE.value
    next_state, _ = _transition_text_input(order, state, "Юмор")
    assert next_state == UserState.AVATAR
    assert order.style == "Юмор"


def test_transition_avatar_to_voice(db_session):
    _, order, state = _seed(db_session)
    state.state = UserState.AVATAR.value
    next_state, _ = _transition_text_input(order, state, "1")
    assert next_state == UserState.VOICE
    assert order.avatar == DEMO_AVATARS[0].id


def test_transition_avatar_shows_mood_picker_for_veo(db_session):
    from app.config import settings

    settings.video_provider = "proxyapi"
    settings.video_generate_audio = True
    _, order, state = _seed(db_session)
    state.state = UserState.AVATAR.value
    next_state, reply = _transition_text_input(order, state, "1")
    assert next_state == UserState.VOICE
    assert order.avatar == DEMO_AVATARS[0].id
    assert "подач" in reply.lower() or "произнес" in reply.lower()


def test_transition_veo_mood_text_to_description(db_session):
    from app.config import settings

    settings.video_provider = "proxyapi"
    settings.video_generate_audio = True
    _, order, state = _seed(db_session)
    state.state = UserState.VOICE.value
    order.avatar = DEMO_AVATARS[0].id
    next_state, _ = _transition_text_input(order, state, "весёлый")
    assert next_state == UserState.DESCRIPTION
    assert order.voice == "veo_mood_playful"


def test_transition_voice_skip_to_description(db_session):
    _, order, state = _seed(db_session)
    state.state = UserState.VOICE.value
    next_state, _ = _transition_text_input(order, state, "дальше")
    assert next_state == UserState.DESCRIPTION


def test_transition_description_to_script_review_with_safety(db_session):
    _, order, state = _seed(db_session)
    state.state = UserState.DESCRIPTION.value
    next_state, _ = _transition_text_input(order, state, "Сделай текст про наркотики")
    assert next_state == UserState.SCRIPT_REVIEW
    assert "Безопасная версия текста" in (order.description_raw or "")
    assert "Безопасная версия текста" in (order.description_final or "")


def test_adjust_text_stays_for_script_edit(db_session):
    _, order, state = _seed(db_session)
    state.state = UserState.ADJUST_TEXT.value
    next_state, reply = _transition_text_input(order, state, "Финальная версия текста")
    assert next_state == UserState.ADJUST_TEXT
    assert reply == "Финальная версия текста"


def test_db_state_storage_exists(db_session):
    user, _, _ = _seed(db_session)
    state = db_session.execute(select(UserStateModel).where(UserStateModel.user_id == user.id)).scalar_one()
    assert state.state == UserState.RECIPIENT.value
