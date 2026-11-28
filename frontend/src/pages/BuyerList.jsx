import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, formatINR, todayISO } from "../api.js";
import { getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";

export default function BuyerList({ vendorId, buyerId, buyerName }) {
  const { lang } = useLanguage();
  const [searchParams] = useSearchParams();
  const qrVendorId = searchParams.get("vendor");
  const initialVendorPref = qrVendorId || vendorId || "";
  const [activeMode, setActiveMode] = useState("order");
  const [products, setProducts] = useState([]);
  const [allCatalogProducts, setAllCatalogProducts] = useState([]);
  const [quantities, setQuantities] = useState({});
  const [orderMode, setOrderMode] = useState("pickup");
  const [confirmation, setConfirmation] = useState(null);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [vendors, setVendors] = useState([]);
  const [currentVendorId, setCurrentVendorId] = useState(initialVendorPref);
  const [loadingVendors, setLoadingVendors] = useState(true);
  const [loadingCatalog, setLoadingCatalog] = useState(false);
  const [sending, setSending] = useState(false);

  // Customer order history & cancellation
  const [myOrders, setMyOrders] = useState([]);
  const [cancellingId, setCancellingId] = useState(null);

  // Tomorrow's list (fuzzy matcher + voice + pre-orders)
  const [freeText, setFreeText] = useState("");
  const [listening, setListening] = useState(false);
  const [matching, setMatching] = useState(false);
  const [parsedItems, setParsedItems] = useState([]);
  const [demandDate, setDemandDate] = useState(todayISO(1));
  const [submittingDemand, setSubmittingDemand] = useState(false);
  const [myDemand, setMyDemand] = useState([]);

  const orderItems = useMemo(
    () => Object.entries(quantities).filter(([, quantity]) => quantity > 0),
    [quantities],
  );
  const currentVendor = vendors.find((vendor) => Number(vendor.id) === Number(currentVendorId));
  const orderTotal = orderItems.reduce((total, [productId, quantity]) => {
    const product = products.find((item) => item.product_id === Number(productId));
    return total + (product ? Number(product.price) * quantity : 0);
  }, 0);

  const loadCustomerActivity = useCallback(async () => {
    try {
      const [ordersData, demandData] = await Promise.all([
        api.getMyOrders(),
        api.getMyDemand(),
      ]);
      setMyOrders(ordersData);
      setMyDemand(demandData);
    } catch {
      // Non-blocking activity refresh
    }
  }, []);

  useEffect(() => {
    let active = true;
    async function loadVendors() {
      let vendorList = [];
      try {
        if (navigator.geolocation) {
          const coords = await new Promise((resolve, reject) =>
            navigator.geolocation.getCurrentPosition(
              (pos) => resolve({ lat: pos.coords.latitude, lng: pos.coords.longitude }),
              reject,
              { timeout: 3000 }
            )
          ).catch(() => null);
          if (coords) {
            const nearby = await api.listNearbyVendors(coords.lat, coords.lng, 10);
            if (nearby.length > 0) vendorList = nearby;
          }
        }
        if (vendorList.length === 0) {
          vendorList = await api.listVendors();
        }
        if (!active) return;
        setVendors(vendorList);
        const preferred = vendorList.find((vendor) => Number(vendor.id) === Number(initialVendorPref));
        setCurrentVendorId(String(preferred?.id || vendorList[0]?.id || ""));
        if (vendorList.length === 0) setError("There are no vendors available to order from yet.");
      } catch (loadError) {
        if (active) setError(loadError.message);
      } finally {
        if (active) setLoadingVendors(false);
      }
    }
    loadVendors();
    loadCustomerActivity();
    return () => {
      active = false;
    };
  }, [initialVendorPref, loadCustomerActivity]);

  useEffect(() => {
    if (!currentVendorId) {
      setProducts([]);
      return undefined;
    }

    let active = true;
    async function loadCatalog() {
      setLoadingCatalog(true);
      setError(null);
      try {
        const [catalog, allProducts] = await Promise.all([
          api.getVendorCatalog(currentVendorId),
          api.getProducts(),
        ]);
        if (!active) return;
        setAllCatalogProducts(allProducts);
        const unitByProductId = new Map(allProducts.map((product) => [product.id, product.unit]));
        setProducts(
          catalog
            .filter((item) => item.available)
            .map((item) => ({
              ...item,
              unit: unitByProductId.get(item.product_id) || "unit",
            })),
        );
      } catch (loadError) {
        if (active) setError(loadError.message);
      } finally {
        if (active) setLoadingCatalog(false);
      }
    }
    loadCatalog();
    return () => {
      active = false;
    };
  }, [currentVendorId]);

  function chooseVendor(event) {
    setCurrentVendorId(event.target.value);
    setQuantities({});
    setConfirmation(null);
    setError(null);
    setNotice(null);
  }

  function adjust(productId, delta, step, maxStock) {
    setError(null);
    setQuantities((previous) => {
      const current = previous[productId] || 0;
      let next = Math.max(0, Math.round((current + delta * step) * 10) / 10);
      if (maxStock && maxStock > 0) {
        next = Math.min(next, maxStock);
      }
      return { ...previous, [productId]: next };
    });
  }

  async function handleSend() {
    setError(null);
    setNotice(null);
    if (!buyerId) {
      setError("Your customer profile isn't ready. Please sign in again.");
      return;
    }
    if (!currentVendorId) {
      setError("Choose a vendor before placing your order.");
      return;
    }
    if (orderItems.length === 0) {
      setError("Add at least one product to your order.");
      return;
    }

    setSending(true);
    try {
      const order = await api.createOrder({
        buyer_id: buyerId,
        vendor_id: Number(currentVendorId),
        mode: orderMode,
        items: orderItems.map(([productId, quantity]) => ({
          product_id: Number(productId),
          quantity,
        })),
      });
      setConfirmation({
        id: order.id,
        itemCount: orderItems.length,
        totalAmount: order.total_amount,
        vendorName: currentVendor?.name || "your vendor",
        vendorUpi: currentVendor?.upi_id || null,
        mode: orderMode,
        summaryLines: orderItems.map(([productId, quantity]) => {
          const p = products.find((item) => item.product_id === Number(productId));
          return `${p?.product_name || "Item"} × ${quantity} ${p?.unit || ""}`.trim();
        }),
      });
      setQuantities({});
      await loadCustomerActivity();
    } catch (sendError) {
      setError(sendError.message);
    } finally {
      setSending(false);
    }
  }

  async function handleCancelOrder(orderId) {
    setError(null);
    setNotice(null);
    setCancellingId(orderId);
    try {
      await api.updateOrderStatus(orderId, "cancelled");
      setNotice(`Order #${orderId} cancelled.`);
      await loadCustomerActivity();
    } catch (cancelError) {
      setError(cancelError.message);
    } finally {
      setCancellingId(null);
    }
  }

  function handleVoiceInput() {
    setError(null);
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      setError("Voice input isn't supported in this browser. You can type your list directly.");
      return;
    }
    const recognition = new SpeechRecognition();
    recognition.lang = lang === "ta" ? "ta-IN" : lang === "hi" ? "hi-IN" : "en-IN";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    setListening(true);

    recognition.onresult = async (event) => {
      const transcript = event.results?.[0]?.[0]?.transcript || "";
      if (transcript) {
        const nextText = freeText ? `${freeText}, ${transcript}` : transcript;
        setFreeText(nextText);
        try {
          const result = await api.matchProducts(nextText);
          setParsedItems(
            (result.matches || []).map((match, index) => ({
              key: `${index}-${match.input_text}`,
              input_text: match.input_text,
              product_id: match.product?.id ? String(match.product.id) : "",
              confidence: match.confidence || 0,
              quantity: match.quantity_hint || 1,
            }))
          );
        } catch {
          // Allow user to submit Match produce manually
        }
      }
      setListening(false);
    };
    recognition.onerror = () => {
      setListening(false);
      setError("Could not capture voice audio. Check microphone permissions and try again.");
    };
    recognition.onend = () => setListening(false);
    recognition.start();
  }

  async function handleParseText(event) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!freeText.trim()) {
      setError("Type at least one item (for example: thakkali 2kg, vengayam 1kg).");
      return;
    }
    setMatching(true);
    try {
      const result = await api.matchProducts(freeText.trim());
      setParsedItems(
        (result.matches || []).map((match, index) => ({
          key: `${index}-${match.input_text}`,
          input_text: match.input_text,
          product_id: match.product?.id ? String(match.product.id) : "",
          confidence: match.confidence || 0,
          quantity: match.quantity_hint || 1,
        }))
      );
    } catch (matchError) {
      setError(matchError.message);
    } finally {
      setMatching(false);
    }
  }

  async function handleSubmitDemand() {
    setError(null);
    setNotice(null);
    if (!currentVendorId) {
      setError("Choose a vendor first.");
      return;
    }
    const validItems = parsedItems.filter((item) => item.product_id && Number(item.quantity) > 0);
    if (validItems.length === 0) {
      setError("Match or select at least one valid product and quantity.");
      return;
    }
    setSubmittingDemand(true);
    try {
      await Promise.all(
        validItems.map((item) =>
          api.submitDemand({
            vendor_id: Number(currentVendorId),
            product_id: Number(item.product_id),
            quantity: Number(item.quantity),
            requested_for_date: demandDate,
          })
        )
      );
      setParsedItems([]);
      setFreeText("");
      setNotice(`Sent ${validItems.length} pre-order item(s) to ${currentVendor?.name || "your vendor"} for ${demandDate}.`);
      await loadCustomerActivity();
    } catch (submitError) {
      setError(submitError.message);
    } finally {
      setSubmittingDemand(false);
    }
  }

  return (
    <div>
      <div className="section-header customer-order-header">
        <div className="section-intro">
          <p className="eyebrow">Fresh from your local market</p>
          <h2>Build your shopping list</h2>
          <p>Hi {buyerName || "there"} — choose a vendor to order now or pre-order tomorrow's produce.</p>
        </div>
        <div className="field vendor-picker">
          <label htmlFor="order-vendor">Your vendor</label>
          <select
            id="order-vendor"
            value={currentVendorId}
            onChange={chooseVendor}
            disabled={loadingVendors || vendors.length === 0 || sending}
          >
            {vendors.length === 0 && <option value="">No vendors available</option>}
            {vendors.map((vendor) => {
              const distance = vendor.distance_km != null ? ` (${vendor.distance_km} km)` : "";
              const statusLabel = vendor.available === false ? " · Closed" : "";
              return (
                <option key={vendor.id} value={vendor.id}>
                  {vendor.name}{distance}{statusLabel}
                </option>
              );
            })}
          </select>
        </div>
      </div>

      <div className="mode-tabs" role="tablist" aria-label="Shopping modes">
        <button
          type="button"
          role="tab"
          aria-selected={activeMode === "order"}
          className={`mode-tab${activeMode === "order" ? " active" : ""}`}
          onClick={() => { setActiveMode("order"); setError(null); setNotice(null); }}
        >
          Order now
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeMode === "tomorrow"}
          className={`mode-tab${activeMode === "tomorrow" ? " active" : ""}`}
          onClick={() => { setActiveMode("tomorrow"); setError(null); setNotice(null); }}
        >
          Tomorrow's list (Smart match)
        </button>
      </div>

      {error && <div className="status-message error" role="alert">{error}</div>}
      {notice && <div className="status-message success" role="status">{notice}</div>}

      {activeMode === "order" ? (
        <>
          <div className="status-message info order-date-note">
            <span>
              {currentVendor?.opening_hours
                ? `${currentVendor.name} hours: ${currentVendor.opening_hours}. `
                : ""}
              Your vendor will receive this {orderMode} order as soon as you place it.
            </span>
          </div>

          {confirmation ? (
            <section className="card order-confirmation" aria-live="polite">
              <div className="role-icon" aria-hidden="true">✓</div>
              <p className="eyebrow">Order received</p>
              <h2>Thanks for your order, {buyerName || "there"}.</h2>
              <p>
                {confirmation.mode === "delivery" ? "Delivery" : "Pickup"} order #{confirmation.id} with{" "}
                {confirmation.vendorName} has been placed ({confirmation.itemCount}{" "}
                {confirmation.itemCount === 1 ? "item" : "items"} · {formatINR(confirmation.totalAmount)}).
              </p>
              <div className="button-row" style={{ justifyContent: "center" }}>
                {confirmation.vendorUpi && (
                  <a
                    className="primary"
                    style={{ textDecoration: "none" }}
                    href={`upi://pay?pa=${encodeURIComponent(confirmation.vendorUpi)}&pn=${encodeURIComponent(confirmation.vendorName)}&am=${encodeURIComponent(confirmation.totalAmount)}&cu=INR&tn=${encodeURIComponent(`Order #${confirmation.id}`)}`}
                  >
                    Pay {formatINR(confirmation.totalAmount)} via UPI
                  </a>
                )}
                <a
                  className="ghost"
                  style={{ textDecoration: "none" }}
                  target="_blank"
                  rel="noopener noreferrer"
                  href={`https://wa.me/?text=${encodeURIComponent(
                    `Order #${confirmation.id} (${confirmation.mode}) for ${confirmation.vendorName}:\n${(confirmation.summaryLines || []).join("\n")}\nTotal: ${formatINR(confirmation.totalAmount)}`
                  )}`}
                >
                  Share on WhatsApp
                </a>
                <button className="ghost" type="button" onClick={() => setConfirmation(null)}>
                  Start another order
                </button>
              </div>
            </section>
          ) : (
            <div className="customer-order-layout">
              <section className="card" aria-labelledby="produce-heading">
                <div className="section-title-row">
                  <div>
                    <h3 id="produce-heading">Available produce</h3>
                    <span className="small-note">Choose quantities for your order.</span>
                  </div>
                </div>

                {loadingVendors || loadingCatalog ? (
                  <div className="loading-state" role="status">
                    <span className="loading-spinner" aria-hidden="true" />
                    Loading this vendor's produce…
                  </div>
                ) : products.length === 0 ? (
                  <p className="empty-state">
                    This vendor has no available products listed right now. Choose another vendor or try Tomorrow's list.
                  </p>
                ) : (
                  <div className="product-grid">
                    {products.map((product) => {
                      const quantity = quantities[product.product_id] || 0;
                      const step = product.unit === "kg" ? 0.5 : 1;
                      const maxStock = product.stock > 0 ? product.stock : null;
                      return (
                        <article key={product.product_id} className="product-card">
                          <div>
                            <div className="product-name">{getLocalizedName(product, lang)}</div>
                            <div className="order-meta">{formatINR(product.price)} per {product.unit}</div>
                            {maxStock && <div className="order-meta">In stock: {maxStock} {product.unit}</div>}
                          </div>
                          <div className="quantity-controls">
                            <button
                              className="ghost small"
                              type="button"
                              aria-label={`Remove ${step} ${product.unit} of ${product.product_name}`}
                              onClick={() => adjust(product.product_id, -1, step, maxStock)}
                              disabled={quantity === 0 || sending}
                            >
                              −
                            </button>
                            <span className="quantity-value" aria-live="polite">
                              {quantity} {quantity > 0 ? product.unit : ""}
                            </span>
                            <button
                              className="ghost small"
                              type="button"
                              aria-label={`Add ${step} ${product.unit} of ${product.product_name}`}
                              onClick={() => adjust(product.product_id, 1, step, maxStock)}
                              disabled={sending || (maxStock !== null && quantity >= maxStock)}
                            >
                              +
                            </button>
                          </div>
                        </article>
                      );
                    })}
                  </div>
                )}
              </section>

              <aside className="card order-summary-panel" aria-labelledby="order-summary-heading">
                <div className="section-title-row">
                  <h3 id="order-summary-heading">Your order</h3>
                  <span className="status-pill">{orderItems.length} {orderItems.length === 1 ? "item" : "items"}</span>
                </div>
                <div className="field" style={{ marginBottom: "14px" }}>
                  <label htmlFor="fulfillment-mode">Fulfillment</label>
                  <select
                    id="fulfillment-mode"
                    value={orderMode}
                    onChange={(event) => setOrderMode(event.target.value)}
                  >
                    <option value="pickup">Pickup at stall</option>
                    <option value="delivery">Local delivery</option>
                  </select>
                </div>
                {orderItems.length === 0 ? (
                  <p className="empty-state">Your selected produce will appear here.</p>
                ) : (
                  <>
                    <div className="order-list">
                      {orderItems.map(([productId, quantity]) => {
                        const product = products.find((item) => item.product_id === Number(productId));
                        return (
                          <div className="order-summary-line" key={productId}>
                            <span>{getLocalizedName(product, lang) || "Produce"}</span>
                            <strong>{quantity} {product?.unit}</strong>
                          </div>
                        );
                      })}
                    </div>
                    <div className="order-total">
                      <span>Estimated total</span>
                      <strong>{formatINR(orderTotal)}</strong>
                    </div>
                  </>
                )}
                <button
                  className="primary order-submit"
                  type="button"
                  onClick={handleSend}
                  disabled={sending || loadingVendors || loadingCatalog || orderItems.length === 0}
                >
                  {sending ? "Placing your order…" : `Place ${orderMode} order`}
                </button>
                <p className="small-note">No payment is collected in the app.</p>
              </aside>
            </div>
          )}

          {myOrders.length > 0 && (
            <section className="card" style={{ marginTop: "18px" }} aria-labelledby="my-orders-heading">
              <div className="section-title-row">
                <h3 id="my-orders-heading">Your recent orders</h3>
                <span className="small-note">{myOrders.length} total</span>
              </div>
              <div className="order-list">
                {myOrders.slice(0, 5).map((order) => {
                  const status = (order.status || "pending").toLowerCase();
                  const canCancel = status === "pending" || status === "accepted";
                  return (
                    <article key={order.id} className="order-card order-card-stack">
                      <div>
                        <div className="order-title">Order #{order.id} · {order.mode}</div>
                        <div className="order-meta">
                          {order.items?.length || 0} items · {formatINR(order.total_amount)}
                        </div>
                      </div>
                      <div className="order-actions">
                        <span className={`status-pill ${status}`}>{status}</span>
                        {canCancel && (
                          <button
                            className="ghost"
                            type="button"
                            disabled={cancellingId === order.id}
                            onClick={() => handleCancelOrder(order.id)}
                          >
                            Cancel
                          </button>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
            </section>
          )}
        </>
      ) : (
        <div className="grid-2">
          <section className="card" aria-labelledby="smart-list-heading">
            <h3 id="smart-list-heading">Send tomorrow's list</h3>
            <p className="helper-text">
              Type naturally in English or transliterated Tamil/Hindi (e.g. "thakkali 2kg, vengayam 1kg, kothamalli").
            </p>
            <form onSubmit={handleParseText}>
              <div className="field-row">
                <div className="field">
                  <label htmlFor="demand-for-date">Pickup date</label>
                  <input
                    id="demand-for-date"
                    type="date"
                    value={demandDate}
                    onChange={(event) => setDemandDate(event.target.value)}
                    required
                  />
                </div>
              </div>
              <div className="field">
                <label htmlFor="free-text-list">Your produce list</label>
                <textarea
                  id="free-text-list"
                  rows={3}
                  value={freeText}
                  onChange={(event) => setFreeText(event.target.value)}
                  placeholder="thakkali 2kg, konjam vengayam, kothamalli 1"
                />
              </div>
              <div className="button-row" style={{ marginTop: "12px" }}>
                <button className="primary" type="submit" disabled={matching}>
                  {matching ? "Matching…" : "Match produce"}
                </button>
                <button
                  className="ghost"
                  type="button"
                  onClick={handleVoiceInput}
                  disabled={listening || matching}
                >
                  {listening ? "Listening…" : "🎤 Speak list"}
                </button>
              </div>
            </form>

            {parsedItems.length > 0 && (
              <div style={{ marginTop: "20px" }}>
                <h4>Review matched items</h4>
                <div className="order-list">
                  {parsedItems.map((item, idx) => (
                    <div key={item.key} className="order-card order-card-stack">
                      <div style={{ flex: 1 }}>
                        <div className="order-title">"{item.input_text}"</div>
                        <div className="order-meta">
                          Match confidence: {Math.round(item.confidence * 100)}%
                        </div>
                      </div>
                      <div className="order-actions">
                        <select
                          aria-label={`Product for ${item.input_text}`}
                          className="form-control"
                          value={item.product_id}
                          onChange={(event) => {
                            const val = event.target.value;
                            setParsedItems((prev) =>
                              prev.map((row, i) => (i === idx ? { ...row, product_id: val } : row))
                            );
                          }}
                        >
                          <option value="">Skip / Select…</option>
                          {allCatalogProducts.map((p) => (
                            <option key={p.id} value={p.id}>
                              {getLocalizedName(p, lang)} ({p.unit})
                            </option>
                          ))}
                        </select>
                        <input
                          aria-label={`Quantity for ${item.input_text}`}
                          className="form-control"
                          style={{ width: "86px" }}
                          type="number"
                          min="0.1"
                          step="0.1"
                          value={item.quantity}
                          onChange={(event) => {
                            const val = event.target.value;
                            setParsedItems((prev) =>
                              prev.map((row, i) => (i === idx ? { ...row, quantity: val } : row))
                            );
                          }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
                <button
                  className="primary"
                  type="button"
                  style={{ marginTop: "14px" }}
                  disabled={submittingDemand}
                  onClick={handleSubmitDemand}
                >
                  {submittingDemand ? "Sending list…" : "Submit tomorrow's list"}
                </button>
              </div>
            )}
          </section>

          <section className="card" aria-labelledby="my-demand-heading">
            <h3 id="my-demand-heading">Your submitted pre-orders</h3>
            <p className="helper-text">Your vendor uses these to plan tomorrow's market purchase.</p>
            {myDemand.length === 0 ? (
              <p className="empty-state">No pre-orders submitted yet.</p>
            ) : (
              <div className="order-list">
                {myDemand.slice(0, 8).map((req) => (
                  <div key={req.id} className="order-card small">
                    <div>
                      <div className="order-title">{getLocalizedName(req, lang)} · {req.quantity}</div>
                      <div className="order-meta">
                        For {req.requested_for_date} · {req.payment_status === "token_paid" ? "Token paid" : "Unpaid"}
                      </div>
                    </div>
                    <span className={`status-pill ${req.status}`}>{req.status}</span>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
