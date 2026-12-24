from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "privet-avatar-backend"
    app_env: str = "dev"
    app_host: str = "0.0.0.0"
    app_port: int = 8000

    database_url: str = "postgresql+psycopg2://postgres:postgres@db:5432/privet_avatar"

    telegram_bot_token: str = "replace_me"
    telegram_provider_token: str = "replace_me"
    telegram_webhook_secret: str = "replace_me"
    telegram_webhook_path: str = "/telegram/webhook"
    telegram_api_base: str = "https://api.telegram.org"
    telegram_stub_mode: bool = False
    app_base_url: str = "http://localhost:8000"

    preview_duration_seconds: int = 7
    full_duration_seconds: int = 35

    generation_retry_attempts: int = 2
    generation_retry_delay_seconds: float = 0.1
    generation_fail_keyword: str = "__fail__"
    web_payment_auto_confirm: bool = True

    ai_provider: str = "mock"  # mock | openai
    ai_api_key: str = ""
    ai_model: str = "gpt-4o"  # gpt-4o for production quality; gpt-4o-mini for budget
    ai_api_base: str = "https://api.openai.com/v1"

    video_provider: str = "mock"  # mock | heygen
    video_api_key: str = ""
    video_api_base: str = "https://api.heygen.com"
    video_avatar_id: str = ""
    video_voice_id: str = ""
    video_create_path: str = "/v2/video/generate"
    video_status_path: str = "/v1/video_status.get?video_id={video_id}"
    video_poll_interval_seconds: float = 2.0
    video_poll_timeout_seconds: int = 120

    heygen_free_tier_mode: bool = True
    preview_video_enabled: bool = True
    max_preview_renders_per_order: int = 1
    free_tier_avatar_limit: int = 2
    free_tier_voice_limit: int = 3

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = Settings()
