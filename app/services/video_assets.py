import logging
import time
from dataclasses import dataclass
from threading import Lock

import httpx

from app.config import settings
from app.services.demo_catalog import DEMO_AVATARS, DEMO_VOICES

logger = logging.getLogger(__name__)

# Simple TTL cache so the wizard doesn't wait on HeyGen API every step.
_CACHE_TTL_SECONDS = 600


@dataclass
class AvatarAsset:
    id: str
    name: str
    default_voice_id: str | None = None
    description: str | None = None
    tags: list[str] | None = None
    category: str | None = None
    emoji: str | None = None
    gradient: str | None = None
    featured: bool = False
    is_custom_photo: bool = False


@dataclass
class VoiceAsset:
    id: str
    name: str
    language: str | None = None
    gender: str | None = None


def _first_list(data: dict, keys: list[str]) -> list[dict]:
    for key in keys:
        value = data.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    inner = data.get("data")
    if isinstance(inner, dict):
        for key in keys:
            value = inner.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
    return []


def _pick(item: dict, keys: list[str], default: str = "") -> str:
    for key in keys:
        value = item.get(key)
        if value is not None:
            return str(value)
    return default


class VideoAssetsService:
    def __init__(self) -> None:
        self._cache: tuple[list[AvatarAsset], list[VoiceAsset]] | None = None
        self._cache_ts: float = 0.0
        self._lock = Lock()

    def invalidate_cache(self) -> None:
        """Force the next list_assets() call to re-fetch from HeyGen."""
        with self._lock:
            self._cache = None
            self._cache_ts = 0.0

    def list_assets(self) -> tuple[list[AvatarAsset], list[VoiceAsset]]:
        if settings.video_provider == "demo":
            avatars, voices = self._demo_assets()
            return self._apply_free_tier_limits(avatars, voices)
        if settings.video_provider == "proxyapi":
            # Full catalog so Veo visual mapping stays consistent with the wizard.
            return self._demo_assets()
        if settings.video_provider == "heygen" and settings.video_api_key:
            with self._lock:
                if self._cache and (time.time() - self._cache_ts) < _CACHE_TTL_SECONDS:
                    return self._apply_free_tier_limits(*self._cache)
            # Avatars are always from curated catalog — HeyGen /v2/avatars takes 30+ s.
            # Only fetch voices from HeyGen API (fast, ~3 s).
            base_avatars, base_voices = self._demo_assets()
            voices = base_voices
            try:
                api_voices = self._list_heygen_voices_only()
                if api_voices:
                    voices = api_voices
            except Exception:
                logger.exception("heygen_voices_fetch_failed")
            result = (base_avatars, voices)
            with self._lock:
                self._cache = result
                self._cache_ts = time.time()
            return self._apply_free_tier_limits(*result)
        avatars, voices = self._mock_assets()
        return self._apply_free_tier_limits(avatars, voices)

    def _demo_assets(self) -> tuple[list[AvatarAsset], list[VoiceAsset]]:
        avatars = [
            AvatarAsset(
                id=item.id,
                name=item.name,
                default_voice_id=item.default_voice_id,
                description=item.description,
                tags=list(item.tags),
                category=item.category,
                emoji=item.emoji,
                gradient=item.gradient,
                featured=item.featured,
                is_custom_photo=item.is_custom_photo,
            )
            for item in DEMO_AVATARS
        ]
        voices = [VoiceAsset(id=item.id, name=item.name, language=item.language, gender=item.gender) for item in DEMO_VOICES]
        return avatars, voices

    def _list_heygen_voices_only(self) -> list[VoiceAsset]:
        """Fetch only Russian voices from HeyGen (fast, ~3s). Skip the slow avatar endpoint."""
        from app.services.demo_catalog import DEMO_VOICES  # noqa: PLC0415
        # Build a lookup: HeyGen voice_id → curated Russian name from our catalog.
        _ru_name_map = {v.id: v.name for v in DEMO_VOICES}

        voice_endpoints = ["/v2/voices", "/v1/voice.list"]
        headers = {"x-api-key": settings.video_api_key, "Accept": "application/json"}
        with httpx.Client(timeout=httpx.Timeout(connect=8.0, read=15.0, write=8.0, pool=8.0)) as client:
            for endpoint in voice_endpoints:
                try:
                    response = client.get(f"{settings.video_api_base.rstrip('/')}{endpoint}", headers=headers)
                    if response.status_code < 400:
                        voices_data = response.json()
                        voices_raw = _first_list(voices_data, ["voices", "voice_list", "items"])
                        all_voices = [
                            VoiceAsset(
                                id=_pick(item, ["voice_id", "id"]),
                                # Use our curated Russian name if available, else fallback to API name.
                                name=_ru_name_map.get(
                                    _pick(item, ["voice_id", "id"]) or "",
                                    _pick(item, ["display_name", "name"], "Голос"),
                                ),
                                language=_pick(item, ["language"]),
                                gender=_pick(item, ["gender"]),
                            )
                            for item in voices_raw
                            if _pick(item, ["voice_id", "id"])
                        ]
                        ru_voices = [v for v in all_voices if v.language and v.language.lower() in ("ru", "russian")]
                        logger.info(
                            "heygen_voices_fetched",
                            extra={"voices_ru": len(ru_voices), "voices_total": len(all_voices)},
                        )
                        return ru_voices if ru_voices else all_voices[:10]
                except httpx.HTTPError:
                    continue
        return []

    def _list_heygen_assets(self) -> tuple[list[AvatarAsset], list[VoiceAsset]]:
        avatar_endpoints = ["/v2/avatars", "/v1/avatar.list"]
        voice_endpoints = ["/v2/voices", "/v1/voice.list"]
        headers = {"x-api-key": settings.video_api_key, "Accept": "application/json"}

        # Increased timeout so real assets are returned instead of falling back to mock.
        with httpx.Client(timeout=httpx.Timeout(connect=10.0, read=20.0, write=10.0, pool=10.0)) as client:
            avatars_data: dict = {}
            voices_data: dict = {}
            for endpoint in avatar_endpoints:
                try:
                    response = client.get(f"{settings.video_api_base.rstrip('/')}{endpoint}", headers=headers)
                    if response.status_code < 400:
                        avatars_data = response.json()
                        break
                except httpx.HTTPError:
                    continue
            for endpoint in voice_endpoints:
                try:
                    response = client.get(f"{settings.video_api_base.rstrip('/')}{endpoint}", headers=headers)
                    if response.status_code < 400:
                        voices_data = response.json()
                        break
                except httpx.HTTPError:
                    continue

        avatars_raw = _first_list(avatars_data, ["avatars", "avatar_list", "items"])
        voices_raw = _first_list(voices_data, ["voices", "voice_list", "items"])

        avatars = [
            AvatarAsset(
                id=_pick(item, ["avatar_id", "id"]),
                name=_pick(item, ["avatar_name", "name"], "Avatar"),
                default_voice_id=_pick(item, ["default_voice_id"], ""),
            )
            for item in avatars_raw
            if _pick(item, ["avatar_id", "id"])
        ]

        voices_all = [
            VoiceAsset(
                id=_pick(item, ["voice_id", "id"]),
                name=_pick(item, ["name", "voice_name"], "Voice"),
                language=_pick(item, ["language", "locale"], ""),
                gender=_pick(item, ["gender"], ""),
            )
            for item in voices_raw
            if _pick(item, ["voice_id", "id"])
        ]

        # Prioritise Russian voices so TTS sounds native for Russian greetings.
        ru_voices = [v for v in voices_all if v.language.lower().startswith("ru")]
        other_voices = [v for v in voices_all if not v.language.lower().startswith("ru")]
        voices = ru_voices + other_voices if ru_voices else voices_all

        logger.info(
            "heygen_assets_fetched",
            extra={"avatars": len(avatars), "voices_ru": len(ru_voices), "voices_total": len(voices_all)},
        )
        return avatars, voices

    def _mock_assets(self) -> tuple[list[AvatarAsset], list[VoiceAsset]]:
        avatars = [
            AvatarAsset(id="avatar_casual_host", name="Серьезный ведущий", default_voice_id="voice_ru_m_1"),
            AvatarAsset(id="avatar_fun_cartoon", name="Мульт персонаж", default_voice_id="voice_ru_f_1"),
            AvatarAsset(id="avatar_soft_friendly", name="Милый персонаж", default_voice_id="voice_ru_f_2"),
        ]
        voices = [
            VoiceAsset(id="voice_ru_m_1", name="Илья", language="ru", gender="male"),
            VoiceAsset(id="voice_ru_f_1", name="Анна", language="ru", gender="female"),
            VoiceAsset(id="voice_ru_f_2", name="Мария", language="ru", gender="female"),
        ]
        return avatars, voices

    def _apply_free_tier_limits(
        self, avatars: list[AvatarAsset], voices: list[VoiceAsset]
    ) -> tuple[list[AvatarAsset], list[VoiceAsset]]:
        # Curated seasonal catalog is the product; do not hide New Year headliners.
        if settings.video_provider in {"demo", "proxyapi", "mock"}:
            return avatars, voices
        if not settings.heygen_free_tier_mode:
            return avatars, voices
        return (
            avatars[: max(settings.free_tier_avatar_limit, 1)],
            voices[: max(settings.free_tier_voice_limit, 1)],
        )


video_assets_service = VideoAssetsService()
