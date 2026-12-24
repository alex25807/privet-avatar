import os
import re
from typing import Tuple


def load_env_file(path: str) -> dict[str, str]:
    result: dict[str, str] = {}
    if not os.path.exists(path):
        return result
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            result[key.strip()] = value.strip().strip('"').strip("'")
    return result


def get_env(name: str, env_file: dict[str, str]) -> str:
    return os.getenv(name) or env_file.get(name, "")


def looks_placeholder(value: str) -> bool:
    lowered = value.lower()
    return (
        value == ""
        or value == "replace_me"
        or value.startswith("YOUR_")
        or lowered in {"changeme", "your_token_here"}
    )


def is_public_https_url(value: str) -> bool:
    return value.startswith("https://") and "localhost" not in value and "127.0.0.1" not in value


def check() -> Tuple[list[str], list[str], list[str]]:
    env_file = load_env_file(".env")
    errors: list[str] = []
    warnings: list[str] = []
    ok: list[str] = []

    required_common = ["DATABASE_URL", "APP_BASE_URL", "TELEGRAM_WEBHOOK_SECRET"]
    required_tg = ["TELEGRAM_BOT_TOKEN", "TELEGRAM_PROVIDER_TOKEN"]

    for key in required_common + required_tg:
        value = get_env(key, env_file)
        if looks_placeholder(value):
            errors.append(f"{key}: missing or placeholder")
        else:
            ok.append(f"{key}: set")

    app_base_url = get_env("APP_BASE_URL", env_file)
    if not is_public_https_url(app_base_url):
        warnings.append("APP_BASE_URL should be public HTTPS URL for Telegram webhook in production")
    else:
        ok.append("APP_BASE_URL: public HTTPS")

    ai_provider = get_env("AI_PROVIDER", env_file) or "mock"
    if ai_provider == "openai":
        ai_key = get_env("AI_API_KEY", env_file)
        if looks_placeholder(ai_key):
            errors.append("AI_API_KEY: required when AI_PROVIDER=openai")
        else:
            ok.append("AI_API_KEY: set for openai")
    else:
        warnings.append("AI_PROVIDER=mock, text generation uses fallback template")

    video_provider = get_env("VIDEO_PROVIDER", env_file) or "mock"
    if video_provider == "heygen":
        video_api_key = get_env("VIDEO_API_KEY", env_file)
        if looks_placeholder(video_api_key):
            errors.append("VIDEO_API_KEY: required when VIDEO_PROVIDER=heygen")
        else:
            ok.append("VIDEO_API_KEY: set for heygen")

        avatar_id = get_env("VIDEO_AVATAR_ID", env_file)
        voice_id = get_env("VIDEO_VOICE_ID", env_file)
        if looks_placeholder(avatar_id) or looks_placeholder(voice_id):
            warnings.append(
                "VIDEO_AVATAR_ID/VIDEO_VOICE_ID are empty placeholders. "
                "This is acceptable for web flow with user selection, "
                "but Telegram fallback generation may fail without defaults."
            )
        else:
            ok.append("VIDEO_AVATAR_ID: set for heygen")
            ok.append("VIDEO_VOICE_ID: set for heygen")
    elif video_provider == "proxyapi":
        proxy_key = get_env("PROXYAPI_API_KEY", env_file) or get_env("VIDEO_API_KEY", env_file)
        if looks_placeholder(proxy_key):
            errors.append("PROXYAPI_API_KEY or VIDEO_API_KEY: required when VIDEO_PROVIDER=proxyapi")
        else:
            ok.append("PROXYAPI_API_KEY: set for proxyapi")
        model = get_env("VIDEO_MODEL", env_file) or "google/veo-3.1-lite"
        ok.append(f"VIDEO_MODEL: {model}")
        preview_s = get_env("VIDEO_PREVIEW_DURATION_SECONDS", env_file) or "4"
        full_s = get_env("VIDEO_FULL_CLIP_DURATION_SECONDS", env_file) or "8"
        for label, raw in (("VIDEO_PREVIEW_DURATION_SECONDS", preview_s), ("VIDEO_FULL_CLIP_DURATION_SECONDS", full_s)):
            if raw not in {"4", "6", "8"}:
                errors.append(f"{label}: Veo accepts only 4, 6, or 8 seconds (got {raw})")
            else:
                ok.append(f"{label}: {raw}")
        clip_count = get_env("VIDEO_FULL_CLIP_COUNT", env_file) or "2"
        ok.append(f"VIDEO_FULL_CLIP_COUNT: {clip_count}")
    elif video_provider == "demo":
        warnings.append("VIDEO_PROVIDER=demo, rendering uses the explicit demo catalog")
    else:
        warnings.append("VIDEO_PROVIDER=mock, video rendering is mock")

    webhook_secret = get_env("TELEGRAM_WEBHOOK_SECRET", env_file)
    if webhook_secret and len(webhook_secret) < 12:
        warnings.append("TELEGRAM_WEBHOOK_SECRET is too short; use 24+ chars")
    elif webhook_secret and not looks_placeholder(webhook_secret):
        ok.append("TELEGRAM_WEBHOOK_SECRET: length looks acceptable")

    db_url = get_env("DATABASE_URL", env_file)
    if "postgresql" not in db_url:
        warnings.append("DATABASE_URL is not postgresql URL")
    else:
        ok.append("DATABASE_URL: postgresql")

    if re.search(r"sk-[A-Za-z0-9_\-]{20,}", "\n".join(env_file.values())):
        warnings.append("Detected API-like keys in .env; ensure file is not committed and rotate if exposed")

    return errors, warnings, ok


def main() -> int:
    errors, warnings, ok = check()

    print("Production readiness check")
    print("==========================")
    for item in ok:
        print(f"[OK] {item}")
    for item in warnings:
        print(f"[WARN] {item}")
    for item in errors:
        print(f"[ERROR] {item}")

    if errors:
        print("\nResult: NOT READY")
        return 2

    print("\nResult: READY WITH WARNINGS" if warnings else "\nResult: READY")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
