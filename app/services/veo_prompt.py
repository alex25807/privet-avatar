"""Structured Veo 3.1 Lite prompts: consistent avatar visuals + exact Russian speech."""

from __future__ import annotations

from dataclasses import dataclass

VEO_ALLOWED_CLIP_DURATIONS = frozenset({4, 6, 8})

FESTIVE_SETTING = (
    "sitting in a cozy festive living room at dusk, warm fairy lights and a softly "
    "decorated Christmas tree glowing in the blurred background, golden candlelight "
    "on a nearby wooden table, shallow depth of field, cinematic lighting"
)

FRAMING = (
    "looking directly at the camera with natural facial expressions and speaking "
    "clearly in Russian"
)


@dataclass(frozen=True)
class AvatarLook:
    id: str
    name: str
    visual: str


# Catalog avatars (HeyGen IDs used in the wizard) plus mock/demo aliases.
# Preview and both full-video clips must reuse the same look and setting.
_ALINA = AvatarLook(
    id="Abigail_expressive_2024112501",
    name="Алина",
    visual=(
        "a warm Slavic woman in her early thirties named Alina, with long chestnut-brown "
        "hair falling over her shoulders, kind brown eyes, natural makeup, and a cream "
        "merino knit sweater with a small gold pendant"
    ),
)

_IGOR = AvatarLook(
    id="Aditya_public_4",
    name="Игорь",
    visual=(
        "a confident Slavic man in his mid-thirties named Igor, with short dark brown hair, "
        "a neatly trimmed beard, calm grey-brown eyes, and a dark burgundy knit sweater "
        "over a collared shirt"
    ),
)

_MILA = AvatarLook(
    id="Abigail_sitting_sofa_front",
    name="Мила",
    visual=(
        "a creative Slavic woman in her late twenties named Mila, with soft wavy "
        "honey-blonde hair, bright hazel eyes, light festive makeup, and a burgundy "
        "blouse with a delicate scarf"
    ),
)

DEFAULT_AVATAR_LOOK = AvatarLook(
    id="default",
    name="Аватар",
    visual=(
        "a friendly Slavic woman in her early thirties with long dark-blonde hair, "
        "kind green-brown eyes, natural makeup, and a soft ivory knit sweater"
    ),
)

AVATAR_LOOKS: dict[str, AvatarLook] = {
    _ALINA.id: _ALINA,
    _IGOR.id: _IGOR,
    _MILA.id: _MILA,
    "avatar_soft_friendly": _ALINA,
    "avatar_casual_host": _IGOR,
    "avatar_fun_cartoon": _MILA,
    "alina": _ALINA,
    "igor": _IGOR,
    "mila": _MILA,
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
    return DEFAULT_AVATAR_LOOK


def _escape_speech(text: str) -> str:
    cleaned = (text or "").strip()
    for src, dst in (('"', "'"), ("«", "'"), ("»", "'")):
        cleaned = cleaned.replace(src, dst)
    return cleaned


def build_veo_speech_prompt(
    speech_text: str,
    avatar_id: str | None = None,
    *,
    clip_index: int = 0,
    clip_count: int = 1,
) -> str:
    """Build a Veo prompt that locks appearance, festive setting, and exact Russian line."""
    look = resolve_avatar_look(avatar_id)
    speech = _escape_speech(speech_text)
    continuity = ""
    if clip_count > 1:
        continuity = (
            " Same person, same clothing, same cozy festive living room, and the same "
            "medium close-up camera framing throughout."
        )
        if clip_index > 0:
            continuity += " Continue the greeting seamlessly from the previous shot, without introducing a new character or location."
    return (
        f"A realistic medium close-up portrait of {look.visual}, {FESTIVE_SETTING}, "
        f"{FRAMING}: \"{speech}\".{continuity}"
    )
