import { useState } from "react";
import { api } from "../api.js";
import PasswordInput from "../components/PasswordInput.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { useLanguage } from "../context/LanguageContext.jsx";
import { getCurrentAppBuild, getCurrentAppVersion } from "../utils/appUpdate.js";

export default function ProfilePage({ user, profile }) {
  const { t } = useLanguage();
  const { appUpdate, appVersionInfo, installedAppMeta, refreshAppVersion } = useAuth();
  const profileName = profile?.name || user.name;
  const [openChange, setOpenChange] = useState(false);
  const [checkingVersion, setCheckingVersion] = useState(false);
  const installedBuild = installedAppMeta?.build || getCurrentAppBuild();
  const installedVersion = installedAppMeta?.version || getCurrentAppVersion();
  const [pwForm, setPwForm] = useState({ currentPassword: "", newPassword: "", confirmPassword: "" });
  const [saving, setSaving] = useState(false);
  const [pwError, setPwError] = useState(null);
  const [pwNotice, setPwNotice] = useState(null);

  async function handlePasswordChange(event) {
    event.preventDefault();
    setPwError(null);
    setPwNotice(null);
    if (pwForm.newPassword.length < 4) {
      setPwError(t("auth.passwordTooShort"));
      return;
    }
    if (pwForm.newPassword !== pwForm.confirmPassword) {
      setPwError(t("auth.passwordMismatch"));
      return;
    }
    setSaving(true);
    try {
      await api.changePassword({
        current_password: pwForm.currentPassword,
        new_password: pwForm.newPassword,
      });
      setPwForm({ currentPassword: "", newPassword: "", confirmPassword: "" });
      setOpenChange(false);
      setPwNotice(t("auth.passwordUpdated"));
    } catch (err) {
      setPwError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="card" aria-labelledby="profile-heading">
      <div className="section-title-row">
        <div>
          <p className="eyebrow">{t("profile.account")}</p>
          <h2 id="profile-heading" className="profile-heading">{profileName}</h2>
        </div>
        <div className="order-actions">
          <span className="status-pill confirmed">
            {user.role === "vendor" ? t("profile.vendorBadge") : t("profile.customerBadge")}
          </span>
          <button
            type="button"
            className="ghost"
            onClick={() => {
              setOpenChange((prev) => !prev);
              setPwError(null);
              setPwNotice(null);
            }}
          >
            🔑 {t("auth.changePassword")}
          </button>
        </div>
      </div>

      {pwNotice && <div className="status-message success" role="status">{pwNotice}</div>}

      <div className="profile-grid">
        <div>
          <div className="field-label">{t("profile.accountName")}</div>
          <div className="profile-value">{user.name}</div>
        </div>
        <div>
          <div className="field-label">{t("profile.phone")}</div>
          <div className="profile-value">{user.phone}</div>
        </div>
        <div>
          <div className="field-label">{t("profile.appVersion")}</div>
          <div className="profile-value order-actions" style={{ gap: "8px", flexWrap: "wrap" }}>
            <span>
              v{installedBuild > 0 ? installedVersion : (appVersionInfo?.app_version || appVersionInfo?.latest_version || installedVersion)}
              {installedBuild > 0 ? ` (#${installedBuild})` : ""}
            </span>
            <button
              type="button"
              className="ghost chat-speak-btn"
              disabled={checkingVersion}
              onClick={async () => {
                setCheckingVersion(true);
                await refreshAppVersion(true);
                setCheckingVersion(false);
              }}
            >
              {checkingVersion ? t("common.pleaseWait") : `🔄 ${t("update.checkNow")}`}
            </button>
            {appUpdate?.updateAvailable && appUpdate.apkUrl && (
              <a
                className="primary chat-speak-btn"
                style={{ textDecoration: "none" }}
                href={appUpdate.apkUrl}
                target="_blank"
                rel="noopener noreferrer"
              >
                ⬇️ {t("update.downloadBtn")} (v{appUpdate.latestVersion})
              </a>
            )}
          </div>
        </div>
      </div>

      {openChange && (
        <form onSubmit={handlePasswordChange} style={{ marginTop: "16px", paddingTop: "14px", borderTop: "1px solid var(--line)" }}>
          {pwError && <div className="status-message error" role="alert">{pwError}</div>}
          <div className="field-row">
            <div className="field">
              <label htmlFor="profile-current-pw">{t("auth.currentPassword")}</label>
              <PasswordInput
                id="profile-current-pw"
                autoComplete="current-password"
                value={pwForm.currentPassword}
                onChange={(e) => setPwForm({ ...pwForm, currentPassword: e.target.value })}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="profile-new-pw">{t("auth.newPassword")}</label>
              <PasswordInput
                id="profile-new-pw"
                autoComplete="new-password"
                value={pwForm.newPassword}
                onChange={(e) => setPwForm({ ...pwForm, newPassword: e.target.value })}
                minLength={4}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="profile-confirm-pw">{t("auth.confirmPassword")}</label>
              <PasswordInput
                id="profile-confirm-pw"
                autoComplete="new-password"
                value={pwForm.confirmPassword}
                onChange={(e) => setPwForm({ ...pwForm, confirmPassword: e.target.value })}
                minLength={4}
                required
              />
            </div>
          </div>
          <div className="button-row" style={{ marginTop: "10px" }}>
            <button type="submit" className="primary" disabled={saving}>
              {saving ? t("common.pleaseWait") : t("auth.changePassword")}
            </button>
            <button type="button" className="ghost" onClick={() => setOpenChange(false)} disabled={saving}>
              {t("common.cancel")}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
