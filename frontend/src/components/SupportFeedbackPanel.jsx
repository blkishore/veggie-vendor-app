import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { useLanguage } from "../context/LanguageContext.jsx";

const CATEGORIES = [
  "performance",
  "suggestion",
  "bug",
  "support",
  "general",
];

/**
 * Shared Support & App Feedback form + ticket list for both Vendors and Customers.
 */
export default function SupportFeedbackPanel({ pageContext = "" }) {
  const { t } = useLanguage();
  const [category, setCategory] = useState("performance");
  const [rating, setRating] = useState(5);
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [loading, setLoading] = useState(true);
  const [tickets, setTickets] = useState([]);
  const [historyError, setHistoryError] = useState(null);
  const [contactLinks, setContactLinks] = useState({
    support_email: null,
    whatsapp_support_url: null,
  });
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const loadTickets = useCallback(async () => {
    setLoading(true);
    setHistoryError(null);
    try {
      const res = await api.getMySupportFeedback();
      setTickets(res.items || []);
      setContactLinks({
        support_email: res.support_email || null,
        whatsapp_support_url: res.whatsapp_support_url || null,
      });
    } catch (loadError) {
      setHistoryError(loadError.message || "");
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    loadTickets();
  }, [loadTickets]);

  async function handleSubmit(event) {
    event.preventDefault();
    const trimmed = message.trim();
    if (!trimmed) return;
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.submitSupportFeedback({
        category,
        rating,
        subject: subject.trim(),
        message: trimmed,
        page_context: pageContext || window.location.pathname,
      });
      setNotice(t("support.submittedNotice", { id: res.ticket?.id || "" }));
      setSubject("");
      setMessage("");
      if (res.ticket) {
        setTickets((prev) => [res.ticket, ...prev]);
      } else {
        await loadTickets();
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="dashboard-content">
      <section className="card" aria-labelledby="support-heading">
        <div className="section-title-row">
          <div>
            <h3 id="support-heading">💬 {t("support.heading")}</h3>
            <p className="helper-text" style={{ marginBottom: 0 }}>{t("support.subheading")}</p>
          </div>
          <div className="order-actions">
            {contactLinks.whatsapp_support_url && (
              <a
                className="ghost chat-speak-btn"
                style={{ textDecoration: "none" }}
                href={contactLinks.whatsapp_support_url}
                target="_blank"
                rel="noopener noreferrer"
              >
                💬 WhatsApp
              </a>
            )}
            {contactLinks.support_email && (
              <a
                className="ghost chat-speak-btn"
                style={{ textDecoration: "none" }}
                href={`mailto:${contactLinks.support_email}?subject=${encodeURIComponent("Veggie Vendor App Support & Feedback")}`}
              >
                ✉️ {contactLinks.support_email}
              </a>
            )}
          </div>
        </div>

        {error && <div className="status-message error" role="alert" style={{ marginTop: "12px" }}>{error}</div>}
        {notice && <div className="status-message success" role="status" style={{ marginTop: "12px" }}>{notice}</div>}

        <form onSubmit={handleSubmit} style={{ marginTop: "14px" }}>
          <div className="field-row">
            <div className="field">
              <label htmlFor="support-category">{t("support.categoryLabel")}</label>
              <select
                id="support-category"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
              >
                {CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {t(`support.cat.${cat}`)}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>{t("support.ratingLabel")}</label>
              <div className="order-actions" role="group" aria-label={t("support.ratingLabel")}>
                {[1, 2, 3, 4, 5].map((star) => (
                  <button
                    key={star}
                    type="button"
                    className={`mode-tab${rating === star ? " active" : ""}`}
                    aria-pressed={rating === star}
                    onClick={() => setRating(star)}
                  >
                    {"★".repeat(star)}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="field" style={{ marginTop: "10px" }}>
            <label htmlFor="support-subject">{t("support.subjectLabel")}</label>
            <input
              id="support-subject"
              type="text"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              placeholder={t("support.subjectPlaceholder")}
            />
          </div>

          <div className="field" style={{ marginTop: "10px" }}>
            <label htmlFor="support-message">{t("support.messageLabel")}</label>
            <textarea
              id="support-message"
              rows={4}
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              placeholder={t("support.messagePlaceholder")}
              required
            />
          </div>

          <div className="button-row" style={{ marginTop: "12px" }}>
            <button className="primary" type="submit" disabled={submitting || !message.trim()}>
              {submitting && <span className="loading-spinner inline-spinner" aria-hidden="true" />}
              {submitting ? t("support.sending") : t("support.submitBtn")}
            </button>
          </div>
        </form>
      </section>

      <section className="card" aria-labelledby="support-history-heading">
        <div className="section-title-row">
          <h4 id="support-history-heading">{t("support.historyHeading")}</h4>
          <span className="small-note">{tickets.length}</span>
        </div>

        {loading ? (
          <p className="small-note">{t("common.loading")}</p>
        ) : historyError !== null ? (
          <div className="status-message error" role="alert" style={{ marginTop: "8px" }}>
            {historyError || t("support.historyLoadError")}
            <button type="button" className="ghost" onClick={loadTickets} style={{ marginLeft: "8px" }}>
              {t("common.refresh")}
            </button>
          </div>
        ) : tickets.length === 0 ? (
          <p className="empty-state" style={{ marginTop: "8px" }}>{t("support.historyEmpty")}</p>
        ) : (
          <div className="order-list" style={{ marginTop: "10px" }}>
            {tickets.map((ticket) => (
              <article key={ticket.id} className="order-card order-card-stack">
                <div style={{ width: "100%" }}>
                  <div className="order-title">
                    #{ticket.id} · {t(`support.cat.${ticket.category}`)}
                    {ticket.subject ? ` — ${ticket.subject}` : ""}
                  </div>
                  <div className="order-meta" style={{ marginTop: "4px" }}>
                    {ticket.message}
                  </div>
                  <div className="order-actions" style={{ marginTop: "6px" }}>
                    <span className="status-pill confirmed">{ticket.status || "received"}</span>
                    {ticket.rating && <span className="status-pill">{"★".repeat(ticket.rating)}</span>}
                    {ticket.created_at && (
                      <span className="small-note">
                        {new Date(ticket.created_at).toLocaleString()}
                      </span>
                    )}
                  </div>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
