import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, formatINR } from "../api.js";
import AppHeader from "../components/AppHeader.jsx";
import OrderQuickMessage from "../components/OrderQuickMessage.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";
import { speakText } from "../utils/voice.js";

const DELIVERY_STEPS = ["placed", "accepted", "packing", "out_for_delivery", "delivered"];
const PICKUP_STEPS = ["placed", "accepted", "packing", "ready_for_pickup", "delivered"];

export default function TrackOrderPage() {
  const { trackingCode } = useParams();
  const { auth, logout } = useAuth();
  const { lang, t } = useLanguage();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    if (!trackingCode) return;
    try {
      const payload = await api.trackOrderPublic(trackingCode);
      setData(payload);
      setError(null);
    } catch (loadErr) {
      setError(loadErr.message);
    } finally {
      setLoading(false);
    }
  }, [trackingCode]);

  useEffect(() => {
    load();
    const timer = setInterval(() => {
      if (typeof document === "undefined" || document.visibilityState === "visible") {
        load();
      }
    }, 15000);
    return () => clearInterval(timer);
  }, [load]);

  const steps = data?.mode === "delivery" ? DELIVERY_STEPS : PICKUP_STEPS;
  const stage = data?.delivery_stage || "placed";
  const currentIdx = steps.indexOf(stage);
  const shareUrl =
    typeof window !== "undefined" ? `${window.location.origin}/track/${trackingCode}` : `/track/${trackingCode}`;
  const shareText = data
    ? `*${data.vendor?.name || t("app.title")}*\nOrder #${data.order_id} (${t(`tracking.stage.${stage}`)})\nTotal: ${formatINR(data.total_amount)}\nTrack live: ${shareUrl}`
    : shareUrl;

  return (
    <div className="app-shell">
      <AppHeader user={auth?.user} onLogout={logout} />
      <main>
        <div className="section-header">
          <div>
            <p className="eyebrow">{t("tracking.eyebrow")}</p>
            <h2>{t("tracking.title", { code: (trackingCode || "").toUpperCase() })}</h2>
          </div>
          <div className="button-row">
            <button type="button" className="ghost" onClick={load}>
              {t("common.refresh")}
            </button>
            <Link className="ghost" style={{ textDecoration: "none" }} to="/">
              {t("common.returnHome")}
            </Link>
          </div>
        </div>

        {loading ? (
          <div className="loading-state" role="status">
            <span className="loading-spinner" aria-hidden="true" />
            {t("common.loading")}
          </div>
        ) : error ? (
          <div className="status-message error" role="alert">{error}</div>
        ) : data ? (
          <div className="grid-2">
            <section className="card">
              <div className="section-title-row">
                <div>
                  <h3>{data.vendor?.name || t("app.title")}</h3>
                  <div className="small-note">
                    {t("orders.orderNumber", { id: data.order_id })} · {data.mode} · {formatINR(data.total_amount)}
                  </div>
                </div>
                <span className={`status-pill ${data.status === "cancelled" ? "cancelled" : "confirmed"}`}>
                  {t(`tracking.stage.${stage}`)}
                </span>
              </div>

              {data.status !== "cancelled" && (
                <div className="tracking-stepper" aria-label={t("tracking.progressLabel")}>
                  {steps.map((stepKey, idx) => {
                    const done = currentIdx >= idx;
                    return (
                      <div key={stepKey} className={`tracking-step${done ? " done" : ""}`}>
                        <span className="tracking-dot" aria-hidden="true">{done ? "✓" : idx + 1}</span>
                        <span>{t(`tracking.stage.${stepKey}`)}</span>
                      </div>
                    );
                  })}
                </div>
              )}

              {data.tracking_note && (
                <div className="status-message info" style={{ marginTop: "12px" }}>
                  {data.tracking_note}
                </div>
              )}

              <div className="button-row" style={{ marginTop: "12px" }}>
                <button
                  type="button"
                  className="ghost"
                  onClick={() =>
                    speakText(
                      `Order ${data.order_id} with ${data.vendor?.name || "vendor"} is ${t(`tracking.stage.${stage}`)}. ${data.tracking_note || ""}`,
                      { lang }
                    )
                  }
                >
                  🔊 {t("chat.speakReply")}
                </button>
                <a
                  className="ghost"
                  style={{ textDecoration: "none" }}
                  target="_blank"
                  rel="noopener noreferrer"
                  href={`https://wa.me/?text=${encodeURIComponent(shareText)}`}
                >
                  💬 {t("customer.shareWhatsapp")}
                </a>
                {data.status !== "cancelled" && data.vendor?.upi_id && (
                  <a
                    className="primary"
                    style={{ textDecoration: "none" }}
                    href={`upi://pay?pa=${encodeURIComponent(data.vendor.upi_id)}&pn=${encodeURIComponent(data.vendor.name || "Vendor")}&am=${encodeURIComponent(data.total_amount)}&cu=INR&tn=${encodeURIComponent(`Order #${data.order_id}`)}`}
                  >
                    {t("customer.payViaUpi", { amount: formatINR(data.total_amount) })}
                  </a>
                )}
              </div>

              {data.status !== "cancelled" && data.vendor?.payment_qr_url && (
                <div className="payment-box" style={{ marginTop: "14px" }}>
                  <div className="field-label" style={{ marginBottom: "8px" }}>{t("customer.paymentInfoHeading")}</div>
                  <img
                    src={api.resolveAssetUrl(data.vendor.payment_qr_url)}
                    alt={t("settings.paymentQrHeading")}
                    className="payment-qr-img"
                  />
                </div>
              )}

              <h4 style={{ marginTop: "18px" }}>{t("tracking.itemsHeading")}</h4>
              <div className="order-list">
                {(data.items || []).map((it) => (
                  <div key={it.id} className="order-summary-line">
                    <span>{getLocalizedName(it, lang) || it.product_name}</span>
                    <strong>{it.quantity} {it.unit} · {formatINR(it.quantity * it.unit_price)}</strong>
                  </div>
                ))}
              </div>
              <div className="order-total">
                <span>{t("common.total")}</span>
                <strong>{formatINR(data.total_amount)}</strong>
              </div>

              {auth?.user && (
                <div style={{ marginTop: "14px" }}>
                  <OrderQuickMessage orderId={data.order_id} onSent={load} />
                </div>
              )}
            </section>

            <section className="card">
              <h3>{t("tracking.timelineHeading")}</h3>
              <div className="tracking-timeline">
                {(data.events || []).map((ev) => (
                  <div key={ev.id} className="tracking-timeline-item">
                    <div className="notif-item-top">
                      <strong>{ev.title}</strong>
                      <span className="small-note">
                        {ev.created_at ? new Date(ev.created_at).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : ""}
                      </span>
                    </div>
                    {ev.description && <div className="notif-item-body">{ev.description}</div>}
                  </div>
                ))}
              </div>
            </section>
          </div>
        ) : null}
      </main>
    </div>
  );
}
