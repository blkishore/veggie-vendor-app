import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, formatINR, todayISO } from "../api.js";
import OrderQuickMessage from "../components/OrderQuickMessage.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";

export default function VendorOrders({ vendorId, tomorrow, onOrderChange }) {
  const { lang, t } = useLanguage();
  const { refreshMessages } = useAuth();
  const [orders, setOrders] = useState([]);
  const [demandRequests, setDemandRequests] = useState([]);
  const [transactions, setTransactions] = useState([]);
  const [demandDate, setDemandDate] = useState(tomorrow || todayISO(1));
  const [txnAmount, setTxnAmount] = useState("");
  const [txnMode, setTxnMode] = useState("upi");
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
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

  async function handleOrderStatus(orderId, status, extra = {}) {
    setError(null);
    setNotice(null);
    setBusyId(`order-${orderId}`);
    try {
      await api.updateOrderStatus(orderId, status, extra);
      setNotice(t("orders.statusUpdated", { id: orderId, status: t(`orders.status.${status}`) }));
      await load();
      refreshMessages?.();
      if (onOrderChange) await onOrderChange();
    } catch (updateError) {
      setError(updateError.message);
    } finally {
      setBusyId(null);
    }
  }

  async function handleOrderTracking(orderId, stage, note = "") {
    setError(null);
    setNotice(null);
    setBusyId(`order-${orderId}`);
    try {
      await api.updateOrderTracking(orderId, { stage, ...(note ? { note } : {}) });
      setNotice(t("tracking.updatedNotice", { id: orderId, stage: t(`tracking.stage.${stage}`) }));
      await load();
      refreshMessages?.();
      if (onOrderChange) await onOrderChange();
    } catch (trackError) {
      setError(trackError.message);
    } finally {
      setBusyId(null);
    }
  }

  async function handleConfirmDemand(requestId, tokenPaid) {
    setError(null);
    setNotice(null);
    setBusyId(`demand-${requestId}`);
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

  return (
    <div>
      {error && <div className="status-message error" role="alert">{error}</div>}
      {notice && <div className="status-message success" role="status">{notice}</div>}

      <section>
        <div className="section-header">
          <div>
            <h3>{t("orders.heading")}</h3>
            <span className="small-note">{t("orders.subheading")}</span>
          </div>
          {!loading && <span className="status-pill confirmed">{orders.length} {t("common.total")}</span>}
        </div>
        {loading ? (
          <div className="loading-state" role="status">
            <span className="loading-spinner" aria-hidden="true" />
            {t("orders.loading")}
          </div>
        ) : orders.length === 0 ? (
          <p className="empty-state">{t("orders.empty")}</p>
        ) : (
          <div className="order-list">
            {orders.map((order) => {
              const itemCount = order.items?.length || 0;
              const status = (order.status || "pending").toLowerCase();
              const isBusy = busyId === `order-${order.id}`;
              const itemSummary = (order.items || [])
                .map((it) => `${getLocalizedName(it, lang) || "Item"} × ${it.quantity}`)
                .join(", ");
              const itemCountLabel = itemCount === 1
                ? t("orders.itemSingle", { count: itemCount })
                : t("orders.itemPlural", { count: itemCount });
              return (
                <article key={order.id} className="order-card order-card-stack">
                  <div>
                    <div className="order-title">
                      {t("orders.orderNumber", { id: order.id })}{order.buyer_name ? ` · ${order.buyer_name}` : ""}
                    </div>
                    <div className="order-meta">
                      {itemCountLabel} · {order.mode} · {formatINR(order.total_amount)}
                    </div>
                    {itemSummary && <div className="order-meta">{itemSummary}</div>}
                    <div className="order-actions" style={{ marginTop: "6px" }}>
                      {order.delivery_stage && (
                        <span className="status-pill">{t(`tracking.stage.${order.delivery_stage}`)}</span>
                      )}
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
                  <div className="order-actions">
                    <span className={`status-pill ${status}`}>{t(`orders.status.${status}`)}</span>
                    {status === "pending" && (
                      <>
                        <button
                          className="primary btn-compact"
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleOrderStatus(order.id, "accepted")}
                        >
                          {t("orders.accept")}
                        </button>
                        <button
                          className="ghost"
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleOrderStatus(order.id, "cancelled")}
                        >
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
                          onClick={() => handleOrderTracking(order.id, "packing")}
                        >
                          📦 {t("tracking.packingBtn")}
                        </button>
                        <button
                          className="ghost btn-compact"
                          type="button"
                          disabled={isBusy}
                          onClick={() =>
                            handleOrderTracking(
                              order.id,
                              order.mode === "delivery" ? "out_for_delivery" : "ready_for_pickup"
                            )
                          }
                        >
                          {order.mode === "delivery" ? `🛵 ${t("tracking.outForDeliveryBtn")}` : `🛍️ ${t("tracking.readyPickupBtn")}`}
                        </button>
                        <button
                          className="primary btn-compact"
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleOrderStatus(order.id, "fulfilled", { payment_mode: "cash" })}
                        >
                          {t("orders.fulfillCash")}
                        </button>
                        <button
                          className="primary btn-compact"
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleOrderStatus(order.id, "fulfilled", { payment_mode: "upi" })}
                        >
                          {t("orders.fulfillUpi")}
                        </button>
                        <button
                          className="ghost"
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleOrderStatus(order.id, "cancelled")}
                        >
                          {t("common.cancel")}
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

      <hr className="divider" />

      <section>
        <div className="section-header">
          <div>
            <h3>{t("orders.demandHeading")}</h3>
            <span className="small-note">{t("orders.demandSubheading")}</span>
          </div>
          <div className="field" style={{ maxWidth: "180px" }}>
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
                          {t("orders.confirm")}
                        </button>
                        <button
                          className="primary btn-compact"
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleConfirmDemand(req.id, true)}
                        >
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

      <hr className="divider" />

      <section>
        <div className="section-header">
          <div>
            <h3>{t("orders.paymentHeading")}</h3>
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
    </div>
  );
}
