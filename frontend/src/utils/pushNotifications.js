import { Capacitor } from "@capacitor/core";
import { PushNotifications } from "@capacitor/push-notifications";

let lastRegisteredToken = null;

/**
 * Return True when running inside a Capacitor native shell (Android/iOS).
 */
export function isNativePushSupported() {
  return (
    typeof window !== "undefined" &&
    typeof Capacitor?.isNativePlatform === "function" &&
    Capacitor.isNativePlatform()
  );
}

/**
 * Return the most recent FCM/APNs device token registered in this session.
 */
export function getLastRegisteredPushToken() {
  return lastRegisteredToken;
}

/**
 * Show a browser Notification when running on web and permission is already granted.
 */
export function notifyBrowserIfPermitted(title, body) {
  if (
    isNativePushSupported() ||
    typeof window === "undefined" ||
    typeof Notification === "undefined" ||
    Notification.permission !== "granted"
  ) {
    return;
  }
  try {
    new Notification(title || "Veggie Vendor", {
      body: body || "",
      icon: "/pwa-192.png",
    });
  } catch {
    // Non-fatal in browsers disallowing direct Notification constructor
  }
}

/**
 * Initialize Capacitor Firebase Cloud Messaging registration and listeners.
 * Returns a cleanup callback (safe no-op when running in web browser / SSR).
 */
export async function registerDevicePushNotifications({
  onToken,
  onNotification,
  onAction,
} = {}) {
  if (!isNativePushSupported()) {
    return () => {};
  }

  const handles = [];
  try {
    try {
      await PushNotifications.createChannel?.({
        id: "veggie_alerts",
        name: "Order & Store Alerts",
        description: "New customer orders, status updates, and payment confirmations",
        importance: 5,
        visibility: 1,
        sound: "default",
        vibration: true,
      });
    } catch {
      // createChannel is Android-only
    }

    let permStatus = await PushNotifications.checkPermissions();
    if (permStatus.receive === "prompt") {
      permStatus = await PushNotifications.requestPermissions();
    }
    if (permStatus.receive !== "granted") {
      return () => {};
    }

    handles.push(
      await PushNotifications.addListener("registration", (token) => {
        if (token?.value) {
          lastRegisteredToken = token.value;
          onToken?.(token.value, Capacitor.getPlatform?.() || "android");
        }
      }),
    );

    handles.push(
      await PushNotifications.addListener("registrationError", (err) => {
        if (typeof console !== "undefined") {
          console.warn("FCM registration failed:", err);
        }
      }),
    );

    handles.push(
      await PushNotifications.addListener("pushNotificationReceived", (notification) => {
        onNotification?.(notification);
      }),
    );

    handles.push(
      await PushNotifications.addListener("pushNotificationActionPerformed", (action) => {
        onAction?.(action);
      }),
    );

    await PushNotifications.register();
  } catch {
    // Non-fatal: web PWA or missing google-services.json skips native FCM cleanly.
  }

  return () => {
    for (const handle of handles) {
      handle?.remove?.();
    }
  };
}
