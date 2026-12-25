import type { OrderPayload, OrderStatusResponse, VideoAssetsResponse } from "../types";

type MockOrder = {
  id: number;
  payload: Partial<OrderPayload>;
  status: OrderStatusResponse;
};

let sequence = 1000;
const orders = new Map<number, MockOrder>();

const delay = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms));

export const mockApi = {
  async getVideoAssets(): Promise<VideoAssetsResponse> {
    await delay(100);
    return {
      avatars: [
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
          tags: ["Новый год", "зима", "хит сезона"],
          category: "seasonal",
          emoji: "❄️",
          featured: true
        },
        {
          id: "festive_cat",
          name: "Праздничный кот",
          default_voice_id: "voice_ru_f_1",
          description: "Харизматичный кот в новогоднем колпаке — уют, юмор и вау-эффект.",
          tags: ["Новый год", "кот", "юмор"],
          category: "seasonal",
          emoji: "🐱",
          featured: true
        },
        {
          id: "solemn_host",
          name: "Торжественный ведущий",
          default_voice_id: "voice_ru_m_1",
          description: "Для 23 февраля, юбилеев и корпоративов: уверенно, тепло, по делу.",
          tags: ["23 февраля", "юбилей", "корпоратив"],
          category: "holiday",
          emoji: "🎖️"
        },
        {
          id: "spring_muse",
          name: "Весенняя муза",
          default_voice_id: "voice_ru_f_2",
          description: "Цветочная атмосфера для 8 марта, дней рождения и тёплых признаний.",
          tags: ["8 марта", "день рождения", "весна"],
          category: "holiday",
          emoji: "🌸"
        },
        {
          id: "avatar_soft_friendly",
          name: "Алина, ведущая",
          default_voice_id: "voice_ru_f_2",
          description: "Тёплая ведущая: душевно, искренне, как от близкого человека.",
          tags: ["классика"],
          category: "classic",
          emoji: "🎤"
        },
        {
          id: "custom_photo",
          name: "Своё фото",
          default_voice_id: "voice_ru_f_2",
          description: "Оживим ваше фото: человек на снимке произнесёт поздравление вслух.",
          tags: ["своё фото", "оживить"],
          category: "custom",
          emoji: "📷",
          featured: true,
          is_custom_photo: true
        }
      ],
      voices: [
        { id: "voice_ru_m_1", name: "Илья", language: "ru", gender: "male" },
        { id: "voice_ru_f_1", name: "Анна", language: "ru", gender: "female" },
        { id: "voice_ru_f_2", name: "Мария", language: "ru", gender: "female" }
      ]
    };
  },
  async createOrder(): Promise<{ order_id: number }> {
    await delay(150);
    const id = sequence++;
    orders.set(id, {
      id,
      payload: {},
      status: {
        order_id: id,
        status: "draft",
        preview_status: null,
        full_status: null,
        preview_url: null,
        full_url: null
      }
    });
    return { order_id: id };
  },

  async updateOrder(orderId: number, payload: Partial<OrderPayload>): Promise<void> {
    await delay(120);
    const order = orders.get(orderId);
    if (!order) throw new Error("Order not found");
    order.payload = { ...order.payload, ...payload };
    orders.set(orderId, order);
  },

  async startPreview(orderId: number): Promise<void> {
    await delay(250);
    const order = orders.get(orderId);
    if (!order) throw new Error("Order not found");
    order.status.preview_status = "queued";
    order.status.status = "preview_queued";
    setTimeout(() => {
      const latest = orders.get(orderId);
      if (!latest) return;
      latest.status.preview_status = "processing";
    }, 1000);
    setTimeout(() => {
      const latest = orders.get(orderId);
      if (!latest) return;
      latest.status.preview_status = "done";
      latest.status.status = "preview_done";
      latest.status.preview_url = "https://samplelib.com/lib/preview/mp4/sample-5s.mp4";
    }, 2500);
  },

  async startPayment(orderId: number): Promise<{ payment_url: string }> {
    await delay(200);
    const order = orders.get(orderId);
    if (!order) throw new Error("Order not found");
    order.status.status = "payment_wait";
    setTimeout(() => {
      const latest = orders.get(orderId);
      if (!latest) return;
      latest.status.status = "paid";
    }, 800);
    return { payment_url: "https://example.com/payment/mock" };
  },

  async getPaymentStatus(orderId: number): Promise<{ order_id: number; status: string; paid: boolean }> {
    await delay(80);
    const order = orders.get(orderId);
    if (!order) throw new Error("Order not found");
    return { order_id: orderId, status: order.status.status, paid: order.status.status === "paid" };
  },

  async uploadOrderPhoto(orderId: number, _file: File): Promise<{ ok: boolean; photo_url: string }> {
    await delay(80);
    const order = orders.get(orderId);
    if (!order) throw new Error("Order not found");
    return { ok: true, photo_url: `https://example.com/mock-photo/${orderId}.jpg` };
  },

  async startFull(orderId: number): Promise<void> {
    await delay(200);
    const order = orders.get(orderId);
    if (!order) throw new Error("Order not found");
    order.status.full_status = "queued";
    order.status.status = "full_queued";
    setTimeout(() => {
      const latest = orders.get(orderId);
      if (!latest) return;
      latest.status.full_status = "processing";
    }, 800);
    setTimeout(() => {
      const latest = orders.get(orderId);
      if (!latest) return;
      latest.status.full_status = "done";
      latest.status.status = "full_done";
      latest.status.full_url = "https://samplelib.com/lib/preview/mp4/sample-10s.mp4";
    }, 3200);
  },

  async getOrderStatus(orderId: number): Promise<OrderStatusResponse> {
    await delay(100);
    const order = orders.get(orderId);
    if (!order) throw new Error("Order not found");
    return order.status;
  }
};
