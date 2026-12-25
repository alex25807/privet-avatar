from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from app.config import settings

CUSTOM_PHOTO_AVATAR_ID = "custom_photo"

# Stable HeyGen-era IDs — keep forever so existing orders and tests still resolve.
ALINA_AVATAR_ID = "Abigail_expressive_2024112501"
IGOR_AVATAR_ID = "Aditya_public_4"
MILA_AVATAR_ID = "Abigail_sitting_sofa_front"

DED_MOROZ_AVATAR_ID = "ded_moroz"
SNEGUROCHKA_AVATAR_ID = "snegurochka"
FESTIVE_CAT_AVATAR_ID = "festive_cat"
SOLEMN_HOST_AVATAR_ID = "solemn_host"
SPRING_MUSE_AVATAR_ID = "spring_muse"

NADIA_VOICE_ID = "aa28b796ef284c5a80497034afe9d93e"  # Nadia RU female
ANDREI_VOICE_ID = "c458964dc4264b70a867b2ebcf36b51e"  # Andrei RU male
DARIYA_VOICE_ID = "bc69c9589d6747028dc5ec4aec2b43c3"  # Dariya Professional RU female
DMITRY_VOICE_ID = "5f99970adadb42398bf1aeb963a3888b"  # Dmitry RU male


@dataclass(frozen=True)
class DemoAvatar:
    id: str
    name: str
    default_voice_id: str
    preview_file: str
    full_file: str
    preview_fallback_url: str
    full_fallback_url: str
    description: str = ""
    tags: tuple[str, ...] = ()
    category: str = "classic"  # seasonal | holiday | classic | custom
    emoji: str = "🎬"
    gradient: str = "linear-gradient(135deg, #18335f 0%, #2b89b6 55%, #9aeaff 100%)"
    featured: bool = False
    is_custom_photo: bool = False


@dataclass(frozen=True)
class DemoVoice:
    id: str
    name: str
    language: str
    gender: str


# Order: New Year headliners first, then year-round holidays, then classic trio, then custom photo.
# Classic IDs stay unchanged for backward compatibility.
DEMO_AVATARS: list[DemoAvatar] = [
    DemoAvatar(
        id=DED_MOROZ_AVATAR_ID,
        name="Дед Мороз",
        default_voice_id=ANDREI_VOICE_ID,
        preview_file="ded_moroz_preview.mp4",
        full_file="ded_moroz_full.mp4",
        preview_fallback_url="https://assets.mixkit.co/videos/23312/23312-360.mp4",
        full_fallback_url="https://assets.mixkit.co/videos/2164/2164-360.mp4",
        description="Главный новогодний персонаж: тёплый, величественный, с искренним поздравлением.",
        tags=("Новый год", "зима", "хит сезона"),
        category="seasonal",
        emoji="🎅",
        gradient="linear-gradient(135deg, #7a1d1d 0%, #c43c3c 45%, #f4d89a 100%)",
        featured=True,
    ),
    DemoAvatar(
        id=SNEGUROCHKA_AVATAR_ID,
        name="Снегурочка",
        default_voice_id=NADIA_VOICE_ID,
        preview_file="snegurochka_preview.mp4",
        full_file="snegurochka_full.mp4",
        preview_fallback_url="https://assets.mixkit.co/videos/2961/2961-360.mp4",
        full_fallback_url="https://assets.mixkit.co/videos/40655/40655-360.mp4",
        description="Нежная внучка Деда Мороза: снежная сказка, свет и душевные слова.",
        tags=("Новый год", "зима", "хит сезона"),
        category="seasonal",
        emoji="❄️",
        gradient="linear-gradient(135deg, #1a3a6b 0%, #4aa3d9 50%, #e8f6ff 100%)",
        featured=True,
    ),
    DemoAvatar(
        id=FESTIVE_CAT_AVATAR_ID,
        name="Праздничный кот",
        default_voice_id=DARIYA_VOICE_ID,
        preview_file="festive_cat_preview.mp4",
        full_file="festive_cat_full.mp4",
        preview_fallback_url="https://assets.mixkit.co/videos/2865/2865-360.mp4",
        full_fallback_url="https://assets.mixkit.co/videos/2961/2961-360.mp4",
        description="Харизматичный кот в новогоднем колпаке — уют, юмор и вау-эффект.",
        tags=("Новый год", "кот", "юмор"),
        category="seasonal",
        emoji="🐱",
        gradient="linear-gradient(135deg, #3a245f 0%, #8d3d2a 50%, #f0b87a 100%)",
        featured=True,
    ),
    DemoAvatar(
        id=SOLEMN_HOST_AVATAR_ID,
        name="Торжественный ведущий",
        default_voice_id=DMITRY_VOICE_ID,
        preview_file="solemn_host_preview.mp4",
        full_file="solemn_host_full.mp4",
        preview_fallback_url="https://assets.mixkit.co/videos/23312/23312-360.mp4",
        full_fallback_url="https://assets.mixkit.co/videos/2164/2164-360.mp4",
        description="Для 23 февраля, юбилеев и корпоративов: уверенно, тепло, по делу.",
        tags=("23 февраля", "юбилей", "корпоратив"),
        category="holiday",
        emoji="🎖️",
        gradient="linear-gradient(135deg, #1e2a4a 0%, #3d5a80 55%, #c9a86c 100%)",
        featured=False,
    ),
    DemoAvatar(
        id=SPRING_MUSE_AVATAR_ID,
        name="Весенняя муза",
        default_voice_id=NADIA_VOICE_ID,
        preview_file="spring_muse_preview.mp4",
        full_file="spring_muse_full.mp4",
        preview_fallback_url="https://assets.mixkit.co/videos/2961/2961-360.mp4",
        full_fallback_url="https://assets.mixkit.co/videos/40655/40655-360.mp4",
        description="Цветочная атмосфера для 8 марта, дней рождения и тёплых признаний.",
        tags=("8 марта", "день рождения", "весна"),
        category="holiday",
        emoji="🌸",
        gradient="linear-gradient(135deg, #6b2d52 0%, #d4789c 50%, #f7d6e8 100%)",
        featured=False,
    ),
    DemoAvatar(
        id=ALINA_AVATAR_ID,
        name="Алина, ведущая",
        default_voice_id=NADIA_VOICE_ID,
        preview_file="elena_preview.mp4",
        full_file="elena_full.mp4",
        preview_fallback_url="https://assets.mixkit.co/videos/2961/2961-360.mp4",
        full_fallback_url="https://assets.mixkit.co/videos/40655/40655-360.mp4",
        description="Тёплая ведущая: душевно, искренне, как от близкого человека.",
        tags=("классика", "дружелюбный"),
        category="classic",
        emoji="🎤",
        gradient="linear-gradient(135deg, #18335f 0%, #2b89b6 55%, #9aeaff 100%)",
    ),
    DemoAvatar(
        id=IGOR_AVATAR_ID,
        name="Игорь, бизнес-спикер",
        default_voice_id=ANDREI_VOICE_ID,
        preview_file="igor_preview.mp4",
        full_file="igor_full.mp4",
        preview_fallback_url="https://assets.mixkit.co/videos/23312/23312-360.mp4",
        full_fallback_url="https://assets.mixkit.co/videos/2164/2164-360.mp4",
        description="Сдержанный спикер для коллег, руководителей и деловых поводов.",
        tags=("классика", "деловой"),
        category="classic",
        emoji="💼",
        gradient="linear-gradient(135deg, #1e4b49 0%, #2a7d77 55%, #99f4e6 100%)",
    ),
    DemoAvatar(
        id=MILA_AVATAR_ID,
        name="Мила, креативный персонаж",
        default_voice_id=DARIYA_VOICE_ID,
        preview_file="mila_preview.mp4",
        full_file="mila_full.mp4",
        preview_fallback_url="https://assets.mixkit.co/videos/2865/2865-360.mp4",
        full_fallback_url="https://assets.mixkit.co/videos/2961/2961-360.mp4",
        description="Лёгкая и яркая подача — для друзей, розыгрышей и тёплых шуток.",
        tags=("классика", "креативный"),
        category="classic",
        emoji="✨",
        gradient="linear-gradient(135deg, #3a245f 0%, #6e3da0 55%, #9a8cff 100%)",
    ),
    DemoAvatar(
        id=CUSTOM_PHOTO_AVATAR_ID,
        name="Своё фото",
        default_voice_id=NADIA_VOICE_ID,
        preview_file="custom_photo_preview.mp4",
        full_file="custom_photo_full.mp4",
        preview_fallback_url="https://assets.mixkit.co/videos/2961/2961-360.mp4",
        full_fallback_url="https://assets.mixkit.co/videos/40655/40655-360.mp4",
        description="Оживим ваше фото: человек на снимке произнесёт поздравление вслух.",
        tags=("своё фото", "оживить"),
        category="custom",
        emoji="📷",
        gradient="linear-gradient(135deg, #2b2346 0%, #4a3d1c 50%, #f4d89a 100%)",
        featured=True,
        is_custom_photo=True,
    ),
]

# Real Russian HeyGen voice IDs verified for this account.
DEMO_VOICES: list[DemoVoice] = [
    DemoVoice(id=NADIA_VOICE_ID, name="Надя", language="ru", gender="female"),
    DemoVoice(id=ANDREI_VOICE_ID, name="Андрей", language="ru", gender="male"),
    DemoVoice(id=DARIYA_VOICE_ID, name="Дарья (проф.)", language="ru", gender="female"),
    DemoVoice(id=DMITRY_VOICE_ID, name="Дмитрий", language="ru", gender="male"),
    DemoVoice(id="81bb7c1a521442f6b812b2294a29acc1", name="Дмитрий (проф.)", language="ru", gender="male"),
    DemoVoice(id="ba1544b5eae84eae9cb92598f078b6b0", name="Олег", language="ru", gender="male"),
    DemoVoice(id="70856236390f4d0392d00187143d3900", name="Лариса", language="ru", gender="female"),
    DemoVoice(id="37832e32d4f7475ab7a1cb0db8e5dd66-ad05735a-7dc5-446d-bdcc-91b8c96c3b70", name="Аня", language="ru", gender="female"),
]


def is_custom_photo_avatar(avatar_id: str | None) -> bool:
    key = (avatar_id or "").strip().lower()
    if not key:
        return False
    if key == CUSTOM_PHOTO_AVATAR_ID:
        return True
    avatar = pick_demo_avatar_strict(avatar_id or "")
    return bool(avatar and avatar.is_custom_photo)


def character_avatars() -> list[DemoAvatar]:
    """Catalog entries that have a generated look (not the custom-photo slot)."""
    return [avatar for avatar in DEMO_AVATARS if not avatar.is_custom_photo]


def pick_demo_avatar(avatar_id: str | None) -> DemoAvatar:
    if avatar_id:
        for avatar in DEMO_AVATARS:
            if avatar.id == avatar_id:
                if avatar.is_custom_photo:
                    return character_avatars()[0]
                return avatar
    return character_avatars()[0]


def pick_demo_avatar_strict(avatar_id: str) -> DemoAvatar | None:
    for avatar in DEMO_AVATARS:
        if avatar.id == avatar_id:
            return avatar
    return None


def demo_media_url(filename: str) -> str:
    return f"{settings.app_base_url.rstrip('/')}/static/demo/{quote(filename)}"


def demo_media_exists(filename: str) -> bool:
    path = Path("static") / "demo" / filename
    return path.exists() and path.stat().st_size > 256_000


def demo_source_url(avatar_id: str, kind: str) -> str | None:
    # Try exact match first; fall back to first demo avatar so legacy IDs still work.
    avatar = pick_demo_avatar_strict(avatar_id) or DEMO_AVATARS[0]
    if avatar.is_custom_photo:
        avatar = character_avatars()[0]
    if kind == "preview":
        return avatar.preview_fallback_url
    if kind == "full":
        return avatar.full_fallback_url
    return None


def demo_proxy_url(avatar_id: str, kind: str) -> str:
    return f"{settings.app_base_url.rstrip('/')}/api/demo-media/{quote(avatar_id)}/{quote(kind)}"
