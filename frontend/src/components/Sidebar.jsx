import { useLanguage } from "../context/LanguageContext.jsx";

const items = [
  ["overview", "nav.overview", "📊"],
  ["orders", "nav.orders", "📦"],
  ["products", "nav.products", "🥕"],
  ["gallery", "nav.gallery", "🖼️"],
  ["settings", "nav.settings", "⚙️"],
  ["support", "nav.support", "💬"],
];

export default function Sidebar({ activeTab, onNavigate }) {
  const { t } = useLanguage();

  return (
    <aside className="sidebar">
      <div className="sidebar-section-label">{t("nav.workspaceSub")}</div>

      <nav className="nav" aria-label={t("role.vendorTitle")}>
        {items.map(([id, labelKey, icon]) => (
          <button
            key={id}
            className={`nav-item${activeTab === id ? " active" : ""}`}
            type="button"
            aria-current={activeTab === id ? "page" : undefined}
            onClick={() => onNavigate(id)}
          >
            <span aria-hidden="true">{icon}</span>
            <span>{t(labelKey)}</span>
          </button>
        ))}
      </nav>

      <div className="sidebar-footer">
        <small className="small-note">{t("nav.sidebarFooter")}</small>
      </div>
    </aside>
  );
}
