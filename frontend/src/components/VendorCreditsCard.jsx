import { useCallback, useEffect, useState } from "react";
import { api, formatINR } from "../api.js";
import { useLanguage } from "../context/LanguageContext.jsx";

export default function VendorCreditsCard({ vendorId, onSettled }) {
  const { t } = useLanguage();
  const [entries, setEntries] = useState([]);
  const [unpaidTotal, setUnpaidTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [payingId, setPayingId] = useState(null);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [form, setForm] = useState({
    customer_name: "",
    customer_phone: "",
    amount: "",
    note: "",
  });

  const loadCredits = useCallback(async () => {
    if (!vendorId) return;
    try {
      const data = await api.listVendorCredits(vendorId);
      setEntries(data.entries || []);
      setUnpaidTotal(Number(data.unpaid_total || 0));
      setError(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [vendorId]);

  useEffect(() => {
    loadCredits();
  }, [loadCredits]);

  async function handleAddCredit(event) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (form.customer_name.trim().length < 2) {
      setError(t("cart.customerNameRequired"));
      return;
    }
    const amt = Number(form.amount);
    if (!Number.isFinite(amt) || amt <= 0) {
      setError(t("credits.amountRequired"));
      return;
    }
    setSaving(true);
    try {
      await api.createVendorCredit(vendorId, {
        customer_name: form.customer_name.trim(),
        customer_phone: form.customer_phone.trim(),
        amount: amt,
        note: form.note.trim(),
      });
      setForm({ customer_name: "", customer_phone: "", amount: "", note: "" });
      setNotice(t("credits.added"));
      await loadCredits();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  async function handlePay(entry, mode) {
    setError(null);
    setNotice(null);
    setPayingId(entry.id);
    try {
      await api.payVendorCredit(vendorId, entry.id, mode);
      setNotice(t("credits.settledNotice", { name: entry.customer_name, amount: formatINR(entry.amount) }));
      await loadCredits();
      if (onSettled) await onSettled();
    } catch (err) {
      setError(err.message);
    } finally {
      setPayingId(null);
    }
  }

  return (
    <section className="card task-surface" aria-labelledby="vendor-credits-heading">
      <div className="task-surface-head">
        <div>
          <span className="section-kicker">📒 {t("credits.kicker")}</span>
          <h3 id="vendor-credits-heading">{t("credits.heading")}</h3>
          <span className="small-note">{t("credits.subheading")}</span>
        </div>
        <span className={`status-pill ${unpaidTotal > 0 ? "pending" : "confirmed"}`}>
          {t("credits.unpaidTotal")}: {formatINR(unpaidTotal)}
        </span>
      </div>

      {error && <div className="status-message error" role="alert">{error}</div>}
      {notice && <div className="status-message success" role="status">{notice}</div>}

      <form onSubmit={handleAddCredit} style={{ marginBottom: "16px" }}>
        <div className="field-row">
          <div className="field">
            <label htmlFor="credit-name">
              {t("cart.customerName")}
              <span className="req-star" aria-hidden="true">*</span>
            </label>
            <input
              id="credit-name"
              value={form.customer_name}
              onChange={(e) => setForm((p) => ({ ...p, customer_name: e.target.value }))}
              placeholder={t("auth.yourNamePlaceholder")}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="credit-phone">{t("auth.phone")}</label>
            <input
              id="credit-phone"
              type="tel"
              inputMode="tel"
              value={form.customer_phone}
              onChange={(e) => setForm((p) => ({ ...p, customer_phone: e.target.value }))}
              placeholder={t("auth.phonePlaceholder")}
            />
          </div>
          <div className="field" style={{ maxWidth: "150px" }}>
            <label htmlFor="credit-amount">
              {t("orders.amount")}
              <span className="req-star" aria-hidden="true">*</span>
            </label>
            <input
              id="credit-amount"
              type="number"
              min="1"
              step="0.01"
              inputMode="decimal"
              value={form.amount}
              onChange={(e) => setForm((p) => ({ ...p, amount: e.target.value }))}
              placeholder="e.g. 120"
              required
            />
          </div>
          <div className="field">
            <label htmlFor="credit-note">{t("credits.noteLabel")}</label>
            <input
              id="credit-note"
              value={form.note}
              onChange={(e) => setForm((p) => ({ ...p, note: e.target.value }))}
              placeholder={t("credits.notePlaceholder")}
            />
          </div>
        </div>
        <button className="primary btn-compact" type="submit" disabled={saving}>
          {saving ? t("common.pleaseWait") : `+ ${t("credits.addBtn")}`}
        </button>
      </form>

      {loading ? (
        <div className="loading-state" role="status">
          <span className="loading-spinner" aria-hidden="true" />
          {t("common.loading")}
        </div>
      ) : entries.length === 0 ? (
        <p className="empty-state">{t("credits.empty")}</p>
      ) : (
        <div className="order-list">
          {entries.map((entry) => {
            const isPaid = entry.status === "paid";
            const cleanDigits = (entry.customer_phone || "").replace(/\D/g, "");
            const waText = encodeURIComponent(
              `Hello ${entry.customer_name}, friendly reminder for pending balance of ${formatINR(entry.amount)}${entry.note ? ` (${entry.note})` : ""}. Thank you!`
            );
            const waUrl = cleanDigits.length >= 10 ? `https://wa.me/${cleanDigits}?text=${waText}` : null;
            return (
              <div
                key={entry.id}
                className={`order-card order-card-stack ${isPaid ? "status-fulfilled" : "status-pending"}`}
              >
                <div>
                  <div className="order-title">
                    {entry.customer_name} · {formatINR(entry.amount)}
                  </div>
                  <div className="order-meta">
                    {entry.customer_phone || t("settings.notProvided")}
                    {entry.note ? ` · ${entry.note}` : ""}
                  </div>
                </div>
                <div className="order-actions" style={{ flexWrap: "wrap" }}>
                  <span className={`status-pill ${isPaid ? "confirmed" : "pending"}`}>
                    {isPaid
                      ? `${t("credits.paid")} (${(entry.paid_mode || "cash").toUpperCase()})`
                      : t("credits.unpaid")}
                  </span>
                  {!isPaid && (
                    <>
                      {waUrl && (
                        <a
                          href={waUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="ghost chat-speak-btn"
                          style={{ textDecoration: "none" }}
                        >
                          💬 {t("credits.remindWhatsapp")}
                        </a>
                      )}
                      <button
                        type="button"
                        className="ghost btn-compact"
                        disabled={payingId === entry.id}
                        onClick={() => handlePay(entry, "cash")}
                      >
                        ✓ {t("orders.cash")}
                      </button>
                      <button
                        type="button"
                        className="primary btn-compact"
                        disabled={payingId === entry.id}
                        onClick={() => handlePay(entry, "upi")}
                      >
                        ✓ {t("orders.upi")}
                      </button>
                    </>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
