import { useEffect, useState } from "react";
import { useLanguage } from "../context/LanguageContext.jsx";
import { speakText } from "../utils/voice.js";

/**
 * Simple tap-friendly eye helper ("👁️") for non-technical / street-seller users.
 * Tapping opens an easy-to-read explanation popup with a voice read-aloud button.
 */
export default function InfoHint({ title, text, label }) {
  const { lang, t } = useLanguage();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) return undefined;
    function onKey(event) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  if (!text) return null;

  return (
    <span className="info-eye-wrap">
      <button
        type="button"
        className="info-eye-btn"
        aria-label={label || title || t("hint.moreInfo")}
        aria-expanded={open}
        title={label || title || t("hint.moreInfo")}
        onClick={(event) => {
          event.stopPropagation();
          setOpen((prev) => !prev);
        }}
      >
        <span aria-hidden="true">👁️</span>
      </button>

      {open && (
        <>
          <div
            className="info-eye-backdrop"
            aria-hidden="true"
            onClick={(event) => {
              event.stopPropagation();
              setOpen(false);
            }}
          />
          <div
            className="info-eye-popover"
            role="dialog"
            aria-label={title || t("hint.moreInfo")}
            onClick={(event) => event.stopPropagation()}
          >
            <div className="info-eye-popover-header">
              <strong>👁️ {title || t("hint.moreInfo")}</strong>
              <button
                type="button"
                className="ghost chat-speak-btn"
                aria-label={t("common.close")}
                onClick={() => setOpen(false)}
              >
                ✕
              </button>
            </div>
            <p className="info-eye-popover-body">{text}</p>
            <div className="info-eye-popover-actions">
              <button
                type="button"
                className="ghost chat-speak-btn"
                onClick={() => speakText(`${title ? `${title}. ` : ""}${text}`, { lang })}
              >
                🔊 {t("hint.listen")}
              </button>
              <button
                type="button"
                className="primary btn-compact"
                onClick={() => setOpen(false)}
              >
                {t("hint.gotIt")}
              </button>
            </div>
          </div>
        </>
      )}
    </span>
  );
}
