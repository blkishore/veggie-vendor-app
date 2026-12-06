import { useState } from "react";
import { api } from "../api.js";
import PasswordInput from "../components/PasswordInput.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { useLanguage } from "../context/LanguageContext.jsx";
import { getCurrentAppBuild, getCurrentAppVersion } from "../utils/appUpdate.js";
import { isNativePushSupported } from "../utils/pushNotifications.js";

export default function AuthPage({ onLogin }) {
  const { t } = useLanguage();
  const { appUpdate, appVersionInfo, installedAppMeta, refreshAppVersion } = useAuth();
  const [checkingUpdate, setCheckingUpdate] = useState(false);
  const isNative = isNativePushSupported();
  const installedBuild = installedAppMeta?.build || getCurrentAppBuild();
  const installedVersion = installedAppMeta?.version || getCurrentAppVersion();
  const [mode, setMode] = useState("login"); // login | register | reset
  const [form, setForm] = useState({
    name: "",
    store_name: "",
    phone: "",
    password: "",
    role: "customer",
  });
  const [resetForm, setResetForm] = useState({
    phone: "",
    role: "",
    step: "request", // request | confirm
    otpDelivered: false,
    otp: "",
    accountName: "",
    newPassword: "",
    confirmPassword: "",
  });
  const [roleChoices, setRoleChoices] = useState(null);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  async function submit(event, explicitRole = null) {
    event?.preventDefault();
    if (submitting) return;
    setError(null);
    setNotice(null);
    if (mode === "register") {
      const digits = form.phone.replace(/\D/g, "");
      if (digits.length < 10) {
        setError(t("auth.phoneInvalid"));
        return;
      }
      if ((form.password || "").length < 4) {
        setError(t("auth.passwordTooShort"));
        return;
      }
    }
    setSubmitting(true);

    try {
      const body = {
        name: form.name.trim(),
        owner_name: form.name.trim(),
        store_name: form.store_name.trim() || form.name.trim(),
        phone: form.phone.trim(),
        password: form.password,
        role: form.role,
      };

      const payload = mode === "login"
        ? await api.login({
          phone: form.phone.trim(),
          password: form.password,
          role: explicitRole || form.role,
        })
        : await api.register(body);

      setRoleChoices(null);
      api.setAuthToken(payload.token);
      onLogin(payload);
    } catch (err) {
      if (err?.code === "choose_role") {
        setRoleChoices(["vendor", "customer"]);
      } else {
        setError(err.message || t("auth.signInError"));
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function submitReset(event, explicitRole = null) {
    event?.preventDefault();
    if (submitting) return;
    setError(null);
    setNotice(null);

    if (resetForm.step === "request") {
      const phone = resetForm.phone.trim();
      const targetRole = explicitRole || resetForm.role || form.role || null;
      if (!phone) return;
      setSubmitting(true);
      try {
        const res = await api.requestPasswordReset(phone, targetRole);
        setRoleChoices(null);
        setResetForm((prev) => ({
          ...prev,
          role: targetRole || "",
          step: "confirm",
          otpDelivered: Boolean(res?.otp_delivered),
          otp: "",
          accountName: "",
          newPassword: "",
          confirmPassword: "",
        }));
        setNotice(res?.otp_delivered ? t("auth.resetOtpHint") : t("auth.resetNameHint"));
      } catch (err) {
        if (err?.code === "choose_role") {
          setRoleChoices(["vendor", "customer"]);
        } else {
          setError(err.message);
        }
      } finally {
        setSubmitting(false);
      }
      return;
    }

    if (resetForm.newPassword.length < 4) {
      setError(t("auth.passwordTooShort"));
      return;
    }
    if (resetForm.newPassword !== resetForm.confirmPassword) {
      setError(t("auth.passwordMismatch"));
      return;
    }

    setSubmitting(true);
    try {
      await api.confirmPasswordReset({
        phone: resetForm.phone.trim(),
        ...(resetForm.role ? { role: resetForm.role } : {}),
        new_password: resetForm.newPassword,
        ...(resetForm.otp.trim() ? { otp: resetForm.otp.trim() } : {}),
        ...(resetForm.accountName.trim() ? { account_name: resetForm.accountName.trim() } : {}),
      });
      setForm((prev) => ({ ...prev, phone: resetForm.phone.trim(), password: "" }));
      setResetForm({
        phone: "",
        role: "",
        step: "request",
        otpDelivered: false,
        otp: "",
        accountName: "",
        newPassword: "",
        confirmPassword: "",
      });
      setRoleChoices(null);
      setMode("login");
      setNotice(t("auth.resetSuccess"));
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  function changeMode(nextMode) {
    setError(null);
    setNotice(null);
    setRoleChoices(null);
    if (nextMode === "reset") {
      setResetForm({
        phone: form.phone.trim(),
        role: form.role,
        step: "request",
        otpDelivered: false,
        otp: "",
        accountName: "",
        newPassword: "",
        confirmPassword: "",
      });
    }
    setMode(nextMode);
  }

  function selectRole(nextRole) {
    if (submitting) return;
    if (isResetting && resetForm.step === "confirm") return;
    setError(null);
    setRoleChoices(null);
    setForm((prev) => ({ ...prev, role: nextRole }));
    if (isResetting) {
      setResetForm((prev) => ({ ...prev, role: nextRole }));
    }
  }

  const isRegistering = mode === "register";
  const isResetting = mode === "reset";
  const activeRole = isResetting && resetForm.role ? resetForm.role : form.role;

  return (
    <div className="auth-layout">
      <section className="auth-aside" aria-labelledby="welcome-heading">
        <p className="eyebrow">{t("auth.eyebrow")}</p>
        <h2 id="welcome-heading">{t("auth.heroTitle")}</h2>
        <p>{t("auth.heroDesc")}</p>
        <ul className="feature-list">
          <li><span className="feature-check" aria-hidden="true">✓</span> {t("auth.feat1")}</li>
          <li><span className="feature-check" aria-hidden="true">✓</span> {t("auth.feat2")}</li>
          <li><span className="feature-check" aria-hidden="true">✓</span> {t("auth.feat3")}</li>
        </ul>
      </section>

      <section className="auth-card" aria-labelledby="auth-heading">
        <div className="auth-heading">
          <h2 id="auth-heading">
            {isResetting
              ? t("auth.resetTitle")
              : isRegistering
                ? t("auth.createTitle")
                : t("auth.welcomeTitle")}
          </h2>
          <p>
            {isResetting
              ? t("auth.resetDesc")
              : isRegistering
                ? t("auth.createDesc")
                : t("auth.welcomeDesc")}
          </p>
        </div>

        <div
          className={`role-slider${activeRole === "vendor" ? " is-vendor" : ""}`}
          role="tablist"
          aria-label={t("auth.roleLabel")}
        >
          <span className="role-slider-thumb" aria-hidden="true" />
          <button
            type="button"
            role="tab"
            aria-selected={activeRole === "customer"}
            className={`role-slider-option${activeRole === "customer" ? " is-active" : ""}`}
            disabled={submitting || (isResetting && resetForm.step === "confirm")}
            onClick={() => selectRole("customer")}
          >
            <span aria-hidden="true">🧺</span>
            <span>{t("auth.roleCustomer")}</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeRole === "vendor"}
            className={`role-slider-option${activeRole === "vendor" ? " is-active" : ""}`}
            disabled={submitting || (isResetting && resetForm.step === "confirm")}
            onClick={() => selectRole("vendor")}
          >
            <span aria-hidden="true">📊</span>
            <span>{t("auth.roleVendor")}</span>
          </button>
        </div>

        {error && (
          <div className="status-message error" role="alert">
            <span>{error}</span>
          </div>
        )}
        {notice && (
          <div className="status-message success" role="status">
            <span>{notice}</span>
          </div>
        )}

        {roleChoices && (
          <div className="status-message info" role="group" aria-label={t("auth.chooseAccountRole")} style={{ flexDirection: "column", alignItems: "stretch", gap: "8px" }}>
            <span>{t("auth.chooseAccountRole")}</span>
            <div className="button-row">
              {roleChoices.map((roleOpt) => (
                <button
                  key={roleOpt}
                  type="button"
                  className="primary btn-compact"
                  disabled={submitting}
                  onClick={() => (isResetting ? submitReset(null, roleOpt) : submit(null, roleOpt))}
                >
                  {roleOpt === "vendor" ? `📊 ${t("auth.roleVendor")}` : `🧺 ${t("auth.roleCustomer")}`}
                </button>
              ))}
            </div>
          </div>
        )}

        {isResetting ? (
          <form onSubmit={submitReset} aria-busy={submitting}>
            <div className="field-row">
              <div className="field">
                <label htmlFor="reset-phone">{t("auth.phone")}</label>
                <input
                  id="reset-phone"
                  type="tel"
                  inputMode="tel"
                  autoComplete="tel"
                  value={resetForm.phone}
                  onChange={(event) => setResetForm({ ...resetForm, phone: event.target.value })}
                  placeholder={t("auth.phonePlaceholder")}
                  disabled={resetForm.step === "confirm"}
                  required
                />
              </div>
            </div>

            {resetForm.step === "confirm" && (
              <>
                {resetForm.otpDelivered ? (
                  <div className="field-row">
                    <div className="field">
                      <label htmlFor="reset-otp">{t("auth.resetOtpLabel")}</label>
                      <input
                        id="reset-otp"
                        type="text"
                        inputMode="numeric"
                        autoComplete="one-time-code"
                        value={resetForm.otp}
                        onChange={(event) => setResetForm({ ...resetForm, otp: event.target.value })}
                        placeholder="123456"
                        required
                      />
                    </div>
                  </div>
                ) : (
                  <div className="field-row">
                    <div className="field">
                      <label htmlFor="reset-account-name">{t("auth.resetNameLabel")}</label>
                      <input
                        id="reset-account-name"
                        type="text"
                        autoComplete="name"
                        value={resetForm.accountName}
                        onChange={(event) => setResetForm({ ...resetForm, accountName: event.target.value })}
                        placeholder={t("auth.yourNamePlaceholder")}
                        required
                      />
                    </div>
                  </div>
                )}

                <div className="field-row">
                  <div className="field">
                    <label htmlFor="reset-new-password">{t("auth.newPassword")}</label>
                    <PasswordInput
                      id="reset-new-password"
                      autoComplete="new-password"
                      value={resetForm.newPassword}
                      onChange={(event) => setResetForm({ ...resetForm, newPassword: event.target.value })}
                      minLength={4}
                      required
                    />
                  </div>
                </div>

                <div className="field-row">
                  <div className="field">
                    <label htmlFor="reset-confirm-password">{t("auth.confirmPassword")}</label>
                    <PasswordInput
                      id="reset-confirm-password"
                      autoComplete="new-password"
                      value={resetForm.confirmPassword}
                      onChange={(event) => setResetForm({ ...resetForm, confirmPassword: event.target.value })}
                      minLength={4}
                      required
                    />
                  </div>
                </div>
              </>
            )}

            <button className="primary" type="submit" disabled={submitting}>
              {submitting
                ? t("common.pleaseWait")
                : resetForm.step === "request"
                  ? t("auth.sendResetCode")
                  : t("auth.resetSubmit")}
            </button>
          </form>
        ) : (
          <form onSubmit={submit} aria-busy={submitting}>
            {isRegistering && (
              <div className="field-row">
                <div className="field">
                  <label htmlFor="account-name">
                    {t("auth.yourName")}
                    <span className="req-star" aria-hidden="true">*</span>
                  </label>
                  <input
                    id="account-name"
                    autoComplete="name"
                    value={form.name}
                    onChange={(event) => setForm({ ...form, name: event.target.value })}
                    placeholder={t("auth.yourNamePlaceholder")}
                    required
                  />
                </div>
              </div>
            )}

            <div className="field-row">
              <div className="field">
                <label htmlFor="account-phone">
                  {t("auth.phone")}
                  <span className="req-star" aria-hidden="true">*</span>
                </label>
                <input
                  id="account-phone"
                  type="tel"
                  inputMode="tel"
                  autoComplete="tel"
                  value={form.phone}
                  onChange={(event) => setForm({ ...form, phone: event.target.value })}
                  placeholder={t("auth.phonePlaceholder")}
                  required
                />
              </div>
            </div>

            <div className="field-row">
              <div className="field">
                <div className="password-label-row">
                  <label htmlFor="account-password">
                    {t("auth.password")}
                    <span className="req-star" aria-hidden="true">*</span>
                  </label>
                  {!isRegistering && (
                    <button
                      type="button"
                      className="text-button"
                      onClick={() => changeMode("reset")}
                      disabled={submitting}
                    >
                      {t("auth.forgotPassword")}
                    </button>
                  )}
                </div>
                <PasswordInput
                  id="account-password"
                  autoComplete={isRegistering ? "new-password" : "current-password"}
                  value={form.password}
                  onChange={(event) => setForm({ ...form, password: event.target.value })}
                  required
                />
              </div>
            </div>

            {isRegistering && form.role === "vendor" && (
              <div className="field-row">
                <div className="field">
                  <label htmlFor="store-name">
                    {t("auth.storeName")} <span className="small-note">({t("common.optional")})</span>
                  </label>
                  <input
                    id="store-name"
                    autoComplete="organization"
                    value={form.store_name}
                    onChange={(event) => setForm({ ...form, store_name: event.target.value })}
                    placeholder={t("auth.storeNamePlaceholder")}
                  />
                </div>
              </div>
            )}

            <button className="primary" type="submit" disabled={submitting}>
              {submitting
                ? t("common.pleaseWait")
                : isRegistering
                  ? t("auth.createAccount")
                  : t("auth.signIn")}
            </button>
          </form>
        )}

        <div className="auth-switch">
          {isResetting ? (
            <button
              className="text-button"
              type="button"
              onClick={() => changeMode("login")}
              disabled={submitting}
            >
              {t("auth.backToSignIn")}
            </button>
          ) : (
            <>
              <span>{isRegistering ? t("auth.alreadyAccount") : t("auth.newUser")}</span>
              <button
                className="text-button"
                type="button"
                onClick={() => changeMode(isRegistering ? "login" : "register")}
                disabled={submitting}
              >
                {isRegistering ? t("auth.signIn") : t("auth.createAccount")}
              </button>
            </>
          )}
        </div>

        {(appUpdate?.updateAvailable || (!isNative && appVersionInfo?.apk_url) || isNative) && (
          <div className="auth-app-release">
            <div className="small-note">
              {appUpdate?.updateAvailable
                ? `🔄 ${t("update.availableTitle", { version: appUpdate.latestVersion })}${
                    appUpdate.currentVersion ? ` (v${appUpdate.currentVersion} #${appUpdate.currentBuild} → v${appUpdate.latestVersion} #${appUpdate.latestBuild})` : ""
                  }`
                : isNative
                  ? `✓ ${t("update.upToDate", {
                      version: installedBuild > 0 ? installedVersion : appVersionInfo?.latest_version || installedVersion,
                    })}`
                  : `📱 ${t("update.androidAppLabel", {
                      version: appVersionInfo?.latest_version || installedVersion,
                    })}`}
            </div>
            <div className="button-row" style={{ justifyContent: "center", marginTop: "6px" }}>
              {(appUpdate?.updateAvailable || !isNative) && (appUpdate?.apkUrl || appVersionInfo?.apk_url) && (
                <a
                  className={appUpdate?.updateAvailable ? "primary btn-compact" : "ghost btn-compact"}
                  style={{ textDecoration: "none" }}
                  href={appUpdate?.apkUrl || appVersionInfo?.apk_url}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  ⬇️ {appUpdate?.updateAvailable ? t("update.downloadBtn") : t("update.getAndroidApp")}
                </a>
              )}
              <button
                type="button"
                className="ghost btn-compact"
                disabled={checkingUpdate}
                onClick={async () => {
                  setCheckingUpdate(true);
                  await refreshAppVersion(true);
                  setCheckingUpdate(false);
                }}
              >
                {checkingUpdate ? t("common.pleaseWait") : `🔄 ${t("update.checkNow")}`}
              </button>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
