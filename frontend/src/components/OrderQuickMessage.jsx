import { useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../context/AuthContext.jsx";
import { useLanguage } from "../context/LanguageContext.jsx";

/**
 * Reusable inline quick-message composer attached to an order card.
 */
export default function OrderQuickMessage({ orderId, placeholder, onSent }) {
  const { t } = useLanguage();
  const { refreshMessages } = useAuth();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [statusMsg, setStatusMsg] = useState(null);

  async function handleSubmit(event) {
    event.preventDefault();
    const clean = text.trim();
    if (!clean) return;
    setSending(true);
    setStatusMsg(null);
    try {
      await api.sendOrderMessage({ order_id: orderId, message: clean });
      setText("");
      setOpen(false);
      setStatusMsg(t("messages.sentOk"));
      refreshMessages?.();
      onSent?.();
    } catch (err) {
      setStatusMsg(err.message);
    } finally {
      setSending(false);
    }
  }

  return (
    <div style={{ width: "100%", marginTop: "6px" }}>
      <div className="order-actions">
        <button
          type="button"
          className="ghost chat-speak-btn"
          onClick={() => {
            setOpen((prev) => !prev);
            setStatusMsg(null);
          }}
        >
          💬 {t("messages.sendNote")}
        </button>
        {statusMsg && <span className="small-note">{statusMsg}</span>}
      </div>
      {open && (
        <form onSubmit={handleSubmit} className="order-msg-form">
          <input
            type="text"
            className="form-control"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={placeholder || t("messages.notePlaceholder")}
            maxLength={500}
            required
          />
          <button type="submit" className="primary btn-compact" disabled={sending || !text.trim()}>
            {sending && <span className="loading-spinner inline-spinner" aria-hidden="true" />}
            {sending ? t("messages.sending") : t("messages.sendBtn")}
          </button>
        </form>
      )}
    </div>
  );
}
