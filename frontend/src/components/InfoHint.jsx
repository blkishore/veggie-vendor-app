import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useLanguage } from "../context/LanguageContext.jsx";
import { speakText } from "../utils/voice.js";

/**
 * Contextual helper ("👁️") that opens smoothly on hover (desktop) or focus,
 * and also supports tap/click on touch devices without obscuring the page.
 */
export default function InfoHint({ title, text, label }) {
  const { lang, t } = useLanguage();
  const [hoverOpen, setHoverOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [coords, setCoords] = useState(null);
  const wrapRef = useRef(null);
  const closeTimerRef = useRef(null);

  const open = hoverOpen || pinned;

  const cancelCloseTimer = useCallback(() => {
    if (closeTimerRef.current) {
      clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
  }, []);

  const scheduleHoverClose = useCallback(() => {
    cancelCloseTimer();
    closeTimerRef.current = setTimeout(() => {
      setHoverOpen(false);
    }, 150);
  }, [cancelCloseTimer]);

  const updatePosition = useCallback(() => {
    if (!wrapRef.current || typeof window === "undefined") return;
    const rect = wrapRef.current.getBoundingClientRect();
    const popWidth = Math.min(320, window.innerWidth - 24);
    const left = Math.max(
      12,
      Math.min(rect.left + rect.width / 2 - popWidth / 2, window.innerWidth - popWidth - 12)
    );
    const placeAbove = rect.bottom + 190 > window.innerHeight && rect.top > 180;
    const top = placeAbove ? Math.max(12, rect.top - 8) : Math.min(window.innerHeight - 24, rect.bottom + 8);
    setCoords({ left, top, placeAbove, width: popWidth });
  }, []);

  useLayoutEffect(() => {
    if (!open) return;
    updatePosition();
  }, [open, updatePosition]);

  useEffect(() => {
    if (!open) return undefined;
    function onKey(event) {
      if (event.key === "Escape") {
        setHoverOpen(false);
        setPinned(false);
      }
    }
    function onDocPointerDown(event) {
      if (wrapRef.current && !wrapRef.current.contains(event.target)) {
        setHoverOpen(false);
        setPinned(false);
      }
    }
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDocPointerDown);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDocPointerDown);
    };
  }, [open, updatePosition]);

  useEffect(() => () => cancelCloseTimer(), [cancelCloseTimer]);

  if (!text) return null;

  return (
    <span
      ref={wrapRef}
      className="info-eye-wrap"
      onMouseEnter={() => {
        cancelCloseTimer();
        setHoverOpen(true);
      }}
      onMouseLeave={scheduleHoverClose}
      onFocus={() => {
        cancelCloseTimer();
        setHoverOpen(true);
      }}
      onBlur={(event) => {
        if (wrapRef.current && !wrapRef.current.contains(event.relatedTarget)) {
          setHoverOpen(false);
        }
      }}
    >
      <button
        type="button"
        className={`info-eye-btn${open ? " is-active" : ""}`}
        aria-label={label || title || t("hint.moreInfo")}
        aria-expanded={open}
        onClick={(event) => {
          event.stopPropagation();
          setPinned((prev) => !prev);
        }}
      >
        <span aria-hidden="true">👁️</span>
      </button>

      {open && (
        <div
          className={`info-eye-popover${coords?.placeAbove ? " is-above" : ""}`}
          role="tooltip"
          aria-label={title || t("hint.moreInfo")}
          style={
            coords
              ? {
                  left: `${coords.left}px`,
                  top: `${coords.top}px`,
                  width: `${coords.width}px`,
                  transform: coords.placeAbove ? "translateY(-100%)" : "none",
                }
              : undefined
          }
          onMouseEnter={cancelCloseTimer}
          onMouseLeave={scheduleHoverClose}
          onClick={(event) => event.stopPropagation()}
        >
          <div className="info-eye-popover-header">
            <strong>👁️ {title || t("hint.moreInfo")}</strong>
            {pinned && (
              <button
                type="button"
                className="ghost chat-speak-btn"
                aria-label={t("common.close")}
                onClick={() => {
                  setPinned(false);
                  setHoverOpen(false);
                }}
              >
                ✕
              </button>
            )}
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
            {pinned && (
              <button
                type="button"
                className="primary btn-compact"
                onClick={() => {
                  setPinned(false);
                  setHoverOpen(false);
                }}
              >
                {t("hint.gotIt")}
              </button>
            )}
          </div>
        </div>
      )}
    </span>
  );
}
