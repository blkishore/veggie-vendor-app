import AuthPage from "./pages/AuthPage.jsx";
import RoleSelector from "./pages/RoleSelector.jsx";
import AppHeader from "./components/AppHeader.jsx";
import { useAuth } from "./context/AuthContext.jsx";
import { useLanguage } from "./context/LanguageContext.jsx";

export default function App() {
  const { auth, checkingSession, sessionError, login, logout } = useAuth();
  const { t } = useLanguage();

  return (
    <div className="app-shell">
      <AppHeader user={auth?.user} onLogout={logout} />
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
          <RoleSelector user={auth.user} profile={auth.profile} />
        </main>
      )}
    </div>
  );
}
