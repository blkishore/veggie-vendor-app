import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { evaluateUpdateAvailable, getCurrentAppBuild, getCurrentAppVersion, getNativeAppInfo } from "../utils/appUpdate.js";
import {
  getLastRegisteredPushToken,
  notifyBrowserIfPermitted,
  registerDevicePushNotifications,
} from "../utils/pushNotifications.js";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [auth, setAuth] = useState(null);
  const [checkingSession, setCheckingSession] = useState(api.hasAuthToken());
  const [sessionError, setSessionError] = useState(null);
  const [pushBanner, setPushBanner] = useState(null);
  const [messages, setMessages] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [messageChannels, setMessageChannels] = useState({ in_app: true });
  const [appUpdate, setAppUpdate] = useState(null);
  const [appVersionInfo, setAppVersionInfo] = useState(null);
  const [installedAppMeta, setInstalledAppMeta] = useState(() => ({
    build: getCurrentAppBuild(),
    version: getCurrentAppVersion(),
  }));
  const dismissedBuildRef = useRef(0);
  const seenMsgIdsRef = useRef(null);

  const refreshMessages = useCallback(async () => {
    if (!api.hasAuthToken()) return;
    try {
      const res = await api.getMessages();
      const list = Array.isArray(res?.messages) ? res.messages : [];
      setMessages(list);
      setUnreadCount(Number(res?.unread_count || 0));
      if (res?.channels) setMessageChannels(res.channels);

      if (seenMsgIdsRef.current === null) {
        seenMsgIdsRef.current = new Set(list.map((m) => m.id));
      } else {
        const newestUnread = list.find(
          (m) => !m.is_read && !seenMsgIdsRef.current.has(m.id)
        );
        for (const m of list) seenMsgIdsRef.current.add(m.id);
        if (newestUnread) {
          setPushBanner({ title: newestUnread.title, body: newestUnread.body });
          notifyBrowserIfPermitted(newestUnread.title, newestUnread.body);
        }
      }
    } catch {
      // Non-blocking message refresh
    }
  }, []);

  const markMessageRead = useCallback(async (messageId) => {
    try {
      await api.markMessageRead(messageId);
      setMessages((prev) =>
        prev.map((m) => (m.id === messageId ? { ...m, is_read: true } : m))
      );
      setUnreadCount((prev) => Math.max(0, prev - 1));
    } catch {
      // Non-blocking
    }
  }, []);

  const markAllMessagesRead = useCallback(async () => {
    try {
      await api.markAllMessagesRead();
      setMessages((prev) => prev.map((m) => ({ ...m, is_read: true })));
      setUnreadCount(0);
    } catch {
      // Non-blocking
    }
  }, []);

  useEffect(() => {
    let active = true;
    async function restoreSession() {
      if (!api.hasAuthToken()) {
        setCheckingSession(false);
        return;
      }

      try {
        const payload = await api.me();
        if (active) setAuth(payload);
      } catch (error) {
        if (!active) return;
        if (error.status === 401) {
          api.setAuthToken(null);
        } else {
          setSessionError(error.message);
        }
      } finally {
        if (active) setCheckingSession(false);
      }
    }

    restoreSession();
    return () => {
      active = false;
    };
  }, []);

  const refreshAppVersion = useCallback(async (fresh = false) => {
    try {
      const [serverInfo, nativeMeta] = await Promise.all([
        api.getAppVersion(fresh),
        getNativeAppInfo(),
      ]);
      if (nativeMeta) {
        setInstalledAppMeta({
          build: nativeMeta.currentBuild || getCurrentAppBuild(),
          version: nativeMeta.currentVersion || getCurrentAppVersion(),
        });
      }
      setAppVersionInfo(serverInfo);
      const evaluated = evaluateUpdateAvailable(serverInfo, nativeMeta || {});
      if (
        evaluated.updateAvailable &&
        (fresh || evaluated.forceUpdate || dismissedBuildRef.current !== evaluated.latestBuild)
      ) {
        if (fresh) dismissedBuildRef.current = 0;
        setAppUpdate(evaluated);
      } else {
        setAppUpdate(null);
      }
      return serverInfo;
    } catch {
      return null;
    }
  }, []);

  useEffect(() => {
    refreshAppVersion(false);
    function handleVisibility() {
      if (typeof document !== "undefined" && document.visibilityState === "visible") {
        refreshAppVersion(false);
      }
    }
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", handleVisibility);
    }
    return () => {
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", handleVisibility);
      }
    };
  }, [refreshAppVersion]);

  useEffect(() => {
    if (!auth?.user?.id || !api.hasAuthToken()) {
      seenMsgIdsRef.current = null;
      return undefined;
    }
    let cleanup = () => {};
    let active = true;
    refreshMessages();
    const pollId = setInterval(() => {
      if (typeof document === "undefined" || document.visibilityState === "visible") {
        refreshMessages();
      }
    }, 20000);

    registerDevicePushNotifications({
      onToken: (token, platform) => {
        if (!active) return;
        api
          .registerPushToken({
            token,
            platform,
            device_name: typeof navigator !== "undefined" ? navigator.userAgent?.slice(0, 80) : "android",
          })
          .catch(() => {});
      },
      onNotification: (notification) => {
        if (!active) return;
        const title = notification?.title || "";
        const body = notification?.body || "";
        if (title || body) {
          setPushBanner({ title, body });
        }
        refreshMessages();
      },
    }).then((fn) => {
      if (active) cleanup = fn;
      else fn?.();
    });
    return () => {
      active = false;
      clearInterval(pollId);
      cleanup();
    };
  }, [auth?.user?.id, refreshMessages]);

  const login = useCallback((payload) => {
    if (payload?.token) {
      api.setAuthToken(payload.token);
    }
    seenMsgIdsRef.current = null;
    setSessionError(null);
    setAuth(payload);
  }, []);

  const logout = useCallback(() => {
    const token = getLastRegisteredPushToken();
    if (api.hasAuthToken()) {
      api.unregisterPushToken(token).catch(() => {});
    }
    api.setAuthToken(null);
    setAuth(null);
    setMessages([]);
    setUnreadCount(0);
    seenMsgIdsRef.current = null;
    setPushBanner(null);
    setSessionError(null);
  }, []);

  const updateProfile = useCallback((nextProfile) => {
    setAuth((previous) =>
      previous ? { ...previous, profile: { ...previous.profile, ...nextProfile } } : previous
    );
  }, []);

  const dismissPushBanner = useCallback(() => setPushBanner(null), []);
  const dismissAppUpdate = useCallback(() => {
    setAppUpdate((prev) => {
      if (prev?.forceUpdate) return prev;
      if (prev?.latestBuild) dismissedBuildRef.current = prev.latestBuild;
      return null;
    });
  }, []);

  return (
    <AuthContext.Provider
      value={{
        auth,
        checkingSession,
        sessionError,
        login,
        logout,
        updateProfile,
        pushBanner,
        dismissPushBanner,
        appUpdate,
        appVersionInfo,
        installedAppMeta,
        refreshAppVersion,
        dismissAppUpdate,
        messages,
        unreadCount,
        messageChannels,
        refreshMessages,
        markMessageRead,
        markAllMessagesRead,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context;
}
