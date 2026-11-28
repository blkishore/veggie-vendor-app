import { createContext, useContext, useState } from "react";
import { LANGUAGES, getLocalizedName } from "../utils/localization.js";

export { LANGUAGES, getLocalizedName };

const LanguageContext = createContext(null);

export function LanguageProvider({ children }) {
  const [lang, setLangState] = useState(() =>
    typeof localStorage !== "undefined" ? localStorage.getItem("appLang") || "en" : "en"
  );

  function setLang(next) {
    setLangState(next);
    if (typeof localStorage !== "undefined") {
      localStorage.setItem("appLang", next);
    }
  }

  return (
    <LanguageContext.Provider value={{ lang, setLang }}>
      {children}
    </LanguageContext.Provider>
  );
}

export function useLanguage() {
  const ctx = useContext(LanguageContext);
  if (!ctx) {
    return { lang: "en", setLang: () => {} };
  }
  return ctx;
}
