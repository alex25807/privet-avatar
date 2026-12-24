import type { Theme, Tone } from "./types";

const toneFromEnv = (import.meta.env.VITE_COPY_TONE as Tone | undefined) ?? "neutral";
const themeFromEnv = (import.meta.env.VITE_THEME as Theme | undefined) ?? "baroque";

export const config = {
  apiBaseUrl: import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000",
  telegramBotUrl: import.meta.env.VITE_TELEGRAM_BOT_URL ?? "https://t.me/your_bot",
  copyTone: toneFromEnv,
  theme: themeFromEnv,
  enableDemoTts: import.meta.env.VITE_ENABLE_DEMO_TTS === "true",
  useMockApi: import.meta.env.MODE === "test" || import.meta.env.VITE_USE_MOCK_API === "true"
};
