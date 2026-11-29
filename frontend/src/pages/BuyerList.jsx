import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, formatINR, todayISO } from "../api.js";
import InfoHint from "../components/InfoHint.jsx";
import OrderPointMap from "../components/OrderPointMap.jsx";
import OrderQuickMessage from "../components/OrderQuickMessage.jsx";
import SpeechControls, { useSpeechSettings } from "../components/SpeechControls.jsx";
import SupportFeedbackPanel from "../components/SupportFeedbackPanel.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { formatQuantityUnit, getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";
import { startVoiceCapture } from "../utils/voice.js";

export default function BuyerList({ vendorId, buyerId, buyerName }) {
  const { lang, t } = useLanguage();
  const { refreshMessages, messageChannels } = useAuth();
  const [searchParams] = useSearchParams();
  const qrVendorId = searchParams.get("vendor");
  const initialVendorPref = qrVendorId || vendorId || "";
  const [activeMode, setActiveMode] = useState("order");
  const [products, setProducts] = useState([]);
  const [allCatalogProducts, setAllCatalogProducts] = useState([]);
  const [quantities, setQuantities] = useState({});
  const [orderMode, setOrderMode] = useState("pickup");
  const [confirmation, setConfirmation] = useState(null);
  const [copiedUpi, setCopiedUpi] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [vendors, setVendors] = useState([]);
  const [currentVendorId, setCurrentVendorId] = useState(initialVendorPref);
  const [loadingVendors, setLoadingVendors] = useState(true);
  const [loadingCatalog, setLoadingCatalog] = useState(false);
  const [sending, setSending] = useState(false);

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
        if (vendorList.length === 0) setError(t("customer.noVendors"));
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
  }, [initialVendorPref, loadCustomerActivity, t]);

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
    setChatMessages([]);
    setChatMatched([]);
    setError(null);
    setNotice(null);
  }

  function adjust(productId, delta, step, maxStock) {
    setError(null);
    setQuantities((previous) => {
      const current = previous[productId] || 0;
      let next = Math.max(0, Math.round((current + delta * step) * 100) / 100);
      if (maxStock && maxStock > 0) {
        next = Math.min(next, maxStock);
      }
      return { ...previous, [productId]: next };
    });
  }

  function setWeightQuantity(productId, weightKg, maxStock) {
    setError(null);
    setQuantities((previous) => {
      const current = previous[productId] || 0;
      let next = Math.abs(current - weightKg) < 0.001 ? 0 : weightKg;
      if (maxStock && maxStock > 0) {
        next = Math.min(next, maxStock);
      }
      return { ...previous, [productId]: next };
    });
  }

  async function handleCopyUpi(upi) {
    if (!upi) return;
    try {
      await navigator.clipboard.writeText(upi);
      setCopiedUpi(true);
      setTimeout(() => setCopiedUpi(false), 2000);
    } catch {
      // Ignore clipboard permission errors
    }
  }

  async function handleSend() {
    setError(null);
    setNotice(null);
    if (!buyerId) {
      setError(t("guard.customerUnavailableDesc"));
      return;
    }
    if (!currentVendorId) {
      setError(t("customer.yourVendor"));
      return;
    }
    if (orderItems.length === 0) {
      setError(t("customer.selectedWillAppear"));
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
        id: order.vendor_order_number ?? order.id,
        dbOrderId: order.id,
        itemCount: orderItems.length,
        totalAmount: order.total_amount,
        vendorName: currentVendor?.name || "vendor",
        vendorUpi: currentVendor?.upi_id || null,
        vendorPaymentQr: currentVendor?.payment_qr_url || null,
        trackingCode: order.tracking_code || null,
        trackingUrl: order.full_tracking_url || (order.tracking_code ? `${window.location.origin}/track/${order.tracking_code}` : null),
        whatsappShareUrl: order.whatsapp_share_url || null,
        mode: orderMode,
        summaryLines: orderItems.map(([productId, quantity]) => {
          const p = products.find((item) => item.product_id === Number(productId));
          return `${getLocalizedName(p, lang) || "Item"} × ${quantity} ${p?.unit || ""}`.trim();
        }),
      });
      setQuantities({});
      await loadCustomerActivity();
      refreshMessages?.();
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
      setNotice(t("orders.statusUpdated", { id: orderId, status: t("orders.status.cancelled") }));
      await loadCustomerActivity();
      refreshMessages?.();
    } catch (cancelError) {
      setError(cancelError.message);
    } finally {
      setCancellingId(null);
    }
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

  function handleAddChatToCart() {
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
    setActiveMode("order");
    setConfirmation(null);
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

  const modeLabel = orderMode === "delivery" ? t("customer.delivery") : t("customer.pickup");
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
    <div>
      <div className="section-header customer-order-header">
        <div className="section-intro">
          <p className="eyebrow">{t("customer.eyebrow")}</p>
          <h2>{t("customer.heading")}</h2>
          <p>{t("customer.greeting", { name: buyerName || "" })}</p>
        </div>
        <div className="field vendor-picker">
          <label htmlFor="order-vendor">{t("customer.yourVendor")}</label>
          <select
            id="order-vendor"
            value={currentVendorId}
            onChange={chooseVendor}
            disabled={loadingVendors || vendors.length === 0 || sending}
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
          {t("customer.orderNow")}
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
          {t("customer.tomorrowsList")}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeMode === "support"}
          className={`mode-tab${activeMode === "support" ? " active" : ""}`}
          onClick={() => { setActiveMode("support"); setError(null); setNotice(null); }}
        >
          💬 {t("nav.support")}
        </button>
        <InfoHint title={t("customer.heading")} text={t("hint.customerModes")} />
      </div>

      {error && <div className="status-message error" role="alert">{error}</div>}
      {notice && <div className="status-message success" role="status">{notice}</div>}

      {activeMode === "order" ? (
        <>
          <div className="status-message info order-date-note">
            <span>
              {currentVendor?.opening_hours
                ? `${t("customer.vendorHours", { name: currentVendor.name, hours: currentVendor.opening_hours })} `
                : ""}
              {t("customer.receiveOrderNote", { mode: modeLabel })}
            </span>
          </div>

          {confirmation ? (
            <section className="card order-confirmation" aria-live="polite">
              <div className="role-icon" aria-hidden="true">✓</div>
              <p className="eyebrow">{t("customer.orderReceived")}</p>
              <h2>{t("customer.thanks", { name: buyerName || "" })}</h2>
              <p>
                {t("customer.orderPlacedSummary", {
                  mode: confirmation.mode === "delivery" ? t("customer.delivery") : t("customer.pickup"),
                  id: confirmation.id,
                  vendor: confirmation.vendorName,
                  count: confirmation.itemCount === 1
                    ? t("orders.itemSingle", { count: confirmation.itemCount })
                    : t("orders.itemPlural", { count: confirmation.itemCount }),
                  total: formatINR(confirmation.totalAmount),
                })}
              </p>

              {(confirmation.vendorPaymentQr || confirmation.vendorUpi) && (
                <div className="payment-box">
                  <p className="small-note" style={{ marginBottom: "10px" }}>{t("customer.scanPayQr")}</p>
                  {confirmation.vendorPaymentQr && (
                    <div className="qr-box" style={{ margin: "0 auto 12px" }}>
                      <img
                        src={api.resolveAssetUrl(confirmation.vendorPaymentQr)}
                        alt={t("settings.paymentQrHeading")}
                        className="payment-qr-img"
                      />
                    </div>
                  )}
                  {confirmation.vendorUpi && (
                    <div className="button-row" style={{ justifyContent: "center", marginBottom: "12px" }}>
                      <span className="status-pill confirmed">UPI: {confirmation.vendorUpi}</span>
                      <button
                        type="button"
                        className="ghost"
                        onClick={() => handleCopyUpi(confirmation.vendorUpi)}
                      >
                        {copiedUpi ? t("common.copied") : t("common.copy")}
                      </button>
                    </div>
                  )}
                </div>
              )}

              <div className="button-row" style={{ justifyContent: "center" }}>
                {confirmation.vendorUpi && (
                  <a
                    className="primary"
                    style={{ textDecoration: "none" }}
                    href={`upi://pay?pa=${encodeURIComponent(confirmation.vendorUpi)}&pn=${encodeURIComponent(confirmation.vendorName)}&am=${encodeURIComponent(confirmation.totalAmount)}&cu=INR&tn=${encodeURIComponent(`Order #${confirmation.id}`)}`}
                  >
                    {t("customer.payViaUpi", { amount: formatINR(confirmation.totalAmount) })}
                  </a>
                )}
                {confirmation.trackingCode && (
                  <Link
                    className="ghost"
                    style={{ textDecoration: "none" }}
                    to={`/track/${confirmation.trackingCode}`}
                  >
                    📍 {t("tracking.trackOrder")}
                  </Link>
                )}
                <a
                  className="ghost"
                  style={{ textDecoration: "none" }}
                  target="_blank"
                  rel="noopener noreferrer"
                  href={confirmation.whatsappShareUrl || `https://wa.me/?text=${encodeURIComponent(
                    `Order #${confirmation.id} (${confirmation.mode}) - ${confirmation.vendorName}:\n${(confirmation.summaryLines || []).join("\n")}\nTotal: ${formatINR(confirmation.totalAmount)}${confirmation.trackingUrl ? `\nTrack live: ${confirmation.trackingUrl}` : ""}`
                  )}`}
                >
                  💬 {t("customer.shareWhatsapp")}
                </a>
                {messageChannels?.whatsapp_activate_url && (
                  <a
                    className="ghost"
                    style={{ textDecoration: "none" }}
                    target="_blank"
                    rel="noopener noreferrer"
                    href={messageChannels.whatsapp_activate_url}
                  >
                    🔔 {t("messages.activateWhatsapp")}
                  </a>
                )}
                <button className="ghost" type="button" onClick={() => setConfirmation(null)}>
                  {t("customer.startAnother")}
                </button>
              </div>
            </section>
          ) : (
            <div className="customer-order-layout">
              <section className="card" aria-labelledby="produce-heading">
                <div className="section-title-row">
                  <div>
                    <h3 id="produce-heading" className="heading-with-hint">
                      <span>{t("customer.availableProduce")}</span>
                      <InfoHint title={t("customer.availableProduce")} text={t("hint.customerWeight")} />
                    </h3>
                    <span className="small-note">{t("customer.chooseQuantities")}</span>
                  </div>
                </div>

                {loadingVendors || loadingCatalog ? (
                  <div className="loading-state" role="status">
                    <span className="loading-spinner" aria-hidden="true" />
                    {t("customer.loadingProduce")}
                  </div>
                ) : products.length === 0 ? (
                  <p className="empty-state">{t("customer.noProduce")}</p>
                ) : (
                  <div className="product-grid">
                    {products.map((product) => {
                      const quantity = quantities[product.product_id] || 0;
                      const isKg = (product.unit || "kg") === "kg";
                      const step = isKg ? 0.25 : 1;
                      const maxStock = product.stock > 0 ? product.stock : null;
                      return (
                        <article key={product.product_id} className="product-card">
                          {product.image_url && (
                            <img
                              className="product-thumb"
                              src={api.resolveAssetUrl(product.image_url)}
                              alt={getLocalizedName(product, lang)}
                              loading="lazy"
                            />
                          )}
                          <div>
                            <div className="product-name">{getLocalizedName(product, lang)}</div>
                            <div className="order-meta">
                              {t("products.perUnit", { price: formatINR(product.price), unit: product.unit })}
                            </div>
                            {maxStock && (
                              <div className="order-meta">
                                {t("customer.inStock", { stock: maxStock, unit: product.unit })}
                              </div>
                            )}
                          </div>
                          {isKg && (
                            <div className="weight-chips" role="group" aria-label={t("hint.customerWeight")}>
                              {[
                                [0.25, "250g"],
                                [0.5, "500g"],
                                [1, "1kg"],
                              ].map(([wVal, wLabel]) => {
                                const activeChip = Math.abs(quantity - wVal) < 0.001;
                                const overStock = maxStock !== null && wVal > maxStock;
                                return (
                                  <button
                                    key={wLabel}
                                    type="button"
                                    className={`weight-chip${activeChip ? " active" : ""}`}
                                    disabled={sending || overStock}
                                    onClick={() => setWeightQuantity(product.product_id, wVal, maxStock)}
                                  >
                                    {wLabel}
                                  </button>
                                );
                              })}
                            </div>
                          )}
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
                              {quantity > 0 ? formatQuantityUnit(quantity, product.unit) : "0"}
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
                  <h3 id="order-summary-heading">{t("customer.yourOrder")}</h3>
                  <span className="status-pill">
                    {orderItems.length === 1
                      ? t("orders.itemSingle", { count: orderItems.length })
                      : t("orders.itemPlural", { count: orderItems.length })}
                  </span>
                </div>
                <div className="field" style={{ marginBottom: "14px" }}>
                  <label htmlFor="fulfillment-mode">{t("customer.fulfillment")}</label>
                  <select
                    id="fulfillment-mode"
                    value={orderMode}
                    onChange={(event) => setOrderMode(event.target.value)}
                  >
                    <option value="pickup">{t("customer.pickup")}</option>
                    <option value="delivery">{t("customer.delivery")}</option>
                  </select>
                </div>
                {orderItems.length === 0 ? (
                  <p className="empty-state">{t("customer.selectedWillAppear")}</p>
                ) : (
                  <>
                    <div className="order-list">
                      {orderItems.map(([productId, quantity]) => {
                        const product = products.find((item) => item.product_id === Number(productId));
                        return (
                          <div className="order-summary-line" key={productId}>
                            <span>{getLocalizedName(product, lang) || "Produce"}</span>
                            <strong>{formatQuantityUnit(quantity, product?.unit)}</strong>
                          </div>
                        );
                      })}
                    </div>
                    <div className="order-total">
                      <span>{t("customer.estimatedTotal")}</span>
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
                  {sending && <span className="loading-spinner inline-spinner" aria-hidden="true" />}
                  {sending ? t("customer.placingOrder") : t("customer.placeOrder", { mode: modeLabel })}
                </button>
                <p className="small-note">{t("customer.noPaymentCollected")}</p>

                {(currentVendor?.payment_qr_url || currentVendor?.upi_id) && (
                  <div className="payment-box" style={{ marginTop: "14px" }}>
                    <div className="field-label" style={{ marginBottom: "8px" }}>{t("customer.paymentInfoHeading")}</div>
                    {currentVendor.payment_qr_url && (
                      <div className="qr-box" style={{ marginBottom: "8px" }}>
                        <img
                          src={api.resolveAssetUrl(currentVendor.payment_qr_url)}
                          alt={t("settings.paymentQrHeading")}
                          className="payment-qr-img"
                        />
                      </div>
                    )}
                    {currentVendor.upi_id && (
                      <div className="button-row" style={{ justifyContent: "space-between" }}>
                        <span className="small-note"><strong>UPI:</strong> {currentVendor.upi_id}</span>
                        <button
                          type="button"
                          className="ghost"
                          onClick={() => handleCopyUpi(currentVendor.upi_id)}
                        >
                          {copiedUpi ? t("common.copied") : t("common.copy")}
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </aside>
            </div>
          )}

          {myOrders.length > 0 && (
            <section className="card" style={{ marginTop: "18px" }} aria-labelledby="my-orders-heading">
              <div className="section-title-row">
                <h3 id="my-orders-heading">{t("customer.recentOrders")}</h3>
                <span className="small-note">{myOrders.length} {t("common.total")}</span>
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
                    .map((it) => `${getLocalizedName(it, lang)} × ${it.quantity} ${it.unit || ""}`.trim())
                    .join(", ");

                  return (
                    <article
                      key={order.id}
                      className={`order-card order-card-stack${isExpanded ? " expanded" : ""}`}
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
                                          ({qty} {item.unit || ""} × {formatINR(unitPrice)})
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
                          : `${item.quantity} ${item.unit}${item.price != null ? ` · ${formatINR(item.price)}/${item.unit}` : ""}`}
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
                  <button type="button" className="primary" onClick={handleAddChatToCart}>
                    {hasCartEditAction ? t("chat.applyCartChanges") : t("chat.addToOrder")} ({cartActionCount})
                  </button>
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
                  placeholder="thakkali 2kg, konjam vengayam, kothamalli 1"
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
                  {parsedItems.map((item, idx) => (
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
                            setParsedItems((prev) =>
                              prev.map((row, i) => (i === idx ? { ...row, product_id: val } : row))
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
                      <div className="order-title">{getLocalizedName(req, lang)} · {req.quantity}</div>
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
