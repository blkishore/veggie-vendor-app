import { Link } from "react-router-dom";
import { LANGUAGES, useLanguage } from "../context/LanguageContext.jsx";

export default function AppHeader({ user, onLogout }) {
  const { lang, setLang } = useLanguage();

  return (
    <header className="app-header">
      <Link className="app-brand" to="/" aria-label="Veggie Vendor home">
        <span className="brand-mark" aria-hidden="true">🥬</span>
        <span>
          <span className="app-title">Veggie Vendor</span>
          <span className="app-subtitle">Local produce. Better everyday business.</span>
        </span>
      </Link>
      <div className="topbar-actions">
        <div className="lang-switcher" role="group" aria-label="Language">
          {LANGUAGES.map((entry) => (
            <button
              key={entry.code}
              type="button"
              className={`lang-btn${lang === entry.code ? " active" : ""}`}
              onClick={() => setLang(entry.code)}
            >
              {entry.label}
            </button>
          ))}
        </div>
        {user && (
          <button className="ghost" type="button" onClick={onLogout}>
            Sign out
          </button>
        )}
      </div>
    </header>
  );
}
