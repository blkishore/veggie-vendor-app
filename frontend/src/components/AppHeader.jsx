import { Link } from "react-router-dom";
import { LANGUAGES, useLanguage } from "../context/LanguageContext.jsx";

export default function AppHeader({ user, onLogout }) {
  const { lang, setLang, t } = useLanguage();

  return (
    <header className="app-header">
      <Link className="app-brand" to="/" aria-label={t("app.homeAria")}>
        <span className="brand-mark" aria-hidden="true">🥬</span>
        <span>
          <span className="app-title">{t("app.title")}</span>
          <span className="app-subtitle">{t("app.subtitle")}</span>
        </span>
      </Link>
      <div className="topbar-actions">
        <div className="lang-switcher" role="group" aria-label={t("app.languageAria")}>
          {LANGUAGES.map((entry) => (
            <button
              key={entry.code}
              type="button"
              className={`lang-btn${lang === entry.code ? " active" : ""}`}
              onClick={() => setLang(entry.code)}
            >
              {entry.label}
            </button>
          ))}
        </div>
        {user && (
          <button className="ghost" type="button" onClick={onLogout}>
            {t("common.signOut")}
          </button>
        )}
      </div>
    </header>
  );
}
