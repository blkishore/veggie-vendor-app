import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import { useAuth } from "../context/AuthContext.jsx";
import { useLanguage } from "../context/LanguageContext.jsx";
import { speakText } from "../utils/voice.js";

const CATEGORY_CLASS = {
  order_new: "pending",
  order_booking: "confirmed",
  order_accepted: "confirmed",
  delivery_update: "confirmed",
  order_delivered: "confirmed",
  order_cancelled: "cancelled",
  payment: "confirmed",
  preorder_new: "pending",
  preorder_booking: "confirmed",
  preorder_confirmed: "confirmed",
  store_update: "confirmed",
  catalog_update: "confirmed",
  security: "pending",
  direct_message: "pending",
};

/**
 * Shared notification bell & persistent message inbox for both Vendor and Customer headers.
 */
export default function NotificationBell() {
  const {
    messages,
    unreadCount,
    messageChannels,
    refreshMessages,
    markMessageRead,
    markAllMessagesRead,
  } = useAuth();
  const { lang, t } = useLanguage();
  const [open, setOpen] = useState(false);
  const [testingPush, setTestingPush] = useState(false);
  const [pushTestFeedback, setPushTestFeedback] = useState(null);
  const wrapRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    refreshMessages();
    function handleOutside(event) {
      if (wrapRef.current && !wrapRef.current.contains(event.target)) {
        setOpen(false);
      }
    }
    function handleEscape(event) {
      if (event.key === "Escape") {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleEscape);
    };
  }, [open, refreshMessages]);

  return (
    <div className="notif-bell-wrap" ref={wrapRef}>
      <button
        type="button"
        className="ghost notif-bell-btn"
        aria-label={t("messages.inboxTitle")}
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
      >
        <span aria-hidden="true">🔔</span>
        <span className="notif-bell-label">{t("messages.inboxShort")}</span>
        {unreadCount > 0 && <span className="notif-badge">{unreadCount}</span>}
      </button>

      {open && (
        <>
          <div className="notif-backdrop" aria-hidden="true" onClick={() => setOpen(false)} />
          <section className="notif-popover" role="dialog" aria-label={t("messages.inboxTitle")}>
            <div className="notif-popover-header">
              <strong>{t("messages.inboxTitle")}</strong>
              <div className="notif-popover-actions">
                <button type="button" className="ghost chat-speak-btn" onClick={refreshMessages}>
                  {t("common.refresh")}
                </button>
                {unreadCount > 0 && (
                  <button type="button" className="ghost chat-speak-btn" onClick={markAllMessagesRead}>
                    {t("messages.markAllRead")}
                  </button>
                )}
                <button
                  type="button"
                  className="ghost chat-speak-btn"
                  aria-label={t("common.close")}
                  onClick={() => setOpen(false)}
                >
                  ✕
                </button>
              </div>
            </div>

          <div className="notif-list">
            {messages.length === 0 ? (
              <p className="empty-state" style={{ margin: "10px 0" }}>{t("messages.empty")}</p>
            ) : (
              messages.map((msg) => {
                const catKey = `messages.cat.${msg.category}`;
                const badgeLabel = t(catKey) === catKey ? msg.category : t(catKey);
                const badgeClass = CATEGORY_CLASS[msg.category] || "pending";
                return (
                  <div
                    key={msg.id}
                    className={`notif-item${msg.is_read ? "" : " unread"}`}
                    onClick={() => {
                      if (!msg.is_read) markMessageRead(msg.id);
                    }}
                  >
                    <div className="notif-item-top">
                      <span className={`status-pill ${badgeClass}`}>{badgeLabel}</span>
                      <span className="small-note">
                        {msg.created_at ? new Date(msg.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : ""}
                      </span>
                    </div>
                    <div className="notif-item-title">{msg.title}</div>
                    <div className="notif-item-body">{msg.body}</div>
                    <div className="order-actions" style={{ marginTop: "6px" }}>
                      <button
                        type="button"
                        className="ghost chat-speak-btn"
                        onClick={(e) => {
                          e.stopPropagation();
                          speakText(`${msg.title}. ${msg.body}`, { lang });
                        }}
                      >
                        🔊 {t("chat.speakReply")}
                      </button>
                      {msg.metadata?.tracking_code && (
                        <Link
                          className="ghost chat-speak-btn"
                          style={{ textDecoration: "none" }}
                          to={`/track/${msg.metadata.tracking_code}`}
                          onClick={(e) => {
                            e.stopPropagation();
                            setOpen(false);
                          }}
                        >
                          📍 {t("tracking.trackShort")}
                        </Link>
                      )}
                      {msg.metadata?.whatsapp_share_url && (
                        <a
                          className="ghost chat-speak-btn"
                          style={{ textDecoration: "none" }}
                          target="_blank"
                          rel="noopener noreferrer"
                          href={msg.metadata.whatsapp_share_url}
                          onClick={(e) => e.stopPropagation()}
                        >
                          💬 WhatsApp
                        </a>
                      )}
                      {!msg.is_read && (
                        <button
                          type="button"
                          className="ghost chat-speak-btn"
                          onClick={(e) => {
                            e.stopPropagation();
                            markMessageRead(msg.id);
                          }}
                        >
                          {t("messages.markRead")}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </div>

          <div className="notif-channels-footer">
            {pushTestFeedback && (
              <div
                className={`small-note${pushTestFeedback.ok ? "" : " status-message error"}`}
                style={{ marginBottom: "6px" }}
              >
                {pushTestFeedback.message}
              </div>
            )}
            <div className="order-actions" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: "6px" }}>
              <span className="small-note">
                {t("messages.channelsLabel")}: {t("messages.channelInApp")} ✓
                {messageChannels?.fcm_push
                  ? ` · ${t("messages.channelPush")} ✓`
                  : ` · ${t("messages.pushNeedsSetup")}`}
                {messageChannels?.whatsapp_cloud ? " · WhatsApp ✓" : ""}
                {messageChannels?.twilio_sms ? " · SMS ✓" : ""}
              </span>
              <div className="order-actions" style={{ gap: "6px" }}>
                <button
                  type="button"
                  className="ghost chat-speak-btn"
                  disabled={testingPush}
                  onClick={async () => {
                    setTestingPush(true);
                    setPushTestFeedback(null);
                    try {
                      const res = await api.sendTestPush();
                      setPushTestFeedback({ ok: Boolean(res?.ok), message: res?.message || "" });
                    } catch (err) {
                      setPushTestFeedback({ ok: false, message: err.message });
                    } finally {
                      setTestingPush(false);
                    }
                  }}
                >
                  {testingPush ? t("messages.testPushSending") : `🔔 ${t("messages.testPush")}`}
                </button>
                {messageChannels?.whatsapp_activate_url && (
                  <a
                    className="ghost chat-speak-btn"
                    style={{ textDecoration: "none" }}
                    target="_blank"
                    rel="noopener noreferrer"
                    href={messageChannels.whatsapp_activate_url}
                  >
                    💬 {t("messages.activateWhatsapp")}
                  </a>
                )}
              </div>
            </div>
          </div>
        </section>
        </>
      )}
    </div>
  );
}
