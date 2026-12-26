import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db import Base, SessionLocal, get_db
from app.main import app
from app.models import GenerationJob, User, UserStateModel, VideoOrder  # noqa: F401


SQLALCHEMY_DATABASE_URL = "sqlite:///./test.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(autouse=True)
def reset_db(tmp_path):
    SessionLocal.configure(bind=engine)
    settings.telegram_webhook_secret = "replace_me"
    settings.telegram_bot_token = "replace_me"
    settings.telegram_stub_mode = False
    settings.video_provider = "mock"
    settings.ai_provider = "mock"
    settings.ai_api_key = ""
    settings.ai_api_base = "https://api.openai.com/v1"
    settings.tts_api_key = ""
    settings.tts_api_base = ""
    settings.tts_model = "tts-1"
    settings.tts_voice = ""
    settings.web_payment_auto_confirm = True
    settings.video_api_key = ""
    settings.proxyapi_api_key = ""
    settings.proxyapi_api_base = "https://api.proxyapi.ru"
    settings.video_model = "google/veo-3.1-lite"
    settings.video_output_duration_seconds = 8
    settings.video_preview_duration_seconds = 4
    settings.video_full_clip_duration_seconds = 8
    settings.video_full_clip_count = 1
    settings.video_output_resolution = "720p"
    settings.video_generate_audio = True
    settings.order_price_minor_units = 49000
    settings.free_video_previews_per_user = 1
    settings.video_storage_dir = str(tmp_path / "videos")
    settings.generation_fail_keyword = "__fail__"
    settings.generation_retry_attempts = 2
    settings.generation_retry_delay_seconds = 0.1
    settings.generation_rate_limit_retry_seconds = 0.05
    settings.video_poll_interval_seconds = 0.01
    settings.video_poll_timeout_seconds = 2
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client():
    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def db_session():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
