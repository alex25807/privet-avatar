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
        { id: "avatar_casual_host", name: "Серьезный ведущий", default_voice_id: "voice_ru_m_1" },
        { id: "avatar_fun_cartoon", name: "Мульт персонаж", default_voice_id: "voice_ru_f_1" },
        { id: "avatar_soft_friendly", name: "Милый персонаж", default_voice_id: "voice_ru_f_2" }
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
