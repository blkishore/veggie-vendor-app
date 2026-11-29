import { Link } from "react-router-dom";
import { formatINR } from "../api.js";
import { formatQuantityUnit, getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";

export default function DigitalBillCard({ bill, buyerName, onStartAnother }) {
  const { lang, t } = useLanguage();
  if (!bill) return null;

  const items = Array.isArray(bill.items) ? bill.items : [];
  const totalAmount = Number(bill.totalAmount ?? bill.total_amount ?? 0);
  const createdLabel = bill.createdAt
    ? new Date(bill.createdAt).toLocaleString("en-IN", {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : new Date().toLocaleString("en-IN", {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });

  const payModeLabel =
    bill.paymentMode === "upi"
      ? t("payment.methodUpi")
      : bill.paymentMode === "qr"
        ? t("payment.methodQr")
        : t("payment.methodCash");

  const whatsappText = [
    `🧾 *${bill.vendorName || "Veggie Vendor"} — Bill #${bill.id}*`,
    `Date: ${createdLabel}`,
    `Mode: ${bill.mode} | Payment: ${payModeLabel}`,
    ...items.map((it) => {
      const name = getLocalizedName(it, lang) || it.name || "Item";
      const qtyStr = formatQuantityUnit(it.quantity, it.unit || "kg");
      const lineTotal = Number(it.lineTotal ?? Number(it.quantity || 0) * Number(it.unitPrice ?? it.unit_price ?? 0));
      return `• ${name}: ${qtyStr} = ${formatINR(lineTotal)}`;
    }),
    `*Grand Total: ${formatINR(totalAmount)}*`,
    bill.trackingUrl ? `Track live: ${bill.trackingUrl}` : "",
  ]
    .filter(Boolean)
    .join("\n");

  return (
    <section className="bill-shell" aria-live="polite">
      <article className="digital-bill">
        <div className="bill-perforation bill-perforation-top" aria-hidden="true" />
        <header className="bill-header">
          <div className="bill-brand-row">
            <div className="bill-stamp">✓ {t("bill.verifiedStamp")}</div>
            <span className="bill-invoice-id">#{bill.id}</span>
          </div>
          <h2>{bill.vendorName || t("app.title")}</h2>
          <p className="bill-subtitle">{t("bill.digitalReceipt")}</p>
          <div className="bill-meta-grid">
            <div>
              <span>{t("bill.dateLabel")}</span>
              <strong>{createdLabel}</strong>
            </div>
            <div>
              <span>{t("bill.customerLabel")}</span>
              <strong>{bill.customerName || buyerName || "Customer"}</strong>
            </div>
            <div>
              <span>{t("bill.modeLabel")}</span>
              <strong>{bill.mode === "delivery" ? t("customer.delivery") : t("customer.pickup")}</strong>
            </div>
            <div>
              <span>{t("bill.paymentLabel")}</span>
              <strong>{payModeLabel}</strong>
            </div>
            {bill.trackingCode && (
              <div>
                <span>{t("bill.trackingCodeLabel")}</span>
                <strong className="bill-mono">{bill.trackingCode}</strong>
              </div>
            )}
            {bill.pickupSlot && bill.mode === "pickup" && (
              <div>
                <span>{t("cart.pickupSlot")}</span>
                <strong>{bill.pickupSlot}</strong>
              </div>
            )}
            {bill.deliveryAddress && bill.mode === "delivery" && (
              <div style={{ gridColumn: "1 / -1" }}>
                <span>{t("cart.deliveryAddress")}</span>
                <strong>{bill.deliveryAddress}</strong>
              </div>
            )}
            {bill.note && (
              <div style={{ gridColumn: "1 / -1" }}>
                <span>{t("cart.orderNote")}</span>
                <strong>{bill.note}</strong>
              </div>
            )}
          </div>
        </header>

        <div className="bill-divider" aria-hidden="true" />

        <div className="bill-table-wrap">
          <table className="bill-table">
            <thead>
              <tr>
                <th>{t("bill.colItem")}</th>
                <th>{t("bill.colQty")}</th>
                <th>{t("bill.colRate")}</th>
                <th style={{ textAlign: "right" }}>{t("bill.colAmount")}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((it, idx) => {
                const unit = it.unit || "kg";
                const rate = Number(it.unitPrice ?? it.unit_price ?? it.price ?? 0);
                const qty = Number(it.quantity || 0);
                const lineAmt = Number(it.lineTotal ?? qty * rate);
                return (
                  <tr key={it.product_id ?? idx}>
                    <td className="bill-item-name">{getLocalizedName(it, lang) || it.name}</td>
                    <td>{formatQuantityUnit(qty, unit)}</td>
                    <td>{formatINR(rate)}/{unit}</td>
                    <td style={{ textAlign: "right", fontWeight: 700 }}>{formatINR(lineAmt)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <div className="bill-divider" aria-hidden="true" />

        <footer className="bill-totals">
          <div className="bill-total-row">
            <span>{t("bill.itemsCount", { count: items.length })}</span>
            <span>{formatINR(totalAmount)}</span>
          </div>
          <div className="bill-total-row">
            <span>{t("bill.platformFee")}</span>
            <span className="bill-free">{t("bill.freeLabel")}</span>
          </div>
          <div className="bill-grand-total">
            <span>{t("bill.grandTotal")}</span>
            <strong>{formatINR(totalAmount)}</strong>
          </div>
          {bill.upiRef && (
            <p className="bill-note-line">
              {t("payment.upiRefLabel")}: <span className="bill-mono">{bill.upiRef}</span>
            </p>
          )}
          <p className="bill-thanks-line">🌿 {t("bill.thankYouFooter")}</p>
        </footer>
        <div className="bill-perforation bill-perforation-bottom" aria-hidden="true" />
      </article>

      <div className="bill-actions no-print">
        {bill.trackingCode && (
          <Link className="primary" style={{ textDecoration: "none" }} to={`/track/${bill.trackingCode}`}>
            📍 {t("tracking.trackOrder")}
          </Link>
        )}
        <a
          className="ghost"
          style={{ textDecoration: "none" }}
          target="_blank"
          rel="noopener noreferrer"
          href={
            bill.whatsappShareUrl ||
            `https://wa.me/?text=${encodeURIComponent(whatsappText)}`
          }
        >
          💬 {t("bill.shareWhatsapp")}
        </a>
        {typeof window !== "undefined" && typeof window.print === "function" && (
          <button type="button" className="ghost" onClick={() => window.print()}>
            🖨️ {t("bill.printReceipt")}
          </button>
        )}
        {onStartAnother && (
          <button type="button" className="ghost" onClick={onStartAnother}>
            🛍️ {t("customer.startAnother")}
          </button>
        )}
      </div>
    </section>
  );
}
