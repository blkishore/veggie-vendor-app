import { useNavigate } from "react-router-dom";
import AppHeader from "../components/AppHeader.jsx";
import SupportFeedbackPanel from "../components/SupportFeedbackPanel.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { useLanguage } from "../context/LanguageContext.jsx";
import AuthPage from "./AuthPage.jsx";

export default function SupportPage() {
  const { auth, checkingSession, login, logout } = useAuth();
  const { t } = useLanguage();
  const navigate = useNavigate();

  function handleBack() {
    if (auth?.user?.role === "vendor") {
      navigate("/vendor/overview");
    } else if (auth?.user?.role === "customer") {
      navigate("/customer/main");
    } else {
      navigate("/");
    }
  }

  return (
    <div className="app-shell">
      <AppHeader
        user={auth?.user}
        onLogout={() => {
          logout();
          navigate("/");
        }}
      />
      {checkingSession ? (
        <div className="loading-state" role="status">
          <span className="loading-spinner" aria-hidden="true" />
          {t("common.checkingAccount")}
        </div>
      ) : !auth?.user ? (
        <main>
          <div className="status-message info" style={{ marginBottom: "14px" }}>
            <span>{t("support.signInFirst")}</span>
          </div>
          <AuthPage onLogin={login} />
        </main>
      ) : (
        <main>
          <div className="section-header" style={{ marginBottom: "14px" }}>
            <div>
              <p className="eyebrow">{t("support.eyebrow")}</p>
              <h2>{t("support.pageTitle")}</h2>
            </div>
            <button className="ghost" type="button" onClick={handleBack}>
              {t("dashboard.back")}
            </button>
          </div>
          <SupportFeedbackPanel pageContext={`role:${auth.user.role}`} />
        </main>
      )}
    </div>
  );
}
