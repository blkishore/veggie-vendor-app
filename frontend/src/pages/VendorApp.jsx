import { Outlet, useNavigate } from "react-router-dom";
import AppHeader from "../components/AppHeader.jsx";
import AuthPage from "./AuthPage.jsx";
import { useAuth } from "../context/AuthContext.jsx";

export default function VendorApp() {
  const { auth, checkingSession, sessionError, login, logout } = useAuth();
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

  return (
    <div className="app-shell">
      <AppHeader user={auth?.user} onLogout={handleLogout} />
      {checkingSession ? (
        <div className="loading-state" role="status">
          <span className="loading-spinner" aria-hidden="true" />
          Checking your account…
        </div>
      ) : canAccess ? (
        <Outlet context={{ auth }} />
      ) : (
        <main>
          {sessionError && <div className="status-message error" role="alert">{sessionError}</div>}
          {auth?.user && (
            <div className="status-message error" role="alert">
              This area is for vendor accounts. You are signed in as a {auth.user.role}.
            </div>
          )}
          <AuthPage onLogin={handleLogin} />
        </main>
      )}
    </div>
  );
}
