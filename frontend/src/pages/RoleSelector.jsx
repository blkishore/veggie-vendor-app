import { useNavigate } from "react-router-dom";
import { useLanguage } from "../context/LanguageContext.jsx";

export default function RoleSelector({ user }) {
  const navigate = useNavigate();
  const { t } = useLanguage();
  const isVendor = user?.role === "vendor";

  if (!user || (!isVendor && user.role !== "customer")) return null;

  return (
    <section>
      <div className="section-intro">
        <p className="eyebrow">{t("role.eyebrow")}</p>
        <h2>{t("role.greeting", { name: user.name })}</h2>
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
            onClick={() => navigate(isVendor ? "/vendor/overview" : "/customer/main")}
          >
            {isVendor ? t("role.openDashboard") : t("role.startOrder")}
          </button>
        </section>
      </div>
    </section>
  );
}
