import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, formatINR } from "../api.js";
import AppHeader from "../components/AppHeader.jsx";
import OrderPointMap from "../components/OrderPointMap.jsx";
import OrderQuickMessage from "../components/OrderQuickMessage.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { formatQuantityUnit, getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";
import { speakText } from "../utils/voice.js";

export default function TrackOrderPage() {
  const { trackingCode } = useParams();
  const { auth, logout } = useAuth();
  const { lang, t } = useLanguage();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState(null);

  const load = useCallback(async (manual = false) => {
    if (!trackingCode) return;
    if (manual) setRefreshing(true);
    try {
      const payload = await api.trackOrderPublic(trackingCode);
      setData(payload);
      setError(null);
    } catch (loadErr) {
      setError(loadErr.message);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [trackingCode]);

  useEffect(() => {
    load(false);
    const timer = setInterval(() => {
      if (typeof document === "undefined" || document.visibilityState === "visible") {
        load(false);
      }
    }, 15000);
    return () => clearInterval(timer);
  }, [load]);

  const stage = data?.delivery_stage || "placed";
  const displayOrderNum = data?.vendor_order_number ?? data?.order_id;
  const originUrl =
    typeof window !== "undefined" &&
    !window.location.origin.includes("localhost") &&
    !window.location.origin.startsWith("capacitor")
      ? `${window.location.origin}/track/${trackingCode}`
      : "";
  const shareUrl = originUrl || data?.tracking_url || `/track/${trackingCode}`;
  const shareText = data
    ? `*${data.vendor?.name || t("app.title")}*\nOrder #${displayOrderNum} (${t(`tracking.stage.${stage}`)})\nTotal: ${formatINR(data.total_amount)}\nTrack live: ${shareUrl}`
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
            <button type="button" className="ghost" disabled={refreshing} onClick={() => load(true)}>
              {refreshing && <span className="loading-spinner inline-spinner" aria-hidden="true" />}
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
                    {t("orders.orderNumber", { id: displayOrderNum })} · {data.mode} · {formatINR(data.total_amount)}
                  </div>
                </div>
                <span className={`status-pill ${data.status === "cancelled" ? "cancelled" : "confirmed"}`}>
                  {t(`tracking.stage.${stage}`)}
                </span>
              </div>

              <OrderPointMap mode={data.mode} stage={stage} status={data.status} />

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
                    <strong>{formatQuantityUnit(it.quantity, it.unit || "kg")} · {formatINR(it.quantity * it.unit_price)}</strong>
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
