import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, formatINR, todayISO } from "../api.js";
import CategorySlider from "../components/CategorySlider.jsx";
import InfoHint from "../components/InfoHint.jsx";
import OrderPointMap from "../components/OrderPointMap.jsx";
import OrderQuickMessage from "../components/OrderQuickMessage.jsx";
import OrderStepper from "../components/OrderStepper.jsx";
import SpeechControls, { useSpeechSettings } from "../components/SpeechControls.jsx";
import SupportFeedbackPanel from "../components/SupportFeedbackPanel.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { useCustomerCart } from "../context/CustomerCartContext.jsx";
import { formatQuantityUnit, getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";
import { handleProduceImageError, resolveProduceImageUrl } from "../utils/produceImage.js";
import { startVoiceCapture } from "../utils/voice.js";

export default function BuyerList({ buyerId, buyerName }) {
  const { lang, t } = useLanguage();
  const { refreshMessages } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const qrVendorId = searchParams.get("vendor");

  const {
    vendors,
    loadingVendors,
    refreshingVendors,
    vendorError,
    refreshVendors,
    currentVendorId,
    currentVendor,
    chooseVendor,
    products,
    allCatalogProducts,
    loadingCatalog,
    refreshCatalog,
    quantities,
    setQuantities,
    adjustQuantity,
    setPresetQuantity,
    cartItems,
    cartTotal,
    setLatestBill,
  } = useCustomerCart();
  const hasUnresolvedCartItems = cartItems.some((item) => !item.product);

  const [activeMode, setActiveMode] = useState("order");
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const [myOrders, setMyOrders] = useState([]);
  const [expandedOrderId, setExpandedOrderId] = useState(null);
  const [cancellingId, setCancellingId] = useState(null);

  const [freeText, setFreeText] = useState("");
  const [listening, setListening] = useState(false);
  const [listeningTranscribing, setListeningTranscribing] = useState(false);
  const [matching, setMatching] = useState(false);
  const [parsedItems, setParsedItems] = useState([]);
  const [demandDate, setDemandDate] = useState(todayISO(1));
  const [submittingDemand, setSubmittingDemand] = useState(false);
  const [myDemand, setMyDemand] = useState([]);

  // Conversational Chat & Voice Order state
  const [chatInput, setChatInput] = useState("");
  const [chatListening, setChatListening] = useState(false);
  const [chatTranscribing, setChatTranscribing] = useState(false);
  const [chatLoading, setChatLoading] = useState(false);
  const [chatMessages, setChatMessages] = useState([]);
  const [chatMatched, setChatMatched] = useState([]);
  const tomorrowRecorderRef = useRef(null);
  const chatRecorderRef = useRef(null);
  const speech = useSpeechSettings(lang);

  useEffect(() => {
    if (qrVendorId && String(qrVendorId) !== String(currentVendorId)) {
      chooseVendor(qrVendorId);
    }
  }, [qrVendorId, currentVendorId, chooseVendor]);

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
    loadCustomerActivity();
  }, [loadCustomerActivity]);

  const categoryCounts = useMemo(() => {
    const counts = { all: products.length, vegetable: 0, fruits: 0, essentials: 0 };
    for (const p of products) {
      const c = (p.category || "vegetable").toLowerCase();
      if (c === "fruits" || c === "fruit") counts.fruits += 1;
      else if (c === "essentials") counts.essentials += 1;
      else counts.vegetable += 1;
    }
    return counts;
  }, [products]);

  const filteredProducts = useMemo(() => {
    if (categoryFilter === "all") return products;
    return products.filter((p) => {
      const c = (p.category || "vegetable").toLowerCase();
      if (categoryFilter === "fruits") return c === "fruits" || c === "fruit";
      if (categoryFilter === "essentials") return c === "essentials";
      return c !== "fruits" && c !== "fruit" && c !== "essentials";
    });
  }, [products, categoryFilter]);

  function handleVendorSelect(event) {
    chooseVendor(event.target.value);
    setChatMessages([]);
    setChatMatched([]);
    setCategoryFilter("all");
    setError(null);
    setNotice(null);
  }

  async function handleCancelOrder(orderId) {
    setError(null);
    setNotice(null);
    setCancellingId(orderId);
    try {
      await api.updateOrderStatus(orderId, "cancelled");
      setNotice(t("orders.statusUpdated", { id: orderId, status: t("orders.status.cancelled") }));
      await loadCustomerActivity();
      refreshMessages?.();
    } catch (cancelError) {
      setError(cancelError.message);
    } finally {
      setCancellingId(null);
    }
  }

  function openBillForOrder(order) {
    const items = Array.isArray(order.items) ? order.items : [];
    setLatestBill({
      id: order.vendor_order_number ?? order.id,
      dbOrderId: order.id,
      vendorName: order.vendor_name || currentVendor?.name || "Veggie Vendor",
      customerName: buyerName || "Customer",
      mode: order.mode || "pickup",
      note: order.tracking_note || "",
      paymentMode: "cash",
      totalAmount: order.total_amount,
      trackingCode: order.tracking_code || null,
      trackingUrl:
        order.full_tracking_url ||
        (order.tracking_code ? `${window.location.origin}/track/${order.tracking_code}` : null),
      whatsappShareUrl: order.whatsapp_share_url || null,
      createdAt: order.created_at,
      items: items.map((it) => ({
        product_id: it.product_id,
        name: it.product_name,
        product_name: it.product_name,
        product_name_ta: it.product_name_ta,
        product_name_hi: it.product_name_hi,
        unit: it.unit || "kg",
        quantity: it.quantity,
        unitPrice: it.unit_price,
        lineTotal: Number(it.quantity || 0) * Number(it.unit_price || 0),
      })),
    });
    navigate("/customer/bill");
  }

  function handleReorder(order) {
    setError(null);
    setNotice(null);
    const items = Array.isArray(order?.items) ? order.items : [];
    const byPid = new Map(products.map((p) => [Number(p.product_id), p]));
    let added = 0;
    const nextUpdates = {};
    for (const item of items) {
      const pid = Number(item.product_id);
      const catalogItem = byPid.get(pid);
      if (!catalogItem || catalogItem.available === false) continue;
      let qty = Number(item.quantity || 0);
      if (!Number.isFinite(qty) || qty <= 0) continue;
      if (catalogItem.stock > 0) {
        qty = Math.min(qty, Number(catalogItem.stock));
      }
      nextUpdates[pid] = Math.round(qty * 100) / 100;
      added += 1;
    }
    if (added === 0) {
      setError(
        t("orders.reorderEmptyNotice", {
          id: order.vendor_order_number ?? order.id,
        })
      );
      return;
    }
    setQuantities((prev) => ({ ...prev, ...nextUpdates }));
    setNotice(
      t("orders.reorderedNotice", {
        count: added,
        id: order.vendor_order_number ?? order.id,
      })
    );
    navigate("/customer/cart");
  }

  function handleVoiceInput() {
    if (listening && tomorrowRecorderRef.current) {
      tomorrowRecorderRef.current.stop();
      return;
    }
    setError(null);
    tomorrowRecorderRef.current = startVoiceCapture({
      lang,
      transcribeFn: api.transcribeVoice,
      onStart: () => setListening(true),
      onTranscribing: (flag) => setListeningTranscribing(flag),
      onEnd: () => {
        setListening(false);
        setListeningTranscribing(false);
        tomorrowRecorderRef.current = null;
      },
      onError: (msg) => setError(msg),
      onTranscript: async (transcript) => {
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
              unit: match.unit_hint || match.product?.unit || "kg",
            }))
          );
        } catch {
          // Allow manual match
        }
      },
    });
  }

  async function submitChatOrder(rawText) {
    const msg = (rawText ?? chatInput).trim();
    if (!msg) return;
    setError(null);
    setNotice(null);
    setChatLoading(true);
    setChatMessages((prev) => [...prev, { role: "user", text: msg }]);
    if (!rawText) setChatInput("");
    try {
      const res = await api.customerChatOrder({
        vendor_id: currentVendorId ? Number(currentVendorId) : null,
        message: msg,
      });
      setChatMessages((prev) => [...prev, { role: "assistant", text: res.reply }]);
      setChatMatched(res.matched_items || []);
      if (speech.autoSpeak && res.reply) {
        speech.speak(res.reply);
      }
      if (res.intent === "cancel_last_order") {
        setNotice(res.reply);
        await loadCustomerActivity();
      }
    } catch (chatError) {
      setError(chatError.message);
    } finally {
      setChatLoading(false);
    }
  }

  function handleChatVoice() {
    if (chatListening && chatRecorderRef.current) {
      chatRecorderRef.current.stop();
      return;
    }
    setError(null);
    chatRecorderRef.current = startVoiceCapture({
      lang,
      transcribeFn: api.transcribeVoice,
      onStart: () => setChatListening(true),
      onTranscribing: (flag) => setChatTranscribing(flag),
      onEnd: () => {
        setChatListening(false);
        setChatTranscribing(false);
        chatRecorderRef.current = null;
      },
      onError: (msg) => setError(msg),
      onTranscript: (transcript) => {
        const nextText = chatInput ? `${chatInput}, ${transcript}` : transcript;
        setChatInput(nextText);
        submitChatOrder(nextText);
      },
    });
  }

  function handleAddChatToCart(openCartPage = false) {
    const applicable = chatMatched.filter(
      (it) => it.product_id && (it.available_now || it.action === "remove")
    );
    if (applicable.length === 0) return;
    const hasMutateAction = applicable.some(
      (it) => it.action === "remove" || it.action === "set"
    );
    setQuantities((prev) => {
      const next = { ...prev };
      for (const item of applicable) {
        const pid = item.product_id;
        const action = item.action || "add";
        if (action === "remove") {
          delete next[pid];
          continue;
        }
        const maxStock = item.max_stock > 0 ? item.max_stock : null;
        let qty =
          action === "set"
            ? Number(item.quantity || 0)
            : Number(next[pid] || 0) + Number(item.quantity || 1);
        if (maxStock !== null) qty = Math.min(qty, maxStock);
        if (qty <= 0) {
          delete next[pid];
        } else {
          next[pid] = Math.round(qty * 100) / 100;
        }
      }
      return next;
    });
    setChatMatched([]);
    if (openCartPage) {
      navigate("/customer/cart");
      return;
    }
    setActiveMode("order");
    setNotice(
      hasMutateAction
        ? t("chat.cartUpdated")
        : t("chat.addedToCart", { count: applicable.length })
    );
  }

  async function handlePreorderFromChat() {
    if (!currentVendorId) return;
    const candidates = chatMatched.filter((it) => !it.available_now && it.product_id && Number(it.quantity) > 0);
    if (candidates.length === 0) return;
    setSubmittingDemand(true);
    setError(null);
    try {
      await Promise.all(
        candidates.map((item) =>
          api.submitDemand({
            vendor_id: Number(currentVendorId),
            product_id: Number(item.product_id),
            quantity: Number(item.quantity),
            requested_for_date: demandDate,
          })
        )
      );
      setNotice(`${candidates.length} · ${demandDate}`);
      setChatMatched((prev) => prev.filter((it) => it.available_now));
      await loadCustomerActivity();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmittingDemand(false);
    }
  }

  async function handleParseText(event) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!freeText.trim()) {
      setError(t("customer.smartListHelper"));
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
          unit: match.unit_hint || match.product?.unit || "kg",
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
      setError(t("customer.yourVendor"));
      return;
    }
    const validItems = parsedItems.filter((item) => item.product_id && Number(item.quantity) > 0);
    if (validItems.length === 0) {
      setError(t("customer.reviewMatched"));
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
      setNotice(`${validItems.length} · ${demandDate}`);
      await loadCustomerActivity();
    } catch (submitError) {
      setError(submitError.message);
    } finally {
      setSubmittingDemand(false);
    }
  }

  const cartActionCount = chatMatched.filter(
    (it) => it.product_id && (it.available_now || it.action === "remove")
  ).length;
  const hasCartEditAction = chatMatched.some(
    (it) => it.action === "remove" || it.action === "set"
  );
  const preorderChatCount = chatMatched.filter(
    (it) => !it.available_now && it.action !== "remove" && it.product_id
  ).length;

  return (
    <div style={{ paddingBottom: cartItems.length > 0 && activeMode === "order" ? "96px" : "0" }}>
      <OrderStepper
        activeStep={1}
        canVisitCart={cartItems.length > 0}
        canVisitPayment={cartItems.length > 0}
      />

      <section className="page-hero-band" aria-label={t("customer.heading")}>
        <div className="section-header customer-order-header" style={{ marginBottom: 0 }}>
          <div className="section-intro">
            <span className="section-kicker">{t("customer.eyebrow")}</span>
            <h2>{t("customer.heading")}</h2>
            <p className="muted-title">{t("customer.greeting", { name: buyerName || "" })}</p>
            {currentVendor?.opening_hours && (
              <div style={{ marginTop: "8px" }}>
                <span className="stock-badge">
                  🕒 {t("customer.vendorHours", { name: currentVendor.name, hours: currentVendor.opening_hours })}
                </span>
              </div>
            )}
          </div>
          <div className="field vendor-picker">
            <div className="vendor-picker-label-row">
              <label htmlFor="order-vendor">{t("customer.yourVendor")}</label>
              <span className="small-note">
                {refreshingVendors
                  ? t("customer.refreshingVendors")
                  : t("customer.vendorsCount", { count: vendors.length })}
              </span>
            </div>
            <div className="vendor-picker-row">
              <select
                id="order-vendor"
                value={currentVendorId}
                onChange={handleVendorSelect}
                disabled={loadingVendors || vendors.length === 0}
              >
                {vendors.length === 0 && <option value="">{t("customer.noVendors")}</option>}
                {vendors.map((vendor) => {
                  const distance = vendor.distance_km != null ? ` (${vendor.distance_km} km)` : "";
                  const statusLabel = vendor.available === false ? ` · ${t("customer.closed")}` : "";
                  return (
                    <option key={vendor.id} value={vendor.id}>
                      {vendor.name}{distance}{statusLabel}
                    </option>
                  );
                })}
              </select>
              <button
                type="button"
                className="ghost btn-compact"
                onClick={() => {
                  refreshVendors();
                  refreshCatalog();
                }}
                disabled={refreshingVendors}
                title={t("common.refresh")}
                aria-label={t("common.refresh")}
              >
                {refreshingVendors ? "⏳" : "🔄"} {t("common.refresh")}
              </button>
            </div>
          </div>
        </div>
      </section>

      <div className="mode-tabs" role="tablist" aria-label="Shopping modes">
        <button
          type="button"
          role="tab"
          aria-selected={activeMode === "order"}
          className={`mode-tab${activeMode === "order" ? " active" : ""}`}
          onClick={() => { setActiveMode("order"); setError(null); setNotice(null); }}
        >
          🛍️ {t("customer.orderNow")}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeMode === "chat"}
          className={`mode-tab${activeMode === "chat" ? " active" : ""}`}
          onClick={() => { setActiveMode("chat"); setError(null); setNotice(null); }}
        >
          💬 {t("chat.customerTab")}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeMode === "tomorrow"}
          className={`mode-tab${activeMode === "tomorrow" ? " active" : ""}`}
          onClick={() => { setActiveMode("tomorrow"); setError(null); setNotice(null); }}
        >
          📝 {t("customer.tomorrowsList")}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeMode === "support"}
          className={`mode-tab${activeMode === "support" ? " active" : ""}`}
          onClick={() => { setActiveMode("support"); setError(null); setNotice(null); }}
        >
          🛟 {t("nav.support")}
        </button>
        {myOrders.length > 0 && (
          <button
            type="button"
            className="mode-tab"
            onClick={() => {
              setActiveMode("order");
              setTimeout(() => {
                document.getElementById("my-orders-section")?.scrollIntoView({ behavior: "smooth" });
              }, 50);
            }}
          >
            📦 {t("nav.myOrders")} ({myOrders.length})
          </button>
        )}
        <button
          type="button"
          className="mode-tab cart-nav-pill"
          onClick={() => navigate("/customer/cart")}
        >
          🧺 {t("flow.stepCart")} ({cartItems.length})
          {cartItems.length > 0 && !hasUnresolvedCartItems ? ` · ${formatINR(cartTotal)}` : ""}
        </button>
        <InfoHint title={t("customer.heading")} text={t("hint.customerModes")} />
      </div>

      {(error || vendorError) && <div className="status-message error" role="alert">{error || vendorError}</div>}
      {notice && <div className="status-message success" role="status">{notice}</div>}

      {activeMode === "order" ? (
        <>
          <section className="card task-surface" aria-labelledby="produce-heading">
            <div className="task-surface-head">
              <div>
                <span className="section-kicker">🛒 {t("customer.orderNow")}</span>
                <h3 id="produce-heading" className="heading-with-hint">
                  <span>{t("customer.availableProduce")}</span>
                  <InfoHint title={t("customer.availableProduce")} text={t("hint.customerWeight")} />
                </h3>
                <span className="small-note">{t("customer.chooseQuantities")}</span>
              </div>
              {cartItems.length > 0 && (
                <button
                  type="button"
                  className="primary btn-compact"
                  onClick={() => navigate("/customer/cart")}
                >
                  🧺 {t("cart.goToCart")} ({cartItems.length}) · {!hasUnresolvedCartItems ? formatINR(cartTotal) : "—"} →
                </button>
              )}
            </div>

            {!loadingCatalog && products.length > 0 && (
              <CategorySlider
                value={categoryFilter}
                onChange={setCategoryFilter}
                counts={categoryCounts}
                showAll={true}
              />
            )}

            {loadingVendors || loadingCatalog ? (
              <div className="loading-state" role="status">
                <span className="loading-spinner" aria-hidden="true" />
                {t("customer.loadingProduce")}
              </div>
            ) : products.length === 0 ? (
              <p className="empty-state">{t("customer.noProduce")}</p>
            ) : filteredProducts.length === 0 ? (
              <p className="empty-state">{t("products.emptyCategory")}</p>
            ) : (
              <div className="product-grid">
                {filteredProducts.map((product) => {
                  const quantity = quantities[product.product_id] || 0;
                  const unit = product.unit || "kg";
                  const isKg = unit === "kg";
                  const step = isKg ? 0.25 : 1;
                  const maxStock = product.stock > 0 ? product.stock : null;
                  const isLowStock = maxStock !== null && maxStock <= 5;
                  const chips = isKg
                    ? [
                        [0.25, "250g"],
                        [0.5, "500g"],
                        [1, "1kg"],
                      ]
                    : unit === "piece"
                      ? [
                          [1, "1 pc"],
                          [6, "6 pcs"],
                          [12, "1 doz"],
                        ]
                      : [
                          [1, `1 ${unit}`],
                          [2, `2 ${unit}`],
                          [3, `3 ${unit}`],
                        ];
                  const cat = (product.category || "vegetable").toLowerCase();
                  const lineTotal = quantity > 0 ? quantity * Number(product.price || 0) : 0;

                  return (
                    <article
                      key={product.product_id}
                      className={`product-card modern-product-card${quantity > 0 ? " in-cart" : ""}`}
                    >
                      <div className="produce-media">
                        <img
                          className="product-thumb"
                          src={resolveProduceImageUrl(product, api.resolveAssetUrl)}
                          alt={getLocalizedName(product, lang)}
                          loading="lazy"
                          onError={(event) => handleProduceImageError(event, product, api.resolveAssetUrl)}
                        />
                        <div className="produce-media-top">
                          <span className="produce-cat-pill">
                            {cat === "fruits" ? `🍎 ${t("products.cat.fruits")}` : cat === "essentials" ? `🥚 ${t("products.cat.essentials")}` : `🥬 ${t("products.cat.vegetable")}`}
                          </span>
                          {quantity > 0 && (
                            <span className="produce-cart-badge">
                              ✓ {formatQuantityUnit(quantity, unit)}
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="produce-body">
                        <div className="product-name">{getLocalizedName(product, lang)}</div>
                        <div className="produce-price-row">
                          <span>
                            <strong className="produce-price-main">{formatINR(product.price)}</strong>{" "}
                            <span className="produce-price-unit">/ {unit}</span>
                          </span>
                          {maxStock && (
                            <span className={`stock-badge${isLowStock ? " is-low" : ""}`}>
                              {t("customer.inStock", { stock: maxStock, unit })}
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="weight-chips" role="group" aria-label={t("hint.customerWeight")}>
                        {chips.map(([wVal, wLabel]) => {
                          const activeChip = Math.abs(quantity - wVal) < 0.001;
                          const overStock = maxStock !== null && wVal > maxStock;
                          return (
                            <button
                              key={wLabel}
                              type="button"
                              className={`weight-chip${activeChip ? " active" : ""}`}
                              disabled={overStock}
                              onClick={() => setPresetQuantity(product.product_id, wVal, maxStock)}
                            >
                              {wLabel}
                            </button>
                          );
                        })}
                      </div>
                      <div className={`quantity-controls qty-stepper${quantity > 0 ? " is-active" : ""}`}>
                        <button
                          className="ghost small"
                          type="button"
                          aria-label={`Remove ${step} ${unit} of ${product.product_name}`}
                          onClick={() => adjustQuantity(product.product_id, -1, step, maxStock)}
                          disabled={quantity === 0}
                        >
                          −
                        </button>
                        <div className="quantity-value" aria-live="polite">
                          <div>{quantity > 0 ? formatQuantityUnit(quantity, unit) : "0"}</div>
                          {quantity > 0 && <div className="qty-line-total">{formatINR(lineTotal)}</div>}
                        </div>
                        <button
                          className="ghost small"
                          type="button"
                          aria-label={`Add ${step} ${unit} of ${product.product_name}`}
                          onClick={() => adjustQuantity(product.product_id, 1, step, maxStock)}
                          disabled={maxStock !== null && quantity >= maxStock}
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

          {myOrders.length > 0 && (
            <section id="my-orders-section" className="card task-surface" style={{ marginTop: "18px" }} aria-labelledby="my-orders-heading">
              <div className="task-surface-head">
                <div>
                  <span className="section-kicker">📦 {t("nav.myOrders")}</span>
                  <h3 id="my-orders-heading">{t("customer.recentOrders")}</h3>
                </div>
                <span className="status-pill confirmed">{myOrders.length} {t("common.total")}</span>
              </div>
              <div className="order-list">
                {myOrders.slice(0, 5).map((order) => {
                  const status = (order.status || "pending").toLowerCase();
                  const canCancel = status === "pending" || status === "accepted";
                  const items = Array.isArray(order.items) ? order.items : [];
                  const itemCount = items.length;
                  const isExpanded = expandedOrderId === order.id;
                  const toggleOrderDetails = () =>
                    setExpandedOrderId((prev) => (prev === order.id ? null : order.id));
                  const previewItems = items
                    .slice(0, 3)
                    .map((it) => `${getLocalizedName(it, lang)} × ${formatQuantityUnit(it.quantity, it.unit || "kg")}`)
                    .join(", ");

                  return (
                    <article
                      key={order.id}
                      className={`order-card order-card-stack status-${status}${isExpanded ? " expanded" : ""}`}
                    >
                      <div style={{ width: "100%" }}>
                        <button
                          type="button"
                          className="recent-order-toggle"
                          aria-expanded={isExpanded}
                          onClick={toggleOrderDetails}
                        >
                          <div className="recent-order-toggle-main">
                            <div className="order-title">
                              {t("orders.orderNumber", { id: order.vendor_order_number ?? order.id })} · {order.mode}
                            </div>
                            <div className="order-meta">
                              {itemCount === 1
                                ? t("orders.itemSingle", { count: itemCount })
                                : t("orders.itemPlural", { count: itemCount })}{" "}
                              · {formatINR(order.total_amount)}
                              {previewItems ? ` — ${previewItems}${items.length > 3 ? "…" : ""}` : ""}
                            </div>
                          </div>
                          <span className="ghost chat-speak-btn recent-order-chevron">
                            {isExpanded ? `▲ ${t("orders.hideItems")}` : `▼ ${t("orders.viewItems")}`}
                          </span>
                        </button>

                        {isExpanded && (
                          <div className="recent-order-items-box">
                            <OrderPointMap mode={order.mode} stage={order.delivery_stage} status={status} />
                            <div className="recent-order-items-header">
                              <strong>{t("orders.orderedItems")}</strong>
                              {order.vendor_name && (
                                <span className="small-note">
                                  {t("orders.vendorLabel")}: {order.vendor_name}
                                </span>
                              )}
                            </div>
                            {items.length > 0 ? (
                              <ul className="recent-order-items-list">
                                {items.map((item, idx) => {
                                  const qty = Number(item.quantity || 0);
                                  const unitPrice = Number(item.unit_price || 0);
                                  const lineTotal = qty * unitPrice;
                                  return (
                                    <li key={item.id ?? `${order.id}-${idx}`} className="recent-order-item-row">
                                      <span>
                                        <strong>{getLocalizedName(item, lang)}</strong>{" "}
                                        <span className="small-note">
                                          ({formatQuantityUnit(qty, item.unit || "kg")} × {formatINR(unitPrice)})
                                        </span>
                                      </span>
                                      <strong>{formatINR(lineTotal)}</strong>
                                    </li>
                                  );
                                })}
                              </ul>
                            ) : (
                              <p className="small-note" style={{ margin: "6px 0 0" }}>
                                {t("orders.itemPlural", { count: 0 })}
                              </p>
                            )}
                            {order.tracking_note && (
                              <p className="small-note" style={{ margin: "6px 0 0" }}>
                                {order.tracking_note}
                              </p>
                            )}
                          </div>
                        )}

                        <div className="order-actions" style={{ marginTop: "6px" }}>
                          {order.delivery_stage && (
                            <span className="status-pill">{t(`tracking.stage.${order.delivery_stage}`)}</span>
                          )}
                          <button
                            type="button"
                            className="ghost chat-speak-btn"
                            onClick={() => openBillForOrder(order)}
                          >
                            🧾 {t("bill.viewBill")}
                          </button>
                          {(order.items || []).length > 0 && (
                            <button
                              type="button"
                              className="ghost chat-speak-btn"
                              onClick={() => handleReorder(order)}
                            >
                              🔁 {t("orders.reorder")}
                            </button>
                          )}
                          {order.tracking_code && (
                            <Link
                              className="ghost chat-speak-btn"
                              style={{ textDecoration: "none" }}
                              to={`/track/${order.tracking_code}`}
                            >
                              📍 {t("tracking.trackShort")}
                            </Link>
                          )}
                          {order.whatsapp_share_url && (
                            <a
                              className="ghost chat-speak-btn"
                              style={{ textDecoration: "none" }}
                              target="_blank"
                              rel="noopener noreferrer"
                              href={order.whatsapp_share_url}
                            >
                              💬 WhatsApp
                            </a>
                          )}
                        </div>
                        <OrderQuickMessage orderId={order.id} />
                      </div>
                      <div className="order-actions">
                        <span className={`status-pill ${status}`}>{t(`orders.status.${status}`)}</span>
                        {canCancel && (
                          <button
                            className="ghost"
                            type="button"
                            disabled={cancellingId === order.id}
                            onClick={() => handleCancelOrder(order.id)}
                          >
                            {cancellingId === order.id && (
                              <span className="loading-spinner inline-spinner" aria-hidden="true" />
                            )}
                            {t("common.cancel")}
                          </button>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
            </section>
          )}

          {cartItems.length > 0 && (
            <div className="sticky-cart-bar" role="region" aria-label={t("cart.heading")}>
              <div className="sticky-cart-info">
                <strong>
                  🧺{" "}
                  {cartItems.length === 1
                    ? t("orders.itemSingle", { count: cartItems.length })
                    : t("orders.itemPlural", { count: cartItems.length })}
                </strong>
                <span>
                  {loadingVendors || loadingCatalog
                    ? t("common.loading")
                    : hasUnresolvedCartItems
                      ? t("cart.unavailableItem")
                      : formatINR(cartTotal)}
                </span>
              </div>
              <button
                type="button"
                className="primary sticky-cart-cta"
                onClick={() => navigate("/customer/cart")}
              >
                {t("cart.goToCart")} →
              </button>
            </div>
          )}
        </>
      ) : activeMode === "chat" ? (
        <section className="card" aria-labelledby="customer-chat-heading">
          <h3 id="customer-chat-heading">💬 {t("chat.customerTitle")}</h3>
          <p className="helper-text">{t("chat.customerSub")}</p>
          <SpeechControls speech={speech} t={t} />

          {chatMessages.length > 0 && (
            <div className="chat-thread" aria-live="polite">
              {chatMessages.map((msg, idx) => (
                <div key={idx} className={`chat-bubble ${msg.role}`}>
                  <div className="chat-bubble-row">
                    <div>{msg.text}</div>
                    {msg.role === "assistant" && msg.text && (
                      <button
                        type="button"
                        className="ghost chat-speak-btn"
                        aria-label={t("chat.speakReply")}
                        onClick={() => speech.speak(msg.text)}
                      >
                        🔊 {t("chat.speakReply")}
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}

          {chatMatched.length > 0 && (
            <div className="chat-items-preview" style={{ marginBottom: "14px" }}>
              {chatMatched.map((item, idx) => {
                const action = item.action || "add";
                const tagClass =
                  action === "remove"
                    ? "cancelled"
                    : item.available_now
                      ? "confirmed"
                      : item.product_id
                        ? "pending"
                        : "cancelled";
                const tagLabel =
                  action === "remove"
                    ? t("chat.actionRemove")
                    : action === "set" && item.available_now
                      ? t("chat.actionSet")
                      : item.available_now
                        ? t("chat.availableTag")
                        : item.product_id
                          ? t("chat.preorderTag")
                          : t("chat.unrecognizedTag");
                return (
                  <div key={`${item.input_text}-${idx}`} className="chat-item-row">
                    <div>
                      <div className="product-name">{getLocalizedName(item, lang)}</div>
                      <div className="order-meta">
                        {action === "remove"
                          ? t("chat.actionRemove")
                          : `${formatQuantityUnit(item.quantity, item.unit || "kg")}${item.price != null ? ` · ${formatINR(item.price)}/${item.unit || "kg"}` : ""}`}
                      </div>
                    </div>
                    <div className="order-actions">
                      <span className={`status-pill ${tagClass}`}>
                        {tagLabel}
                      </span>
                    </div>
                  </div>
                );
              })}
              <div className="button-row">
                {cartActionCount > 0 && (
                  <>
                    <button type="button" className="primary" onClick={() => handleAddChatToCart(true)}>
                      🧺 {hasCartEditAction ? t("chat.applyCartChanges") : t("cart.addAndOpenCart")} ({cartActionCount}) →
                    </button>
                    <button type="button" className="ghost" onClick={() => handleAddChatToCart(false)}>
                      {t("chat.addToOrder")} ({cartActionCount})
                    </button>
                  </>
                )}
                {preorderChatCount > 0 && (
                  <button
                    type="button"
                    className="ghost"
                    disabled={submittingDemand}
                    onClick={handlePreorderFromChat}
                  >
                    {t("chat.sendPreorder")} ({preorderChatCount})
                  </button>
                )}
              </div>
            </div>
          )}

          <form
            onSubmit={(event) => {
              event.preventDefault();
              submitChatOrder();
            }}
            className="gallery-form"
          >
            <input
              aria-label={t("chat.customerTitle")}
              placeholder={t("chat.customerPlaceholder")}
              value={chatInput}
              onChange={(event) => setChatInput(event.target.value)}
            />
            <button className="primary" type="submit" disabled={chatLoading || chatTranscribing || !chatInput.trim()}>
              {chatLoading ? t("customer.matching") : t("chat.findItems")}
            </button>
            <button
              className="ghost"
              type="button"
              disabled={chatLoading || chatTranscribing}
              onClick={handleChatVoice}
            >
              🎤 {chatTranscribing
                ? t("chat.transcribing")
                : chatListening
                  ? t("chat.stopListening")
                  : t("customer.speakList")}
            </button>
          </form>
        </section>
      ) : activeMode === "support" ? (
        <SupportFeedbackPanel pageContext="customer-ordering" />
      ) : (
        <div className="grid-2">
          <section className="card" aria-labelledby="smart-list-heading">
            <h3 id="smart-list-heading">{t("customer.sendTomorrowsList")}</h3>
            <p className="helper-text">{t("customer.smartListHelper")}</p>
            <form onSubmit={handleParseText}>
              <div className="field-row">
                <div className="field">
                  <label htmlFor="demand-for-date">{t("orders.pickupDate")}</label>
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
                <label htmlFor="free-text-list">{t("customer.yourProduceList")}</label>
                <textarea
                  id="free-text-list"
                  rows={3}
                  value={freeText}
                  onChange={(event) => setFreeText(event.target.value)}
                  placeholder="thakkali 2kg, konjam vengayam, eggs 1 dozen"
                />
              </div>
              <div className="button-row" style={{ marginTop: "12px" }}>
                <button className="primary" type="submit" disabled={matching || listeningTranscribing}>
                  {matching ? t("customer.matching") : t("customer.matchProduce")}
                </button>
                <button
                  className="ghost"
                  type="button"
                  onClick={handleVoiceInput}
                  disabled={matching || listeningTranscribing}
                >
                  🎤 {listeningTranscribing
                    ? t("chat.transcribing")
                    : listening
                      ? t("chat.stopListening")
                      : t("customer.speakList")}
                </button>
              </div>
            </form>

            {parsedItems.length > 0 && (
              <div style={{ marginTop: "20px" }}>
                <h4>{t("customer.reviewMatched")}</h4>
                <div className="order-list">
                  {parsedItems.map((item, idx) => {
                    const chosenProduct = allCatalogProducts.find((p) => String(p.id) === String(item.product_id));
                    const activeUnit = chosenProduct?.unit || item.unit || "kg";
                    return (
                      <div key={item.key} className="order-card order-card-stack">
                        <div style={{ flex: 1 }}>
                          <div className="order-title">"{item.input_text}"</div>
                          <div className="order-meta">
                            {t("customer.matchConfidence", { pct: Math.round(item.confidence * 100) })}
                          </div>
                        </div>
                        <div className="order-actions">
                          <select
                            aria-label={`Product for ${item.input_text}`}
                            className="form-control"
                            value={item.product_id}
                            onChange={(event) => {
                              const val = event.target.value;
                              const prod = allCatalogProducts.find((p) => String(p.id) === val);
                              setParsedItems((prev) =>
                                prev.map((row, i) =>
                                  i === idx
                                    ? { ...row, product_id: val, unit: prod?.unit || row.unit || "kg" }
                                    : row
                                )
                              );
                            }}
                          >
                            <option value="">{t("customer.skipSelect")}</option>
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
                          <span className="unit-chip">{activeUnit}</span>
                        </div>
                      </div>
                    );
                  })}
                </div>
                <button
                  className="primary"
                  type="button"
                  style={{ marginTop: "14px" }}
                  disabled={submittingDemand}
                  onClick={handleSubmitDemand}
                >
                  {submittingDemand ? t("customer.sendingList") : t("customer.submitTomorrowsList")}
                </button>
              </div>
            )}
          </section>

          <section className="card" aria-labelledby="my-demand-heading">
            <h3 id="my-demand-heading">{t("customer.submittedPreorders")}</h3>
            <p className="helper-text">{t("customer.submittedPreordersSub")}</p>
            {myDemand.length === 0 ? (
              <p className="empty-state">{t("customer.noPreorders")}</p>
            ) : (
              <div className="order-list">
                {myDemand.slice(0, 8).map((req) => (
                  <div key={req.id} className="order-card small">
                    <div>
                      <div className="order-title">
                        {getLocalizedName(req, lang)} · {formatQuantityUnit(req.quantity, req.unit || "kg")}
                      </div>
                      <div className="order-meta">
                        {t("orders.forDate", { date: req.requested_for_date })} · {req.payment_status === "token_paid" ? t("orders.tokenPaid") : t("orders.unpaid")}
                      </div>
                    </div>
                    <span className={`status-pill ${req.status}`}>{t(`orders.status.${req.status}`)}</span>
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
