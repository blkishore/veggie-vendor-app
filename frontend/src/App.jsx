import AuthPage from "./pages/AuthPage.jsx";
import ProfilePage from "./pages/ProfilePage.jsx";
import RoleSelector from "./pages/RoleSelector.jsx";
import AppHeader from "./components/AppHeader.jsx";
import { useAuth } from "./context/AuthContext.jsx";
import { useLanguage } from "./context/LanguageContext.jsx";

export default function App() {
  const { auth, checkingSession, sessionError, login, logout, pushBanner, dismissPushBanner } = useAuth();
  const { t } = useLanguage();

  return (
    <div className="app-shell">
      <AppHeader user={auth?.user} onLogout={logout} />
      {pushBanner && (
        <div className="status-message success" role="status" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "10px" }}>
          <span><strong>{pushBanner.title}</strong>{pushBanner.body ? ` — ${pushBanner.body}` : ""}</span>
          <button type="button" className="ghost small" onClick={dismissPushBanner}>✕</button>
        </div>
      )}
      {checkingSession ? (
        <div className="loading-state" role="status">
          <span className="loading-spinner" aria-hidden="true" />
          {t("common.restoringSession")}
        </div>
      ) : !auth ? (
        <main>
          {sessionError && (
            <div className="status-message error" role="alert">
              <span>{sessionError} {t("auth.sessionRestoreNote")}</span>
            </div>
          )}
          <AuthPage onLogin={login} />
        </main>
      ) : (
        <main>
          <ProfilePage user={auth.user} profile={auth.profile} />
          <RoleSelector user={auth.user} />
        </main>
      )}
    </div>
  );
}
