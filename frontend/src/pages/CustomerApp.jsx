import { Outlet, useNavigate } from "react-router-dom";
import AppHeader from "../components/AppHeader.jsx";
import AuthPage from "./AuthPage.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { CustomerCartProvider } from "../context/CustomerCartContext.jsx";
import { useLanguage } from "../context/LanguageContext.jsx";

export default function CustomerApp() {
  const { auth, checkingSession, sessionError, login, logout } = useAuth();
  const { t } = useLanguage();
  const navigate = useNavigate();

  function handleLogin(payload) {
    login(payload);
    if (payload?.user?.role === "customer") navigate("/customer/main");
  }

  function handleLogout() {
    logout();
    navigate("/");
  }

  const canAccess = auth?.user?.role === "customer";
  const signedInRole =
    auth?.user?.role === "vendor"
      ? t("auth.roleVendor")
      : auth?.user?.role === "customer"
        ? t("auth.roleCustomer")
        : auth?.user?.role;
  const buyer = auth?.profile;

  return (
    <div className="app-shell">
      <AppHeader user={auth?.user} onLogout={handleLogout} />
      {checkingSession ? (
        <div className="loading-state" role="status">
          <span className="loading-spinner" aria-hidden="true" />
          {t("common.checkingAccount")}
        </div>
      ) : canAccess ? (
        <CustomerCartProvider
          buyerId={buyer?.id}
          preferredVendorId={buyer?.preferred_vendor_id}
          defaultCustomerName={buyer?.name || auth?.user?.name || ""}
          defaultCustomerPhone={buyer?.phone || auth?.user?.phone || ""}
        >
          <Outlet context={{ auth }} />
        </CustomerCartProvider>
      ) : auth?.user ? (
        <main>
          <section className="card role-mismatch">
            <div className="role-icon" aria-hidden="true">🔒</div>
            <h2>{t("guard.customerOnly", { role: signedInRole })}</h2>
            <button
              className="primary"
              type="button"
              onClick={() => navigate(auth.user.role === "vendor" ? "/vendor/overview" : "/")}
            >
              {auth.user.role === "vendor" ? t("role.openDashboard") : t("common.returnHome")}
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
