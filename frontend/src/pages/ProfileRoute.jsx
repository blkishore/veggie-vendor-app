import { useNavigate } from "react-router-dom";
import AppHeader from "../components/AppHeader.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { useLanguage } from "../context/LanguageContext.jsx";
import AuthPage from "./AuthPage.jsx";
import ProfilePage from "./ProfilePage.jsx";

export default function ProfileRoute() {
  const { auth, checkingSession, sessionError, login, logout } = useAuth();
  const { t } = useLanguage();
  const navigate = useNavigate();

  function handleLogout() {
    logout();
    navigate("/");
  }

  return (
    <div className="app-shell">
      <AppHeader user={auth?.user} onLogout={handleLogout} />
      {checkingSession ? (
        <div className="loading-state" role="status">
          <span className="loading-spinner" aria-hidden="true" />
          {t("common.restoringSession")}
        </div>
      ) : !auth?.user ? (
        <main>
          {sessionError && (
            <div className="status-message error" role="alert">
              <span>{sessionError} {t("auth.sessionRestoreNote")}</span>
            </div>
          )}
          <AuthPage onLogin={(payload) => {
            login(payload);
            navigate("/profile");
          }} />
        </main>
      ) : (
        <main>
          <div className="section-header" style={{ marginBottom: "14px" }}>
            <div className="section-intro">
              <p className="eyebrow">{t("profile.account")}</p>
              <h2>{auth.profile?.name || auth.user.name}</h2>
            </div>
            <button
              type="button"
              className="primary btn-compact"
              onClick={() => navigate(auth.user.role === "vendor" ? "/vendor/overview" : "/customer/main")}
            >
              {auth.user.role === "vendor"
                ? `📊 ${t("role.openDashboard")}`
                : `🛍️ ${t("role.startOrder")}`}
            </button>
          </div>
          <ProfilePage user={auth.user} profile={auth.profile} />
        </main>
      )}
    </div>
  );
}
