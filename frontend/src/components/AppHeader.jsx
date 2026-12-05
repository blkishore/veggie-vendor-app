import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { LANGUAGES, useLanguage } from "../context/LanguageContext.jsx";
import NotificationBell from "./NotificationBell.jsx";

export default function AppHeader({ user, onLogout }) {
  const { lang, setLang, t } = useLanguage();
  const { pushBanner, dismissPushBanner, appUpdate, dismissAppUpdate } = useAuth();

  return (
    <>
      <header className="app-header">
        <Link className="app-brand" to="/" aria-label={t("app.homeAria")}>
          <span className="brand-mark" aria-hidden="true">🥬</span>
          <div className="brand-text">
            <span className="app-title">{t("app.title")}</span>
            <span className="app-subtitle">{t("app.subtitle")}</span>
          </div>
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
      {appUpdate?.updateAvailable && (
        <div className="update-banner" role="region" aria-label={t("update.availableTitle", { version: appUpdate.latestVersion })}>
          <div className="update-banner-main">
            <strong>🔄 {t("update.availableTitle", { version: appUpdate.latestVersion })}</strong>
            <span className="small-note">
              {appUpdate.releaseNotes
                ? appUpdate.releaseNotes
                : appUpdate.isNative
                  ? t("update.apkDesc")
                  : t("update.webDesc")}
              {appUpdate.currentVersion ? ` (v${appUpdate.currentVersion} #${appUpdate.currentBuild} → v${appUpdate.latestVersion} #${appUpdate.latestBuild})` : ""}
            </span>
          </div>
          <div className="update-banner-actions">
            {appUpdate.isNative && appUpdate.apkUrl ? (
              <a
                className="primary btn-compact"
                href={appUpdate.apkUrl}
                target="_blank"
                rel="noopener noreferrer"
                style={{ textDecoration: "none" }}
              >
                ⬇️ {t("update.downloadBtn")}
              </a>
            ) : (
              <button
                type="button"
                className="primary btn-compact"
                onClick={() => window.location.reload()}
              >
                🔄 {t("update.refreshBtn")}
              </button>
            )}
            {!appUpdate.forceUpdate && (
              <button
                type="button"
                className="ghost btn-compact"
                onClick={dismissAppUpdate}
              >
                {t("update.laterBtn")}
              </button>
            )}
          </div>
        </div>
      )}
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
