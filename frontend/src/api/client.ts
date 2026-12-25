import { config } from "../config";
import type { OrderPayload, OrderStatusResponse, PaymentStatusResponse, VideoAssetsResponse } from "../types";
import { endpoints } from "./contracts";
import { mockApi } from "./mockApi";

type HttpMethod = "GET" | "POST" | "PATCH";

const uploadPhoto = async (orderId: number, file: File): Promise<{ ok: boolean; photo_url: string }> => {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 30000);
  try {
    const form = new FormData();
    form.append("file", file);
    const response = await fetch(`${config.apiBaseUrl}${endpoints.uploadPhoto(orderId)}`, {
      method: "POST",
      signal: controller.signal,
      body: form
    });
    if (!response.ok) {
      let detail = `API error: ${response.status}`;
      try {
        const body = (await response.json()) as { detail?: string };
        if (typeof body.detail === "string" && body.detail) {
          detail = body.detail;
        }
      } catch {
        // keep status message
      }
      throw new Error(detail);
    }
    return (await response.json()) as { ok: boolean; photo_url: string };
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new Error("timeout");
    }
    throw error;
  } finally {
    clearTimeout(timeout);
  }
};

const request = async <T>(path: string, method: HttpMethod, body?: unknown): Promise<T> => {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10000);
  try {
    const response = await fetch(`${config.apiBaseUrl}${path}`, {
      method,
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json"
      },
      body: body ? JSON.stringify(body) : undefined
    });

    if (!response.ok) {
      throw new Error(`API error: ${response.status}`);
    }

    return (await response.json()) as T;
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new Error("timeout");
    }
    throw error;
  } finally {
    clearTimeout(timeout);
  }
};

const pollUntil = async (
  orderId: number,
  key: "preview_status" | "full_status",
  timeoutMs: number
): Promise<OrderStatusResponse> => {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    const status = await api.getOrderStatus(orderId);
    const state = status[key];
    if (state === "done" || state === "failed") {
      return status;
    }
    await new Promise((resolve) => setTimeout(resolve, 1400));
  }
  throw new Error("timeout");
};

const pollPaymentUntilPaid = async (orderId: number, timeoutMs: number): Promise<PaymentStatusResponse> => {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    const status = await api.getPaymentStatus(orderId);
    if (status.paid) {
      return status;
    }
    await new Promise((resolve) => setTimeout(resolve, 1200));
  }
  throw new Error("timeout");
};

export const api = config.useMockApi
  ? {
      getVideoAssets: mockApi.getVideoAssets,
      refreshVideoAssets: mockApi.getVideoAssets,
      createOrder: mockApi.createOrder,
      updateOrder: mockApi.updateOrder,
      startPreview: mockApi.startPreview,
      getOrderStatus: mockApi.getOrderStatus,
      startPayment: mockApi.startPayment,
      getPaymentStatus: mockApi.getPaymentStatus,
      startFull: mockApi.startFull,
      uploadOrderPhoto: mockApi.uploadOrderPhoto,
      pollPreview: (orderId: number) => pollUntil(orderId, "preview_status", 180000),
      pollFull: (orderId: number) => pollUntil(orderId, "full_status", 600000),
      pollPayment: (orderId: number) => pollPaymentUntilPaid(orderId, 30000)
    }
  : {
      getVideoAssets: () => request<VideoAssetsResponse>(endpoints.videoAssets, "GET"),
      refreshVideoAssets: () => request<VideoAssetsResponse>(endpoints.refreshVideoAssets, "POST"),
      createOrder: () => request<{ order_id: number }>(endpoints.createOrder, "POST"),
      updateOrder: (orderId: number, payload: Partial<OrderPayload>) =>
        request<void>(endpoints.updateOrder(orderId), "PATCH", payload),
      startPreview: (orderId: number) => request<void>(endpoints.startPreview(orderId), "POST"),
      getOrderStatus: (orderId: number) =>
        request<OrderStatusResponse>(endpoints.orderStatus(orderId), "GET"),
      startPayment: (orderId: number) =>
        request<{ payment_url: string }>(endpoints.startPayment(orderId), "POST"),
      getPaymentStatus: (orderId: number) =>
        request<PaymentStatusResponse>(endpoints.paymentStatus(orderId), "GET"),
      startFull: (orderId: number) => request<void>(endpoints.startFull(orderId), "POST"),
      uploadOrderPhoto: (orderId: number, file: File) => uploadPhoto(orderId, file),
      pollPreview: (orderId: number) => pollUntil(orderId, "preview_status", 180000),
      pollFull: (orderId: number) => pollUntil(orderId, "full_status", 600000),
      pollPayment: (orderId: number) => pollPaymentUntilPaid(orderId, 30000)
    };
