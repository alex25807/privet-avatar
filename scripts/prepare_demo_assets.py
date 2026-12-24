from pathlib import Path

import httpx


TARGET_DIR = Path("static/demo")
ASSETS: dict[str, list[str]] = {
    "elena_preview.mp4": ["https://assets.mixkit.co/videos/2961/2961-360.mp4"],
    "elena_full.mp4": ["https://assets.mixkit.co/videos/40655/40655-360.mp4"],
    "igor_preview.mp4": ["https://assets.mixkit.co/videos/23312/23312-360.mp4"],
    "igor_full.mp4": ["https://assets.mixkit.co/videos/2164/2164-360.mp4"],
    "mila_preview.mp4": ["https://assets.mixkit.co/videos/2865/2865-360.mp4"],
    "mila_full.mp4": ["https://assets.mixkit.co/videos/2961/2961-360.mp4"],
}


def download_if_needed(filename: str, urls: list[str]) -> bool:
    target = TARGET_DIR / filename
    if target.exists() and target.stat().st_size > 256_000:
        return True

    for url in urls:
        try:
            with httpx.stream("GET", url, timeout=20.0) as response:
                response.raise_for_status()
                with target.open("wb") as output:
                    for chunk in response.iter_bytes():
                        output.write(chunk)
            if target.exists() and target.stat().st_size > 256_000:
                return True
        except Exception:
            if target.exists():
                target.unlink(missing_ok=True)
            continue
    return False


def main() -> None:
    TARGET_DIR.mkdir(parents=True, exist_ok=True)
    ready = 0
    for filename, urls in ASSETS.items():
        if download_if_needed(filename, urls):
            ready += 1
    print(f"demo assets ready: {ready}/{len(ASSETS)}")


if __name__ == "__main__":
    main()
