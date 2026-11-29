import { useCallback, useEffect, useState } from "react";
import { ApiError, api, formatINR } from "../api.js";
import VendorCatalogChatCard from "../components/VendorCatalogChatCard.jsx";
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
  const { lang, t } = useLanguage();
  const [form, setForm] = useState(emptyForm);
  const [savingStock, setSavingStock] = useState(false);
  const [editingRowId, setEditingRowId] = useState(null);
  const [rowDraft, setRowDraft] = useState({ purchased_qty: "", unit_cost: "", sold_qty: "", unit_price: "" });
  const [savingRowId, setSavingRowId] = useState(null);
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
        setNotice(t("overview.syncedNotice", { count: result.synced, unit: result.synced === 1 ? "entry" : "entries" }));
        await onRefresh();
      }
    } finally {
      setSyncingOffline(false);
    }
  }, [onRefresh, refreshQueueCount, t]);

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
        setNotice(t("overview.copiedNotice", { count: res.copied, date: res.source_date }));
        await onRefresh();
      } else {
        setNotice(
          res.source_date
            ? t("overview.alreadyCopied", { date: res.source_date })
            : t("overview.noPrevStock")
        );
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
      setError(t("overview.qtyRequired"));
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
        setNotice(t("overview.stockSavedOffline"));
        return;
      }
      await api.addStockEntry(payload);
      setForm(emptyForm);
      setNotice(t("overview.stockSaved"));
      await onRefresh();
    } catch (saveError) {
      if (saveError instanceof ApiError && !saveError.status) {
        await enqueueStockEntry(payload);
        await refreshQueueCount();
        setForm(emptyForm);
        setNotice(t("overview.stockFallbackOffline"));
      } else {
        setError(saveError.message);
      }
    } finally {
      setSavingStock(false);
    }
  }

  function startEditSummaryRow(item) {
    setEditingRowId(item.product_id);
    setRowDraft({
      purchased_qty: String(item.purchased_qty ?? 0),
      unit_cost: String(item.unit_cost ?? 0),
      sold_qty: String(item.sold_qty ?? 0),
      unit_price: String(item.unit_price ?? 0),
    });
    setError(null);
    setNotice(null);
  }

  async function saveSummaryRow(item) {
    setSavingRowId(item.product_id);
    setError(null);
    setNotice(null);
    try {
      await api.addStockEntry({
        vendor_id: vendorId,
        product_id: Number(item.product_id),
        stock_date: today,
        purchased_qty: Number(rowDraft.purchased_qty || 0),
        unit_cost: Number(rowDraft.unit_cost || 0),
        sold_qty: Number(rowDraft.sold_qty || 0),
        unit_price: Number(rowDraft.unit_price || 0),
      });
      setEditingRowId(null);
      setNotice(t("overview.rowSaved", { name: getLocalizedName(item, lang) }));
      await onRefresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingRowId(null);
    }
  }

  function handleSelectStockProduct(productIdStr) {
    const existing = summary?.items?.find((it) => Number(it.product_id) === Number(productIdStr));
    if (existing) {
      setForm({
        product_id: productIdStr,
        purchased_qty: String(existing.purchased_qty ?? ""),
        unit_cost: String(existing.unit_cost ?? ""),
        sold_qty: String(existing.sold_qty ?? ""),
        unit_price: String(existing.unit_price ?? ""),
      });
    } else {
      setForm({ ...form, product_id: productIdStr });
    }
  }

  const presetQuestions = [
    t("overview.preset1"),
    t("overview.preset2"),
    t("overview.preset3"),
    t("overview.preset4"),
    t("overview.preset5"),
  ];

  return (
    <div>
      <VendorCatalogChatCard
        compact
        vendorId={vendorId}
        stockDate={today}
        onApplied={onRefresh}
      />

      <section className="card" aria-labelledby="daily-summary-heading">
        <div className="section-header">
          <div>
            <h3 id="daily-summary-heading">{t("overview.heading")}</h3>
            <span className="small-note">
              {lastUpdated
                ? t("overview.lastRefreshed", { time: lastUpdated })
                : t("overview.todaySalesCosts")}
            </span>
          </div>
          <button className="ghost" type="button" onClick={onRefresh} disabled={loading}>
            {t("common.refresh")}
          </button>
        </div>

        {loading && !summary ? (
          <div className="loading-state" role="status">
            <span className="loading-spinner" aria-hidden="true" />
            {t("overview.loadingSummary")}
          </div>
        ) : summary ? (
          <>
            <div className="grid-3">
              <div className="card stat">
                <div className="label">{t("overview.cost")}</div>
                <div className="value">{formatINR(summary.total_cost)}</div>
              </div>
              <div className="card stat">
                <div className="label">{t("overview.revenue")}</div>
                <div className="value">{formatINR(summary.total_revenue)}</div>
              </div>
              <div className={`card stat${summary.total_profit < 0 ? " negative" : " profit"}`}>
                <div className="label">{t("overview.profit")}</div>
                <div className="value">{formatINR(summary.total_profit)}</div>
              </div>
            </div>

            {summary.items?.length > 0 && (
              <div className="table-wrap" style={{ marginTop: "16px" }}>
                <table>
                  <thead>
                    <tr>
                      <th>{t("overview.colProduct")}</th>
                      <th>{t("overview.colBought")}</th>
                      <th>{t("overview.colCost")}</th>
                      <th>{t("overview.colSold")}</th>
                      <th>{t("overview.colRevenue")}</th>
                      <th>{t("overview.colUnsold")}</th>
                      <th>{t("overview.colProfit")}</th>
                      <th>{t("overview.colActions")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {summary.items.map((item) => {
                      const isEditing = editingRowId === item.product_id;
                      const isSavingRow = savingRowId === item.product_id;
                      return (
                        <tr key={item.id || item.product_id}>
                          <td className="product-name">{getLocalizedName(item, lang)}</td>
                          <td>
                            {isEditing ? (
                              <input
                                type="number"
                                min="0"
                                step="0.1"
                                className="table-inline-input"
                                aria-label={t("overview.colBought")}
                                value={rowDraft.purchased_qty}
                                onChange={(e) => setRowDraft({ ...rowDraft, purchased_qty: e.target.value })}
                              />
                            ) : (
                              item.purchased_qty
                            )}
                          </td>
                          <td>
                            {isEditing ? (
                              <input
                                type="number"
                                min="0"
                                step="0.5"
                                className="table-inline-input"
                                aria-label={t("overview.costPerUnit")}
                                value={rowDraft.unit_cost}
                                onChange={(e) => setRowDraft({ ...rowDraft, unit_cost: e.target.value })}
                              />
                            ) : (
                              formatINR(item.cost_total)
                            )}
                          </td>
                          <td>
                            {isEditing ? (
                              <input
                                type="number"
                                min="0"
                                step="0.1"
                                className="table-inline-input"
                                aria-label={t("overview.colSold")}
                                value={rowDraft.sold_qty}
                                onChange={(e) => setRowDraft({ ...rowDraft, sold_qty: e.target.value })}
                              />
                            ) : (
                              item.sold_qty
                            )}
                          </td>
                          <td>
                            {isEditing ? (
                              <input
                                type="number"
                                min="0"
                                step="0.5"
                                className="table-inline-input"
                                aria-label={t("overview.sellingPrice")}
                                value={rowDraft.unit_price}
                                onChange={(e) => setRowDraft({ ...rowDraft, unit_price: e.target.value })}
                              />
                            ) : (
                              formatINR(item.revenue_total)
                            )}
                          </td>
                          <td>{item.unsold_qty}</td>
                          <td>{formatINR(item.profit)}</td>
                          <td>
                            {isEditing ? (
                              <div className="order-actions">
                                <button
                                  type="button"
                                  className="primary chat-speak-btn"
                                  disabled={isSavingRow}
                                  onClick={() => saveSummaryRow(item)}
                                >
                                  {isSavingRow && (
                                    <span className="loading-spinner inline-spinner" aria-hidden="true" />
                                  )}
                                  {isSavingRow ? t("overview.saving") : t("common.save")}
                                </button>
                                <button
                                  type="button"
                                  className="ghost chat-speak-btn"
                                  disabled={isSavingRow}
                                  onClick={() => setEditingRowId(null)}
                                >
                                  {t("common.cancel")}
                                </button>
                              </div>
                            ) : (
                              <button
                                type="button"
                                className="ghost chat-speak-btn"
                                onClick={() => startEditSummaryRow(item)}
                              >
                                {t("common.edit")}
                              </button>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </>
        ) : (
          <p className="empty-state">{t("overview.emptySummary")}</p>
        )}
      </section>

      <section className="card" aria-labelledby="stock-entry-heading">
        <div className="section-title-row">
          <div>
            <h3 id="stock-entry-heading">{t("overview.stockHeading")}</h3>
            <p className="helper-text">{t("overview.stockHelper")}</p>
          </div>
          <button
            className="ghost"
            type="button"
            onClick={handleCopyPrevious}
            disabled={copyingPrev || loading}
          >
            {copyingPrev && <span className="loading-spinner inline-spinner" aria-hidden="true" />}
            {copyingPrev ? t("overview.copying") : t("overview.copyYesterday")}
          </button>
        </div>
        {error && <div className="status-message error" role="alert">{error}</div>}
        {notice && <div className="status-message success" role="status">{notice}</div>}
        {pendingOfflineCount > 0 && (
          <div className="status-message info" style={{ justifyContent: "space-between", alignItems: "center" }}>
            <span>
              {t("overview.queuedCount", {
                count: pendingOfflineCount,
                unit: pendingOfflineCount === 1 ? "entry" : "entries",
              })}
            </span>
            <button className="ghost" type="button" onClick={handleSyncOffline} disabled={syncingOffline}>
              {syncingOffline ? t("overview.syncing") : t("overview.syncNow")}
            </button>
          </div>
        )}
        <form onSubmit={handleSubmitStock} aria-busy={savingStock}>
          <div className="field-row">
            <div className="field">
              <label htmlFor="stock-product">{t("products.productLabel")}</label>
              <select
                id="stock-product"
                value={form.product_id}
                onChange={(event) => handleSelectStockProduct(event.target.value)}
                required
              >
                <option value="" disabled>{t("overview.selectProduct")}</option>
                {products.map((product) => (
                  <option key={product.id} value={product.id}>
                    {getLocalizedName(product, lang)} ({product.unit})
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="stock-purchased">{t("overview.purchasedQty")}</label>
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
              <label htmlFor="stock-cost">{t("overview.costPerUnit")}</label>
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
              <label htmlFor="stock-sold">{t("overview.soldQty")}</label>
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
              <label htmlFor="stock-price">{t("overview.sellingPrice")}</label>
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
            {savingStock && <span className="loading-spinner inline-spinner" aria-hidden="true" />}
            {savingStock ? t("overview.savingEntry") : t("overview.saveStock")}
          </button>
        </form>
      </section>

      <section className="card" aria-labelledby="procurement-heading">
        <div className="section-title-row">
          <div>
            <h3 id="procurement-heading">{t("overview.procurementHeading")}</h3>
            <p className="helper-text">{t("overview.procurementHelper")}</p>
          </div>
        </div>
        {loading && procurement.length === 0 ? (
          <div className="loading-state" role="status">
            <span className="loading-spinner" aria-hidden="true" />
            {t("overview.preparingList")}
          </div>
        ) : procurement.length === 0 ? (
          <p className="empty-state">{t("overview.emptyProcurement")}</p>
        ) : (
          <div className="order-list">
            {procurement.map((row) => (
              <div key={row.product} className="order-card small order-card-stack">
                <div>
                  <div className="order-title">{getLocalizedName(row, lang)}</div>
                  <div className="order-meta">
                    {t("overview.preOrders")} {row.pre_ordered_qty} · {t("overview.walkIns")} {row.predicted_walkin_qty}
                    {row.recommended_min != null && row.recommended_max != null
                      ? ` · ${t("overview.range")} ${row.recommended_min}–${row.recommended_max} ${row.unit}`
                      : ""}
                  </div>
                </div>
                <div className="order-actions">
                  {row.model_type && (
                    <span className="status-pill confirmed">
                      {row.model_type === "ml_ridge" ? t("overview.mlForecast") : t("overview.heuristic")}
                    </span>
                  )}
                  {row.wastage_risk && row.wastage_risk !== "low" && (
                    <span className={`status-pill${row.wastage_risk === "high" ? " cancelled" : ""}`}>
                      {t("overview.spoilageRisk", { risk: row.wastage_risk })}
                    </span>
                  )}
                  <div className="qty-tag">
                    {t("overview.planFor", { qty: row.recommended_purchase_qty, unit: row.unit })}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="card" aria-labelledby="assistant-heading">
        <div className="section-title-row">
          <div>
            <h3 id="assistant-heading">{t("overview.assistantHeading")}</h3>
            <p className="helper-text">{t("overview.assistantHelper")}</p>
          </div>
          <button className="ghost" type="button" onClick={handleRunEval} disabled={loadingEval}>
            {loadingEval ? t("overview.runningEval") : t("overview.runEval")}
          </button>
        </div>

        {anomalies.length > 0 && (
          <div className="status-message error" role="alert" style={{ flexDirection: "column", gap: "4px" }}>
            <strong>{t("overview.detectedAnomalies", { count: anomalies.length })}</strong>
            {anomalies.slice(0, 2).map((a, idx) => (
              <span key={idx}>{a.message}</span>
            ))}
          </div>
        )}

        <div className="button-row" style={{ marginBottom: "12px" }}>
          {presetQuestions.map((preset) => (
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
            aria-label={t("overview.assistantHeading")}
            placeholder={t("overview.askPlaceholder")}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
          />
          <button className="primary" type="submit" disabled={asking || !question.trim()}>
            {asking ? t("overview.streaming") : t("overview.ask")}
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
                  {t("overview.approveCount", { count: assistantReply.interrupt.count })}
                </button>
                <button
                  type="button"
                  className="primary btn-compact"
                  disabled={resumingHitl}
                  onClick={() => handleResumeHitl(true, true)}
                >
                  {t("overview.approveToken")}
                </button>
                <button
                  type="button"
                  className="ghost"
                  disabled={resumingHitl}
                  onClick={() => handleResumeHitl(false, false)}
                >
                  {t("common.cancel")}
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
