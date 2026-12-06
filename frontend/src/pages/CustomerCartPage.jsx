import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, formatINR } from "../api.js";
import OrderStepper from "../components/OrderStepper.jsx";
import { useCustomerCart } from "../context/CustomerCartContext.jsx";
import { formatQuantityUnit, getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";
import { handleProduceImageError, resolveProduceImageUrl } from "../utils/produceImage.js";

export default function CustomerCartPage() {
  const { lang, t } = useLanguage();
  const navigate = useNavigate();
  const [cartError, setCartError] = useState(null);
  const {
    currentVendor,
    cartItems,
    cartTotal,
    loadingCatalog,
    catalogError,
    refreshCatalog,
    adjustQuantity,
    setPresetQuantity,
    removeFromCart,
    clearCart,
    checkoutDetails,
    setCheckoutDetails,
  } = useCustomerCart();

  const isDelivery = checkoutDetails.orderMode === "delivery";
  const hasUnresolvedItems = cartItems.some((item) => !item.product);

  return (
    <main>
      <OrderStepper activeStep={2} canVisitCart={true} canVisitPayment={cartItems.length > 0} />

      <div className="section-header" style={{ marginBottom: "16px" }}>
        <div className="section-intro">
          <p className="eyebrow">🧺 {currentVendor?.name || t("customer.yourOrder")}</p>
          <h2>{t("cart.heading")}</h2>
          <p>{t("cart.subheading")}</p>
        </div>
        <div className="button-row">
          <button type="button" className="ghost" onClick={() => navigate("/customer/main")}>
            ← {t("cart.addMoreItems")}
          </button>
          {cartItems.length > 0 && (
            <button type="button" className="ghost" onClick={clearCart}>
              🗑️ {t("common.clear")}
            </button>
          )}
        </div>
      </div>

      {cartItems.length === 0 ? (
        <section className="card" style={{ textAlign: "center", padding: "36px 20px" }}>
          <div style={{ fontSize: "42px", marginBottom: "8px" }}>🧺</div>
          <h3>{t("cart.emptyTitle")}</h3>
          <p className="helper-text">{t("customer.selectedWillAppear")}</p>
          <button
            type="button"
            className="primary"
            style={{ width: "auto", marginTop: "8px" }}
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
      ) : (
        <div className="checkout-grid">
          {hasUnresolvedItems && (
            <div className="status-message error cart-catalog-error" role="alert">
              <span>{catalogError || t("cart.unavailableItems")}</span>
              {catalogError && (
                <button
                  type="button"
                  className="ghost btn-compact"
                  disabled={loadingCatalog}
                  onClick={refreshCatalog}
                >
                  {loadingCatalog ? t("common.pleaseWait") : t("common.refresh")}
                </button>
              )}
            </div>
          )}
          <section className="card">
            <div className="section-title-row">
              <h3>{t("cart.itemsTitle")}</h3>
              <span className="status-pill confirmed">
                {cartItems.length === 1
                  ? t("orders.itemSingle", { count: cartItems.length })
                  : t("orders.itemPlural", { count: cartItems.length })}
              </span>
            </div>

            <div className="cart-list">
              {cartItems.map((item) => {
                const isKg = (item.unit || "kg") === "kg";
                const step = isKg ? 0.25 : 1;
                const chips = isKg
                  ? [
                      [0.25, "250g"],
                      [0.5, "500g"],
                      [1, "1kg"],
                    ]
                  : item.unit === "piece"
                    ? [
                        [1, "1 pc"],
                        [6, "6 pcs"],
                        [12, "1 doz"],
                      ]
                    : [
                        [1, `1 ${item.unit}`],
                        [2, `2 ${item.unit}`],
                        [3, `3 ${item.unit}`],
                      ];

                return (
                  <article key={item.product_id} className="cart-item-card">
                    <div className="cart-item-top">
                      <div className="cart-item-media">
                        <img
                          src={resolveProduceImageUrl(item, api.resolveAssetUrl)}
                          alt={getLocalizedName(item, lang)}
                          className="cart-item-thumb"
                          loading="lazy"
                          onError={(event) => handleProduceImageError(event, item, api.resolveAssetUrl)}
                        />
                        <div>
                          <div className="product-name">{getLocalizedName(item, lang)}</div>
                          <div className="order-meta">
                            {item.product
                              ? t("products.perUnit", { price: formatINR(item.price), unit: item.unit })
                              : t("cart.unavailableItem")}
                            {item.maxStock ? ` · ${t("customer.inStock", { stock: item.maxStock, unit: item.unit })}` : ""}
                          </div>
                        </div>
                      </div>
                      <div className="cart-item-price-col">
                        <strong className="cart-line-total">
                          {item.product ? formatINR(item.lineTotal) : "—"}
                        </strong>
                        <button
                          type="button"
                          className="ghost chat-speak-btn"
                          onClick={() => removeFromCart(item.product_id)}
                        >
                          ✕ {t("common.remove")}
                        </button>
                      </div>
                    </div>

                    <div className="cart-item-controls">
                      <div className="weight-chips" style={{ marginBottom: 0 }}>
                        {chips.map(([val, lbl]) => {
                          const active = Math.abs(item.quantity - val) < 0.001;
                          const over = item.maxStock !== null && val > item.maxStock;
                          return (
                            <button
                              key={lbl}
                              type="button"
                              className={`weight-chip${active ? " active" : ""}`}
                              disabled={over}
                              onClick={() => setPresetQuantity(item.product_id, val, item.maxStock)}
                            >
                              {lbl}
                            </button>
                          );
                        })}
                      </div>
                      <div className="quantity-controls" style={{ width: "auto", minWidth: "150px" }}>
                        <button
                          className="ghost small"
                          type="button"
                          onClick={() => adjustQuantity(item.product_id, -1, step, item.maxStock)}
                        >
                          −
                        </button>
                        <span className="quantity-value">
                          {formatQuantityUnit(item.quantity, item.unit)}
                        </span>
                        <button
                          className="ghost small"
                          type="button"
                          disabled={item.maxStock !== null && item.quantity >= item.maxStock}
                          onClick={() => adjustQuantity(item.product_id, 1, step, item.maxStock)}
                        >
                          +
                        </button>
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          </section>

          <aside className="card order-summary-panel">
            <h3>📋 {t("cart.detailsHeading")}</h3>

            <div
              className={`role-slider${isDelivery ? " is-vendor" : ""}`}
              role="tablist"
              aria-label={t("customer.fulfillment")}
              style={{ marginBottom: "14px" }}
            >
              <span className="role-slider-thumb" aria-hidden="true" />
              <button
                type="button"
                role="tab"
                aria-selected={!isDelivery}
                className={`role-slider-option${!isDelivery ? " is-active" : ""}`}
                onClick={() => {
                  setCartError(null);
                  setCheckoutDetails((p) => ({ ...p, orderMode: "pickup" }));
                }}
              >
                🏪 {t("customer.pickup")}
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={isDelivery}
                className={`role-slider-option${isDelivery ? " is-active" : ""}`}
                onClick={() => setCheckoutDetails((p) => ({ ...p, orderMode: "delivery" }))}
              >
                🛵 {t("customer.delivery")}
              </button>
            </div>

            <div className="field" style={{ marginBottom: "10px" }}>
              <label htmlFor="cart-cust-name">
                {t("cart.customerName")}
                <span className="req-star" aria-hidden="true">*</span>
              </label>
              <input
                id="cart-cust-name"
                type="text"
                value={checkoutDetails.customerName}
                onChange={(e) => {
                  if (cartError) setCartError(null);
                  setCheckoutDetails((p) => ({ ...p, customerName: e.target.value }));
                }}
                placeholder={t("auth.yourNamePlaceholder")}
                required
              />
            </div>

            <div className="field" style={{ marginBottom: "10px" }}>
              <label htmlFor="cart-cust-phone">
                {t("auth.phone")}
                <span className="req-star" aria-hidden="true">*</span>
              </label>
              <input
                id="cart-cust-phone"
                type="tel"
                inputMode="tel"
                value={checkoutDetails.contactPhone}
                onChange={(e) => {
                  if (cartError) setCartError(null);
                  setCheckoutDetails((p) => ({ ...p, contactPhone: e.target.value }));
                }}
                placeholder={t("auth.phonePlaceholder")}
                required
              />
            </div>

            {isDelivery ? (
              <div className="field" style={{ marginBottom: "10px" }}>
                <label htmlFor="cart-address">
                  {t("cart.deliveryAddress")}
                  <span className="req-star" aria-hidden="true">*</span>
                </label>
                <textarea
                  id="cart-address"
                  rows={2}
                  value={checkoutDetails.deliveryAddress}
                  onChange={(e) => {
                    if (cartError) setCartError(null);
                    setCheckoutDetails((p) => ({ ...p, deliveryAddress: e.target.value }));
                  }}
                  placeholder={t("cart.deliveryAddressPlaceholder")}
                  required
                />
              </div>
            ) : (
              <div className="field" style={{ marginBottom: "10px" }}>
                <label htmlFor="cart-slot">{t("cart.pickupSlot")}</label>
                <select
                  id="cart-slot"
                  value={checkoutDetails.pickupSlot}
                  onChange={(e) => setCheckoutDetails((p) => ({ ...p, pickupSlot: e.target.value }))}
                >
                  <option value="Now (15 mins)">Now (15 mins)</option>
                  <option value="Within 30 mins">Within 30 mins</option>
                  <option value="Evening (5 PM - 8 PM)">Evening (5 PM - 8 PM)</option>
                </select>
              </div>
            )}

            <div className="field" style={{ marginBottom: "14px" }}>
              <label htmlFor="cart-note">
                {t("cart.orderNote")} <span className="small-note">({t("common.optional")})</span>
              </label>
              <input
                id="cart-note"
                type="text"
                value={checkoutDetails.orderNote}
                onChange={(e) => setCheckoutDetails((p) => ({ ...p, orderNote: e.target.value }))}
                placeholder={t("cart.orderNotePlaceholder")}
              />
            </div>

            <div className="order-total">
              <span>{t("customer.estimatedTotal")}</span>
              <strong>{hasUnresolvedItems ? "—" : formatINR(cartTotal)}</strong>
            </div>

            {cartError && (
              <div className="status-message error" role="alert" style={{ marginBottom: "10px" }}>
                {cartError}
              </div>
            )}

            <button
              type="button"
              className="primary order-submit"
              disabled={hasUnresolvedItems}
              onClick={() => {
                if ((checkoutDetails.customerName || "").trim().length < 2) {
                  setCartError(t("cart.customerNameRequired"));
                  return;
                }
                const digits = (checkoutDetails.contactPhone || "").replace(/\D/g, "");
                if (digits.length < 10) {
                  setCartError(t("cart.phoneRequired"));
                  return;
                }
                if (isDelivery && !(checkoutDetails.deliveryAddress || "").trim()) {
                  setCartError(t("cart.deliveryAddressRequired"));
                  return;
                }
                setCartError(null);
                navigate("/customer/payment");
              }}
            >
              💳 {t("cart.proceedToPayment")} →
            </button>
          </aside>
        </div>
      )}
    </main>
  );
}
