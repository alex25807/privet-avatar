import type { WizardStep } from "../types";

type EventPayload = {
  order_id?: number;
  step?: WizardStep;
  utm?: Record<string, string>;
};

type EventName =
  | "landing_cta_click"
  | "wizard_step_view"
  | "wizard_step_submit"
  | "preview_shown"
  | "payment_started"
  | "payment_success"
  | "video_ready"
  | "dropoff_step";

declare global {
  interface Window {
    dataLayer?: Array<Record<string, unknown>>;
  }
}

export const track = (event: EventName, payload: EventPayload = {}): void => {
  const data = { event, ...payload };
  window.dataLayer = window.dataLayer ?? [];
  window.dataLayer.push(data);
  if (import.meta.env.DEV) {
    // Keep analytics visible during local development.
    // eslint-disable-next-line no-console
    console.info("[analytics]", data);
  }
};
