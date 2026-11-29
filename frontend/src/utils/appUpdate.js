import { isNativePushSupported } from "./pushNotifications.js";

export function getCurrentAppBuild(rawBuild) {
  const src =
    rawBuild !== undefined
      ? rawBuild
      : typeof import.meta !== "undefined"
        ? import.meta.env?.VITE_APP_BUILD
        : undefined;
  const parsed = Number.parseInt(String(src ?? "").trim(), 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
}

export function getCurrentAppVersion(rawVersion) {
  const src =
    rawVersion !== undefined
      ? rawVersion
      : typeof import.meta !== "undefined"
        ? import.meta.env?.VITE_APP_VERSION
        : undefined;
  const cleaned = String(src ?? "").trim();
  return cleaned || "1.0";
}

export function evaluateUpdateAvailable(
  serverInfo,
  {
    currentBuild = getCurrentAppBuild(),
    isNative = isNativePushSupported(),
  } = {},
) {
  if (!serverInfo || typeof serverInfo !== "object") {
    return { updateAvailable: false };
  }
  const latestBuild = Number(serverInfo.latest_build || 0);
  const minSupported = Number(serverInfo.min_supported_build || 0);
  const effectiveBuild =
    currentBuild > 0 ? currentBuild : isNative ? 1 : 0;
  if (!Number.isFinite(latestBuild) || latestBuild <= 0 || effectiveBuild <= 0) {
    return { updateAvailable: false };
  }
  if (latestBuild <= effectiveBuild) {
    return { updateAvailable: false };
  }
  return {
    updateAvailable: true,
    forceUpdate: Boolean(minSupported > 0 && effectiveBuild < minSupported),
    currentBuild: effectiveBuild,
    latestBuild,
    latestVersion: String(serverInfo.latest_version || `1.0.${latestBuild}`),
    apkUrl: String(serverInfo.apk_url || ""),
    releaseNotes: serverInfo.release_notes || null,
    isNative: Boolean(isNative),
  };
}
