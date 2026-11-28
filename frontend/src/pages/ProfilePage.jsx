import { useLanguage } from "../context/LanguageContext.jsx";

export default function ProfilePage({ user, profile }) {
  const { t } = useLanguage();
  const profileName = profile?.name || user.name;

  return (
    <section className="card" aria-labelledby="profile-heading">
      <div className="section-title-row">
        <div>
          <p className="eyebrow">{t("profile.account")}</p>
          <h2 id="profile-heading" className="profile-heading">{profileName}</h2>
        </div>
        <span className="status-pill confirmed">
          {user.role === "vendor" ? t("profile.vendorBadge") : t("profile.customerBadge")}
        </span>
      </div>
      <div className="profile-grid">
        <div>
          <div className="field-label">{t("profile.accountName")}</div>
          <div className="profile-value">{user.name}</div>
        </div>
        <div>
          <div className="field-label">{t("profile.phone")}</div>
          <div className="profile-value">{user.phone}</div>
        </div>
      </div>
    </section>
  );
}
