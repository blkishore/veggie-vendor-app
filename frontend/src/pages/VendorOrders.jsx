import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, formatINR, todayISO } from "../api.js";
import OrderPointMap from "../components/OrderPointMap.jsx";
import OrderQuickMessage from "../components/OrderQuickMessage.jsx";
import InfoHint from "../components/InfoHint.jsx";
import VendorCreditsCard from "../components/VendorCreditsCard.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { formatQuantityUnit, getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";

export default function VendorOrders({ vendorId, tomorrow, onOrderChange }) {
  const { lang, t } = useLanguage();
  const { refreshMessages } = useAuth();
  const [orders, setOrders] = useState([]);
  const [orderTab, setOrderTab] = useState("all");
  const [demandRequests, setDemandRequests] = useState([]);
  const [transactions, setTransactions] = useState([]);
  const [demandDate, setDemandDate] = useState(tomorrow || todayISO(1));
  const [txnAmount, setTxnAmount] = useState("");
  const [txnMode, setTxnMode] = useState("upi");
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
  const [busyAction, setBusyAction] = useState(null);
  const [savingTxn, setSavingTxn] = useState(false);

  const load = useCallback(async () => {
    try {
      const [orderList, demandList, txnList] = await Promise.all([
        api.getVendorOrders(vendorId),
        api.getVendorDemand(vendorId, demandDate),
        api.getTransactions(vendorId),
      ]);
      setOrders(orderList);
      setDemandRequests(demandList);
      setTransactions(txnList);
      setError(null);
    } catch (loadError) {
      setError(loadError.message);
    } finally {
      setLoading(false);
    }
  }, [vendorId, demandDate]);

  useEffect(() => {
    if (vendorId) load();
    else setLoading(false);
  }, [vendorId, load]);

  async function handleOrderStatus(order, status, extra = {}, actionKey = null) {
    const orderId = order.id;
    const displayId = order.vendor_order_number ?? orderId;
    setError(null);
    setNotice(null);
    setBusyId(`order-${orderId}`);
    setBusyAction(actionKey || `order-${orderId}:${status}`);
    try {
      await api.updateOrderStatus(orderId, status, extra);
      setNotice(t("orders.statusUpdated", { id: displayId, status: t(`orders.status.${status}`) }));
      await load();
      refreshMessages?.();
      if (onOrderChange) await onOrderChange();
    } catch (updateError) {
      setError(updateError.message);
    } finally {
      setBusyId(null);
      setBusyAction(null);
    }
  }

  async function handleOrderTracking(order, stage, note = "") {
    const orderId = order.id;
    const displayId = order.vendor_order_number ?? orderId;
    setError(null);
    setNotice(null);
    setBusyId(`order-${orderId}`);
    setBusyAction(`order-${orderId}:track:${stage}`);
    try {
      await api.updateOrderTracking(orderId, { stage, ...(note ? { note } : {}) });
      setNotice(t("tracking.updatedNotice", { id: displayId, stage: t(`tracking.stage.${stage}`) }));
      await load();
      refreshMessages?.();
      if (onOrderChange) await onOrderChange();
    } catch (trackError) {
      setError(trackError.message);
    } finally {
      setBusyId(null);
      setBusyAction(null);
    }
  }

  async function handleConfirmDemand(requestId, tokenPaid) {
    setError(null);
    setNotice(null);
    setBusyId(`demand-${requestId}`);
    setBusyAction(`demand-${requestId}:${tokenPaid ? "token" : "confirm"}`);
    try {
      await api.confirmDemand(requestId, tokenPaid);
      setNotice(tokenPaid ? t("orders.confirmToken") : t("orders.confirm"));
      await load();
      refreshMessages?.();
      if (onOrderChange) await onOrderChange();
    } catch (confirmError) {
      setError(confirmError.message);
    } finally {
      setBusyId(null);
      setBusyAction(null);
    }
  }

  async function handleRecordTransaction(event) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    setSavingTxn(true);
    try {
      await api.recordTransaction({
        vendor_id: vendorId,
        amount: Number(txnAmount),
        mode: txnMode,
      });
      setTxnAmount("");
      setNotice(t("orders.paymentRecorded"));
      await load();
      refreshMessages?.();
    } catch (txnError) {
      setError(txnError.message);
    } finally {
      setSavingTxn(false);
    }
  }

  if (!vendorId) return <p className="empty-state">{t("orders.chooseVendor")}</p>;

  const newOrders = orders.filter((o) => (o.status || "pending").toLowerCase() === "pending");
  const pendingOrders = orders.filter((o) => (o.status || "").toLowerCase() === "accepted");
  const completedOrders = orders.filter((o) => (o.status || "").toLowerCase() === "fulfilled");
  const cancelledOrders = orders.filter((o) => (o.status || "").toLowerCase() === "cancelled");

  const tabs = [
    ["all", `${t("orders.tabAll")} (${orders.length})`],
    ["new", `${t("orders.tabNew")} (${newOrders.length})`],
    ["pending", `${t("orders.tabPending")} (${pendingOrders.length})`],
    ["completed", `${t("orders.tabCompleted")} (${completedOrders.length})`],
    ["cancelled", `${t("orders.tabCancelled")} (${cancelledOrders.length})`],
  ];

  function renderOrderCard(order) {
    const itemCount = order.items?.length || 0;
    const status = (order.status || "pending").toLowerCase();
    const isBusy = busyId === `order-${order.id}`;
    const displayNum = order.vendor_order_number ?? order.id;
    const itemSummary = (order.items || [])
      .map((it) => `${getLocalizedName(it, lang) || "Item"} × ${formatQuantityUnit(it.quantity, it.unit || "kg")}`)
      .join(", ");
    const itemCountLabel = itemCount === 1
      ? t("orders.itemSingle", { count: itemCount })
      : t("orders.itemPlural", { count: itemCount });
    const busyStage =
      busyAction && busyAction.startsWith(`order-${order.id}:track:`)
        ? busyAction.split(":")[2]
        : null;

    return (
      <article key={order.id} className={`order-card order-card-stack status-${status}`}>
        <div style={{ width: "100%", minWidth: 0 }}>
          <div className="section-title-row" style={{ marginBottom: "4px" }}>
            <div className="order-title">
              {t("orders.orderNumber", { id: displayNum })}
              {order.buyer_name ? ` · ${order.buyer_name}` : ""}
            </div>
            <span className={`status-pill ${status}`}>{t(`orders.status.${status}`)}</span>
          </div>
          <div className="order-meta">
            {itemCountLabel} · {order.mode} · {formatINR(order.total_amount)}
          </div>
          {itemSummary && <div className="order-meta">{itemSummary}</div>}
          {order.tracking_note && (
            <div className="order-meta" style={{ color: "var(--green-700)" }}>
              📋 {order.tracking_note}
            </div>
          )}

          <OrderPointMap
            mode={order.mode}
            stage={order.delivery_stage || "placed"}
            status={status}
            interactive={status === "accepted"}
            disabled={isBusy}
            busyStage={busyStage}
            onSelectStage={(stage) => handleOrderTracking(order, stage)}
          />

          <div className="order-actions" style={{ marginTop: "6px" }}>
            {order.tracking_code && (
              <Link className="ghost chat-speak-btn" style={{ textDecoration: "none" }} to={`/track/${order.tracking_code}`}>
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
                💬 {t("tracking.sendWhatsappUpdate")}
              </a>
            )}
          </div>
          <OrderQuickMessage orderId={order.id} />
        </div>
        <div className="order-workflow-group">
          {status === "pending" && (
            <>
              <button
                className="primary btn-compact"
                type="button"
                disabled={isBusy}
                onClick={() => handleOrderStatus(order, "accepted")}
              >
                {busyAction === `order-${order.id}:accepted` && (
                  <span className="loading-spinner inline-spinner" aria-hidden="true" />
                )}
                {t("orders.accept")}
              </button>
              <button
                className="ghost"
                type="button"
                disabled={isBusy}
                onClick={() => handleOrderStatus(order, "cancelled")}
              >
                {busyAction === `order-${order.id}:cancelled` && (
                  <span className="loading-spinner inline-spinner" aria-hidden="true" />
                )}
                {t("common.cancel")}
              </button>
            </>
          )}
          {status === "accepted" && (
            <>
              <button
                className="ghost btn-compact"
                type="button"
                disabled={isBusy}
                onClick={() => handleOrderTracking(order, "packing")}
              >
                {busyStage === "packing" && (
                  <span className="loading-spinner inline-spinner" aria-hidden="true" />
                )}
                📦 {t("tracking.packingBtn")}
              </button>
              <button
                className="ghost btn-compact"
                type="button"
                disabled={isBusy}
                onClick={() =>
                  handleOrderTracking(
                    order,
                    order.mode === "delivery" ? "out_for_delivery" : "ready_for_pickup"
                  )
                }
              >
                {(busyStage === "out_for_delivery" || busyStage === "ready_for_pickup") && (
                  <span className="loading-spinner inline-spinner" aria-hidden="true" />
                )}
                {order.mode === "delivery" ? `🛵 ${t("tracking.outForDeliveryBtn")}` : `🛍️ ${t("tracking.readyPickupBtn")}`}
              </button>
              <button
                className="primary btn-compact"
                type="button"
                disabled={isBusy}
                onClick={() =>
                  handleOrderStatus(order, "fulfilled", { payment_mode: "cash" }, `order-${order.id}:fulfilled_cash`)
                }
              >
                {busyAction === `order-${order.id}:fulfilled_cash` && (
                  <span className="loading-spinner inline-spinner" aria-hidden="true" />
                )}
                {t("orders.fulfillCash")}
              </button>
              <button
                className="primary btn-compact"
                type="button"
                disabled={isBusy}
                onClick={() =>
                  handleOrderStatus(order, "fulfilled", { payment_mode: "upi" }, `order-${order.id}:fulfilled_upi`)
                }
              >
                {busyAction === `order-${order.id}:fulfilled_upi` && (
                  <span className="loading-spinner inline-spinner" aria-hidden="true" />
                )}
                {t("orders.fulfillUpi")}
              </button>
              <button
                className="ghost"
                type="button"
                disabled={isBusy}
                onClick={() => handleOrderStatus(order, "cancelled")}
              >
                {busyAction === `order-${order.id}:cancelled` && (
                  <span className="loading-spinner inline-spinner" aria-hidden="true" />
                )}
                {t("common.cancel")}
              </button>
            </>
          )}
        </div>
      </article>
    );
  }

  return (
    <div>
      {error && <div className="status-message error" role="alert">{error}</div>}
      {notice && <div className="status-message success" role="status">{notice}</div>}

      <section className="card task-surface" aria-labelledby="vendor-orders-heading">
        <div className="task-surface-head">
          <div>
            <span className="section-kicker">🛎️ {t("nav.orders")}</span>
            <h3 id="vendor-orders-heading" className="heading-with-hint">
              <span>{t("orders.heading")}</span>
              <InfoHint title={t("orders.heading")} text={t("hint.ordersTabs")} />
            </h3>
            <span className="small-note">{t("orders.subheading")}</span>
          </div>
          {!loading && (
            <div className="order-actions" style={{ flexWrap: "wrap" }}>
              {newOrders.length > 0 && (
                <span className="status-pill pending">🆕 {t("orders.tabNew")}: {newOrders.length}</span>
              )}
              <span className="status-pill confirmed">{orders.length} {t("common.total")}</span>
            </div>
          )}
        </div>

        {!loading && orders.length > 0 && (
          <div className="mode-tabs" role="tablist" aria-label={t("orders.heading")}>
            {tabs.map(([id, label]) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={orderTab === id}
                className={`mode-tab${orderTab === id ? " active" : ""}`}
                onClick={() => setOrderTab(id)}
              >
                {label}
              </button>
            ))}
          </div>
        )}

        {loading ? (
          <div className="loading-state" role="status">
            <span className="loading-spinner" aria-hidden="true" />
            {t("orders.loading")}
          </div>
        ) : orders.length === 0 ? (
          <p className="empty-state">{t("orders.empty")}</p>
        ) : orderTab === "all" ? (
          <div className="dashboard-content">
            {newOrders.length > 0 && (
              <div>
                <h4 style={{ marginBottom: "8px" }}>🆕 {t("orders.tabNew")} ({newOrders.length})</h4>
                <div className="order-list">{newOrders.map(renderOrderCard)}</div>
              </div>
            )}
            {pendingOrders.length > 0 && (
              <div>
                <h4 style={{ marginBottom: "8px" }}>⏳ {t("orders.tabPending")} ({pendingOrders.length})</h4>
                <div className="order-list">{pendingOrders.map(renderOrderCard)}</div>
              </div>
            )}
            {(completedOrders.length > 0 || cancelledOrders.length > 0) && (
              <div>
                <h4 style={{ marginBottom: "8px" }}>
                  ✅ {t("orders.tabCompleted")} / {t("orders.tabCancelled")} ({completedOrders.length + cancelledOrders.length})
                </h4>
                <div className="order-list">
                  {[...completedOrders, ...cancelledOrders].map(renderOrderCard)}
                </div>
              </div>
            )}
          </div>
        ) : (
          (() => {
            const filtered =
              orderTab === "new"
                ? newOrders
                : orderTab === "pending"
                  ? pendingOrders
                  : orderTab === "completed"
                    ? completedOrders
                    : cancelledOrders;
            return filtered.length === 0 ? (
              <p className="empty-state">{t("orders.empty")}</p>
            ) : (
              <div className="order-list">{filtered.map(renderOrderCard)}</div>
            );
          })()
        )}
      </section>

      <section className="card task-surface" aria-labelledby="vendor-demand-heading">
        <div className="task-surface-head">
          <div>
            <span className="section-kicker">📝 {t("orders.tabPending")}</span>
            <h3 id="vendor-demand-heading">{t("orders.demandHeading")}</h3>
            <span className="small-note">{t("orders.demandSubheading")}</span>
          </div>
          <div className="field" style={{ maxWidth: "190px", flex: "0 0 auto" }}>
            <label htmlFor="demand-date">{t("orders.pickupDate")}</label>
            <input
              id="demand-date"
              type="date"
              value={demandDate}
              onChange={(event) => setDemandDate(event.target.value)}
            />
          </div>
        </div>

        {demandRequests.length === 0 ? (
          <p className="empty-state">{t("orders.noDemand", { date: demandDate })}</p>
        ) : (
          <div className="order-list">
            {demandRequests.map((req) => {
              const isBusy = busyId === `demand-${req.id}`;
              const status = (req.status || "pending").toLowerCase();
              return (
                <article key={req.id} className="order-card order-card-stack">
                  <div>
                    <div className="order-title">
                      {getLocalizedName(req, lang)} · {req.quantity} ({req.buyer_name || t("auth.roleCustomer")})
                    </div>
                    <div className="order-meta">
                      {t("orders.forDate", { date: req.requested_for_date })} · {t("orders.paymentLabel")}: {req.payment_status === "token_paid" ? t("orders.tokenPaid") : t("orders.unpaid")}
                    </div>
                  </div>
                  <div className="order-actions">
                    <span className={`status-pill ${status}`}>{t(`orders.status.${status}`)}</span>
                    {status === "pending" && (
                      <>
                        <button
                          className="ghost"
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleConfirmDemand(req.id, false)}
                        >
                          {busyAction === `demand-${req.id}:confirm` && (
                            <span className="loading-spinner inline-spinner" aria-hidden="true" />
                          )}
                          {t("orders.confirm")}
                        </button>
                        <button
                          className="primary btn-compact"
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleConfirmDemand(req.id, true)}
                        >
                          {busyAction === `demand-${req.id}:token` && (
                            <span className="loading-spinner inline-spinner" aria-hidden="true" />
                          )}
                          {t("orders.confirmToken")}
                        </button>
                      </>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>

      <section className="card task-surface" aria-labelledby="vendor-payment-log-heading">
        <div className="task-surface-head">
          <div>
            <span className="section-kicker">💳 {t("orders.paymentMode")}</span>
            <h3 id="vendor-payment-log-heading">{t("orders.paymentHeading")}</h3>
            <span className="small-note">{t("orders.paymentSubheading")}</span>
          </div>
        </div>
        <form onSubmit={handleRecordTransaction} className="field-row" style={{ alignItems: "flex-end" }}>
          <div className="field">
            <label htmlFor="txn-amount">{t("orders.amount")}</label>
            <input
              id="txn-amount"
              type="number"
              min="1"
              step="0.01"
              value={txnAmount}
              onChange={(event) => setTxnAmount(event.target.value)}
              placeholder="e.g. 150"
              required
            />
          </div>
          <div className="field">
            <label htmlFor="txn-mode">{t("orders.paymentMode")}</label>
            <select
              id="txn-mode"
              value={txnMode}
              onChange={(event) => setTxnMode(event.target.value)}
            >
              <option value="upi">{t("orders.upi")}</option>
              <option value="cash">{t("orders.cash")}</option>
            </select>
          </div>
          <button className="primary" type="submit" disabled={savingTxn}>
            {savingTxn && <span className="loading-spinner inline-spinner" aria-hidden="true" />}
            {savingTxn ? t("orders.recording") : t("orders.recordPayment")}
          </button>
        </form>

        {transactions.length > 0 && (
          <div className="order-list">
            {transactions.slice(0, 5).map((txn) => (
              <div key={txn.id} className="order-card small">
                <div>
                  <div className="order-title">{formatINR(txn.amount)}</div>
                  <div className="order-meta">{new Date(txn.timestamp).toLocaleString()}</div>
                </div>
                <span className="status-pill confirmed">{txn.mode.toUpperCase()}</span>
              </div>
            ))}
          </div>
        )}
      </section>

      <VendorCreditsCard
        vendorId={vendorId}
        onSettled={async () => {
          await load();
          if (onOrderChange) await onOrderChange();
        }}
      />
    </div>
  );
}
