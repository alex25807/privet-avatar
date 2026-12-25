export type Tone = "neutral" | "young" | "business";
export type Theme = "baroque" | "classic";

export type WizardStep =
  | "recipient"
  | "occasion"
  | "style"
  | "avatar"
  | "description"
  | "preview"
  | "payment"
  | "done";

export type OrderPayload = {
  recipient: string;
  occasion: string;
  style: string;
  avatar: string;
  voice: string;
  description: string;
};

export type ApiStatus = "queued" | "processing" | "done" | "failed";

export type OrderStatusResponse = {
  order_id: number;
  status: string;
  preview_status: ApiStatus | null;
  full_status: ApiStatus | null;
  preview_url: string | null;
  preview_text?: string | null;
  full_url: string | null;
  full_text?: string | null;
  is_demo_result?: boolean;
  error?: string | null;
};

export type PaymentStatusResponse = {
  order_id: number;
  status: string;
  paid: boolean;
};

export type AvatarOption = {
  id: string;
  name: string;
  default_voice_id?: string | null;
  description?: string | null;
  tags?: string[] | null;
  category?: string | null;
  emoji?: string | null;
  gradient?: string | null;
  featured?: boolean;
  is_custom_photo?: boolean;
};

export type VoiceOption = {
  id: string;
  name: string;
  language?: string | null;
  gender?: string | null;
};

export type VideoAssetsResponse = {
  avatars: AvatarOption[];
  voices: VoiceOption[];
};
