import { createContext, useContext, useEffect, useState } from "react";

const DARK_KEY = "vv_dark_mode";
const LOW_DATA_KEY = "vv_low_data_mode";

function readFlag(key) {
  if (typeof localStorage === "undefined") return false;
  try {
    return localStorage.getItem(key) === "1";
  } catch {
    return false;
  }
}

const PreferencesContext = createContext({
  darkMode: false,
  toggleDarkMode: () => {},
  lowDataMode: false,
  toggleLowDataMode: () => {},
});

export function PreferencesProvider({ children }) {
  const [darkMode, setDarkMode] = useState(() => readFlag(DARK_KEY));
  const [lowDataMode, setLowDataMode] = useState(() => readFlag(LOW_DATA_KEY));

  useEffect(() => {
    if (typeof document !== "undefined") {
      document.documentElement.dataset.theme = darkMode ? "dark" : "light";
    }
    if (typeof localStorage !== "undefined") {
      try {
        localStorage.setItem(DARK_KEY, darkMode ? "1" : "0");
      } catch {
        // Ignore storage errors in restricted environments
      }
    }
  }, [darkMode]);

  useEffect(() => {
    if (typeof document !== "undefined") {
      document.documentElement.dataset.lowData = lowDataMode ? "true" : "false";
    }
    if (typeof localStorage !== "undefined") {
      try {
        localStorage.setItem(LOW_DATA_KEY, lowDataMode ? "1" : "0");
      } catch {
        // Ignore storage errors in restricted environments
      }
    }
  }, [lowDataMode]);

  return (
    <PreferencesContext.Provider
      value={{
        darkMode,
        toggleDarkMode: () => setDarkMode((prev) => !prev),
        lowDataMode,
        toggleLowDataMode: () => setLowDataMode((prev) => !prev),
      }}
    >
      {children}
    </PreferencesContext.Provider>
  );
}

export function usePreferences() {
  return useContext(PreferencesContext);
}
