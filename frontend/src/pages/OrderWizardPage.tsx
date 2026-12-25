import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { Button, Card, InputStep } from "../components/Ui";
import { config } from "../config";
import { copyByTone } from "../copy";
import { track } from "../lib/analytics";
import { readUtm } from "../lib/utm";
import type { AvatarOption, OrderPayload, VoiceOption, WizardStep } from "../types";

type RetryAction =
  | { type: "none" }
  | { type: "loadAssets" }
  | { type: "submitField"; field: keyof OrderPayload }
  | { type: "submitAvatarVoice" }
  | { type: "requestPreview" }
  | { type: "startPayment" }
  | { type: "waitForFull" };

const nextStep: Record<Exclude<WizardStep, "done">, WizardStep> = {
  recipient: "occasion",
  occasion: "style",
  style: "avatar",
  avatar: "description",
  description: "preview",
  preview: "payment",
  payment: "done"
};

const stepOrder: WizardStep[] = [
  "recipient",
  "occasion",
  "style",
  "avatar",
  "description",
  "preview",
  "payment",
  "done"
];

const initialDraft: OrderPayload = {
  recipient: "",
  occasion: "",
  style: "",
  avatar: "",
  voice: "",
  description: ""
};

const recipientOptions = [
  "Другу / подруге",
  "Коллеге",
  "Маме / папе",
  "Мужу / жене",
  "Ребёнку",
  "Руководителю",
  "Сотруднику от компании",
];

const occasionOptions = [
  "День рождения",
  "Повышение в должности",
  "Юбилей",
  "Новый год",
  "8 марта / 23 февраля",
  "Свадьба",
  "Просто так",
];

const styleOptions = [
  { title: "Теплое и трогательное", hint: "Душевно, искренне, без резких формулировок." },
  { title: "С юмором", hint: "Легко и позитивно, уместные шутки." },
  { title: "Жесткий юмор, но без обид", hint: "Остро, но без токсичности и грубости." },
  { title: "Официально и по-деловому", hint: "Сдержанный стиль для работы и формальных случаев." }
];

const fallbackAvatars: AvatarOption[] = [
  {
    id: "ded_moroz",
    name: "Дед Мороз",
    default_voice_id: "voice_ru_m_1",
    description: "Главный новогодний персонаж: тёплый, величественный, с искренним поздравлением.",
    tags: ["Новый год", "зима", "хит сезона"],
    category: "seasonal",
    emoji: "🎅",
    featured: true
  },
  {
    id: "snegurochka",
    name: "Снегурочка",
    default_voice_id: "voice_ru_f_2",
    description: "Нежная внучка Деда Мороза: снежная сказка, свет и душевные слова.",
    tags: ["Новый год", "зима"],
    category: "seasonal",
    emoji: "❄️",
    featured: true
  },
  {
    id: "festive_cat",
    name: "Праздничный кот",
    default_voice_id: "voice_ru_f_1",
    description: "Харизматичный кот в новогоднем колпаке — уют, юмор и вау-эффект.",
    tags: ["Новый год", "кот"],
    category: "seasonal",
    emoji: "🐱",
    featured: true
  },
  {
    id: "solemn_host",
    name: "Торжественный ведущий",
    default_voice_id: "voice_ru_m_1",
    description: "Для 23 февраля, юбилеев и корпоративов.",
    tags: ["23 февраля", "корпоратив"],
    category: "holiday",
    emoji: "🎖️"
  },
  {
    id: "spring_muse",
    name: "Весенняя муза",
    default_voice_id: "voice_ru_f_2",
    description: "Цветочная атмосфера для 8 марта и дней рождения.",
    tags: ["8 марта", "весна"],
    category: "holiday",
    emoji: "🌸"
  },
  {
    id: "avatar_soft_friendly",
    name: "Алина, ведущая",
    default_voice_id: "voice_ru_f_2",
    description: "Тёплая ведущая: душевно и искренне.",
    tags: ["классика"],
    category: "classic",
    emoji: "🎤"
  },
  {
    id: "custom_photo",
    name: "Своё фото",
    default_voice_id: "voice_ru_f_2",
    description: "Оживим ваше фото: человек на снимке произнесёт поздравление.",
    tags: ["своё фото"],
    category: "custom",
    emoji: "📷",
    is_custom_photo: true
  }
];

const fallbackVoices: VoiceOption[] = [
  { id: "voice_ru_m_1", name: "Илья", language: "ru", gender: "male" },
  { id: "voice_ru_f_1", name: "Анна", language: "ru", gender: "female" },
  { id: "voice_ru_f_2", name: "Мария", language: "ru", gender: "female" },
  { id: "voice_ru_m_2", name: "Дмитрий", language: "ru", gender: "male" },
  { id: "voice_ru_f_3", name: "Екатерина", language: "ru", gender: "female" },
  { id: "voice_ru_m_3", name: "Артем", language: "ru", gender: "male" }
];

const previewPalettes = [
  "linear-gradient(135deg, #18335f 0%, #2b89b6 55%, #9aeaff 100%)",
  "linear-gradient(135deg, #3a245f 0%, #6e3da0 55%, #9a8cff 100%)",
  "linear-gradient(135deg, #4a2d1c 0%, #8d5230 55%, #f0b87a 100%)",
  "linear-gradient(135deg, #1e4b49 0%, #2a7d77 55%, #99f4e6 100%)"
];

const pickAvatarIcon = (avatar: AvatarOption | string) => {
  if (typeof avatar !== "string" && avatar.emoji) return avatar.emoji;
  const name = typeof avatar === "string" ? avatar : avatar.name;
  const words = name
    .split(/[ ,.-]+/)
    .map((part) => part.trim())
    .filter(Boolean);
  if (!words.length) return "AV";
  const initials = words
    .slice(0, 2)
    .map((word) => word[0]?.toUpperCase() ?? "")
    .join("");
  return initials || "AV";
};

const pickAvatarBackground = (avatar: AvatarOption | string) => {
  if (typeof avatar !== "string" && avatar.gradient) return avatar.gradient;
  const avatarId = typeof avatar === "string" ? avatar : avatar.id;
  const hash = [...avatarId].reduce((acc, ch) => acc + ch.charCodeAt(0), 0);
  return previewPalettes[hash % previewPalettes.length];
};

const normalizeGender = (gender?: string | null) => {
  if (!gender) return "";
  if (gender.toLowerCase().startsWith("m")) return "мужской";
  if (gender.toLowerCase().startsWith("f")) return "женский";
  return gender;
};

const normalizeLanguage = (language?: string | null) => {
  if (!language) return "";
  if (language.toLowerCase() === "ru") return "русский";
  return language;
};

const voiceMeta = (voice: VoiceOption) => {
  const language = normalizeLanguage(voice.language);
  const gender = normalizeGender(voice.gender);
  return [language, gender].filter(Boolean).join(" • ");
};

const voiceGenderKey = (voice: VoiceOption): "male" | "female" | "unknown" => {
  const gender = voice.gender?.toLowerCase() ?? "";
  if (gender.startsWith("m")) return "male";
  if (gender.startsWith("f")) return "female";
  return "unknown";
};


const avatarMood = (avatar: AvatarOption) => {
  if (avatar.is_custom_photo || avatar.category === "custom") return "Своё фото";
  if (avatar.category === "seasonal") return "Хит сезона";
  if (avatar.category === "holiday") return "Праздник";
  const tag = avatar.tags?.[0];
  if (tag) return tag;
  const normalized = `${avatar.id} ${avatar.name}`.toLowerCase();
  if (normalized.includes("business") || normalized.includes("бизнес") || normalized.includes("серьез")) {
    return "Деловой";
  }
  if (normalized.includes("fun") || normalized.includes("мульт") || normalized.includes("show")) {
    return "Креативный";
  }
  return "Дружелюбный";
};

const demoNarrativeByAvatar: Record<string, { before: string; after: string }> = {
  demo_host_elena: {
    before: "До: обычное текстовое поздравление без подачи и эмоций.",
    after: "После: ведущая с личным обращением, теплой интонацией и персональными фактами."
  },
  demo_speaker_igor: {
    before: "До: формальная фраза в рабочем чате, которую быстро пролистают.",
    after: "После: деловой спикер с четким тоном и акцентом на достижениях адресата."
  },
  demo_fun_mila: {
    before: "До: короткое сухое «с днем рождения» без вау-эффекта.",
    after: "После: яркий креативный персонаж с легким юмором и дружелюбной подачей."
  }
};

export const OrderWizardPage = () => {
  const [step, setStep] = useState<WizardStep>("recipient");
  const [orderId, setOrderId] = useState<number | null>(null);
  const [draft, setDraft] = useState<OrderPayload>(initialDraft);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewText, setPreviewText] = useState<string | null>(null);
  const [fullUrl, setFullUrl] = useState<string | null>(null);
  const [fullText, setFullText] = useState<string | null>(null);
  const [isDemoResult, setIsDemoResult] = useState(false);
  // TTS for done step (full text)
  const [doneTtsUrl, setDoneTtsUrl] = useState<string | null>(null);
  const [doneTtsLoading, setDoneTtsLoading] = useState(false);
  const [doneTtsPlaying, setDoneTtsPlaying] = useState(false);
  const doneTtsRef = useRef<HTMLAudioElement | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retryAction, setRetryAction] = useState<RetryAction>({ type: "none" });
  const [paymentStarted, setPaymentStarted] = useState(false);
  const [avatars, setAvatars] = useState<AvatarOption[]>([]);
  const [voices, setVoices] = useState<VoiceOption[]>([]);
  const [avatarQuery, setAvatarQuery] = useState("");
  const [voiceQuery, setVoiceQuery] = useState("");
  const [voiceFilter, setVoiceFilter] = useState<"all" | "male" | "female">("all");
  const [photoPreviewUrl, setPhotoPreviewUrl] = useState<string | null>(null);
  const [photoUploading, setPhotoUploading] = useState(false);
  const photoInputRef = useRef<HTMLInputElement | null>(null);
  const [assetsInfo, setAssetsInfo] = useState<string | null>(null);
  const [, setRefreshTick] = useState(0);
  const [, setPreviewElapsedSeconds] = useState(0);
  const [fullElapsedSeconds, setFullElapsedSeconds] = useState(0);
  const [, setPreviewMediaReady] = useState(false);
  // OpenAI TTS state
  const [ttsAudioUrl, setTtsAudioUrl] = useState<string | null>(null);
  const [ttsLoading, setTtsLoading] = useState(false);
  const [ttsError, setTtsError] = useState<string | null>(null);
  const [ttsPlaying, setTtsPlaying] = useState(false);
  const ttsAudioRef = useRef<HTMLAudioElement | null>(null);
  const previewRequestedRef = useRef(false);
  const fullRequestedRef = useRef(false);
  const copy = copyByTone[config.copyTone];
  const utm = useMemo(readUtm, []);

  const loadAssets = async (manualRefresh = false) => {
    try {
      // On manual refresh: hit the cache-busting endpoint so HeyGen is re-queried.
      const data = manualRefresh ? await api.refreshVideoAssets() : await api.getVideoAssets();
      const safeAvatars = data.avatars?.length ? data.avatars : fallbackAvatars;
      const safeVoices = data.voices?.length ? data.voices : fallbackVoices;
      setAvatars(safeAvatars);
      setVoices(safeVoices);
      if (manualRefresh) {
        setRefreshTick((prev) => prev + 1);
        setAssetsInfo(`Варианты обновлены. Аватаров: ${safeAvatars.length}, голосов: ${safeVoices.length}.`);
      } else {
        setAssetsInfo(null);
      }
      setRetryAction({ type: "none" });
    } catch {
      setAvatars(fallbackAvatars);
      setVoices(fallbackVoices);
      setError("Не удалось загрузить список аватаров и голосов из провайдера. Показан демо-набор.");
      setRetryAction({ type: "loadAssets" });
    }
  };

  useEffect(() => {
    void loadAssets();
  }, []);

  useEffect(() => {
    track("wizard_step_view", { step, order_id: orderId ?? undefined, utm });
  }, [step, orderId, utm]);

  useEffect(() => {
    if (step === "preview" || step === "payment" || step === "done") {
      return;
    }
    return () => {
      track("dropoff_step", { step, order_id: orderId ?? undefined, utm });
    };
  }, [orderId, step, utm]);

  const setField = (field: keyof OrderPayload, value: string) => {
    setDraft((prev) => ({ ...prev, [field]: value }));
  };

  const withRetry = async <T,>(action: () => Promise<T>, attempts = 2): Promise<T> => {
    let lastError: unknown;
    for (let i = 0; i < attempts; i += 1) {
      try {
        return await action();
      } catch (error) {
        lastError = error;
        if (i < attempts - 1) {
          await new Promise((resolve) => setTimeout(resolve, 500));
        }
      }
    }
    throw lastError;
  };

  const chooseAvatar = (avatarId: string) => {
    const avatar = avatars.find((item) => item.id === avatarId);
    setDraft((prev) => ({
      ...prev,
      avatar: avatarId,
      voice: prev.voice || avatar?.default_voice_id || prev.voice
    }));
    if (!avatar?.is_custom_photo) {
      setPhotoPreviewUrl(null);
    }
  };

  const selectedIsCustomPhoto = (avatarId?: string) => {
    const id = avatarId ?? draft.avatar;
    const avatar = avatars.find((item) => item.id === id);
    return Boolean(avatar?.is_custom_photo || id === "custom_photo");
  };

  const ensureOrderId = async (): Promise<number> => {
    if (orderId) return orderId;
    const created = await withRetry(() => api.createOrder(), 2);
    setOrderId(created.order_id);
    return created.order_id;
  };

  const uploadSelectedPhoto = async (file: File) => {
    try {
      setPhotoUploading(true);
      setError(null);
      const createdOrderId = await ensureOrderId();
      const result = await api.uploadOrderPhoto(createdOrderId, file);
      const localUrl = URL.createObjectURL(file);
      setPhotoPreviewUrl(result.photo_url || localUrl);
      if (!draft.avatar) {
        setDraft((prev) => ({ ...prev, avatar: "custom_photo" }));
      }
      setRetryAction({ type: "none" });
    } catch (err) {
      const message = err instanceof Error ? err.message : "";
      setError(
        message && /[А-Яа-яЁё]/.test(message)
          ? message
          : "Не удалось загрузить фото. Нужен JPEG, PNG или WebP до 8 МБ."
      );
    } finally {
      setPhotoUploading(false);
    }
  };

  const voiceNameById = (voiceId?: string | null) =>
    voices.find((voice) => voice.id === voiceId)?.name ?? (voiceId ? "доступен после выбора" : "");

  const filteredAvatars = useMemo(() => {
    const query = avatarQuery.trim().toLowerCase();
    if (!query) return avatars;
    return avatars.filter((avatar) =>
      `${avatar.name} ${avatar.id} ${avatar.description ?? ""} ${(avatar.tags ?? []).join(" ")}`
        .toLowerCase()
        .includes(query)
    );
  }, [avatarQuery, avatars]);

  const filteredVoices = useMemo(() => {
    const query = voiceQuery.trim().toLowerCase();
    return voices.filter((voice) => {
      const byQuery = !query || `${voice.name} ${voice.id} ${voiceMeta(voice)}`.toLowerCase().includes(query);
      const gender = voiceGenderKey(voice);
      const byFilter = voiceFilter === "all" ? true : gender === voiceFilter;
      return byQuery && byFilter;
    });
  }, [voiceFilter, voiceQuery, voices]);

  const submitField = async (field: keyof OrderPayload) => {
    try {
      setLoading(true);
      setError(null);
      const createdOrderId = orderId ?? (await withRetry(() => api.createOrder(), 2)).order_id;
      if (!orderId) {
        setOrderId(createdOrderId);
      }
      await withRetry(() => api.updateOrder(createdOrderId, { [field]: draft[field] }), 2);
      track("wizard_step_submit", { step, order_id: createdOrderId, utm });
      setStep(nextStep[step as Exclude<WizardStep, "done">]);
      setRetryAction({ type: "none" });
    } catch (error) {
      const details = error instanceof Error && error.message.includes("timeout") ? " (таймаут API)" : "";
      setError(`Не удалось сохранить ответ${details}. Проверьте, что backend запущен, и нажмите "Повторить".`);
      setRetryAction({ type: "submitField", field });
    } finally {
      setLoading(false);
    }
  };

  const submitAvatarVoice = async () => {
    try {
      setLoading(true);
      setError(null);
      if (selectedIsCustomPhoto() && !photoPreviewUrl) {
        setError("Загрузите фото, чтобы оживить его в видео.");
        setLoading(false);
        return;
      }
      const createdOrderId = orderId ?? (await api.createOrder()).order_id;
      if (!orderId) {
        setOrderId(createdOrderId);
      }
      await api.updateOrder(createdOrderId, { avatar: draft.avatar, voice: draft.voice });
      track("wizard_step_submit", { step, order_id: createdOrderId, utm });
      setStep("description");
      setRetryAction({ type: "none" });
    } catch {
      setError("Не удалось сохранить аватар/голос. Попробуйте еще раз.");
      setRetryAction({ type: "submitAvatarVoice" });
    } finally {
      setLoading(false);
    }
  };

  const requestPreview = async () => {
    if (!orderId) return;
    try {
      setLoading(true);
      setError(null);
      setPreviewElapsedSeconds(0);
      setPreviewMediaReady(false);
      await api.startPreview(orderId);
      const status = await api.pollPreview(orderId);
      if (status.preview_status !== "done") {
        throw new Error(status.error || "Preview failed");
      }
      setPreviewUrl(status.preview_url ?? null);
      setPreviewText(status.preview_text ?? null);
      track("preview_shown", { order_id: orderId, step: "preview", utm });
      setRetryAction({ type: "none" });
    } catch (err) {
      previewRequestedRef.current = false;
      const message = err instanceof Error ? err.message : "";
      setError(
        message && /[А-Яа-яЁё]/.test(message)
          ? message
          : "Не удалось сгенерировать превью. Пожалуйста, попробуйте позже."
      );
      setRetryAction({ type: "requestPreview" });
    } finally {
      setLoading(false);
    }
  };

  const startPayment = async () => {
    if (!orderId) return;
    try {
      setLoading(true);
      setError(null);
      track("payment_started", { order_id: orderId, step: "payment", utm });
      await api.startPayment(orderId);
      await api.pollPayment(orderId);
      await api.startFull(orderId);
      setPaymentStarted(true);
      track("payment_success", { order_id: orderId, step: "payment", utm });
      setRetryAction({ type: "none" });
    } catch {
      setError("Не удалось инициировать оплату. Попробуйте снова.");
      setRetryAction({ type: "startPayment" });
    } finally {
      setLoading(false);
    }
  };

  const waitForFull = async (restart = false) => {
    if (!orderId) return;
    try {
      setLoading(true);
      setError(null);
      if (restart) {
        const current = await api.getOrderStatus(orderId);
        if (
          current.full_status === "failed" ||
          current.status === "full_failed" ||
          current.status === "paid"
        ) {
          await api.startFull(orderId);
        }
      }
      const status = await api.pollFull(orderId);
      if (status.full_status !== "done") {
        throw new Error(status.error || "Full failed");
      }
      setFullUrl(status.full_url ?? null);
      setFullText(status.full_text ?? status.preview_text ?? null);
      setIsDemoResult(status.is_demo_result ?? false);
      setStep("done");
      track("video_ready", { order_id: orderId, step: "done", utm });
      setRetryAction({ type: "none" });
    } catch (err) {
      fullRequestedRef.current = false;
      const message = err instanceof Error ? err.message : "";
      setError(
        message && /[А-Яа-яЁё]/.test(message)
          ? message
          : "Не удалось сгенерировать видео. Пожалуйста, попробуйте позже."
      );
      setRetryAction({ type: "waitForFull" });
    } finally {
      setLoading(false);
    }
  };

  const retryLastAction = async () => {
    setError(null);
    switch (retryAction.type) {
      case "loadAssets":
        await loadAssets();
        break;
      case "submitField":
        await submitField(retryAction.field);
        break;
      case "submitAvatarVoice":
        await submitAvatarVoice();
        break;
      case "requestPreview":
        await requestPreview();
        break;
      case "startPayment":
        await startPayment();
        break;
      case "waitForFull":
        await waitForFull(true);
        break;
      default:
        break;
    }
  };

  useEffect(() => {
    if (step !== "preview") {
      previewRequestedRef.current = false;
    }
    if (step !== "payment") {
      fullRequestedRef.current = false;
    }
    if (step === "preview" && !previewRequestedRef.current) {
      previewRequestedRef.current = true;
      void requestPreview();
    }
    if (step === "payment" && paymentStarted && !fullUrl && !fullRequestedRef.current) {
      fullRequestedRef.current = true;
      void waitForFull();
    }
  }, [fullUrl, paymentStarted, step]);

  useEffect(() => {
    if (step !== "preview" || !loading) {
      return;
    }
    const timer = window.setInterval(() => {
      setPreviewElapsedSeconds((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [loading, step]);

  useEffect(() => {
    if (step !== "payment" || !paymentStarted || !loading) {
      setFullElapsedSeconds(0);
      return;
    }
    const timer = window.setInterval(() => {
      setFullElapsedSeconds((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [loading, paymentStarted, step]);

  const previewNarrative = demoNarrativeByAvatar[draft.avatar] ?? {
    before: "До: обычный текст без эффекта личного видеопоздравления.",
    after: "После: персональное видео с выбранным аватаром и голосом."
  };
  const afterNarrative = previewText ?? previewNarrative.after;
  const selectedVoice = voices.find((voice) => voice.id === draft.voice) ?? null;
  const selectedAvatar = avatars.find((avatar) => avatar.id === draft.avatar) ?? null;
  const selectedVoiceTitle = selectedVoice?.name ?? draft.voice;
  const selectedAvatarTitle = selectedAvatar?.name ?? draft.avatar;

  // Fetch OpenAI TTS audio when preview text is ready
  useEffect(() => {
    if (step !== "preview" || !orderId || !(previewText ?? previewUrl)) return;
    if (ttsAudioUrl || ttsLoading) return;

    setTtsLoading(true);
    setTtsError(null);

    fetch(`${import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000"}/api/orders/${orderId}/tts-preview`)
      .then((res) => {
        if (!res.ok) throw new Error(`tts_${res.status}`);
        return res.blob();
      })
      .then((blob) => {
        const url = URL.createObjectURL(blob);
        setTtsAudioUrl(url);
        // Auto-play once loaded
        const audio = new Audio(url);
        audio.onplay = () => setTtsPlaying(true);
        audio.onended = () => setTtsPlaying(false);
        audio.onpause = () => setTtsPlaying(false);
        audio.onerror = () => { setTtsPlaying(false); setTtsError("Ошибка воспроизведения"); };
        ttsAudioRef.current = audio;
        void audio.play().catch(() => {
          // Autoplay blocked — user must click
        });
      })
      .catch(() => {
        setTtsError("Озвучка временно недоступна");
      })
      .finally(() => setTtsLoading(false));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, orderId, previewText, previewUrl]);

  // Cleanup TTS audio on unmount / step change
  useEffect(() => {
    if (step !== "preview") {
      ttsAudioRef.current?.pause();
      if (ttsAudioUrl) {
        URL.revokeObjectURL(ttsAudioUrl);
        setTtsAudioUrl(null);
      }
      setTtsPlaying(false);
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step]);

  const toggleTtsPlay = () => {
    const audio = ttsAudioRef.current;
    if (!audio) return;
    if (ttsPlaying) {
      audio.pause();
    } else {
      audio.currentTime = 0;
      void audio.play();
    }
  };

  // Fetch TTS for the "done" step (full text) when in demo mode
  useEffect(() => {
    if (step !== "done" || !orderId || !isDemoResult) return;
    if (doneTtsUrl || doneTtsLoading) return;

    setDoneTtsLoading(true);
    fetch(`${import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000"}/api/orders/${orderId}/tts-preview`)
      .then((res) => {
        if (!res.ok) throw new Error(`tts_${res.status}`);
        return res.blob();
      })
      .then((blob) => {
        const url = URL.createObjectURL(blob);
        setDoneTtsUrl(url);
        const audio = new Audio(url);
        audio.onplay = () => setDoneTtsPlaying(true);
        audio.onended = () => setDoneTtsPlaying(false);
        audio.onpause = () => setDoneTtsPlaying(false);
        doneTtsRef.current = audio;
        void audio.play().catch(() => {});
      })
      .catch(() => {})
      .finally(() => setDoneTtsLoading(false));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, orderId, isDemoResult]);

  const toggleDoneTtsPlay = () => {
    const audio = doneTtsRef.current;
    if (!audio) return;
    if (doneTtsPlaying) {
      audio.pause();
    } else {
      audio.currentTime = 0;
      void audio.play();
    }
  };

  return (
    <main className="container wizard">
      <header className="wizard-header">
        <Link to="/">На главную</Link>
        <span className="step-chip">
          Шаг {stepOrder.indexOf(step) + 1}/{stepOrder.length}
        </span>
      </header>

      <Card title={
        step === "done" && isDemoResult
          ? "Ваше поздравление готово"
          : copy.wizardTitles[step]
      }>
        {error ? (
          <div className="error">
            <p>{error}</p>
            <Button variant="secondary" onClick={() => void retryLastAction()}>
              Повторить
            </Button>
          </div>
        ) : null}

        {step === "recipient" ? (
          <form className="form" onSubmit={(e) => { e.preventDefault(); void submitField("recipient"); }}>
            <p className="asset-title">Кому адресовано поздравление?</p>
            <div className="quick-chips">
              {recipientOptions.map((opt) => (
                <button
                  key={opt}
                  type="button"
                  className={`quick-chip ${draft.recipient === opt ? "selected" : ""}`}
                  onClick={() => setField("recipient", opt)}
                >
                  {opt}
                </button>
              ))}
            </div>
            <label className="label" style={{ marginTop: 12 }}>
              Или укажите свой вариант
              <input
                value={draft.recipient}
                placeholder="Например: лучшей подруге, тёще..."
                onChange={(e) => setField("recipient", e.target.value)}
              />
            </label>
            <Button type="submit" disabled={loading || !draft.recipient.trim()}>
              {loading ? "Сохраняем..." : "Продолжить"}
            </Button>
          </form>
        ) : null}

        {step === "occasion" ? (
          <form className="form" onSubmit={(e) => { e.preventDefault(); void submitField("occasion"); }}>
            <p className="asset-title">Какой повод?</p>
            <div className="quick-chips">
              {occasionOptions.map((opt) => (
                <button
                  key={opt}
                  type="button"
                  className={`quick-chip ${draft.occasion === opt ? "selected" : ""}`}
                  onClick={() => setField("occasion", opt)}
                >
                  {opt}
                </button>
              ))}
            </div>
            <label className="label" style={{ marginTop: 12 }}>
              Или укажите свой повод
              <input
                value={draft.occasion}
                placeholder="Например: выход на пенсию, победа в конкурсе..."
                onChange={(e) => setField("occasion", e.target.value)}
              />
            </label>
            <Button type="submit" disabled={loading || !draft.occasion.trim()}>
              {loading ? "Сохраняем..." : "Продолжить"}
            </Button>
          </form>
        ) : null}

        {step === "style" ? (
          <form
            className="form"
            onSubmit={(event) => {
              event.preventDefault();
              void submitField("style");
            }}
          >
            <p className="asset-title">Выберите стиль поздравления</p>
            <div className="asset-grid">
              {styleOptions.map((style) => (
                <button
                  key={style.title}
                  type="button"
                  className={`asset-card ${draft.style === style.title ? "selected" : ""}`}
                  onClick={() => setField("style", style.title)}
                >
                  <span className="asset-name">{style.title}</span>
                  <span className="asset-meta">{style.hint}</span>
                </button>
              ))}
            </div>
            <label className="label">
              Или укажите свой стиль
              <input value={draft.style} onChange={(event) => setField("style", event.target.value)} />
            </label>
            <Button type="submit" disabled={loading || !draft.style.trim()}>
              {loading ? "Отправляем..." : "Продолжить"}
            </Button>
          </form>
        ) : null}

        {step === "avatar" ? (
          <form
            className="form"
            onSubmit={(event) => {
              event.preventDefault();
              void submitAvatarVoice();
            }}
          >
            <div className="asset-toolbar">
              <p className="asset-hint">Не подошел список? Нажмите "Обновить варианты".</p>
              <Button type="button" variant="secondary" onClick={() => void loadAssets(true)} disabled={loading}>
                Обновить варианты
              </Button>
            </div>
            {assetsInfo ? <p className="asset-hint">{assetsInfo}</p> : null}
            <div>
              <div className="asset-header">
                <p className="asset-title">Выберите персонажа</p>
                <span className="asset-counter">{filteredAvatars.length} вариантов</span>
              </div>
              <label className="label">
                Поиск по персонажам
                <input
                  placeholder="Например: Дед Мороз, кот, 8 марта, своё фото"
                  value={avatarQuery}
                  onChange={(event) => setAvatarQuery(event.target.value)}
                />
              </label>
              <div className="asset-grid">
                {filteredAvatars.map((avatar) => (
                  <button
                    key={avatar.id}
                    type="button"
                    className={`asset-card ${draft.avatar === avatar.id ? "selected" : ""} ${avatar.featured ? "featured" : ""}`}
                    onClick={() => chooseAvatar(avatar.id)}
                  >
                    <span className="asset-preview" style={{ background: pickAvatarBackground(avatar) }}>
                      <span aria-hidden="true">{pickAvatarIcon(avatar)}</span>
                    </span>
                    <span className="asset-badge">{avatarMood(avatar)}</span>
                    <span className="asset-name">{avatar.name}</span>
                    {avatar.description ? <span className="asset-desc">{avatar.description}</span> : null}
                    <span className="asset-tags">
                      {(avatar.tags ?? []).map((tag) => (
                        <span key={tag} className="asset-tag">{tag}</span>
                      ))}
                    </span>
                    <span className="asset-meta">
                      {avatar.is_custom_photo
                        ? "Загрузите JPEG, PNG или WebP"
                        : avatar.default_voice_id
                        ? `Рекомендованный голос: ${voiceNameById(avatar.default_voice_id)}`
                        : "Персональный"}
                    </span>
                  </button>
                ))}
              </div>
              {!filteredAvatars.length ? <p className="asset-empty">По вашему запросу персонажи не найдены.</p> : null}
            </div>
            {selectedIsCustomPhoto() ? (
              <div className="photo-upload">
                <p className="asset-title">Оживить своё фото</p>
                <p className="asset-hint">Портрет крупным планом, JPEG / PNG / WebP, до 8 МБ.</p>
                <input
                  ref={photoInputRef}
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  hidden
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    if (file) void uploadSelectedPhoto(file);
                    event.target.value = "";
                  }}
                />
                <div className="photo-upload-row">
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={() => photoInputRef.current?.click()}
                    disabled={loading || photoUploading}
                  >
                    {photoUploading ? "Загружаем..." : photoPreviewUrl ? "Заменить фото" : "Загрузить фото"}
                  </Button>
                  {photoPreviewUrl ? (
                    <img src={photoPreviewUrl} alt="Загруженное фото" className="photo-thumb" />
                  ) : (
                    <span className="photo-placeholder" aria-hidden="true">📷</span>
                  )}
                </div>
              </div>
            ) : null}
            <div>
              <div className="asset-header">
                <p className="asset-title">Выберите голос</p>
                <span className="asset-counter">{filteredVoices.length} вариантов</span>
              </div>
              <label className="label">
                Поиск по голосам
                <input
                  placeholder="Например: Анна, мужской, русский"
                  value={voiceQuery}
                  onChange={(event) => setVoiceQuery(event.target.value)}
                />
              </label>
              <div className="filter-row">
                <button
                  type="button"
                  className={`filter-chip ${voiceFilter === "all" ? "active" : ""}`}
                  onClick={() => setVoiceFilter("all")}
                >
                  Все
                </button>
                <button
                  type="button"
                  className={`filter-chip ${voiceFilter === "male" ? "active" : ""}`}
                  onClick={() => setVoiceFilter("male")}
                >
                  Мужские
                </button>
                <button
                  type="button"
                  className={`filter-chip ${voiceFilter === "female" ? "active" : ""}`}
                  onClick={() => setVoiceFilter("female")}
                >
                  Женские
                </button>
              </div>
              <div className="asset-grid">
                {filteredVoices.map((voice) => (
                  <button
                    key={voice.id}
                    type="button"
                    className={`asset-card ${draft.voice === voice.id ? "selected" : ""}`}
                    onClick={() => setField("voice", voice.id)}
                  >
                    <span className="asset-name">{voice.name}</span>
                    <span className="asset-meta">{voiceMeta(voice)}</span>
                  </button>
                ))}
              </div>
              {!filteredVoices.length ? <p className="asset-empty">По вашему запросу голоса не найдены.</p> : null}
            </div>
            <Button
              type="submit"
              disabled={
                loading ||
                photoUploading ||
                !draft.avatar ||
                !draft.voice ||
                (selectedIsCustomPhoto() && !photoPreviewUrl)
              }
            >
              {loading ? "Отправляем..." : "Продолжить"}
            </Button>
          </form>
        ) : null}

        {step === "description" ? (
          <InputStep
            label="Добавьте детали сообщения"
            value={draft.description}
            submitLabel="Сгенерировать превью"
            loading={loading}
            onChange={(value) => setField("description", value)}
            onSubmit={() => submitField("description")}
          />
        ) : null}

        {step === "preview" ? (
          <div className="preview-stage">
            {/* ── Phase 1: AI generating text ── */}
            {loading ? (
              <div className="preview-loading">
                <div className="preview-loading-avatar" style={{ background: pickAvatarBackground(draft.avatar || "demo") }}>
                  <span className="preview-loading-icon">{pickAvatarIcon(selectedAvatarTitle || "AV")}</span>
                  <span className="preview-loading-spinner" />
                </div>
                <p className="preview-loading-title">Создаём персональное поздравление...</p>
                <p className="preview-loading-sub">ИИ пишет текст специально для вашего случая</p>
              </div>
            ) : null}

            {/* ── Phase 2: TTS loading after text ready ── */}
            {!loading && (previewUrl || previewText) && ttsLoading ? (
              <div className="preview-loading">
                <div className="preview-loading-avatar" style={{ background: pickAvatarBackground(draft.avatar || "demo") }}>
                  <span className="preview-loading-icon">{pickAvatarIcon(selectedAvatarTitle || "AV")}</span>
                  <span className="preview-loading-spinner tts-spin" />
                </div>
                <p className="preview-loading-title">Записываем голос аватара...</p>
                <p className="preview-loading-sub">Генерируем озвучку вашего текста</p>
              </div>
            ) : null}

            {/* ── Main preview content ── */}
            {!loading && (previewUrl || previewText) && !ttsLoading ? (
              <>
                {/* Central speaking avatar */}
                <div className={`speaking-avatar-hero ${ttsPlaying ? "is-speaking" : ""}`}
                  style={{ background: pickAvatarBackground(draft.avatar || "demo") }}
                  onClick={ttsAudioUrl ? toggleTtsPlay : undefined}
                  role={ttsAudioUrl ? "button" : undefined}
                  title={ttsAudioUrl ? (ttsPlaying ? "Остановить" : "Прослушать") : undefined}
                >
                  <div className="speaking-avatar-badge">{pickAvatarIcon(selectedAvatarTitle || "AV")}</div>
                  <div className="speaking-avatar-info">
                    <p className="speaking-avatar-name">{selectedAvatarTitle || "Аватар"}</p>
                    <p className="speaking-avatar-voice">голос: {selectedVoiceTitle || "не выбран"}</p>
                  </div>
                  {ttsPlaying ? (
                    <div className="speaking-wave" aria-hidden="true">
                      {[0,1,2,3,4].map((i) => (
                        <span key={i} className="speaking-wave-bar" style={{ animationDelay: `${i * 0.12}s` }} />
                      ))}
                    </div>
                  ) : ttsAudioUrl ? (
                    <div className="speaking-play-hint">▶ нажмите, чтобы услышать</div>
                  ) : ttsError ? (
                    <div className="speaking-play-hint error">{ttsError}</div>
                  ) : null}
                </div>

                {/* "After" block — the product, make it the star */}
                <div className="after-hero-card">
                  <p className="after-hero-label">Текст поздравления ✨</p>
                  <p className="after-hero-text" spellCheck={false}>{afterNarrative}</p>
                  {ttsAudioUrl && !ttsPlaying ? (
                    <button className="after-play-btn" onClick={toggleTtsPlay}>
                      ▶ Прослушать вслух
                    </button>
                  ) : null}
                </div>

                {/* "Before" — compact, for contrast */}
                <details className="before-details">
                  <summary className="before-summary">Сравнить с обычным текстовым поздравлением</summary>
                  <p className="before-details-text">{previewNarrative.before}</p>
                </details>

                <div className="preview-actions">
                  <Button onClick={() => setStep("payment")}>Сделать полный ролик — 490 ₽</Button>
                  <Button variant="secondary" onClick={() => setStep("description")}>
                    Изменить текст
                  </Button>
                </div>
              </>
            ) : null}
          </div>
        ) : null}

        {step === "payment" ? (
          <div className="payment">
            <p>Тариф: 490 ₽</p>
            <p className="asset-hint">
              {previewUrl
                ? "Бесплатное видеопревью уже показано на предыдущем шаге."
                : "Бесплатный сценарий-превью уже показан на предыдущем шаге."}
            </p>
            {!paymentStarted ? (
              <Button onClick={startPayment} disabled={loading}>
                Оплатить
              </Button>
            ) : loading ? (
              <div className="full-progress">
                <p className="full-progress-title">Генерируем ваше видео...</p>
                <p className="asset-hint">
                  {fullElapsedSeconds < 30
                    ? "Подготавливаем аватар и текст (~1–5 минут)"
                    : fullElapsedSeconds < 120
                    ? `Рендеринг видео... ${Math.floor(fullElapsedSeconds / 60)}:${String(fullElapsedSeconds % 60).padStart(2, "0")} прошло`
                    : `Ещё немного... ${Math.floor(fullElapsedSeconds / 60)}:${String(fullElapsedSeconds % 60).padStart(2, "0")} (HeyGen иногда занимает до 5 мин)`}
                </p>
                {fullElapsedSeconds >= 60 ? (
                  <p className="asset-hint">Можете не ждать на странице — видео сохранится и будет доступно здесь после перезагрузки.</p>
                ) : null}
              </div>
            ) : (
              <p className="asset-hint">Платёж подтверждён, ролик скоро будет готов.</p>
            )}
          </div>
        ) : null}

        {step === "done" ? (
          <div className="done">
            {!isDemoResult && fullUrl ? (
              /* ── Real HeyGen video ── */
              <>
                <p>Ваше видео готово. Можно просмотреть, скачать и поделиться.</p>
                <video controls src={fullUrl} className="video" />
                <div className="row">
                  <a className="btn btn-secondary" href={fullUrl} download>Скачать</a>
                  <Button onClick={() => window.location.reload()}>Сделать ещё одно</Button>
                </div>
              </>
            ) : (
              /* ── Demo result: avatar card + TTS ── */
              <>
                <div
                  className={`speaking-avatar-hero ${doneTtsPlaying ? "is-speaking" : ""}`}
                  style={{ background: pickAvatarBackground(draft.avatar || "demo"), cursor: doneTtsUrl ? "pointer" : "default" }}
                  onClick={doneTtsUrl ? toggleDoneTtsPlay : undefined}
                >
                  <div className="speaking-avatar-badge">{pickAvatarIcon(draft.avatar || "demo")}</div>
                  <div className="speaking-avatar-info">
                    <span className="speaking-avatar-name">{selectedAvatarTitle}</span>
                    <span className="speaking-avatar-voice">
                      {voices.find((v) => v.id === draft.voice)?.name ?? "Голос аватара"}
                    </span>
                  </div>
                  {doneTtsPlaying ? (
                    <div className="speaking-wave" aria-hidden>
                      {[0,1,2,3,4].map((i) => <span key={i} className="speaking-wave-bar" style={{"--i": i} as React.CSSProperties} />)}
                    </div>
                  ) : (
                    <div className="speaking-play-hint">
                      {doneTtsLoading ? "Готовим озвучку..." : doneTtsUrl ? "▶ Нажмите, чтобы прослушать" : ""}
                    </div>
                  )}
                </div>

                {/* Full congratulation text */}
                <div className="after-hero-card">
                  <p className="after-hero-label">Полный текст поздравления ✨</p>
                  <p className="after-hero-text" spellCheck={false}>
                    {fullText ?? previewText ?? "Поздравление подготовлено"}
                  </p>
                  {doneTtsUrl && !doneTtsPlaying ? (
                    <button className="after-play-btn" onClick={toggleDoneTtsPlay}>▶ Прослушать вслух</button>
                  ) : null}
                </div>

                {/* Demo note */}
                <div className="demo-result-note">
                  <p>
                    🎬 <strong>Это демо-результат:</strong> вы слышите живой голос и видите персональный текст.
                    В реальном сервисе аватар <strong>говорит с синхронизацией губ</strong> — как настоящий диктор на видео.
                    Именно это и покупает ваш клиент за 490 ₽.
                  </p>
                </div>

                <div className="row" style={{ marginTop: 16 }}>
                  <Button onClick={() => window.location.reload()}>Сделать новое поздравление</Button>
                </div>
              </>
            )}
          </div>
        ) : null}
      </Card>
    </main>
  );
};
