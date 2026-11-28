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
