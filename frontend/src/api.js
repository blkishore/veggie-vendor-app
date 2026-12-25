const BASE = (typeof import.meta !== "undefined" && import.meta.env?.VITE_API_BASE) || "/api";
const storage = typeof localStorage !== "undefined" ? localStorage : null;
let authToken = storage?.getItem("authToken") || null;

const errorMessages = {
  invalid_credentials: "That phone number and password don't match. Please try again.",
  authorization_required: "Please sign in to continue.",
  invalid_token: "Your session has expired. Please sign in again.",
  user_not_found: "We couldn't find your account. Please sign in again.",
  forbidden: "You don't have permission to do that.",
  product_unavailable: "One of the products in this order is no longer available. Review your order and try again.",
  insufficient_stock: "One of the items doesn't have enough stock left. Lower the quantity and try again.",
  product_not_found: "That product is no longer in the catalog. Refresh the list and try again.",
  vendor_not_found: "That vendor is no longer available. Choose another vendor and try again.",
  buyer_not_found: "We couldn't find that customer. Refresh the list and try again.",
  order_not_found: "We couldn't find that order. Refresh the page and try again.",
  demand_request_not_found: "We couldn't find that pre-order request. Refresh and try again.",
  invalid_transition: "That order status can't be changed like that anymore. Refresh to see the latest status.",
  invalid_mode: "Please choose a valid option and try again.",
  invalid_status: "Please choose a valid status.",
  "phone already registered": "That phone number is already registered. Try signing in instead.",
  "phone and password are required": "Enter your phone number and password to continue.",
  "name, phone, password and role are required": "Complete all required fields to create your account.",
  "product_id and price are required": "Choose a product and enter its price.",
  "Product does not exist": "That product is no longer in the catalog. Refresh the list and try again.",
};

export class ApiError extends Error {
  constructor(message, status, code) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

function setAuthToken(token) {
  authToken = token;
  if (!storage) return;
  if (token) {
    storage.setItem("authToken", token);
  } else {
    storage.removeItem("authToken");
  }
}

function getErrorMessage(body, status) {
  const code = body?.error;
  if (code && errorMessages[code]) return errorMessages[code];
  if (body?.message) return body.message;
  if (status >= 500) return "Something went wrong on our end. Please try again in a moment.";
  if (status === 403) return "You don't have permission to do that.";
  if (status === 401) return "Your session has expired. Please sign in again.";
  if (status === 404) return "We couldn't find what you asked for. Refresh the page and try again.";
  if (typeof code === "string" && code.includes(" ")) return code;
  return "We couldn't complete that request. Check the details and try again.";
}

async function request(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;
  const headers = {
    ...(isFormData ? {} : { "Content-Type": "application/json" }),
    ...(authToken ? { Authorization: `Bearer ${authToken}` } : {}),
    ...(options.headers || {}),
  };

  let res;
  try {
    res = await fetch(`${BASE}${path}`, {
      ...options,
      ...(method === "GET" && !options.cache ? { cache: "no-store" } : {}),
      headers,
    });
  } catch (error) {
    if (error instanceof TypeError) {
      throw new ApiError("We couldn't connect to the service. Check your connection and try again.");
    }
    throw error;
  }

  const responseText = await res.text();
  let body = null;
  if (responseText) {
    try {
      body = JSON.parse(responseText);
    } catch {
      if (res.ok) {
        throw new ApiError("The service returned an unreadable response.", res.status);
      }
    }
  }
  if (!res.ok) {
    throw new ApiError(getErrorMessage(body, res.status), res.status, body?.error);
  }
  return body;
}

export const api = {
  setAuthToken,
  hasAuthToken: () => Boolean(authToken),
  login: (credentials) => request("/auth/login", { method: "POST", body: JSON.stringify(credentials) }),
  register: (data) => request("/auth/register", { method: "POST", body: JSON.stringify(data) }),
  me: () => request("/auth/me"),
  requestPasswordReset: (phone, role = null) =>
    request("/auth/reset-password/request", {
      method: "POST",
      body: JSON.stringify(role ? { phone, role } : { phone }),
    }),
  confirmPasswordReset: (payload) =>
    request("/auth/reset-password/confirm", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  changePassword: (payload) =>
    request("/auth/change-password", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listVendors: () => request("/vendors"),
  listNearbyVendors: (lat, lng, radius_km = 5) =>
    request(`/vendors/nearby?lat=${lat}&lng=${lng}&radius_km=${radius_km}`),
  listBuyers: () => request("/buyers"),
  getProducts: () => request("/products"),
  createProduct: (payload) =>
    request("/products", { method: "POST", body: JSON.stringify(payload) }),
  getVendor: (vendorId) => request(`/vendors/${vendorId}`),
  updateVendor: (vendorId, payload) =>
    request(`/vendors/${vendorId}`, { method: "PATCH", body: JSON.stringify(payload) }),
  uploadVendorPaymentQrFile: (vendorId, file) => {
    const form = new FormData();
    form.append("file", file);
    return request(`/vendors/${vendorId}/payment-qr`, { method: "POST", body: form });
  },
  setVendorPaymentQrUrl: (vendorId, url) =>
    request(`/vendors/${vendorId}/payment-qr`, {
      method: "POST",
      body: JSON.stringify({ url }),
    }),
  deleteVendorPaymentQr: (vendorId) =>
    request(`/vendors/${vendorId}/payment-qr`, { method: "DELETE" }),

  addStockEntry: (payload) =>
    request("/stock", { method: "POST", body: JSON.stringify(payload) }),
  copyPreviousStock: (vendorId, payload = {}) =>
    request(`/vendors/${vendorId}/stock/copy-previous`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getVendorQrUrl: (vendorId, baseUrl) =>
    `${BASE}/vendors/${vendorId}/qr.svg${baseUrl ? `?base_url=${encodeURIComponent(baseUrl)}` : ""}`,
  getStock: (vendorId, date) =>
    request(`/vendors/${vendorId}/stock?date=${date}`),
  getSummary: (vendorId, date) =>
    request(`/vendors/${vendorId}/summary?date=${date}`),

  matchProducts: (text) =>
    request("/match-products", { method: "POST", body: JSON.stringify({ text }) }),
  submitDemand: (payload) =>
    request("/demand", { method: "POST", body: JSON.stringify(payload) }),
  getMyDemand: () => request("/demand"),
  createOrder: (payload) =>
    request("/orders", { method: "POST", body: JSON.stringify(payload) }),
  getMyOrders: () => request("/orders"),
  getVendorCatalog: (vendorId) => request(`/vendors/${vendorId}/catalog`),
  upsertVendorProduct: (vendorId, payload) =>
    request(`/vendors/${vendorId}/catalog`, {
      method: "POST",
      body: typeof FormData !== "undefined" && payload instanceof FormData
        ? payload
        : JSON.stringify(payload),
    }),
  vendorChatCatalog: (vendorId, payload) =>
    request(`/vendors/${vendorId}/chat-catalog`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  customerChatOrder: (payload) =>
    request("/customer/chat-order", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  transcribeVoice: (audioBlob, lang = "") => {
    const form = new FormData();
    const ext = audioBlob?.type?.includes("mp4")
      ? "m4a"
      : audioBlob?.type?.includes("ogg")
        ? "ogg"
        : "webm";
    form.append("audio", audioBlob, `voice.${ext}`);
    if (lang) form.append("lang", lang);
    return request("/voice/transcribe", {
      method: "POST",
      body: form,
    });
  },
  vendorVisionScan: (vendorId, file, mode = "auto", savePhoto = true) => {
    const form = new FormData();
    form.append("file", file);
    form.append("mode", mode);
    form.append("save_photo", savePhoto ? "true" : "false");
    return request(`/vendors/${vendorId}/vision-scan`, {
      method: "POST",
      body: form,
    });
  },
  vendorVisionApply: (vendorId, payload) =>
    request(`/vendors/${vendorId}/vision-apply`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  registerPushToken: (payload) =>
    request("/notifications/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  unregisterPushToken: (token) =>
    request("/notifications/register", {
      method: "DELETE",
      body: JSON.stringify(token ? { token } : {}),
    }),
  getNotificationStatus: () => request("/notifications/status"),
  sendTestPush: () =>
    request("/notifications/test", {
      method: "POST",
    }),
  getMessages: (unreadOnly = false) =>
    request(`/messages${unreadOnly ? "?unread_only=true" : ""}`),
  markMessageRead: (messageId) =>
    request(`/messages/${messageId}/read`, { method: "PATCH" }),
  markAllMessagesRead: () =>
    request("/messages/read-all", { method: "POST" }),
  sendOrderMessage: (payload) =>
    request("/messages/send", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getStorageStatus: () => request("/storage/status"),
  getVendorOrders: (vendorId) => request(`/vendors/${vendorId}/orders`),
  updateOrderStatus: (orderId, status, extra = {}) =>
    request(`/orders/${orderId}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status, ...extra }),
    }),
  updateOrderTracking: (orderId, payload) =>
    request(`/orders/${orderId}/tracking`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  trackOrderPublic: (trackingCode) =>
    request(`/track/${encodeURIComponent(trackingCode)}`),
  getVendorDemand: (vendorId, date) =>
    request(`/vendors/${vendorId}/demand?date=${date}`),
  getProcurementList: (vendorId, date) =>
    request(`/vendors/${vendorId}/procurement-list?date=${date}`),
  confirmDemand: (requestId, tokenPaid) =>
    request(`/demand/${requestId}/confirm`, {
      method: "PATCH",
      body: JSON.stringify({ token_paid: tokenPaid }),
    }),
  getTransactions: (vendorId) => request(`/vendors/${vendorId}/transactions`),
  recordTransaction: (payload) =>
    request("/transactions", { method: "POST", body: JSON.stringify(payload) }),
  getVendorPhotos: (vendorId) => request(`/vendors/${vendorId}/photos`),
  uploadVendorPhotoFile: (vendorId, file, caption = "") => {
    const form = new FormData();
    form.append("file", file);
    if (caption) form.append("caption", caption);
    return request(`/vendors/${vendorId}/photos`, { method: "POST", body: form });
  },
  addVendorPhotoUrl: (vendorId, url, caption = "") =>
    request(`/vendors/${vendorId}/photos`, {
      method: "POST",
      body: JSON.stringify({ url, caption }),
    }),
  deleteVendorPhoto: (vendorId, photoId) =>
    request(`/vendors/${vendorId}/photos/${photoId}`, { method: "DELETE" }),
  askAssistant: (vendorId, question, threadId = null) =>
    request(`/vendors/${vendorId}/assistant`, {
      method: "POST",
      body: JSON.stringify({ question, ...(threadId ? { thread_id: threadId } : {}) }),
    }),
  resumeAssistant: (vendorId, threadId, approved, tokenPaid = false) =>
    request(`/vendors/${vendorId}/assistant/resume`, {
      method: "POST",
      body: JSON.stringify({ thread_id: threadId, approved, token_paid: tokenPaid }),
    }),
  streamAssistant: async (vendorId, question, onEvent) => {
    let res;
    try {
      res = await fetch(`${BASE}/vendors/${vendorId}/assistant/stream`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(authToken ? { Authorization: `Bearer ${authToken}` } : {}),
        },
        body: JSON.stringify({ question }),
      });
    } catch (error) {
      if (error instanceof TypeError) {
        throw new ApiError("We couldn't connect to the service. Check your connection and try again.");
      }
      throw error;
    }
    if (!res.ok) {
      let body = null;
      try { body = await res.json(); } catch {}
      throw new ApiError(getErrorMessage(body, res.status), res.status, body?.error);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split("\n\n");
      buffer = frames.pop() || "";
      for (const frame of frames) {
        let eventName = "message";
        let dataLine = "";
        for (const line of frame.split("\n")) {
          if (line.startsWith("event:")) eventName = line.slice(6).trim();
          else if (line.startsWith("data:")) dataLine += line.slice(5).trim();
        }
        if (dataLine) {
          onEvent(eventName, JSON.parse(dataLine));
        }
      }
    }
  },
  getAnomalies: (vendorId) => request(`/vendors/${vendorId}/anomalies`),
  getEvaluation: (vendorId) => request(`/vendors/${vendorId}/eval`),
  getWeeklySummary: (vendorId) => request(`/vendors/${vendorId}/weekly-summary`),
  listVendorCredits: (vendorId) => request(`/vendors/${vendorId}/credits`),
  createVendorCredit: (vendorId, payload) =>
    request(`/vendors/${vendorId}/credits`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  payVendorCredit: (vendorId, creditId, mode = "cash") =>
    request(`/vendors/${vendorId}/credits/${creditId}/pay`, {
      method: "POST",
      body: JSON.stringify({ mode }),
    }),
  submitSupportFeedback: (payload) =>
    request("/support/feedback", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getMySupportFeedback: () => request("/support/feedback"),
  getAppVersion: (fresh = false) => request(fresh ? "/app-version?fresh=1" : "/app-version"),
  getMarketPrice: (name, unit = "") => {
    const qs = new URLSearchParams({ name: String(name || "") });
    if (unit) qs.set("unit", unit);
    return request(`/market-prices?${qs.toString()}`);
  },
  lookupProduceImage: (name, category = "vegetable") => {
    const qs = new URLSearchParams({
      name: String(name || ""),
      category: String(category || "vegetable"),
    });
    return request(`/produce-images/lookup?${qs.toString()}`);
  },
  resolveAssetUrl: (url) => {
    if (!url) return "";
    if (url.startsWith("http://") || url.startsWith("https://")) return url;
    if (url.startsWith("/api/") && BASE.startsWith("http")) {
      return `${BASE.replace(/\/api\/?$/, "")}${url}`;
    }
    return url;
  },
};

export function formatINR(amount) {
  const value = Number(amount);
  if (!Number.isFinite(value)) return "—";
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(value);
}

export function todayISO(offsetDays = 0) {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}
