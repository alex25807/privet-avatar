"""Structured Veo 3.1 Lite prompts: consistent avatar visuals + exact Russian speech."""

from __future__ import annotations

import base64
from dataclasses import dataclass

from app.services.demo_catalog import (
    ALINA_AVATAR_ID,
    CUSTOM_PHOTO_AVATAR_ID,
    DED_MOROZ_AVATAR_ID,
    FESTIVE_CAT_AVATAR_ID,
    IGOR_AVATAR_ID,
    MILA_AVATAR_ID,
    SNEGUROCHKA_AVATAR_ID,
    SOLEMN_HOST_AVATAR_ID,
    SPRING_MUSE_AVATAR_ID,
    is_custom_photo_avatar,
)
from app.services.veo_delivery import resolve_veo_delivery, voice_instruction_for_veo

VEO_ALLOWED_CLIP_DURATIONS = frozenset({4, 6, 8})

FRAMING = (
    "looking directly at the camera with natural facial expressions and speaking "
    "clearly in Russian"
)

PHOTO_FRAMING = (
    "the person or character from the photo comes alive naturally, keeping the same "
    "face, hair, age, clothing, and identity, looking toward the camera with genuine "
    "facial expressions and speaking clearly in natural conversational Russian"
)


@dataclass(frozen=True)
class AvatarLook:
    id: str
    name: str
    visual: str
    setting: str
    voice_hint: str = ""


_NEW_YEAR_ROOM = (
    "sitting in a cozy festive living room at dusk, warm fairy lights and a softly "
    "decorated Christmas tree glowing in the blurred background, golden candlelight "
    "on a nearby wooden table, shallow depth of field, cinematic lighting"
)

_SNOW_PALACE = (
    "standing in a magical winter hall with frost-laced windows, softly falling snow "
    "outside, twinkling ice-blue fairy lights, a grand decorated fir tree, cinematic "
    "backlight and shallow depth of field"
)

_CAT_NEST = (
    "lounging in a cozy festive living room at dusk, a knitted blanket, warm fairy "
    "lights and a softly decorated Christmas tree glowing in the blurred background, "
    "golden candlelight, shallow depth of field, cinematic lighting"
)

_FORMAL_HALL = (
    "standing in an elegant ceremonial hall with warm oak panels, a discreet Russian "
    "flag and festive garlands in the blurred background, soft spotlight, shallow "
    "depth of field, cinematic lighting"
)

_SPRING_GARDEN = (
    "sitting in a sunlit spring conservatory filled with peonies, tulips and soft "
    "pink blossoms, warm daylight through tall windows, delicate fairy lights, "
    "shallow depth of field, cinematic lighting"
)

_CLASSIC_ROOM = (
    "sitting in a cozy festive living room at dusk, warm fairy lights and a softly "
    "decorated Christmas tree glowing in the blurred background, golden candlelight "
    "on a nearby wooden table, shallow depth of field, cinematic lighting"
)

# Backward-compatible alias used by older tests and prompt copy.
FESTIVE_SETTING = _CLASSIC_ROOM

_ALINA = AvatarLook(
    id=ALINA_AVATAR_ID,
    name="Алина",
    visual=(
        "a warm Slavic woman in her early thirties named Alina, with long chestnut-brown "
        "hair falling over her shoulders, kind brown eyes, natural makeup, and a cream "
        "merino knit sweater with a small gold pendant"
    ),
    setting=_CLASSIC_ROOM,
    voice_hint="warm female Russian voice",
)

_IGOR = AvatarLook(
    id=IGOR_AVATAR_ID,
    name="Игорь",
    visual=(
        "a confident Slavic man in his mid-thirties named Igor, with short dark brown hair, "
        "a neatly trimmed beard, calm grey-brown eyes, and a dark burgundy knit sweater "
        "over a collared shirt"
    ),
    setting=_CLASSIC_ROOM,
    voice_hint="calm male Russian voice",
)

_MILA = AvatarLook(
    id=MILA_AVATAR_ID,
    name="Мила",
    visual=(
        "a creative Slavic woman in her late twenties named Mila, with soft wavy "
        "honey-blonde hair, bright hazel eyes, light festive makeup, and a burgundy "
        "blouse with a delicate scarf"
    ),
    setting=_CLASSIC_ROOM,
    voice_hint="bright female Russian voice",
)

_DED_MOROZ = AvatarLook(
    id=DED_MOROZ_AVATAR_ID,
    name="Дед Мороз",
    visual=(
        "a majestic Slavic Grandfather Frost (Ded Moroz) in his sixties, with a full "
        "silvery-white beard and kind ice-blue eyes, wearing a rich crimson brocade "
        "coat trimmed with white fur, a matching winter hat, and a staff with a "
        "crystal snowflake, photorealistic, not a Western Santa costume"
    ),
    setting=_SNOW_PALACE,
    voice_hint="deep warm grandfatherly Russian voice",
)

_SNEGUROCHKA = AvatarLook(
    id=SNEGUROCHKA_AVATAR_ID,
    name="Снегурочка",
    visual=(
        "a graceful young Slavic Snow Maiden (Snegurochka) with long platinum-blonde "
        "hair in a loose braid, luminous pale-blue eyes, light frost-kissed makeup, "
        "wearing a sky-blue velvet kokoshnik-style headdress and a silver-embroidered "
        "winter coat with white fur trim, photorealistic fairy-tale beauty"
    ),
    setting=_SNOW_PALACE,
    voice_hint="gentle youthful female Russian voice",
)

_FESTIVE_CAT = AvatarLook(
    id=FESTIVE_CAT_AVATAR_ID,
    name="Праздничный кот",
    visual=(
        "a charismatic fluffy ginger tabby cat wearing a tiny red New Year party hat "
        "with a gold pompom, bright intelligent amber eyes, sitting upright like a "
        "beloved holiday mascot, photorealistic fur, slightly mischievous expression"
    ),
    setting=_CAT_NEST,
    voice_hint="playful warm Russian voice",
)

_SOLEMN_HOST = AvatarLook(
    id=SOLEMN_HOST_AVATAR_ID,
    name="Торжественный ведущий",
    visual=(
        "a distinguished Slavic man in his early forties, short salt-and-pepper hair, "
        "a neat beard, steady hazel eyes, wearing a well-tailored dark navy suit, "
        "white shirt and a subtle burgundy tie, ceremonial yet warm presence"
    ),
    setting=_FORMAL_HALL,
    voice_hint="confident ceremonial male Russian voice",
)

_SPRING_MUSE = AvatarLook(
    id=SPRING_MUSE_AVATAR_ID,
    name="Весенняя муза",
    visual=(
        "a radiant Slavic woman in her late twenties with long wavy auburn hair, "
        "warm green eyes, a light spring blush, wearing a cream silk blouse with a "
        "small bouquet of fresh flowers pinned near the collar"
    ),
    setting=_SPRING_GARDEN,
    voice_hint="warm lyrical female Russian voice",
)

DEFAULT_AVATAR_LOOK = AvatarLook(
    id="default",
    name="Аватар",
    visual=(
        "a friendly Slavic woman in her early thirties with long dark-blonde hair, "
        "kind green-brown eyes, natural makeup, and a soft ivory knit sweater"
    ),
    setting=_CLASSIC_ROOM,
    voice_hint="warm female Russian voice",
)

AVATAR_LOOKS: dict[str, AvatarLook] = {
    _ALINA.id: _ALINA,
    _IGOR.id: _IGOR,
    _MILA.id: _MILA,
    _DED_MOROZ.id: _DED_MOROZ,
    _SNEGUROCHKA.id: _SNEGUROCHKA,
    _FESTIVE_CAT.id: _FESTIVE_CAT,
    _SOLEMN_HOST.id: _SOLEMN_HOST,
    _SPRING_MUSE.id: _SPRING_MUSE,
    "avatar_soft_friendly": _ALINA,
    "avatar_casual_host": _IGOR,
    "avatar_fun_cartoon": _MILA,
    "alina": _ALINA,
    "igor": _IGOR,
    "mila": _MILA,
    "дед мороз": _DED_MOROZ,
    "снегурочка": _SNEGUROCHKA,
    "праздничный кот": _FESTIVE_CAT,
    "торжественный ведущий": _SOLEMN_HOST,
    "весенняя муза": _SPRING_MUSE,
}


def validate_veo_clip_duration(duration: int | None) -> int:
    """Veo 3.1 Lite only accepts 4, 6, or 8 second clips (HTTP 400 otherwise)."""
    if duration is None:
        raise ValueError("Veo clip duration is required and must be 4, 6, or 8 seconds")
    try:
        value = int(duration)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Veo clip duration must be 4, 6, or 8 seconds, got {duration!r}") from exc
    if value not in VEO_ALLOWED_CLIP_DURATIONS:
        raise ValueError(f"Veo clip duration must be 4, 6, or 8 seconds, got {value}")
    return value


def clip_duration_for_kind(kind: str) -> int:
    from app.config import settings  # noqa: PLC0415

    if kind == "preview":
        return validate_veo_clip_duration(settings.video_preview_duration_seconds)
    return validate_veo_clip_duration(settings.video_full_clip_duration_seconds)


def resolve_avatar_look(avatar_id: str | None) -> AvatarLook:
    key = (avatar_id or "").strip()
    if key in AVATAR_LOOKS:
        return AVATAR_LOOKS[key]
    lower = key.lower()
    if lower in AVATAR_LOOKS:
        return AVATAR_LOOKS[lower]
    if "алина" in lower or "abigail_expressive" in lower or "soft_friendly" in lower:
        return _ALINA
    if "игорь" in lower or "igor" in lower or "aditya" in lower or "casual_host" in lower:
        return _IGOR
    if "мила" in lower or "sitting_sofa" in lower or "fun_cartoon" in lower:
        return _MILA
    if "дед" in lower or "moroz" in lower or "frost" in lower:
        return _DED_MOROZ
    if "снегур" in lower or "snow maiden" in lower:
        return _SNEGUROCHKA
    if "кот" in lower or "cat" in lower:
        return _FESTIVE_CAT
    if "торжествен" in lower or "solemn" in lower or "ведущий" in lower:
        return _SOLEMN_HOST
    if "муза" in lower or "spring" in lower or "весенн" in lower:
        return _SPRING_MUSE
    return DEFAULT_AVATAR_LOOK


def _escape_speech(text: str) -> str:
    cleaned = (text or "").strip()
    for src, dst in (('"', "'"), ("«", "'"), ("»", "'")):
        cleaned = cleaned.replace(src, dst)
    return cleaned


def _continuity_clause(clip_index: int, clip_count: int) -> str:
    if clip_count <= 1:
        return ""
    continuity = (
        " Same person, same clothing, same environment, and the same "
        "medium close-up camera framing throughout."
    )
    if clip_index > 0:
        continuity += (
            " Continue the greeting seamlessly from the previous shot, without introducing "
            "a new character or location."
        )
    return continuity


def build_veo_speech_prompt(
    speech_text: str,
    avatar_id: str | None = None,
    *,
    clip_index: int = 0,
    clip_count: int = 1,
    photo_mode: bool | None = None,
    voice_id: str | None = None,
) -> str:
    """Build a Veo prompt that locks appearance, festive setting, and exact Russian line."""
    if photo_mode is None:
        photo_mode = is_custom_photo_avatar(avatar_id)
    if photo_mode:
        return build_photo_animation_prompt(
            speech_text,
            clip_index=clip_index,
            clip_count=clip_count,
            voice_id=voice_id,
        )
    look = resolve_avatar_look(avatar_id)
    speech = _escape_speech(speech_text)
    continuity = _continuity_clause(clip_index, clip_count)
    delivery = resolve_veo_delivery(voice_id)
    voice_line = voice_instruction_for_veo(
        character_voice_hint=look.voice_hint,
        delivery=delivery,
        photo=False,
    )
    return (
        f"A realistic medium close-up portrait of {look.visual}, {look.setting}, "
        f"{FRAMING} in a {voice_line}: \"{speech}\".{continuity}"
    )


def build_photo_animation_prompt(
    speech_text: str,
    *,
    clip_index: int = 0,
    clip_count: int = 1,
    voice_id: str | None = None,
) -> str:
    """Animate the uploaded photo: the person on it speaks the greeting in Russian."""
    speech = _escape_speech(speech_text)
    continuity = ""
    if clip_count > 1:
        continuity = (
            " Keep the same identity, clothing, lighting, and camera framing as the "
            "provided first frame throughout."
        )
        if clip_index > 0:
            continuity += (
                " Continue the greeting seamlessly from the previous shot, without "
                "changing the person or the room."
            )
    delivery = resolve_veo_delivery(voice_id, photo=True) or resolve_veo_delivery(voice_id)
    voice_line = voice_instruction_for_veo(
        character_voice_hint="",
        delivery=delivery,
        photo=True,
    )
    return (
        "Photorealistic image-to-video from the provided first-frame photograph. "
        f"{PHOTO_FRAMING} in a {voice_line}: \"{speech}\". "
        "Subtle natural motion only: gentle breathing, a warm smile, small head movement, "
        "no morphing, no extra people, no text overlay."
        f"{continuity}"
    )


def jpeg_data_uri(jpeg_bytes: bytes) -> str:
    encoded = base64.b64encode(jpeg_bytes).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def first_frame_images_payload(jpeg_bytes: bytes) -> list[dict]:
    """ProxyAPI / Veo 3.1 Lite first-frame image-to-video payload."""
    return [
        {
            "type": "image_url",
            "image_url": {"url": jpeg_data_uri(jpeg_bytes)},
            "frame_type": "first_frame",
        }
    ]


# Re-export for callers that want a named constant.
CUSTOM_PHOTO_ID = CUSTOM_PHOTO_AVATAR_ID
