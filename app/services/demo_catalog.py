from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from app.config import settings

@dataclass(frozen=True)
class DemoAvatar:
    id: str
    name: str
    default_voice_id: str
    preview_file: str
    full_file: str
    preview_fallback_url: str
    full_fallback_url: str


@dataclass(frozen=True)
class DemoVoice:
    id: str
    name: str
    language: str
    gender: str


# Real HeyGen avatar IDs (public system avatars, available on all accounts).
# Avatar IDs verified to exist; voice IDs are real Russian voices from this account's HeyGen.
DEMO_AVATARS: list[DemoAvatar] = [
    DemoAvatar(
        id="Abigail_expressive_2024112501",
        name="Алина, ведущая",
        default_voice_id="aa28b796ef284c5a80497034afe9d93e",  # Nadia RU female
        preview_file="elena_preview.mp4",
        full_file="elena_full.mp4",
        preview_fallback_url="https://assets.mixkit.co/videos/2961/2961-360.mp4",
        full_fallback_url="https://assets.mixkit.co/videos/40655/40655-360.mp4",
    ),
    DemoAvatar(
        id="Aditya_public_4",
        name="Игорь, бизнес-спикер",
        default_voice_id="c458964dc4264b70a867b2ebcf36b51e",  # Andrei RU male
        preview_file="igor_preview.mp4",
        full_file="igor_full.mp4",
        preview_fallback_url="https://assets.mixkit.co/videos/23312/23312-360.mp4",
        full_fallback_url="https://assets.mixkit.co/videos/2164/2164-360.mp4",
    ),
    DemoAvatar(
        id="Abigail_sitting_sofa_front",
        name="Мила, креативный персонаж",
        default_voice_id="bc69c9589d6747028dc5ec4aec2b43c3",  # Dariya Professional RU female
        preview_file="mila_preview.mp4",
        full_file="mila_full.mp4",
        preview_fallback_url="https://assets.mixkit.co/videos/2865/2865-360.mp4",
        full_fallback_url="https://assets.mixkit.co/videos/2961/2961-360.mp4",
    ),
]

# Real Russian HeyGen voice IDs verified for this account.
DEMO_VOICES: list[DemoVoice] = [
    DemoVoice(id="aa28b796ef284c5a80497034afe9d93e", name="Надя", language="ru", gender="female"),
    DemoVoice(id="c458964dc4264b70a867b2ebcf36b51e", name="Андрей", language="ru", gender="male"),
    DemoVoice(id="bc69c9589d6747028dc5ec4aec2b43c3", name="Дарья (проф.)", language="ru", gender="female"),
    DemoVoice(id="5f99970adadb42398bf1aeb963a3888b", name="Дмитрий", language="ru", gender="male"),
    DemoVoice(id="81bb7c1a521442f6b812b2294a29acc1", name="Дмитрий (проф.)", language="ru", gender="male"),
    DemoVoice(id="ba1544b5eae84eae9cb92598f078b6b0", name="Олег", language="ru", gender="male"),
    DemoVoice(id="70856236390f4d0392d00187143d3900", name="Лариса", language="ru", gender="female"),
    DemoVoice(id="37832e32d4f7475ab7a1cb0db8e5dd66-ad05735a-7dc5-446d-bdcc-91b8c96c3b70", name="Аня", language="ru", gender="female"),
]


def pick_demo_avatar(avatar_id: str | None) -> DemoAvatar:
    if avatar_id:
        for avatar in DEMO_AVATARS:
            if avatar.id == avatar_id:
                return avatar
    return DEMO_AVATARS[0]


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
    if kind == "preview":
        return avatar.preview_fallback_url
    if kind == "full":
        return avatar.full_fallback_url
    return None


def demo_proxy_url(avatar_id: str, kind: str) -> str:
    return f"{settings.app_base_url.rstrip('/')}/api/demo-media/{quote(avatar_id)}/{quote(kind)}"
