import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { LANGUAGES, useLanguage } from "../context/LanguageContext.jsx";
import { usePreferences } from "../context/PreferencesContext.jsx";
import { getCurrentAppBuild, getCurrentAppVersion } from "../utils/appUpdate.js";
import { fallbackBackPath, getNavConfig } from "../utils/navigation.js";
import NotificationBell from "./NotificationBell.jsx";

export default function AppHeader({ user, onLogout }) {
  const { lang, setLang, t } = useLanguage();
  const { darkMode, toggleDarkMode, lowDataMode, toggleLowDataMode } = usePreferences();
  const {
    auth,
    pushBanner,
    dismissPushBanner,
    appUpdate,
    dismissAppUpdate,
    appVersionInfo,
    installedAppMeta,
    refreshAppVersion,
  } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  const [menuOpen, setMenuOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [checkingUpdate, setCheckingUpdate] = useState(false);

  const pathname = location?.pathname || "/";
  const isHome = pathname === "/";
  const role = user?.role || null;
  const { desktopLinks, bottomTabs, drawerLinks } = getNavConfig(role);

  const installedBuild = installedAppMeta?.build || getCurrentAppBuild();
  const installedVersion = installedAppMeta?.version || getCurrentAppVersion();
  const displayVersion =
    installedBuild > 0
      ? `${installedVersion} (#${installedBuild})`
      : appVersionInfo?.latest_version || installedVersion;

  const initials =
    user?.name
      ?.trim()
      .split(/\s+/)
      .map((part) => part[0])
      .join("")
      .slice(0, 2)
      .toUpperCase() || "👤";

  useEffect(() => {
    setMenuOpen(false);
    setProfileOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!menuOpen && !profileOpen) return undefined;
    function handleKeyDown(event) {
      if (event.key === "Escape") {
        setMenuOpen(false);
        setProfileOpen(false);
      }
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [menuOpen, profileOpen]);

  function handleBack() {
    const fallback = fallbackBackPath(pathname, role);
    if (typeof window !== "undefined" && window.history.length > 1) {
      const idx = window.history.state?.idx;
      if (typeof idx === "number" && idx > 0) {
        navigate(-1);
        return;
      }
    }
    navigate(fallback);
  }

  function handleProfileTrigger() {
    setMenuOpen(false);
    if (!user) {
      navigate("/");
      return;
    }
    setProfileOpen((prev) => !prev);
  }

  function handleMenuTrigger() {
    setProfileOpen(false);
    setMenuOpen((prev) => !prev);
  }

  async function handleCheckUpdate() {
    setCheckingUpdate(true);
    try {
      await refreshAppVersion(true);
    } finally {
      setCheckingUpdate(false);
    }
  }

  function handleSignOut() {
    setMenuOpen(false);
    setProfileOpen(false);
    if (onLogout) {
      onLogout();
    }
  }

  return (
    <>
      <header className="app-header-sticky">
        <div className="app-header">
          <div className="app-header-left">
            {!isHome && (
              <button
                type="button"
                className="ghost btn-compact header-back-btn"
                onClick={handleBack}
                aria-label={t("nav.back")}
              >
                ← <span className="hide-xs">{t("nav.back")}</span>
              </button>
            )}
            <Link className="app-brand" to="/" aria-label={t("app.homeAria")}>
              <span className="brand-mark" aria-hidden="true">🥬</span>
              <div className="brand-text">
                <span className="app-title">{t("app.title")}</span>
                <span className="app-subtitle">{t("app.subtitle")}</span>
              </div>
            </Link>
          </div>

          <nav className="desktop-header-nav" aria-label={t("app.homeAria")}>
            {desktopLinks.map((item) => {
              const active = item.match(pathname);
              return (
                <Link
                  key={item.id}
                  to={item.to}
                  className={`desktop-nav-pill${active ? " active" : ""}`}
                  aria-current={active ? "page" : undefined}
                >
                  <span aria-hidden="true">{item.icon}</span>
                  <span>{t(item.labelKey)}</span>
                </Link>
              );
            })}
          </nav>

          <div className="topbar-actions app-header-controls">
            <button
              type="button"
              className={`ghost header-icon-btn pref-toggle-btn${darkMode ? " is-open" : ""}`}
              onClick={toggleDarkMode}
              aria-pressed={darkMode}
              aria-label={t("ui.darkMode")}
              title={t("ui.darkMode")}
            >
              <span aria-hidden="true">{darkMode ? "☀️" : "🌙"}</span>
            </button>
            <button
              type="button"
              className={`ghost header-icon-btn pref-toggle-btn hide-xs${lowDataMode ? " is-open" : ""}`}
              onClick={toggleLowDataMode}
              aria-pressed={lowDataMode}
              aria-label={t("ui.lowDataMode")}
              title={t("ui.lowDataMode")}
            >
              <span aria-hidden="true">{lowDataMode ? "📶" : "🖼️"}</span>
            </button>
            {user && <NotificationBell />}

            <div className="profile-menu-anchor">
              <button
                type="button"
                className={`ghost header-icon-btn profile-pill-btn${profileOpen ? " is-open" : ""}`}
                onClick={handleProfileTrigger}
                aria-label={t("nav.profile")}
                aria-expanded={user ? profileOpen : undefined}
                title={user ? `${user.name} (${t("nav.profile")})` : t("nav.profile")}
              >
                <span className="header-avatar" aria-hidden="true">
                  {user ? initials : "👤"}
                </span>
                <span className="hide-sm">{user ? user.name.split(" ")[0] : t("auth.signIn")}</span>
              </button>

              {profileOpen && user && (
                <>
                  <div
                    className="notif-backdrop"
                    aria-hidden="true"
                    onClick={() => setProfileOpen(false)}
                  />
                  <section
                    className="profile-popover"
                    role="dialog"
                    aria-label={t("nav.profile")}
                  >
                    <div className="profile-popover-head">
                      <div className="avatar" aria-hidden="true">{initials}</div>
                      <div className="profile-popover-meta">
                        <strong>{auth?.profile?.name || user.name}</strong>
                        <span className="small-note">{user.phone}</span>
                      </div>
                      <span className="status-pill confirmed">
                        {role === "vendor" ? t("profile.vendorBadge") : t("profile.customerBadge")}
                      </span>
                    </div>

                    <div className="profile-popover-links">
                      <Link
                        to="/profile"
                        className={`drawer-link${pathname === "/profile" ? " active" : ""}`}
                        onClick={() => setProfileOpen(false)}
                      >
                        <span>👤 {t("nav.profile")} &amp; {t("auth.changePassword")}</span>
                        <span aria-hidden="true">→</span>
                      </Link>
                      <Link
                        to="/"
                        className="drawer-link"
                        onClick={() => setProfileOpen(false)}
                      >
                        <span>🏠 {t("nav.home")}</span>
                        <span aria-hidden="true">→</span>
                      </Link>
                      <Link
                        to={role === "vendor" ? "/vendor/overview" : "/customer/main"}
                        className="drawer-link"
                        onClick={() => setProfileOpen(false)}
                      >
                        <span>
                          {role === "vendor"
                            ? `📊 ${t("role.openDashboard")}`
                            : `🛍️ ${t("role.startOrder")}`}
                        </span>
                        <span aria-hidden="true">→</span>
                      </Link>
                      {role === "vendor" && (
                        <Link
                          to="/vendor/settings"
                          className="drawer-link"
                          onClick={() => setProfileOpen(false)}
                        >
                          <span>⚙️ {t("nav.settings")}</span>
                          <span aria-hidden="true">→</span>
                        </Link>
                      )}
                    </div>

                    <div className="profile-popover-foot">
                      <span className="small-note">v{displayVersion}</span>
                      <div className="button-row">
                        <button
                          type="button"
                          className="ghost btn-compact"
                          disabled={checkingUpdate}
                          onClick={handleCheckUpdate}
                        >
                          {checkingUpdate ? t("common.pleaseWait") : `🔄 ${t("update.checkNow")}`}
                        </button>
                        <button
                          type="button"
                          className="ghost btn-compact danger-text"
                          onClick={handleSignOut}
                        >
                          {t("common.signOut")}
                        </button>
                      </div>
                    </div>
                  </section>
                </>
              )}
            </div>

            <button
              type="button"
              className={`ghost header-icon-btn${menuOpen ? " is-open" : ""}`}
              onClick={handleMenuTrigger}
              aria-label={t("nav.menu")}
              aria-expanded={menuOpen}
            >
              <span aria-hidden="true">{menuOpen ? "✕" : "☰"}</span>
              <span className="hide-xs">{t("nav.menu")}</span>
            </button>
          </div>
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

      {menuOpen && (
        <>
          <div
            className="drawer-backdrop"
            aria-hidden="true"
            onClick={() => setMenuOpen(false)}
          />
          <aside className="app-drawer" role="dialog" aria-label={t("nav.menu")}>
            <div className="app-drawer-head">
              <div className="app-brand" style={{ flex: "1 1 auto" }}>
                <span className="brand-mark" aria-hidden="true">🥬</span>
                <div className="brand-text">
                  <span className="app-title">{t("app.title")}</span>
                  <span className="app-subtitle">
                    {user ? `${auth?.profile?.name || user.name} · ${user.phone}` : t("app.subtitle")}
                  </span>
                </div>
              </div>
              <button
                type="button"
                className="ghost btn-compact"
                aria-label={t("common.close")}
                onClick={() => setMenuOpen(false)}
              >
                ✕
              </button>
            </div>

            <div className="drawer-section">
              <div className="drawer-section-title">{t("app.homeAria")}</div>
              <nav className="drawer-nav" aria-label={t("nav.menu")}>
                {drawerLinks.map((item) => {
                  const active = item.match(pathname);
                  return (
                    <Link
                      key={item.id}
                      to={item.to}
                      className={`drawer-link${active ? " active" : ""}`}
                      aria-current={active ? "page" : undefined}
                      onClick={() => setMenuOpen(false)}
                    >
                      <span>{item.icon} {t(item.labelKey)}</span>
                      <span aria-hidden="true">{active ? "✓" : "→"}</span>
                    </Link>
                  );
                })}
              </nav>
            </div>

            <div className="drawer-section">
              <div className="drawer-section-title">{t("app.languageAria")}</div>
              <div className="lang-switcher drawer-lang" role="group" aria-label={t("app.languageAria")}>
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
              <div className="button-row" style={{ marginTop: "10px" }}>
                <button
                  type="button"
                  className={`ghost btn-compact${darkMode ? " active" : ""}`}
                  onClick={toggleDarkMode}
                  aria-pressed={darkMode}
                >
                  {darkMode ? "☀️" : "🌙"} {t("ui.darkMode")}
                </button>
                <button
                  type="button"
                  className={`ghost btn-compact${lowDataMode ? " active" : ""}`}
                  onClick={toggleLowDataMode}
                  aria-pressed={lowDataMode}
                >
                  📶 {t("ui.lowDataMode")}
                </button>
              </div>
            </div>

            <div className="drawer-section drawer-footer-info">
              <div className="drawer-section-title">{t("nav.appInfo")}</div>
              <div className="small-note" style={{ marginBottom: "8px" }}>
                {t("profile.appVersion")}: <strong>v{displayVersion}</strong>
              </div>
              <div className="button-row">
                <button
                  type="button"
                  className="ghost btn-compact"
                  disabled={checkingUpdate}
                  onClick={handleCheckUpdate}
                >
                  {checkingUpdate ? t("common.pleaseWait") : `🔄 ${t("update.checkNow")}`}
                </button>
                {user && (
                  <button
                    type="button"
                    className="ghost btn-compact danger-text"
                    onClick={handleSignOut}
                  >
                    {t("common.signOut")}
                  </button>
                )}
              </div>
            </div>
          </aside>
        </>
      )}

      <footer className="app-footer-bar" role="contentinfo" aria-label="App navigation footer">
        <nav className="app-footer-nav" aria-label={t("nav.menu")}>
          {bottomTabs.map((tab) => {
            if (tab.action === "menu") {
              return (
                <button
                  key={tab.id}
                  type="button"
                  className={`app-footer-tab${menuOpen ? " active" : ""}`}
                  aria-expanded={menuOpen}
                  onClick={handleMenuTrigger}
                >
                  <span className="footer-tab-icon" aria-hidden="true">{tab.icon}</span>
                  <span className="footer-tab-label">{t(tab.labelKey)}</span>
                </button>
              );
            }
            if (tab.action === "profile") {
              const active = tab.match(pathname) || profileOpen;
              return (
                <button
                  key={tab.id}
                  type="button"
                  className={`app-footer-tab${active ? " active" : ""}`}
                  aria-expanded={user ? profileOpen : undefined}
                  onClick={handleProfileTrigger}
                >
                  <span className="footer-tab-icon" aria-hidden="true">
                    {user ? initials : tab.icon}
                  </span>
                  <span className="footer-tab-label">{t(tab.labelKey)}</span>
                </button>
              );
            }
            const active = tab.match(pathname);
            return (
              <Link
                key={tab.id}
                to={tab.to}
                className={`app-footer-tab${active ? " active" : ""}`}
                aria-current={active ? "page" : undefined}
              >
                <span className="footer-tab-icon" aria-hidden="true">
                  {tab.id === "profile" && user ? initials : tab.icon}
                </span>
                <span className="footer-tab-label">{t(tab.labelKey)}</span>
              </Link>
            );
          })}
        </nav>
        <div className="app-footer-meta">
          <span>🥬 {t("footer.tagline")}</span>
          <span>v{displayVersion}</span>
        </div>
      </footer>
    </>
  );
}
