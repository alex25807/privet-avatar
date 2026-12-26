"""Veo native-audio delivery profiles: gender/timbre + mood for script and video."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VeoDelivery:
    id: str
    kind: str  # photo | mood
    mood: str  # warm | playful | ceremonial | humor
    gender: str  # male | female | unknown
    label: str
    llm_style: str  # warm | fun | formal — for gpt-4o / fallback
    voice_label_en: str
    mood_hint: str
    keywords: tuple[str, ...] = ()


PHOTO_MALE_WARM = VeoDelivery(
    id="veo_photo_male_warm",
    kind="photo",
    mood="warm",
    gender="male",
    label="👨 Мужской тёплый",
    llm_style="warm",
    voice_label_en="warm adult male Russian voice",
    mood_hint="warm heartfelt intonation, gentle smile, sincere close delivery",
    keywords=("мужской", "мужской тёплый", "male", "папа", "дед"),
)

PHOTO_FEMALE_WARM = VeoDelivery(
    id="veo_photo_female_warm",
    kind="photo",
    mood="warm",
    gender="female",
    label="👩 Женский тёплый",
    llm_style="warm",
    voice_label_en="warm adult female Russian voice",
    mood_hint="warm heartfelt intonation, gentle smile, sincere close delivery",
    keywords=("женский", "женский тёплый", "female", "мама", "бабушка"),
)

PHOTO_PLAYFUL = VeoDelivery(
    id="veo_photo_playful",
    kind="photo",
    mood="playful",
    gender="unknown",
    label="🎉 Весёлый / энергичный",
    llm_style="fun",
    voice_label_en="bright energetic Russian voice matching the person in the photo",
    mood_hint="upbeat energetic intonation, bright smile, lively tempo",
    keywords=("весёл", "энергич", "playful", "яркий"),
)

PHOTO_CEREMONIAL = VeoDelivery(
    id="veo_photo_ceremonial",
    kind="photo",
    mood="ceremonial",
    gender="unknown",
    label="✨ Торжественный",
    llm_style="formal",
    voice_label_en="composed ceremonial Russian voice matching the person in the photo",
    mood_hint="solemn ceremonial intonation, dignified pacing, composed posture",
    keywords=("торжествен", "ceremonial", "парадн"),
)

PHOTO_HUMOR = VeoDelivery(
    id="veo_photo_humor",
    kind="photo",
    mood="humor",
    gender="unknown",
    label="😄 С лёгким юмором",
    llm_style="fun",
    voice_label_en="light humorous Russian voice matching the person in the photo",
    mood_hint="light humorous intonation, a playful sparkle, friendly teasing without mockery",
    keywords=("юмор", "шутк", "прикол", "смеш"),
)

PHOTO_WARM_DEFAULT = VeoDelivery(
    id="veo_photo_warm",
    kind="photo",
    mood="warm",
    gender="unknown",
    label="💛 Тёплый",
    llm_style="warm",
    voice_label_en="natural Russian voice matching the person in the photo",
    mood_hint="warm heartfelt intonation, gentle smile, sincere close delivery",
    keywords=("тёплый", "теплый", "warm"),
)

MOOD_WARM = VeoDelivery(
    id="veo_mood_warm",
    kind="mood",
    mood="warm",
    gender="unknown",
    label="💛 Тёплый и душевный",
    llm_style="warm",
    voice_label_en="",
    mood_hint="warm heartfelt intonation, gentle smile, sincere close delivery",
    keywords=("тёплый", "теплый", "душевн", "warm"),
)

MOOD_PLAYFUL = VeoDelivery(
    id="veo_mood_playful",
    kind="mood",
    mood="playful",
    gender="unknown",
    label="🎉 Весёлый и энергичный",
    llm_style="fun",
    voice_label_en="",
    mood_hint="upbeat energetic intonation, bright smile, lively tempo",
    keywords=("весёл", "энергич", "playful", "яркий"),
)

MOOD_CEREMONIAL = VeoDelivery(
    id="veo_mood_ceremonial",
    kind="mood",
    mood="ceremonial",
    gender="unknown",
    label="✨ Торжественный",
    llm_style="formal",
    voice_label_en="",
    mood_hint="solemn ceremonial intonation, dignified pacing, composed posture",
    keywords=("торжествен", "ceremonial", "парадн"),
)

MOOD_HUMOR = VeoDelivery(
    id="veo_mood_humor",
    kind="mood",
    mood="humor",
    gender="unknown",
    label="😄 С лёгким юмором",
    llm_style="fun",
    voice_label_en="",
    mood_hint="light humorous intonation, a playful sparkle, friendly teasing without mockery",
    keywords=("юмор", "шутк", "прикол", "смеш"),
)

PHOTO_CHOICES: tuple[VeoDelivery, ...] = (
    PHOTO_MALE_WARM,
    PHOTO_FEMALE_WARM,
    PHOTO_PLAYFUL,
    PHOTO_CEREMONIAL,
    PHOTO_HUMOR,
)

MOOD_CHOICES: tuple[VeoDelivery, ...] = (
    MOOD_WARM,
    MOOD_PLAYFUL,
    MOOD_CEREMONIAL,
    MOOD_HUMOR,
)

_ALL: tuple[VeoDelivery, ...] = PHOTO_CHOICES + MOOD_CHOICES + (PHOTO_WARM_DEFAULT,)
DELIVERY_BY_ID: dict[str, VeoDelivery] = {item.id: item for item in _ALL}

_CALLBACK_ALIASES: dict[str, str] = {
    "vv:male_warm": PHOTO_MALE_WARM.id,
    "vv:female_warm": PHOTO_FEMALE_WARM.id,
    "vv:playful": PHOTO_PLAYFUL.id,
    "vv:ceremonial": PHOTO_CEREMONIAL.id,
    "vv:humor": PHOTO_HUMOR.id,
    "vv:warm": PHOTO_WARM_DEFAULT.id,
    "vm:warm": MOOD_WARM.id,
    "vm:playful": MOOD_PLAYFUL.id,
    "vm:ceremonial": MOOD_CEREMONIAL.id,
    "vm:humor": MOOD_HUMOR.id,
}


def is_veo_delivery_id(value: str | None) -> bool:
    return bool(value) and (value in DELIVERY_BY_ID or value in _CALLBACK_ALIASES)


def default_veo_delivery(*, photo: bool) -> VeoDelivery:
    return PHOTO_WARM_DEFAULT if photo else MOOD_WARM


def resolve_veo_delivery(value: str | None, *, photo: bool | None = None) -> VeoDelivery | None:
    key = (value or "").strip()
    if not key:
        return None
    if key in DELIVERY_BY_ID:
        profile = DELIVERY_BY_ID[key]
        if photo is True and profile.kind != "photo":
            return None
        if photo is False and profile.kind != "mood":
            return None
        return profile
    alias = _CALLBACK_ALIASES.get(key) or _CALLBACK_ALIASES.get(key.lower())
    if alias:
        return resolve_veo_delivery(alias, photo=photo)
    return None


def resolve_veo_delivery_from_text(text: str, *, photo: bool) -> VeoDelivery | None:
    raw = (text or "").strip()
    if not raw:
        return None
    choices = PHOTO_CHOICES if photo else MOOD_CHOICES
    if raw.isdigit():
        idx = int(raw) - 1
        if 0 <= idx < len(choices):
            return choices[idx]
    low = raw.lower()
    direct = resolve_veo_delivery(raw, photo=photo)
    if direct:
        return direct
    for item in choices:
        if item.label.lower() == low or item.id == raw:
            return item
        if any(word in low for word in item.keywords):
            return item
    return None


def voice_instruction_for_veo(
    *,
    character_voice_hint: str = "",
    delivery: VeoDelivery | None,
    photo: bool,
) -> str:
    """English fragment for the Veo speech prompt."""
    if photo:
        if delivery is None:
            delivery = PHOTO_WARM_DEFAULT
        timbre = delivery.voice_label_en or PHOTO_WARM_DEFAULT.voice_label_en
        return f"{timbre}, {delivery.mood_hint}"
    base = (character_voice_hint or "warm Russian voice").strip()
    mood = (delivery.mood_hint if delivery else MOOD_WARM.mood_hint).strip()
    return f"{base}, {mood}"
