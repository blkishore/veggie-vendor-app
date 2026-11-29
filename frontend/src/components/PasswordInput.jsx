import { useState } from "react";
import { useLanguage } from "../context/LanguageContext.jsx";

/**
 * Shared password input with an accessible Show/Hide password toggle button.
 */
export default function PasswordInput({
  id,
  value,
  onChange,
  autoComplete = "current-password",
  placeholder = "",
  required = false,
  minLength,
}) {
  const { t } = useLanguage();
  const [visible, setVisible] = useState(false);

  return (
    <div className="password-field-wrap">
      <input
        id={id}
        type={visible ? "text" : "password"}
        autoComplete={autoComplete}
        value={value}
        onChange={onChange}
        placeholder={placeholder}
        required={required}
        minLength={minLength}
      />
      <button
        type="button"
        className="ghost password-toggle-btn"
        aria-pressed={visible}
        aria-label={visible ? t("auth.hidePassword") : t("auth.showPassword")}
        onClick={() => setVisible((prev) => !prev)}
      >
        {visible ? `🙈 ${t("auth.hidePassword")}` : `👁️ ${t("auth.showPassword")}`}
      </button>
    </div>
  );
}
