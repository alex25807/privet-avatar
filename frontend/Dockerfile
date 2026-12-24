FROM node:20-alpine AS build

WORKDIR /app

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./

# Same-origin API via nginx reverse proxy unless a public API URL is baked in.
ARG VITE_API_BASE_URL=
ARG VITE_TELEGRAM_BOT_URL=https://t.me/your_bot
ARG VITE_COPY_TONE=neutral
ARG VITE_THEME=baroque
ARG VITE_USE_MOCK_API=false
ARG VITE_ENABLE_DEMO_TTS=false

ENV VITE_API_BASE_URL=$VITE_API_BASE_URL \
    VITE_TELEGRAM_BOT_URL=$VITE_TELEGRAM_BOT_URL \
    VITE_COPY_TONE=$VITE_COPY_TONE \
    VITE_THEME=$VITE_THEME \
    VITE_USE_MOCK_API=$VITE_USE_MOCK_API \
    VITE_ENABLE_DEMO_TTS=$VITE_ENABLE_DEMO_TTS

RUN npm run build

FROM nginx:1.27-alpine

COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
