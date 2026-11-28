import { useCallback, useEffect, useState } from "react";
import { ApiError, api, formatINR } from "../api.js";
import { getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";
import {
  enqueueStockEntry,
  flushStockQueue,
  listQueuedStockEntries,
} from "../utils/offlineQueue.js";

const emptyForm = {
  product_id: "",
  purchased_qty: "",
  unit_cost: "",
  sold_qty: "",
  unit_price: "",
};

export default function VendorOverview({
  vendorId,
  today,
  products,
  summary,
  procurement,
  loading,
  lastUpdated,
  onRefresh,
}) {
  const { lang } = useLanguage();
  const [form, setForm] = useState(emptyForm);
  const [savingStock, setSavingStock] = useState(false);
  const [copyingPrev, setCopyingPrev] = useState(false);
  const [pendingOfflineCount, setPendingOfflineCount] = useState(0);
  const [syncingOffline, setSyncingOffline] = useState(false);
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [streamTraces, setStreamTraces] = useState([]);
  const [assistantReply, setAssistantReply] = useState(null);
  const [anomalies, setAnomalies] = useState([]);
  const [backtest, setBacktest] = useState(null);
  const [evalReport, setEvalReport] = useState(null);
  const [loadingEval, setLoadingEval] = useState(false);
  const [resumingHitl, setResumingHitl] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const refreshQueueCount = useCallback(async () => {
    try {
      const queued = await listQueuedStockEntries();
      setPendingOfflineCount(queued.length);
    } catch {
      // Ignore storage inspection issues
    }
  }, []);

  const handleSyncOffline = useCallback(async () => {
    setSyncingOffline(true);
    try {
      const result = await flushStockQueue((payload) => api.addStockEntry(payload));
      await refreshQueueCount();
      if (result.synced > 0) {
        setNotice(`Synced ${result.synced} offline stock ${result.synced === 1 ? "entry" : "entries"}.`);
        await onRefresh();
      }
    } finally {
      setSyncingOffline(false);
    }
  }, [onRefresh, refreshQueueCount]);

  useEffect(() => {
    refreshQueueCount();
    if (vendorId) {
      api.getAnomalies(vendorId).then((res) => {
        setAnomalies(res.anomalies || []);
        setBacktest(res.backtest || null);
      }).catch(() => {});
    }
    function onOnline() {
      handleSyncOffline();
    }
    window.addEventListener("online", onOnline);
    return () => window.removeEventListener("online", onOnline);
  }, [vendorId, refreshQueueCount, handleSyncOffline]);

  async function handleAskAssistant(promptText) {
    const q = (promptText ?? question).trim();
    if (!q) return;
    setError(null);
    setAsking(true);
    setStreamTraces([]);
    try {
      let finalPayload = null;
      await api.streamAssistant(vendorId, q, (eventName, data) => {
        if (eventName === "trace") {
          setStreamTraces((prev) => [...prev, data]);
        } else if (eventName === "answer" || eventName === "interrupt") {
          finalPayload = data;
        }
      });
      if (finalPayload) {
        setAssistantReply({ question: q, ...finalPayload });
      }
      if (!promptText) setQuestion("");
    } catch (askError) {
      setError(askError.message);
    } finally {
      setAsking(false);
    }
  }

  async function handleResumeHitl(approved, tokenPaid = false) {
    if (!assistantReply?.thread_id) return;
    setResumingHitl(true);
    setError(null);
    try {
      const res = await api.resumeAssistant(vendorId, assistantReply.thread_id, approved, tokenPaid);
      setAssistantReply({ question: assistantReply.question, ...res });
      if (approved) await onRefresh();
    } catch (resumeError) {
      setError(resumeError.message);
    } finally {
      setResumingHitl(false);
    }
  }

  async function handleRunEval() {
    setLoadingEval(true);
    setError(null);
    try {
      setEvalReport(await api.getEvaluation(vendorId));
    } catch (evalError) {
      setError(evalError.message);
    } finally {
      setLoadingEval(false);
    }
  }

  async function handleCopyPrevious() {
    setError(null);
    setNotice(null);
    setCopyingPrev(true);
    try {
      const res = await api.copyPreviousStock(vendorId, { target_date: today });
      if (res.copied > 0) {
        setNotice(`Copied ${res.copied} item(s) from ${res.source_date} into today's list.`);
        await onRefresh();
      } else {
        setNotice(res.source_date ? `Today already has all items from ${res.source_date}.` : "No previous day's stock found to copy.");
      }
    } catch (copyError) {
      setError(copyError.message);
    } finally {
      setCopyingPrev(false);
    }
  }

  async function handleSubmitStock(event) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!form.purchased_qty && !form.sold_qty) {
      setError("Enter a purchased quantity or a sold quantity before saving.");
      return;
    }
    setSavingStock(true);
    const payload = {
      vendor_id: vendorId,
      product_id: Number(form.product_id),
      stock_date: today,
      ...(form.purchased_qty !== "" && { purchased_qty: Number(form.purchased_qty) }),
      ...(form.unit_cost !== "" && { unit_cost: Number(form.unit_cost) }),
      ...(form.sold_qty !== "" && { sold_qty: Number(form.sold_qty) }),
      ...(form.unit_price !== "" && { unit_price: Number(form.unit_price) }),
    };
    try {
      if (typeof navigator !== "undefined" && navigator.onLine === false) {
        await enqueueStockEntry(payload);
        await refreshQueueCount();
        setForm(emptyForm);
        setNotice("You're offline — stock entry queued and will sync automatically when connected.");
        return;
      }
      await api.addStockEntry(payload);
      setForm(emptyForm);
      setNotice("Today's stock entry has been saved.");
      await onRefresh();
    } catch (saveError) {
      if (saveError instanceof ApiError && !saveError.status) {
        await enqueueStockEntry(payload);
        await refreshQueueCount();
        setForm(emptyForm);
        setNotice("Connection unavailable — stock entry saved offline and will sync when back online.");
      } else {
        setError(saveError.message);
      }
    } finally {
      setSavingStock(false);
    }
  }

  return (
    <div>
      <section className="card" aria-labelledby="daily-summary-heading">
        <div className="section-header">
          <div>
            <h3 id="daily-summary-heading">Business overview</h3>
            <span className="small-note">
              {lastUpdated ? `Last refreshed at ${lastUpdated}` : "Today's sales and costs"}
            </span>
          </div>
          <button className="ghost" type="button" onClick={onRefresh} disabled={loading}>
            Refresh
          </button>
        </div>

        {loading && !summary ? (
          <div className="loading-state" role="status">
            <span className="loading-spinner" aria-hidden="true" />
            Loading your business summary…
          </div>
        ) : summary ? (
          <>
            <div className="grid-3">
              <div className="card stat">
                <div className="label">Cost</div>
                <div className="value">{formatINR(summary.total_cost)}</div>
              </div>
              <div className="card stat">
                <div className="label">Revenue</div>
                <div className="value">{formatINR(summary.total_revenue)}</div>
              </div>
              <div className={`card stat${summary.total_profit < 0 ? " negative" : " profit"}`}>
                <div className="label">Profit</div>
                <div className="value">{formatINR(summary.total_profit)}</div>
              </div>
            </div>

            {summary.items?.length > 0 && (
              <div className="table-wrap" style={{ marginTop: "16px" }}>
                <table>
                  <thead>
                    <tr>
                      <th>Product</th>
                      <th>Bought</th>
                      <th>Sold</th>
                      <th>Unsold</th>
                      <th>Cost</th>
                      <th>Revenue</th>
                      <th>Profit</th>
                    </tr>
                  </thead>
                  <tbody>
                    {summary.items.map((item) => (
                      <tr key={item.id}>
                        <td className="product-name">{getLocalizedName(item, lang)}</td>
                        <td>{item.purchased_qty}</td>
                        <td>{item.sold_qty}</td>
                        <td>{item.unsold_qty}</td>
                        <td>{formatINR(item.cost_total)}</td>
                        <td>{formatINR(item.revenue_total)}</td>
                        <td>{formatINR(item.profit)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        ) : (
          <p className="empty-state">Daily figures will appear here once your business data is available.</p>
        )}
      </section>

      <section className="card" aria-labelledby="stock-entry-heading">
        <div className="section-title-row">
          <div>
            <h3 id="stock-entry-heading">Record today's stock</h3>
            <p className="helper-text">Add a purchase, a sale, or both. Saving updates today's entry for that product.</p>
          </div>
          <button
            className="ghost"
            type="button"
            onClick={handleCopyPrevious}
            disabled={copyingPrev || loading}
          >
            {copyingPrev ? "Copying…" : "Copy yesterday's items"}
          </button>
        </div>
        {error && <div className="status-message error" role="alert">{error}</div>}
        {notice && <div className="status-message success" role="status">{notice}</div>}
        {pendingOfflineCount > 0 && (
          <div className="status-message info" style={{ justifyContent: "space-between", alignItems: "center" }}>
            <span>{pendingOfflineCount} stock {pendingOfflineCount === 1 ? "entry" : "entries"} waiting to sync.</span>
            <button className="ghost" type="button" onClick={handleSyncOffline} disabled={syncingOffline}>
              {syncingOffline ? "Syncing…" : "Sync now"}
            </button>
          </div>
        )}
        <form onSubmit={handleSubmitStock} aria-busy={savingStock}>
          <div className="field-row">
            <div className="field">
              <label htmlFor="stock-product">Product</label>
              <select
                id="stock-product"
                value={form.product_id}
                onChange={(event) => setForm({ ...form, product_id: event.target.value })}
                required
              >
                <option value="" disabled>Select a product</option>
                {products.map((product) => (
                  <option key={product.id} value={product.id}>
                    {getLocalizedName(product, lang)} ({product.unit})
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="stock-purchased">Purchased quantity</label>
              <input
                id="stock-purchased"
                type="number"
                min="0"
                step="0.1"
                inputMode="decimal"
                value={form.purchased_qty}
                onChange={(event) => setForm({ ...form, purchased_qty: event.target.value })}
                placeholder="e.g. 10"
              />
            </div>
            <div className="field">
              <label htmlFor="stock-cost">Cost per unit (₹)</label>
              <input
                id="stock-cost"
                type="number"
                min="0"
                step="0.01"
                inputMode="decimal"
                value={form.unit_cost}
                onChange={(event) => setForm({ ...form, unit_cost: event.target.value })}
                placeholder="e.g. 24.00"
              />
            </div>
          </div>
          <div className="field-row">
            <div className="field">
              <label htmlFor="stock-sold">Sold quantity</label>
              <input
                id="stock-sold"
                type="number"
                min="0"
                step="0.1"
                inputMode="decimal"
                value={form.sold_qty}
                onChange={(event) => setForm({ ...form, sold_qty: event.target.value })}
                placeholder="e.g. 7"
              />
            </div>
            <div className="field">
              <label htmlFor="stock-price">Selling price per unit (₹)</label>
              <input
                id="stock-price"
                type="number"
                min="0"
                step="0.01"
                inputMode="decimal"
                value={form.unit_price}
                onChange={(event) => setForm({ ...form, unit_price: event.target.value })}
                placeholder="e.g. 32.00"
              />
            </div>
          </div>
          <button className="primary" type="submit" disabled={savingStock || loading || products.length === 0}>
            {savingStock ? "Saving entry…" : "Save stock entry"}
          </button>
        </form>
      </section>

      <section className="card" aria-labelledby="procurement-heading">
        <div className="section-title-row">
          <div>
            <h3 id="procurement-heading">Suggested purchases for tomorrow</h3>
            <p className="helper-text">A guide combining customer pre-orders with estimated walk-in demand.</p>
          </div>
        </div>
        {loading && procurement.length === 0 ? (
          <div className="loading-state" role="status">
            <span className="loading-spinner" aria-hidden="true" />
            Preparing your list…
          </div>
        ) : procurement.length === 0 ? (
          <p className="empty-state">No purchase suggestions yet. Add today's sales or collect customer pre-orders.</p>
        ) : (
          <div className="order-list">
            {procurement.map((row) => (
              <div key={row.product} className="order-card small order-card-stack">
                <div>
                  <div className="order-title">{getLocalizedName(row, lang)}</div>
                  <div className="order-meta">
                    Pre-orders {row.pre_ordered_qty} · Estimated walk-ins {row.predicted_walkin_qty}
                    {row.recommended_min != null && row.recommended_max != null
                      ? ` · Range ${row.recommended_min}–${row.recommended_max} ${row.unit}`
                      : ""}
                  </div>
                </div>
                <div className="order-actions">
                  {row.model_type && (
                    <span className="status-pill confirmed">
                      {row.model_type === "ml_ridge" ? "ML forecast" : "Heuristic"}
                    </span>
                  )}
                  {row.wastage_risk && row.wastage_risk !== "low" && (
                    <span className={`status-pill${row.wastage_risk === "high" ? " cancelled" : ""}`}>
                      {row.wastage_risk} spoilage risk
                    </span>
                  )}
                  <div className="qty-tag">Plan for {row.recommended_purchase_qty} {row.unit}</div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="card" aria-labelledby="assistant-heading">
        <div className="section-title-row">
          <div>
            <h3 id="assistant-heading">LangGraph Market Copilot (SSE + RAG + Text-to-SQL)</h3>
            <p className="helper-text">
              Ask about profits, anomalies, storage tips (Hybrid RAG), analytics queries, or bulk-confirm tomorrow's pre-orders.
            </p>
          </div>
          <button className="ghost" type="button" onClick={handleRunEval} disabled={loadingEval}>
            {loadingEval ? "Running eval…" : "Run AI Eval Suite"}
          </button>
        </div>

        {anomalies.length > 0 && (
          <div className="status-message error" role="alert" style={{ flexDirection: "column", gap: "4px" }}>
            <strong>Detected Anomalies ({anomalies.length})</strong>
            {anomalies.slice(0, 2).map((a, idx) => (
              <span key={idx}>{a.message}</span>
            ))}
          </div>
        )}

        <div className="button-row" style={{ marginBottom: "12px" }}>
          {[
            "How did today go?",
            "What had the most wastage this week?",
            "Show profit by product",
            "What should I buy tomorrow?",
            "Confirm pending preorders",
          ].map((preset) => (
            <button
              key={preset}
              type="button"
              className="ghost"
              disabled={asking}
              onClick={() => handleAskAssistant(preset)}
            >
              {preset}
            </button>
          ))}
        </div>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            handleAskAssistant();
          }}
          className="gallery-form"
        >
          <input
            aria-label="Ask market assistant"
            placeholder="Ask a question about sales, anomalies, storage tips, or analytics…"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
          />
          <button className="primary" type="submit" disabled={asking || !question.trim()}>
            {asking ? "Streaming…" : "Ask"}
          </button>
        </form>

        {streamTraces.length > 0 && (
          <div className="button-row" style={{ marginBottom: "12px" }}>
            {streamTraces.map((sp, i) => (
              <span key={i} className="status-pill confirmed">
                {sp.node} ({sp.latency_ms}ms)
              </span>
            ))}
          </div>
        )}

        {assistantReply && (
          <div className="status-message info" role="status" style={{ flexDirection: "column", gap: "8px" }}>
            <strong>{assistantReply.question}</strong>
            <span>{assistantReply.answer}</span>

            {assistantReply.status === "interrupted" && assistantReply.interrupt && (
              <div className="button-row" style={{ marginTop: "6px" }}>
                <button
                  type="button"
                  className="primary btn-compact"
                  disabled={resumingHitl}
                  onClick={() => handleResumeHitl(true, false)}
                >
                  Approve ({assistantReply.interrupt.count} pre-orders)
                </button>
                <button
                  type="button"
                  className="primary btn-compact"
                  disabled={resumingHitl}
                  onClick={() => handleResumeHitl(true, true)}
                >
                  Approve + Token Paid
                </button>
                <button
                  type="button"
                  className="ghost"
                  disabled={resumingHitl}
                  onClick={() => handleResumeHitl(false, false)}
                >
                  Cancel
                </button>
              </div>
            )}

            {assistantReply.sql_result?.ok && assistantReply.sql_result.rows?.length > 0 && (
              <div className="table-wrap" style={{ width: "100%", marginTop: "6px" }}>
                <table>
                  <thead>
                    <tr>
                      {assistantReply.sql_result.columns.map((col) => (
                        <th key={col}>{col}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {assistantReply.sql_result.rows.map((row, rIdx) => (
                      <tr key={rIdx}>
                        {assistantReply.sql_result.columns.map((col) => (
                          <td key={col}>{String(row[col] ?? "")}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {assistantReply.rag_citations?.length > 0 && (
              <div className="small-note">
                <strong>RAG Citations:</strong>{" "}
                {assistantReply.rag_citations.map((c) => `${c.title} (RRF ${c.rrf_score})`).join(" · ")}
              </div>
            )}

            <span className="small-note">
              Tools: {(assistantReply.tools_used || []).join(", ")} · Engine: {assistantReply.engine}
            </span>
          </div>
        )}

        {(evalReport || backtest?.samples > 0) && (
          <div className="card" style={{ marginTop: "14px", marginBottom: 0 }}>
            <h4>AI Observability & Evaluation Metrics</h4>
            <div className="grid-3">
              {evalReport && (
                <>
                  <div className="stat-tag">
                    <span className="label">NLP F1 / Slot Acc</span>
                    {evalReport.nlp_matching.f1} / {evalReport.nlp_matching.quantity_slot_accuracy}
                  </div>
                  <div className="stat-tag">
                    <span className="label">Hybrid RAG Hit@3 / MRR</span>
                    {evalReport.hybrid_rag.hit_at_3} / {evalReport.hybrid_rag.mrr}
                  </div>
                  <div className="stat-tag">
                    <span className="label">SQL Safety & PII Mask</span>
                    {evalReport.text_to_sql.accuracy_and_safety_rate} / {evalReport.pii_masking.redaction_rate}
                  </div>
                </>
              )}
              {backtest?.samples > 0 && (
                <div className="stat-tag">
                  <span className="label">Forecast Backtest (MAE / RMSE)</span>
                  {backtest.mae} / {backtest.rmse}
                </div>
              )}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
