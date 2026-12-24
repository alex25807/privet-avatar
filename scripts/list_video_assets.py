import os
import sys
from typing import Any

import httpx


def _read_env_file(path: str) -> dict[str, str]:
    values: dict[str, str] = {}
    if not os.path.exists(path):
        return values
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def _env(name: str, fallback: str = "") -> str:
    if os.getenv(name):
        return str(os.getenv(name))
    dot_env = _read_env_file(".env")
    if name in dot_env:
        return dot_env[name]
    return fallback


def _first_list(data: Any, keys: list[str]) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if not isinstance(data, dict):
        return []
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


def _pick(item: dict[str, Any], keys: list[str], default: str = "") -> str:
    for key in keys:
        value = item.get(key)
        if value is not None:
            return str(value)
    return default


def _print_table(title: str, rows: list[tuple[str, str, str]]) -> None:
    print(f"\n{title}")
    print("-" * len(title))
    if not rows:
        print("No items found.")
        return
    print(f"{'ID':<40} {'NAME':<28} {'META'}")
    for rid, name, meta in rows:
        print(f"{rid:<40} {name[:28]:<28} {meta}")


def _fetch_json(client: httpx.Client, base_url: str, endpoint: str, api_key: str) -> Any:
    url = f"{base_url.rstrip('/')}{endpoint}"
    response = client.get(url, headers={"x-api-key": api_key, "Accept": "application/json"})
    response.raise_for_status()
    return response.json()


def main() -> int:
    api_key = _env("VIDEO_API_KEY")
    base_url = _env("VIDEO_API_BASE", "https://api.heygen.com")

    if not api_key:
        print("VIDEO_API_KEY is empty. Set it in .env or environment.")
        return 1

    avatar_endpoints = ["/v2/avatars", "/v1/avatar.list"]
    voice_endpoints = ["/v2/voices", "/v1/voice.list"]

    avatars_data: Any = None
    voices_data: Any = None

    with httpx.Client(timeout=20.0) as client:
        avatar_errors: list[str] = []
        for ep in avatar_endpoints:
            try:
                avatars_data = _fetch_json(client, base_url, ep, api_key)
                break
            except Exception as exc:
                avatar_errors.append(f"{ep}: {exc}")

        voice_errors: list[str] = []
        for ep in voice_endpoints:
            try:
                voices_data = _fetch_json(client, base_url, ep, api_key)
                break
            except Exception as exc:
                voice_errors.append(f"{ep}: {exc}")

    avatars = _first_list(avatars_data, ["avatars", "avatar_list", "items"])
    voices = _first_list(voices_data, ["voices", "voice_list", "items"])

    avatar_rows: list[tuple[str, str, str]] = []
    for avatar in avatars:
        avatar_id = _pick(avatar, ["avatar_id", "id"])
        name = _pick(avatar, ["avatar_name", "name"], "unknown")
        meta = f"default_voice={_pick(avatar, ['default_voice_id'], '-')}"
        if avatar_id:
            avatar_rows.append((avatar_id, name, meta))

    voice_rows: list[tuple[str, str, str]] = []
    for voice in voices:
        voice_id = _pick(voice, ["voice_id", "id"])
        name = _pick(voice, ["name", "voice_name"], "unknown")
        lang = _pick(voice, ["language", "locale"], "-")
        gender = _pick(voice, ["gender"], "-")
        meta = f"lang={lang}; gender={gender}"
        if voice_id:
            voice_rows.append((voice_id, name, meta))

    _print_table("Available Avatars", avatar_rows)
    _print_table("Available Voices", voice_rows)

    if not avatar_rows:
        print("\nAvatar endpoints failed or returned empty data:")
        for err in avatar_errors:
            print(f"- {err}")
    if not voice_rows:
        print("\nVoice endpoints failed or returned empty data:")
        for err in voice_errors:
            print(f"- {err}")

    if avatar_rows and voice_rows:
        print("\nUse values in .env:")
        print(f"VIDEO_AVATAR_ID={avatar_rows[0][0]}")
        print(f"VIDEO_VOICE_ID={voice_rows[0][0]}")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
