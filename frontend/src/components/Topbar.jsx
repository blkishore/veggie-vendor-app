import { useLanguage } from "../context/LanguageContext.jsx";

export default function Topbar({ title, user, profile }) {
  const { t } = useLanguage();
  const initials = user?.name
    ?.trim()
    .split(/\s+/)
    .map((part) => part[0])
    .join("")
    .slice(0, 2)
    .toUpperCase() || "VV";
  return (
    <header className="topbar">
      <div>
        <h2 className="topbar-title">{title}</h2>
        <div className="small-note">{profile?.name || user?.name || t("nav.workspaceSub")}</div>
      </div>
      <div className="topbar-actions">
        <div className="avatar" aria-label={user?.name || "user"}>{initials}</div>
      </div>
    </header>
  );
}
