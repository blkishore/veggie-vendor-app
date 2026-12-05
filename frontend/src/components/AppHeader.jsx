import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { LANGUAGES, useLanguage } from "../context/LanguageContext.jsx";
import NotificationBell from "./NotificationBell.jsx";

function fallbackBackPath(pathname, role) {
  if (pathname.startsWith("/customer/bill")) return "/customer/main";
  if (pathname.startsWith("/customer/payment")) return "/customer/cart";
  if (pathname.startsWith("/customer/cart")) return "/customer/main";
  if (pathname.startsWith("/customer")) return "/";
  if (pathname.startsWith("/vendor/") && pathname !== "/vendor/overview") {
    return "/vendor/overview";
  }
  if (pathname.startsWith("/vendor")) return "/";
  if (pathname === "/support") {
    if (role === "vendor") return "/vendor/overview";
    if (role === "customer") return "/customer/main";
  }
  return "/";
}

export default function AppHeader({ user, onLogout }) {
  const { lang, setLang, t } = useLanguage();
  const { pushBanner, dismissPushBanner, appUpdate, dismissAppUpdate } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  const pathname = location?.pathname || "/";
  const isHome = pathname === "/";
  const isVendor = user?.role === "vendor";
  const isCustomer = user?.role === "customer";

  const quickNavLinks = isVendor
    ? [
        { to: "/", label: `🏠 ${t("nav.home")}`, match: (p) => p === "/" },
        { to: "/vendor/overview", label: `📊 ${t("nav.overview")}`, match: (p) => p === "/vendor/overview" },
        { to: "/vendor/orders", label: `📦 ${t("nav.orders")}`, match: (p) => p === "/vendor/orders" },
        { to: "/vendor/products", label: `🥕 ${t("nav.products")}`, match: (p) => p === "/vendor/products" },
        { to: "/vendor/gallery", label: `🖼️ ${t("nav.gallery")}`, match: (p) => p === "/vendor/gallery" },
        { to: "/vendor/settings", label: `⚙️ ${t("nav.settings")}`, match: (p) => p === "/vendor/settings" },
        { to: "/vendor/support", label: `💬 ${t("support.navShort")}`, match: (p) => p === "/vendor/support" || p === "/support" },
      ]
    : isCustomer
      ? [
          { to: "/", label: `🏠 ${t("nav.home")}`, match: (p) => p === "/" },
          { to: "/customer/main", label: `🛍️ ${t("nav.shop")}`, match: (p) => p === "/customer/main" },
          { to: "/customer/cart", label: `🧺 ${t("nav.cart")}`, match: (p) => p === "/customer/cart" },
          { to: "/support", label: `💬 ${t("support.navShort")}`, match: (p) => p === "/support" },
        ]
      : !isHome
        ? [{ to: "/", label: `🏠 ${t("nav.home")}`, match: (p) => p === "/" }]
        : [];

  function handleBack() {
    const fallback = fallbackBackPath(pathname, user?.role);
    if (typeof window !== "undefined" && window.history.length > 1) {
      const idx = window.history.state?.idx;
      if (typeof idx === "number" && idx > 0) {
        navigate(-1);
        return;
      }
    }
    navigate(fallback);
  }

  return (
    <>
      <header className="app-header">
        <div className="app-header-left">
          {!isHome && (
            <button
              type="button"
              className="ghost btn-compact header-back-btn"
              onClick={handleBack}
              aria-label={t("nav.back")}
            >
              ← {t("nav.back")}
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
            <button className="ghost" type="button" onClick={onLogout}>
              {t("common.signOut")}
            </button>
          )}
        </div>
        {quickNavLinks.length > 0 && (
          <nav className="app-subnav" aria-label={t("app.homeAria")}>
            {quickNavLinks.map((item) => {
              const active = item.match(pathname);
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  className={`app-subnav-link${active ? " active" : ""}`}
                  aria-current={active ? "page" : undefined}
                >
                  {item.label}
                </Link>
              );
            })}
          </nav>
        )}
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
