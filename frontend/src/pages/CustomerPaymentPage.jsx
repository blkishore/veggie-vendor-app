import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, formatINR } from "../api.js";
import OrderStepper from "../components/OrderStepper.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { useCustomerCart } from "../context/CustomerCartContext.jsx";
import { formatQuantityUnit, getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";

export default function CustomerPaymentPage() {
  const { lang, t } = useLanguage();
  const { refreshMessages } = useAuth();
  const navigate = useNavigate();
  const {
    buyerId,
    currentVendorId,
    currentVendor,
    cartItems,
    cartTotal,
    loadingCatalog,
    catalogError,
    clearCart,
    checkoutDetails,
    setCheckoutDetails,
    setLatestBill,
  } = useCustomerCart();

  const [copiedUpi, setCopiedUpi] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  const hasUpi = Boolean(currentVendor?.upi_id);
  const hasQr = Boolean(currentVendor?.payment_qr_url);
  const paymentMode = checkoutDetails.paymentMode || "upi";
  const hasUnresolvedItems = cartItems.some((item) => !item.product);

  async function handleCopyUpi(upi) {
    try {
      await navigator.clipboard.writeText(upi);
      setCopiedUpi(true);
      setTimeout(() => setCopiedUpi(false), 2000);
    } catch {
      // Ignore clipboard issues
    }
  }

  async function handleConfirmOrder() {
    setError(null);
    if (!buyerId || !currentVendorId || cartItems.length === 0 || hasUnresolvedItems || loadingCatalog) {
      setError(t("cart.unavailableItems"));
      return;
    }

    setSubmitting(true);
    try {
      const order = await api.createOrder({
        buyer_id: buyerId,
        vendor_id: Number(currentVendorId),
        mode: checkoutDetails.orderMode || "pickup",
        payment_mode: paymentMode,
        pickup_slot: checkoutDetails.pickupSlot,
        delivery_address: checkoutDetails.deliveryAddress,
        contact_phone: checkoutDetails.contactPhone,
        note: checkoutDetails.upiRef
          ? `${checkoutDetails.orderNote ? `${checkoutDetails.orderNote} · ` : ""}UPI Ref: ${checkoutDetails.upiRef}`
          : checkoutDetails.orderNote,
        items: cartItems.map((it) => ({
          product_id: Number(it.product_id),
          quantity: Number(it.quantity),
        })),
      });

      const billPayload = {
        id: order.vendor_order_number ?? order.id,
        dbOrderId: order.id,
        vendorName: currentVendor?.name || "Veggie Vendor",
        vendorPhone: currentVendor?.phone || null,
        vendorUpi: currentVendor?.upi_id || null,
        customerName: checkoutDetails.customerName || "Customer",
        contactPhone: checkoutDetails.contactPhone || "",
        mode: checkoutDetails.orderMode || "pickup",
        pickupSlot: checkoutDetails.pickupSlot,
        deliveryAddress: checkoutDetails.deliveryAddress,
        note: checkoutDetails.orderNote,
        paymentMode,
        upiRef: checkoutDetails.upiRef,
        totalAmount: order.total_amount ?? cartTotal,
        trackingCode: order.tracking_code || null,
        trackingUrl:
          order.full_tracking_url ||
          (order.tracking_code ? `${window.location.origin}/track/${order.tracking_code}` : null),
        whatsappShareUrl: order.whatsapp_share_url || null,
        createdAt: order.created_at || new Date().toISOString(),
        items: cartItems.map((it) => ({
          product_id: it.product_id,
          name: it.product_name,
          product_name: it.product_name,
          product_name_ta: it.product_name_ta,
          product_name_hi: it.product_name_hi,
          unit: it.unit,
          quantity: it.quantity,
          unitPrice: it.price,
          lineTotal: it.lineTotal,
        })),
      };

      setLatestBill(billPayload);
      clearCart();
      setCheckoutDetails((p) => ({ ...p, upiRef: "" }));
      refreshMessages?.();
      navigate("/customer/bill");
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main>
      <OrderStepper activeStep={3} canVisitCart={true} canVisitPayment={cartItems.length > 0} />

      <div className="section-header" style={{ marginBottom: "16px" }}>
        <div className="section-intro">
          <p className="eyebrow">💳 {currentVendor?.name || t("payment.heading")}</p>
          <h2>{t("payment.heading")}</h2>
          <p>{t("payment.subheading")}</p>
        </div>
        <button type="button" className="ghost" onClick={() => navigate("/customer/cart")}>
          ← {t("payment.backToCart")}
        </button>
      </div>

      {error && <div className="status-message error" role="alert">{error}</div>}

      {cartItems.length === 0 ? (
        <section className="card" style={{ textAlign: "center", padding: "32px 20px" }}>
          <p className="helper-text">{t("customer.selectedWillAppear")}</p>
          <button
            type="button"
            className="primary"
            style={{ width: "auto" }}
            onClick={() => navigate("/customer/main")}
          >
            🛍️ {t("cart.browseStore")}
          </button>
        </section>
      ) : hasUnresolvedItems && loadingCatalog ? (
        <section className="card" aria-live="polite">
          <div className="loading-state" role="status">
            <span className="loading-spinner" aria-hidden="true" />
            {t("cart.loadingSavedItems")}
          </div>
        </section>
      ) : hasUnresolvedItems ? (
        <section className="card">
          <div className="status-message error" role="alert">
            {catalogError || t("cart.unavailableItems")}
          </div>
          <button type="button" className="primary" onClick={() => navigate("/customer/cart")}>
            ← {t("payment.backToCart")}
          </button>
        </section>
      ) : (
        <div className="checkout-grid">
          <section className="card">
            <h3>{t("payment.chooseMethod")}</h3>
            <div className="payment-methods-grid">
              {[
                { id: "upi", icon: "📱", title: t("payment.methodUpi"), desc: t("payment.methodUpiDesc") },
                { id: "qr", icon: "📷", title: t("payment.methodQr"), desc: t("payment.methodQrDesc") },
                { id: "cash", icon: "💵", title: t("payment.methodCash"), desc: t("payment.methodCashDesc") },
              ].map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  className={`payment-method-card${paymentMode === opt.id ? " is-selected" : ""}`}
                  onClick={() => setCheckoutDetails((p) => ({ ...p, paymentMode: opt.id }))}
                >
                  <span className="payment-method-icon" aria-hidden="true">{opt.icon}</span>
                  <div>
                    <strong>{opt.title}</strong>
                    <div className="small-note">{opt.desc}</div>
                  </div>
                </button>
              ))}
            </div>

            {paymentMode === "upi" && (
              <div className="payment-box" style={{ marginTop: "16px" }}>
                {hasUpi ? (
                  <>
                    <div className="button-row" style={{ justifyContent: "space-between", marginBottom: "10px" }}>
                      <span>
                        <strong>UPI ID:</strong> <span className="bill-mono">{currentVendor.upi_id}</span>
                      </span>
                      <button
                        type="button"
                        className="ghost btn-compact"
                        onClick={() => handleCopyUpi(currentVendor.upi_id)}
                      >
                        {copiedUpi ? t("common.copied") : t("common.copy")}
                      </button>
                    </div>
                    <a
                      className="primary"
                      style={{ textDecoration: "none", marginBottom: "10px" }}
                      href={`upi://pay?pa=${encodeURIComponent(currentVendor.upi_id)}&pn=${encodeURIComponent(currentVendor.name)}&am=${encodeURIComponent(cartTotal)}&cu=INR&tn=${encodeURIComponent(`Veggie Order`)}`}
                    >
                      {t("customer.payViaUpi", { amount: formatINR(cartTotal) })}
                    </a>
                  </>
                ) : (
                  <p className="small-note">{t("payment.noUpiNotice")}</p>
                )}
              </div>
            )}

            {paymentMode === "qr" && (
              <div className="payment-box" style={{ marginTop: "16px", textAlign: "center" }}>
                {hasQr ? (
                  <>
                    <p className="small-note" style={{ marginBottom: "10px" }}>{t("customer.scanPayQr")}</p>
                    <div className="qr-box" style={{ margin: "0 auto" }}>
                      <img
                        src={api.resolveAssetUrl(currentVendor.payment_qr_url)}
                        alt={t("settings.paymentQrHeading")}
                        className="payment-qr-img"
                      />
                    </div>
                  </>
                ) : (
                  <p className="small-note">{t("payment.noQrNotice")}</p>
                )}
              </div>
            )}

            {paymentMode !== "cash" && (
              <div className="field" style={{ marginTop: "14px" }}>
                <label htmlFor="upi-ref">
                  {t("payment.upiRefLabel")} <span className="small-note">({t("common.optional")})</span>
                </label>
                <input
                  id="upi-ref"
                  type="text"
                  value={checkoutDetails.upiRef}
                  onChange={(e) => setCheckoutDetails((p) => ({ ...p, upiRef: e.target.value }))}
                  placeholder={t("payment.upiRefPlaceholder")}
                />
              </div>
            )}
          </section>

          <aside className="card order-summary-panel">
            <div className="section-title-row">
              <h3>🧾 {t("payment.summaryHeading")}</h3>
              <span className="status-pill confirmed">
                {checkoutDetails.orderMode === "delivery" ? t("customer.delivery") : t("customer.pickup")}
              </span>
            </div>

            <div className="small-note" style={{ marginBottom: "10px" }}>
              <div><strong>{checkoutDetails.customerName || "Customer"}</strong> {checkoutDetails.contactPhone ? `· ${checkoutDetails.contactPhone}` : ""}</div>
              {checkoutDetails.orderMode === "delivery" && checkoutDetails.deliveryAddress && (
                <div>📍 {checkoutDetails.deliveryAddress}</div>
              )}
              {checkoutDetails.orderMode === "pickup" && checkoutDetails.pickupSlot && (
                <div>🕒 {checkoutDetails.pickupSlot}</div>
              )}
            </div>

            <div className="order-list">
              {cartItems.map((it) => (
                <div key={it.product_id} className="order-summary-line">
                  <span>
                    {getLocalizedName(it, lang)} ({formatQuantityUnit(it.quantity, it.unit)})
                  </span>
                  <strong>{formatINR(it.lineTotal)}</strong>
                </div>
              ))}
            </div>

            <div className="order-total">
              <span>{t("payment.totalPayable")}</span>
              <strong>{formatINR(cartTotal)}</strong>
            </div>

            <button
              type="button"
              className="primary order-submit"
              disabled={submitting}
              onClick={handleConfirmOrder}
            >
              {submitting && <span className="loading-spinner inline-spinner" aria-hidden="true" />}
              {submitting ? t("customer.placingOrder") : `🧾 ${t("payment.confirmAndBill")}`}
            </button>
          </aside>
        </div>
      )}
    </main>
  );
}
