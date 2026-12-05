import { Outlet, useNavigate } from "react-router-dom";
import AppHeader from "../components/AppHeader.jsx";
import AuthPage from "./AuthPage.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { useLanguage } from "../context/LanguageContext.jsx";

export default function VendorApp() {
  const { auth, checkingSession, sessionError, login, logout } = useAuth();
  const { t } = useLanguage();
  const navigate = useNavigate();

  function handleLogin(payload) {
    login(payload);
    if (payload?.user?.role === "vendor") navigate("/vendor/overview");
  }

  function handleLogout() {
    logout();
    navigate("/");
  }

  const canAccess = auth?.user?.role === "vendor";
  const signedInRole =
    auth?.user?.role === "customer"
      ? t("auth.roleCustomer")
      : auth?.user?.role === "vendor"
        ? t("auth.roleVendor")
        : auth?.user?.role;

  return (
    <div className="app-shell">
      <AppHeader user={auth?.user} onLogout={handleLogout} />
      {checkingSession ? (
        <div className="loading-state" role="status">
          <span className="loading-spinner" aria-hidden="true" />
          {t("common.checkingAccount")}
        </div>
      ) : canAccess ? (
        <Outlet context={{ auth }} />
      ) : auth?.user ? (
        <main>
          <section className="card role-mismatch">
            <div className="role-icon" aria-hidden="true">🔒</div>
            <h2>{t("guard.vendorOnly", { role: signedInRole })}</h2>
            <button
              className="primary"
              type="button"
              onClick={() => navigate(auth.user.role === "customer" ? "/customer/main" : "/")}
            >
              {auth.user.role === "customer" ? t("role.startOrder") : t("common.returnHome")}
            </button>
          </section>
        </main>
      ) : (
        <main>
          {sessionError && <div className="status-message error" role="alert">{sessionError}</div>}
          <AuthPage onLogin={handleLogin} />
        </main>
      )}
    </div>
  );
}
