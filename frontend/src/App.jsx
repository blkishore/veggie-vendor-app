import AuthPage from "./pages/AuthPage.jsx";
import ProfilePage from "./pages/ProfilePage.jsx";
import RoleSelector from "./pages/RoleSelector.jsx";
import AppHeader from "./components/AppHeader.jsx";
import { useAuth } from "./context/AuthContext.jsx";

export default function App() {
  const { auth, checkingSession, sessionError, login, logout } = useAuth();

  return (
    <div className="app-shell">
      <AppHeader user={auth?.user} onLogout={logout} />
      {checkingSession ? (
        <div className="loading-state" role="status">
          <span className="loading-spinner" aria-hidden="true" />
          Restoring your session…
        </div>
      ) : !auth ? (
        <main>
          {sessionError && (
            <div className="status-message error" role="alert">
              <span>{sessionError} You can still sign in once the service is available.</span>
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
