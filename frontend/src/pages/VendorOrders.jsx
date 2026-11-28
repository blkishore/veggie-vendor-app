import { useCallback, useEffect, useState } from "react";
import { api, formatINR, todayISO } from "../api.js";
import { getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";

export default function VendorOrders({ vendorId, tomorrow, onOrderChange }) {
  const { lang } = useLanguage();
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
      const suffix = extra.payment_mode ? ` (${extra.payment_mode.toUpperCase()} logged)` : "";
      setNotice(`Order #${orderId} marked as ${status}${suffix}.`);
      await load();
      if (onOrderChange) await onOrderChange();
    } catch (updateError) {
      setError(updateError.message);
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
      setNotice(tokenPaid ? "Pre-order confirmed with token payment." : "Pre-order confirmed.");
      await load();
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
      setNotice("Payment recorded.");
      await load();
    } catch (txnError) {
      setError(txnError.message);
    } finally {
      setSavingTxn(false);
    }
  }

  if (!vendorId) return <p className="empty-state">Choose a vendor to view orders.</p>;

  return (
    <div>
      {error && <div className="status-message error" role="alert">{error}</div>}
      {notice && <div className="status-message success" role="status">{notice}</div>}

      <section>
        <div className="section-header">
          <div>
            <h3>Customer orders</h3>
            <span className="small-note">Accept, fulfill, or cancel pickup and delivery orders.</span>
          </div>
          {!loading && <span className="status-pill confirmed">{orders.length} total</span>}
        </div>
        {loading ? (
          <div className="loading-state" role="status">
            <span className="loading-spinner" aria-hidden="true" />
            Loading your orders…
          </div>
        ) : orders.length === 0 ? (
          <p className="empty-state">No orders yet. New customer orders will appear here.</p>
        ) : (
          <div className="order-list">
            {orders.map((order) => {
              const itemCount = order.items?.length || 0;
              const status = (order.status || "pending").toLowerCase();
              const isBusy = busyId === `order-${order.id}`;
              const itemSummary = (order.items || [])
                .map((it) => `${getLocalizedName(it, lang) || "Item"} × ${it.quantity}`)
                .join(", ");
              return (
                <article key={order.id} className="order-card order-card-stack">
                  <div>
                    <div className="order-title">
                      Order #{order.id}{order.buyer_name ? ` · ${order.buyer_name}` : ""}
                    </div>
                    <div className="order-meta">
                      {itemCount} {itemCount === 1 ? "item" : "items"} · {order.mode} · {formatINR(order.total_amount)}
                    </div>
                    {itemSummary && <div className="order-meta">{itemSummary}</div>}
                  </div>
                  <div className="order-actions">
                    <span className={`status-pill ${status}`}>{status}</span>
                    {status === "pending" && (
                      <>
                        <button
                          className="primary btn-compact"
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleOrderStatus(order.id, "accepted")}
                        >
                          Accept
                        </button>
                        <button
                          className="ghost"
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleOrderStatus(order.id, "cancelled")}
                        >
                          Cancel
                        </button>
                      </>
                    )}
                    {status === "accepted" && (
                      <>
                        <button
                          className="primary btn-compact"
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleOrderStatus(order.id, "fulfilled", { payment_mode: "cash" })}
                        >
                          Fulfill (Cash)
                        </button>
                        <button
                          className="primary btn-compact"
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleOrderStatus(order.id, "fulfilled", { payment_mode: "upi" })}
                        >
                          Fulfill (UPI)
                        </button>
                        <button
                          className="ghost"
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleOrderStatus(order.id, "cancelled")}
                        >
                          Cancel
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
            <h3>Pre-order demand requests</h3>
            <span className="small-note">Buyer lists feeding tomorrow's wholesale procurement plan.</span>
          </div>
          <div className="field" style={{ maxWidth: "180px" }}>
            <label htmlFor="demand-date">Pickup date</label>
            <input
              id="demand-date"
              type="date"
              value={demandDate}
              onChange={(event) => setDemandDate(event.target.value)}
            />
          </div>
        </div>

        {demandRequests.length === 0 ? (
          <p className="empty-state">No pre-orders requested for {demandDate}.</p>
        ) : (
          <div className="order-list">
            {demandRequests.map((req) => {
              const isBusy = busyId === `demand-${req.id}`;
              const status = (req.status || "pending").toLowerCase();
              return (
                <article key={req.id} className="order-card order-card-stack">
                  <div>
                    <div className="order-title">
                      {getLocalizedName(req, lang)} · {req.quantity} ({req.buyer_name || "Customer"})
                    </div>
                    <div className="order-meta">
                      For {req.requested_for_date} · Payment: {req.payment_status === "token_paid" ? "Token paid" : "Unpaid"}
                    </div>
                  </div>
                  <div className="order-actions">
                    <span className={`status-pill ${status}`}>{status}</span>
                    {status === "pending" && (
                      <>
                        <button
                          className="ghost"
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleConfirmDemand(req.id, false)}
                        >
                          Confirm
                        </button>
                        <button
                          className="primary btn-compact"
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleConfirmDemand(req.id, true)}
                        >
                          Confirm + Token paid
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
            <h3>Payment log</h3>
            <span className="small-note">Record UPI or cash payments received at the stall.</span>
          </div>
        </div>
        <form onSubmit={handleRecordTransaction} className="field-row" style={{ alignItems: "flex-end" }}>
          <div className="field">
            <label htmlFor="txn-amount">Amount (₹)</label>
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
            <label htmlFor="txn-mode">Payment mode</label>
            <select
              id="txn-mode"
              value={txnMode}
              onChange={(event) => setTxnMode(event.target.value)}
            >
              <option value="upi">UPI</option>
              <option value="cash">Cash</option>
            </select>
          </div>
          <button className="primary" type="submit" disabled={savingTxn}>
            {savingTxn ? "Recording…" : "Record payment"}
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
