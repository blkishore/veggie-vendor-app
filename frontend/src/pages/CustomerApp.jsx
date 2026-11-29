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
      ) : (
        <main>
          {sessionError && <div className="status-message error" role="alert">{sessionError}</div>}
          {auth?.user && (
            <div className="status-message error" role="alert">
              {t("guard.customerOnly", { role: auth.user.role })}
            </div>
          )}
          <AuthPage onLogin={handleLogin} />
        </main>
      )}
    </div>
  );
}
