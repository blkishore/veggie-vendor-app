import { registerPlugin } from "@capacitor/core";
import { isNativePushSupported } from "./pushNotifications.js";

const AppMeta =
  typeof registerPlugin === "function" ? registerPlugin("AppMeta") : null;

function readNativeBridgeBuild() {
  if (typeof window === "undefined") return 0;
  try {
    const val = window.VeggieNativeApp?.getBuildNumber?.();
    const parsed = Number.parseInt(String(val ?? "").trim(), 10);
    return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
  } catch {
    return 0;
  }
}

function readNativeBridgeVersion() {
  if (typeof window === "undefined") return "";
  try {
    return String(window.VeggieNativeApp?.getVersionName?.() ?? "").trim();
  } catch {
    return "";
  }
}

export function compareSemver(a, b) {
  const pa = String(a ?? "").trim().replace(/^v/i, "").split(".").map((n) => Number.parseInt(n, 10));
  const pb = String(b ?? "").trim().replace(/^v/i, "").split(".").map((n) => Number.parseInt(n, 10));
  if (pa.some((n) => !Number.isFinite(n)) || pb.some((n) => !Number.isFinite(n))) {
    return null;
  }
  const len = Math.max(pa.length, pb.length);
  for (let i = 0; i < len; i += 1) {
    const va = pa[i] || 0;
    const vb = pb[i] || 0;
    if (va > vb) return 1;
    if (va < vb) return -1;
  }
  return 0;
}

export async function getNativeAppInfo() {
  let pluginBuild = 0;
  let pluginVersion = "";
  if (isNativePushSupported() && AppMeta && typeof AppMeta.getInfo === "function") {
    try {
      const info = await AppMeta.getInfo();
      const parsed = Number.parseInt(String(info?.buildNumber ?? "").trim(), 10);
      if (Number.isFinite(parsed) && parsed > 0) pluginBuild = parsed;
      if (info?.versionName) pluginVersion = String(info.versionName).trim();
    } catch {
      // Fall back cleanly to JS bridge / compile-time env vars
    }
  }
  const jsBuild = getCurrentAppBuild();
  const build = Math.max(jsBuild, pluginBuild);
  const version = pluginVersion || getCurrentAppVersion();
  return {
    currentBuild: build,
    currentVersion: version,
  };
}

export function getCurrentAppBuild(rawBuild) {
  if (rawBuild !== undefined) {
    const explicit = Number.parseInt(String(rawBuild ?? "").trim(), 10);
    return Number.isFinite(explicit) && explicit > 0 ? explicit : 0;
  }
  const src = typeof import.meta !== "undefined" ? import.meta.env?.VITE_APP_BUILD : undefined;
  const parsed = Number.parseInt(String(src ?? "").trim(), 10);
  const jsBuild = Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
  return Math.max(jsBuild, readNativeBridgeBuild());
}

export function getCurrentAppVersion(rawVersion) {
  if (rawVersion !== undefined) {
    const cleaned = String(rawVersion ?? "").trim();
    return cleaned || "1.0";
  }
  const nativeVer = readNativeBridgeVersion();
  const src = typeof import.meta !== "undefined" ? import.meta.env?.VITE_APP_VERSION : undefined;
  const cleaned = String(src ?? "").trim();
  return nativeVer || cleaned || "1.0";
}

export function evaluateUpdateAvailable(
  serverInfo,
  {
    currentBuild = getCurrentAppBuild(),
    currentVersion = getCurrentAppVersion(),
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
  const hasExplicitVersion = Boolean(currentVersion && currentVersion !== "1.0");
  const effectiveVersion = String(
    (hasExplicitVersion ? currentVersion : "") ||
      (effectiveBuild > 0 ? `1.0.${effectiveBuild}` : "1.0"),
  ).trim();
  const latestVersion = String(serverInfo.latest_version || (latestBuild > 0 ? `1.0.${latestBuild}` : "1.0")).trim();

  if (hasExplicitVersion && serverInfo.latest_version) {
    const cmp = compareSemver(effectiveVersion, latestVersion);
    if (cmp !== null && cmp >= 0) {
      return { updateAvailable: false };
    }
  }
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
    currentVersion: effectiveVersion,
    latestBuild,
    latestVersion,
    apkUrl: String(serverInfo.apk_url || ""),
    releaseNotes: serverInfo.release_notes || null,
    isNative: Boolean(isNative),
  };
}
