export const endpoints = {
  videoAssets: "/api/video-assets",
  refreshVideoAssets: "/api/video-assets/refresh",
  createOrder: "/api/orders",
  updateOrder: (orderId: number) => `/api/orders/${orderId}`,
  startPreview: (orderId: number) => `/api/orders/${orderId}/preview`,
  orderStatus: (orderId: number) => `/api/orders/${orderId}/status`,
  startPayment: (orderId: number) => `/api/orders/${orderId}/payment`,
  paymentStatus: (orderId: number) => `/api/orders/${orderId}/payment/status`,
  startFull: (orderId: number) => `/api/orders/${orderId}/full`,
  ttsPreview: (orderId: number) => `/api/orders/${orderId}/tts-preview`,
  uploadPhoto: (orderId: number) => `/api/orders/${orderId}/photo`,
  orderPhoto: (orderId: number) => `/api/orders/${orderId}/photo`
};
