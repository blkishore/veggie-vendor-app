import { Link, useNavigate } from "react-router-dom";
import { useLanguage } from "../context/LanguageContext.jsx";

export default function RoleSelector({ user, profile }) {
  const navigate = useNavigate();
  const { t } = useLanguage();
  const isVendor = user?.role === "vendor";

  if (!user || (!isVendor && user.role !== "customer")) return null;

  const quickShortcuts = isVendor
    ? [
        { to: "/vendor/orders", icon: "📦", label: t("nav.orders") },
        { to: "/vendor/products", icon: "🥕", label: t("nav.products") },
        { to: "/vendor/gallery", icon: "🖼️", label: t("nav.gallery") },
        { to: "/vendor/settings", icon: "⚙️", label: t("nav.settings") },
        { to: "/profile", icon: "👤", label: t("nav.profile") },
        { to: "/vendor/support", icon: "💬", label: t("support.navShort") },
      ]
    : [
        { to: "/customer/main", icon: "🛍️", label: t("nav.shop") },
        { to: "/customer/cart", icon: "🧺", label: t("nav.cart") },
        { to: "/profile", icon: "👤", label: t("nav.profile") },
        { to: "/support", icon: "💬", label: t("support.navShort") },
      ];

  return (
    <section>
      <div className="section-intro">
        <p className="eyebrow">{t("role.eyebrow")}</p>
        <h2>{t("role.greeting", { name: profile?.name || user.name })}</h2>
        <p>{t("role.subtitle")}</p>
      </div>
      <div className="role-grid">
        <section className="role-card">
          <div>
            <div className="role-icon" aria-hidden="true">{isVendor ? "📊" : "🧺"}</div>
            <h3>{isVendor ? t("role.vendorTitle") : t("role.customerTitle")}</h3>
            <p>{isVendor ? t("role.vendorDesc") : t("role.customerDesc")}</p>
          </div>
          <button
            className="primary"
            type="button"
            onClick={() => navigate(isVendor ? "/vendor/overview" : "/customer/main")}
          >
            {isVendor ? t("role.openDashboard") : t("role.startOrder")}
          </button>
        </section>

        <section className="role-card">
          <div>
            <div className="role-icon" aria-hidden="true">🧭</div>
            <h3>{t("nav.home")} &amp; {t("nav.menu")}</h3>
            <p>{t("nav.sidebarFooter")}</p>
          </div>
          <div className="button-row" style={{ gap: "8px", flexWrap: "wrap", width: "100%" }}>
            {quickShortcuts.map((item) => (
              <Link
                key={item.to}
                to={item.to}
                className="ghost btn-compact"
                style={{ textDecoration: "none" }}
              >
                {item.icon} {item.label}
              </Link>
            ))}
          </div>
        </section>
      </div>
    </section>
  );
}
