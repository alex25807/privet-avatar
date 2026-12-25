# ПриветАватар (MVP)

Платформа для персональных AI-видеопоздравлений:
- Telegram webhook-бот;
- веб-воронка (лендинг + wizard);
- генерация текста (LLM) + видео через ProxyAPI (`google/veo-3.1-lite`) или HeyGen;
- оплата через Telegram Payments.

## Текущий функционал

- **Webhook-бот**: `POST /telegram/webhook`.
- **Public API для веба**:
  - `GET /api/video-assets`
  - `POST /api/orders`
  - `PATCH /api/orders/{order_id}`
  - `POST /api/orders/{order_id}/photo` (JPEG/PNG/WebP → нормализованный JPEG)
  - `GET /api/orders/{order_id}/photo`
  - `POST /api/orders/{order_id}/preview`
  - `GET /api/orders/{order_id}/status`
  - `POST /api/orders/{order_id}/payment`
  - `GET /api/orders/{order_id}/payment/status`
  - `POST /api/orders/{order_id}/full`
- **Internal API**: `internal_api.http`.
- **Выбор аватара/голоса клиентом** в UI (карточки на шаге `avatar`).
- **State machine** с хранением заказов и состояния пользователя в PostgreSQL.
- **Платежи**: invoice + обработка `successful_payment` + idempotency.
- **Метрики**: `/metrics`.
- **Логи**: JSON + `correlation_id`.
- **VideoProvider**: `mock` / `demo` / `heygen` / `proxyapi` переключаются через `VIDEO_PROVIDER` без правок бота, wizard и платежей.
- **Generation jobs** хранятся в PostgreSQL/SQLite; скачанные ролики — в `VIDEO_STORAGE_DIR` (локально `data/videos`, в Docker/VDSina `/data/videos`).
- **Честный fail**: при ошибке превью/полного рендера заказ не помечается выполненным и не подменяется демо-роликом или превью.
- **Veo / ProxyAPI**: 4-секундное превью и полное видео 16 с (два клипа по 8 с, склейка `ffmpeg`). Длительность клипа только `4`, `6` или `8`. Клип 2 получает последний кадр клипа 1 через `frame_images`.
- **Сезонный каталог**: Дед Мороз, Снегурочка, праздничный кот, торжественный ведущий, весенняя муза + классика Алина/Игорь/Мила (старые ID сохранены) + «Своё фото».

## Видео-провайдеры

| `VIDEO_PROVIDER` | Поведение |
| --- | --- |
| `mock` | Локальная/тестовая заглушка (sample clips). |
| `demo` | Явный демо-каталог (local/static или proxy). |
| `heygen` | Текущий talking-avatar flow HeyGen. |
| `proxyapi` | `POST /v1/videos`, poll `GET /v1/videos/{id}`, download `unsigned_urls[0]` (Bearer). Прод-модель: `google/veo-3.1-lite`. Превью 4 с, полное видео 2×8 с. |

Превью TTS: `TTS_API_BASE` / `TTS_API_KEY` / `TTS_MODEL` / `TTS_VOICE` (пустое значение наследует `AI_*`). Цена заказа: `ORDER_PRICE_MINOR_UNITS` (по умолчанию 49000 копеек).

## Free-tier режим HeyGen (для MVP-тестов)

В код внедрены настройки для экономии минут на бесплатном тарифе:
- лимит превью на заказ (`MAX_PREVIEW_RENDERS_PER_ORDER`, по умолчанию 1);
- возможность отключить видео-превью и отдавать текст (`PREVIEW_VIDEO_ENABLED=false`);
- ограничение количества вариантов аватаров/голосов в UI (`FREE_TIER_AVATAR_LIMIT`, `FREE_TIER_VOICE_LIMIT`);
- флаг режима тестов `HEYGEN_FREE_TIER_MODE=true`.

Рекомендованные значения для MVP:
- `FULL_DURATION_SECONDS=20`
- `MAX_PREVIEW_RENDERS_PER_ORDER=1`
- `FREE_TIER_AVATAR_LIMIT=2`
- `FREE_TIER_VOICE_LIMIT=3`

## Быстрый старт (Docker)

1. Создай `.env`:

```bash
cp .env.example .env
```

2. Заполни минимум:
- `APP_BASE_URL` (публичный `https://...` для webhook);
- `TELEGRAM_BOT_TOKEN`;
- `TELEGRAM_PROVIDER_TOKEN`;
- `TELEGRAM_WEBHOOK_SECRET`.

Для локального режима "только веб" без Telegram:
- `TELEGRAM_STUB_MODE=true`
- можно оставить `TELEGRAM_*` как `replace_me`

3. Для реального текста:
- `AI_PROVIDER=openai`
- `AI_API_KEY=...`

4. Для реального видео (production):
- `VIDEO_PROVIDER=proxyapi`
- `PROXYAPI_API_KEY=...`
- `VIDEO_MODEL=google/veo-3.1-lite`
- `VIDEO_PREVIEW_DURATION_SECONDS=4`
- `VIDEO_FULL_CLIP_DURATION_SECONDS=8`
- `VIDEO_FULL_CLIP_COUNT=2`

5. Проверка `.env`:

```bash
python scripts/check_prod_readiness.py
```

6. Запуск:

```bash
docker compose up --build -d
```

Для локального запуска backend + frontend одной командой в одном терминале:

```bash
docker compose up --build
```

После старта:
- backend: `http://localhost:8000/health`
- frontend (nginx, production build): `http://localhost/`
- API через nginx: `http://localhost/api/...`

## Деплой на VDSina (Ubuntu VPS, Docker Compose)

1. На сервере: Ubuntu, открыты порты `80` и `8000` (или свой reverse-proxy с TLS на `80/443`).
2. Установи Docker Engine и Docker Compose plugin.
3. Склонируй репозиторий и создай `.env`:

```bash
git clone <repo> privet-avatar && cd privet-avatar
cp .env.example .env
```

4. Заполни секреты (файл `.env` не коммитить):
- `APP_BASE_URL` — публичный `https://...` (домен на этот VPS);
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_PROVIDER_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`;
- `AI_API_KEY` и `AI_API_BASE=https://api.proxyapi.ru/openai/v1`;
- `PROXYAPI_API_KEY`;
- `VIDEO_PROVIDER=proxyapi`, `VIDEO_MODEL=google/veo-3.1-lite`;
- `VIDEO_PREVIEW_DURATION_SECONDS=4`, `VIDEO_FULL_CLIP_DURATION_SECONDS=8`, `VIDEO_FULL_CLIP_COUNT=2`;
- `VIDEO_POLL_TIMEOUT_SECONDS=300`;
- `VIDEO_STORAGE_DIR=/data/videos` (compose монтирует named volume).

5. Сборка и запуск:

```bash
docker compose up --build -d
docker compose ps
curl -fsS http://127.0.0.1:8000/health
```

Compose сам делает `alembic upgrade head` при старте backend, кладёт PostgreSQL в volume `postgres_data`, ролики — в `generated_videos` → `/data/videos`, фронт отдаёт production-сборку через nginx (не `vite dev`).

6. Webhook Telegram:

```bash
curl -X POST "https://api.telegram.org/bot<TOKEN>/setWebhook" \
  -H "Content-Type: application/json" \
  -d '{"url":"https://<DOMAIN>/telegram/webhook","secret_token":"<TELEGRAM_WEBHOOK_SECRET>"}'
```

7. Проверка: `GET /health`, лендинг на `http://<IP>/`, один тестовый заказ (превью 4 с, после оплаты полное видео 16 с). При сбое полного рендера заказ остаётся `full_failed` и его можно повторить без повторной оплаты.

## Railway deployment (проверенный путь)

1. Создай проект в Railway и подключи репозиторий.
2. Добавь PostgreSQL plugin в этом же проекте.
3. В Variables задай env из `.env.example`:
   - обязательно: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_PROVIDER_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `APP_BASE_URL`;
   - для прод-ИИ: `AI_PROVIDER=openai`, `AI_API_KEY`;
   - для HeyGen: `VIDEO_PROVIDER=heygen`, `VIDEO_API_KEY`;
   - для free-tier MVP: `FULL_DURATION_SECONDS=20`, `MAX_PREVIEW_RENDERS_PER_ORDER=1`, при экономии минут `PREVIEW_VIDEO_ENABLED=false`.
4. В `APP_BASE_URL` укажи публичный Railway URL (`https://...up.railway.app`) или свой домен.
5. В Start Command сервиса backend:

```bash
alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

6. После первого деплоя выполни `setWebhook` на:
   - `https://<your-railway-domain>/telegram/webhook`
7. Проверь:
   - `GET /health`
   - `getWebhookInfo`
   - один тестовый платежный сценарий.

### Railway Variables (copy-paste)

```env
APP_NAME=privet-avatar-backend
APP_ENV=prod
APP_HOST=0.0.0.0
APP_PORT=8000
APP_BASE_URL=https://your-railway-domain.up.railway.app

DATABASE_URL=${{Postgres.DATABASE_URL}}

TELEGRAM_BOT_TOKEN=replace_me
TELEGRAM_PROVIDER_TOKEN=replace_me
TELEGRAM_WEBHOOK_SECRET=replace_me
TELEGRAM_WEBHOOK_PATH=/telegram/webhook
TELEGRAM_API_BASE=https://api.telegram.org

PREVIEW_DURATION_SECONDS=7
FULL_DURATION_SECONDS=20

GENERATION_RETRY_ATTEMPTS=2
GENERATION_RETRY_DELAY_SECONDS=0.1
GENERATION_FAIL_KEYWORD=__fail__
WEB_PAYMENT_AUTO_CONFIRM=false

AI_PROVIDER=openai
AI_API_KEY=replace_me
AI_MODEL=gpt-4o-mini
AI_API_BASE=https://api.openai.com/v1

VIDEO_PROVIDER=heygen
VIDEO_API_KEY=replace_me
VIDEO_API_BASE=https://api.heygen.com
VIDEO_AVATAR_ID=
VIDEO_VOICE_ID=
VIDEO_CREATE_PATH=/v2/video/generate
VIDEO_STATUS_PATH=/v1/video_status.get?video_id={video_id}
VIDEO_POLL_INTERVAL_SECONDS=2.0
VIDEO_POLL_TIMEOUT_SECONDS=120

ORDER_PRICE_MINOR_UNITS=49000
VIDEO_STORAGE_DIR=/data/videos
PROXYAPI_API_BASE=https://api.proxyapi.ru
PROXYAPI_API_KEY=
VIDEO_MODEL=google/veo-3.1-lite
VIDEO_OUTPUT_DURATION_SECONDS=8
VIDEO_OUTPUT_RESOLUTION=720p
VIDEO_GENERATE_AUDIO=true
TTS_API_BASE=
TTS_API_KEY=
TTS_MODEL=tts-1
TTS_VOICE=

HEYGEN_FREE_TIER_MODE=true
PREVIEW_VIDEO_ENABLED=false
MAX_PREVIEW_RENDERS_PER_ORDER=1
FREE_TIER_AVATAR_LIMIT=2
FREE_TIER_VOICE_LIMIT=3
```

Замени минимум:
- `APP_BASE_URL`
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_PROVIDER_TOKEN`
- `TELEGRAM_WEBHOOK_SECRET`
- `AI_API_KEY`
- `VIDEO_API_KEY`

### PowerShell quick commands (copy-paste)

1) Сгенерировать webhook secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

2) Проверить готовность `.env`:

```powershell
python scripts/check_prod_readiness.py
```

3) Установить webhook:

```powershell
$BOT_TOKEN = "YOUR_TELEGRAM_BOT_TOKEN"
$PUBLIC_HOST = "https://your-railway-domain.up.railway.app"
$SECRET = "YOUR_TELEGRAM_WEBHOOK_SECRET"

Invoke-RestMethod -Method Post `
  -Uri "https://api.telegram.org/bot$BOT_TOKEN/setWebhook" `
  -ContentType "application/json" `
  -Body (@{
    url = "$PUBLIC_HOST/telegram/webhook"
    secret_token = $SECRET
  } | ConvertTo-Json)
```

4) Проверить webhook status:

```powershell
$BOT_TOKEN = "YOUR_TELEGRAM_BOT_TOKEN"
Invoke-RestMethod -Method Get -Uri "https://api.telegram.org/bot$BOT_TOKEN/getWebhookInfo"
```

## Локальный запуск backend

```bash
python -m venv .venv
. .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

### Локальный запуск без Docker (одна команда, один терминал)

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run_local.ps1
```

Короткая команда (из корня проекта):

```powershell
.\run.ps1
```

Скрипт:
- запускает миграции;
- поднимает backend (`:8000`) и frontend (`:5173`);
- использует локальную SQLite-базу (`local-dev.db`) для dev-режима;
- включает `TELEGRAM_STUB_MODE=true` на время запуска.

### Локальный веб-only режим (без Telegram)

Рекомендуемые настройки в `.env`:
- `TELEGRAM_STUB_MODE=true`
- `AI_PROVIDER=mock` (чтобы не тратить LLM токены)
- `VIDEO_PROVIDER=mock` (чтобы не тратить минуты HeyGen)

После этого можно тестировать веб-воронку локально без рабочего Telegram.

## Локальный запуск frontend

```bash
cd frontend
npm install
npm run dev
```

Фронтенд читает `VITE_*` переменные из корневого `.env` (единый источник конфигурации с backend).

Переменные фронта в корневом `.env`:
- `VITE_API_BASE_URL`
- `VITE_TELEGRAM_BOT_URL`
- `VITE_COPY_TONE`
- `VITE_THEME` (`baroque` или `classic`)
- `VITE_USE_MOCK_API`

## Получение ассетов HeyGen

Скрипт для получения доступных `avatar_id`/`voice_id`:

```bash
python scripts/list_video_assets.py
```

## Авто-проверки

- Быстрый ручной smoke (2-3 мин): `SMOKE_CHECKLIST.md`
- Политика freeze: `MVP_FREEZE.md` (снят для upgrade видео-провайдера и надёжности)

- Интеграционный smoke (web + bot):

```bash
python scripts/run_e2e_web_bot.py
```

- Backend тесты:

```bash
pytest -q
```

## Настройка webhook

```bash
curl -X POST "https://api.telegram.org/bot<YOUR_BOT_TOKEN>/setWebhook" \
  -H "Content-Type: application/json" \
  -d '{
    "url":"https://<PUBLIC_HOST>/telegram/webhook",
    "secret_token":"<TELEGRAM_WEBHOOK_SECRET>"
  }'
```

Проверка:

```bash
curl "https://api.telegram.org/bot<YOUR_BOT_TOKEN>/getWebhookInfo"
```

## Миграции

- применить: `alembic upgrade head`
- откат на 1 шаг: `alembic downgrade -1`
- откат в base: `alembic downgrade base`
