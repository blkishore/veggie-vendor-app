import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { LANGUAGES, useLanguage } from "../context/LanguageContext.jsx";
import NotificationBell from "./NotificationBell.jsx";

export default function AppHeader({ user, onLogout }) {
  const { lang, setLang, t } = useLanguage();
  const { pushBanner, dismissPushBanner } = useAuth();

  return (
    <>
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
          {user && <NotificationBell />}
          {user && (
            <Link
              className="ghost chat-speak-btn"
              style={{ textDecoration: "none" }}
              to="/support"
            >
              💬 {t("support.navShort")}
            </Link>
          )}
          {user && (
            <button className="ghost" type="button" onClick={onLogout}>
              {t("common.signOut")}
            </button>
          )}
        </div>
      </header>
      {pushBanner && (
        <div
          className="status-message success"
          role="status"
          style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "10px", marginBottom: "14px" }}
        >
          <span><strong>{pushBanner.title}</strong>{pushBanner.body ? ` — ${pushBanner.body}` : ""}</span>
          <button type="button" className="ghost small" onClick={dismissPushBanner}>✕</button>
        </div>
      )}
    </>
  );
}
