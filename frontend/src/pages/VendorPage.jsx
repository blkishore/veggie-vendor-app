import { useNavigate, useOutletContext } from "react-router-dom";
import VendorDashboard from "./VendorDashboard.jsx";
import { useLanguage } from "../context/LanguageContext.jsx";

export default function VendorPage({ activeTab = "overview" }) {
  const { auth } = useOutletContext() || {};
  const { t } = useLanguage();
  const navigate = useNavigate();
  const vendor = auth?.profile;

  if (!vendor?.id) {
    return (
      <main>
        <div className="card">
          <h2>{t("guard.vendorUnavailable")}</h2>
          <p className="helper-text">{t("guard.vendorUnavailableDesc")}</p>
          <button className="primary" type="button" onClick={() => navigate("/")}>
            {t("common.returnHome")}
          </button>
        </div>
      </main>
    );
  }

  return (
    <VendorDashboard
      vendorId={vendor.id}
      vendorName={vendor.name}
      user={auth.user}
      profile={vendor}
      activeTab={activeTab}
      onBack={() => navigate("/")}
    />
  );
}
