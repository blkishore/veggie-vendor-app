import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "../api.js";
import {
  getLastRegisteredPushToken,
  registerDevicePushNotifications,
} from "../utils/pushNotifications.js";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [auth, setAuth] = useState(null);
  const [checkingSession, setCheckingSession] = useState(api.hasAuthToken());
  const [sessionError, setSessionError] = useState(null);
  const [pushBanner, setPushBanner] = useState(null);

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

  useEffect(() => {
    if (!auth?.user?.id || !api.hasAuthToken()) {
      return undefined;
    }
    let cleanup = () => {};
    let active = true;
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
      },
    }).then((fn) => {
      if (active) cleanup = fn;
      else fn?.();
    });
    return () => {
      active = false;
      cleanup();
    };
  }, [auth?.user?.id]);

  const login = useCallback((payload) => {
    if (payload?.token) {
      api.setAuthToken(payload.token);
    }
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
    setPushBanner(null);
    setSessionError(null);
  }, []);

  const updateProfile = useCallback((nextProfile) => {
    setAuth((previous) =>
      previous ? { ...previous, profile: { ...previous.profile, ...nextProfile } } : previous
    );
  }, []);

  const dismissPushBanner = useCallback(() => setPushBanner(null), []);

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
