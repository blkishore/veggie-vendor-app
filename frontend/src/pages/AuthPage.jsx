import { useState } from "react";
import { api } from "../api.js";
import { useLanguage } from "../context/LanguageContext.jsx";

export default function AuthPage({ onLogin }) {
  const { t } = useLanguage();
  const [mode, setMode] = useState("login");
  const [form, setForm] = useState({
    name: "",
    store_name: "",
    phone: "",
    password: "",
    role: "vendor",
  });
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  async function submit(event) {
    event.preventDefault();
    if (submitting) return;
    setError(null);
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
        ? await api.login({ phone: form.phone.trim(), password: form.password })
        : await api.register(body);

      api.setAuthToken(payload.token);
      onLogin(payload);
    } catch (err) {
      setError(err.message || t("auth.signInError"));
    } finally {
      setSubmitting(false);
    }
  }

  function changeMode(nextMode) {
    setError(null);
    setMode(nextMode);
  }

  const isRegistering = mode === "register";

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
          <h2 id="auth-heading">{isRegistering ? t("auth.createTitle") : t("auth.welcomeTitle")}</h2>
          <p>{isRegistering ? t("auth.createDesc") : t("auth.welcomeDesc")}</p>
        </div>

        {error && (
          <div className="status-message error" role="alert">
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={submit} aria-busy={submitting}>
          {isRegistering && (
            <div className="field-row">
              <div className="field">
                <label htmlFor="account-name">{t("auth.yourName")}</label>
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
              <label htmlFor="account-phone">{t("auth.phone")}</label>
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
              <label htmlFor="account-password">{t("auth.password")}</label>
              <input
                id="account-password"
                type="password"
                autoComplete={isRegistering ? "new-password" : "current-password"}
                value={form.password}
                onChange={(event) => setForm({ ...form, password: event.target.value })}
                required
              />
            </div>
          </div>

          {isRegistering && (
            <>
              <div className="field-row">
                <div className="field">
                  <label htmlFor="account-role">{t("auth.roleLabel")}</label>
                  <select
                    id="account-role"
                    value={form.role}
                    onChange={(event) => setForm({ ...form, role: event.target.value })}
                  >
                    <option value="vendor">{t("auth.roleVendor")}</option>
                    <option value="customer">{t("auth.roleCustomer")}</option>
                  </select>
                </div>
              </div>
              {form.role === "vendor" && (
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
            </>
          )}

          <button className="primary" type="submit" disabled={submitting}>
            {submitting
              ? t("common.pleaseWait")
              : isRegistering
                ? t("auth.createAccount")
                : t("auth.signIn")}
          </button>
        </form>

        <div className="auth-switch">
          <span>{isRegistering ? t("auth.alreadyAccount") : t("auth.newUser")}</span>
          <button
            className="text-button"
            type="button"
            onClick={() => changeMode(isRegistering ? "login" : "register")}
            disabled={submitting}
          >
            {isRegistering ? t("auth.signIn") : t("auth.createAccount")}
          </button>
        </div>
      </section>
    </div>
  );
}
