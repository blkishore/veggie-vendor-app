import { createContext, useContext, useState } from "react";
import { LANGUAGES, formatQuantityUnit, getLocalizedName, translate } from "../utils/localization.js";

export { LANGUAGES, formatQuantityUnit, getLocalizedName };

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

  function t(key, vars) {
    return translate(lang, key, vars);
  }

  return (
    <LanguageContext.Provider value={{ lang, setLang, t }}>
      {children}
    </LanguageContext.Provider>
  );
}

export function useLanguage() {
  const ctx = useContext(LanguageContext);
  if (!ctx) {
    return {
      lang: "en",
      setLang: () => {},
      t: (key, vars) => translate("en", key, vars),
    };
  }
  return ctx;
}
