import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "../api.js";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [auth, setAuth] = useState(null);
  const [checkingSession, setCheckingSession] = useState(api.hasAuthToken());
  const [sessionError, setSessionError] = useState(null);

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

  const login = useCallback((payload) => {
    if (payload?.token) {
      api.setAuthToken(payload.token);
    }
    setSessionError(null);
    setAuth(payload);
  }, []);

  const logout = useCallback(() => {
    api.setAuthToken(null);
    setAuth(null);
    setSessionError(null);
  }, []);

  const updateProfile = useCallback((nextProfile) => {
    setAuth((previous) =>
      previous ? { ...previous, profile: { ...previous.profile, ...nextProfile } } : previous
    );
  }, []);

  return (
    <AuthContext.Provider
      value={{ auth, checkingSession, sessionError, login, logout, updateProfile }}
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
