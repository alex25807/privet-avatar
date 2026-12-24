from dataclasses import dataclass

from app.config import settings

_TTS_VOICE_MAP = {
    "male": "onyx",
    "female": "nova",
    "unknown": "alloy",
}


@dataclass(frozen=True)
class TtsConfig:
    api_base: str
    api_key: str
    model: str
    voice: str


def resolve_tts_voice(gender: str | None = None, override: str | None = None) -> str:
    if override:
        return override
    if settings.tts_voice:
        return settings.tts_voice
    return _TTS_VOICE_MAP.get(gender or "unknown", "alloy")


def resolve_tts_config(gender: str | None = None) -> TtsConfig | None:
    api_key = settings.resolved_tts_api_key()
    api_base = settings.resolved_tts_api_base()
    if not api_key or not api_base:
        return None
    return TtsConfig(
        api_base=api_base.rstrip("/"),
        api_key=api_key,
        model=settings.tts_model,
        voice=resolve_tts_voice(gender),
    )
