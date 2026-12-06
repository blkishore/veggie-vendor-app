import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api, formatINR } from "../api.js";
import InfoHint from "../components/InfoHint.jsx";
import ProfitTrendCard from "../components/ProfitTrendCard.jsx";
import VendorCatalogChatCard from "../components/VendorCatalogChatCard.jsx";
import { formatQuantityUnit, getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";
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
  const [rowEdits, setRowEdits] = useState({});
  const [savingRowId, setSavingRowId] = useState(null);
  const [autoSaveMsg, setAutoSaveMsg] = useState(null);
  const rowTimersRef = useRef({});
  const dirtyRowsRef = useRef({});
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
    if (!form.product_id) {
      setError(t("overview.productRequired"));
      return;
    }
    const purchasedQty = form.purchased_qty === "" ? 0 : Number(form.purchased_qty);
    const soldQty = form.sold_qty === "" ? 0 : Number(form.sold_qty);
    if (!form.purchased_qty && !form.sold_qty) {
      setError(t("overview.qtyRequired"));
      return;
    }
    const unitCost = form.unit_cost === "" ? Number.NaN : Number(form.unit_cost);
    if (purchasedQty > 0 && (!Number.isFinite(unitCost) || unitCost < 0)) {
      setError(t("overview.costRequired"));
      return;
    }
    const sellingPrice = form.unit_price === "" ? Number.NaN : Number(form.unit_price);
    if (!Number.isFinite(sellingPrice) || sellingPrice <= 0) {
      setError(t("overview.sellingPriceRequired"));
      return;
    }
    setSavingStock(true);
    const payload = {
      vendor_id: vendorId,
      product_id: Number(form.product_id),
      stock_date: today,
      ...(form.purchased_qty !== "" && { purchased_qty: purchasedQty }),
      ...(form.unit_cost !== "" && { unit_cost: unitCost }),
      ...(form.sold_qty !== "" && { sold_qty: soldQty }),
      unit_price: sellingPrice,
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

  useEffect(() => {
    if (!summary?.items) return;
    setRowEdits((prev) => {
      const next = { ...prev };
      for (const item of summary.items) {
        const pid = item.product_id;
        if (!dirtyRowsRef.current[pid]) {
          next[pid] = {
            purchased_qty: String(item.purchased_qty ?? 0),
            unit_cost: String(item.unit_cost ?? 0),
            sold_qty: String(item.sold_qty ?? 0),
            unit_price: String(item.unit_price ?? 0),
          };
        }
      }
      return next;
    });
  }, [summary]);

  useEffect(() => {
    const timers = rowTimersRef.current;
    return () => {
      Object.values(timers).forEach((id) => clearTimeout(id));
    };
  }, []);

  async function commitAutoRow(item, draft) {
    const pid = item.product_id;
    if (rowTimersRef.current[pid]) {
      clearTimeout(rowTimersRef.current[pid]);
      delete rowTimersRef.current[pid];
    }
    const sellingPrice = String(draft.unit_price ?? "").trim() === "" ? Number.NaN : Number(draft.unit_price);
    if (!Number.isFinite(sellingPrice) || sellingPrice <= 0) {
      setError(t("overview.sellingPriceRequired"));
      return;
    }
    delete dirtyRowsRef.current[pid];
    setSavingRowId(pid);
    setError(null);
    try {
      await api.addStockEntry({
        vendor_id: vendorId,
        product_id: Number(pid),
        stock_date: today,
        purchased_qty: Number(draft.purchased_qty || 0),
        unit_cost: Number(draft.unit_cost || 0),
        sold_qty: Number(draft.sold_qty || 0),
        unit_price: sellingPrice,
      });
      setAutoSaveMsg(t("overview.autoSavedBadge"));
      await onRefresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingRowId(null);
    }
  }

  function handleAutoRowChange(item, field, value) {
    const pid = item.product_id;
    const base = rowEdits[pid] || {
      purchased_qty: String(item.purchased_qty ?? 0),
      unit_cost: String(item.unit_cost ?? 0),
      sold_qty: String(item.sold_qty ?? 0),
      unit_price: String(item.unit_price ?? 0),
    };
    const nextDraft = { ...base, [field]: value };
    dirtyRowsRef.current[pid] = true;
    setAutoSaveMsg(t("overview.saving"));
    setRowEdits((prev) => ({ ...prev, [pid]: nextDraft }));
    if (rowTimersRef.current[pid]) {
      clearTimeout(rowTimersRef.current[pid]);
    }
    rowTimersRef.current[pid] = setTimeout(() => {
      commitAutoRow(item, nextDraft);
    }, 650);
  }

  function handleAutoRowBlur(item) {
    const pid = item.product_id;
    if (!dirtyRowsRef.current[pid]) return;
    const draft = rowEdits[pid];
    if (draft) {
      commitAutoRow(item, draft);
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
      const prod = products.find((p) => Number(p.id) === Number(productIdStr));
      if (prod) {
        api.getMarketPrice(prod.name, prod.unit || "kg").then((info) => {
          if (info?.price != null) {
            setForm((prev) =>
              String(prev.product_id) === String(productIdStr) && prev.unit_price === ""
                ? { ...prev, unit_price: String(info.price) }
                : prev
            );
          }
        }).catch(() => {});
      }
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

      <section className="card task-surface" aria-labelledby="daily-summary-heading">
        <div className="task-surface-head">
          <div>
            <div className="heading-with-hint" style={{ marginBottom: "6px" }}>
              <span className="section-kicker">{t("overview.todayBadge", { date: today })}</span>
              {autoSaveMsg && <span className="stock-badge">{autoSaveMsg}</span>}
            </div>
            <h3 id="daily-summary-heading" className="heading-with-hint">
              <span>📅 {t("overview.heading")}</span>
              <InfoHint title={t("overview.heading")} text={t("hint.overviewToday")} />
            </h3>
            <span className="small-note">
              {t("overview.todaySalesCosts")}
              {lastUpdated ? ` · ${t("overview.lastRefreshed", { time: lastUpdated })}` : ""}
            </span>
          </div>
          <button className="ghost btn-compact" type="button" onClick={onRefresh} disabled={loading}>
            {loading && <span className="loading-spinner inline-spinner" aria-hidden="true" />}
            🔄 {t("common.refresh")}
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
              <div className="card stat has-accent-cost">
                <div className="label">{t("overview.cost")}</div>
                <div className="value">{formatINR(summary.total_cost)}</div>
              </div>
              <div className="card stat has-accent-revenue">
                <div className="label">{t("overview.revenue")}</div>
                <div className="value">{formatINR(summary.total_revenue)}</div>
              </div>
              <div className={`card stat has-accent-profit${summary.total_profit < 0 ? " negative" : " profit"}`}>
                <div className="label heading-with-hint">
                  <span>{t("overview.profit")}</span>
                  <InfoHint title={t("overview.profit")} text={t("hint.profit")} />
                </div>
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
                      <th>
                        <span className="heading-with-hint">
                          <span>{t("overview.costPerUnit")}</span>
                          <InfoHint title={t("overview.costPerUnit")} text={t("hint.costPerKg")} />
                        </span>
                      </th>
                      <th>{t("overview.colSold")}</th>
                      <th>{t("overview.sellingPrice")}</th>
                      <th>{t("overview.colUnsold")}</th>
                      <th>{t("overview.colRevenue")}</th>
                      <th>{t("overview.colProfit")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {summary.items.map((item) => {
                      const pid = item.product_id;
                      const unit = item.unit || "kg";
                      const stepVal = unit === "kg" ? "0.25" : "1";
                      const draft = rowEdits[pid] || {
                        purchased_qty: String(item.purchased_qty ?? 0),
                        unit_cost: String(item.unit_cost ?? 0),
                        sold_qty: String(item.sold_qty ?? 0),
                        unit_price: String(item.unit_price ?? 0),
                      };
                      const isSavingRow = savingRowId === pid;
                      return (
                        <tr key={item.id || pid}>
                          <td className="product-name">
                            {getLocalizedName(item, lang)}
                            <span className="unit-chip" style={{ marginLeft: "6px" }}>{unit}</span>
                            {isSavingRow && (
                              <span
                                className="loading-spinner inline-spinner"
                                style={{ marginLeft: "6px" }}
                                aria-hidden="true"
                              />
                            )}
                          </td>
                          <td>
                            <div className="inline-unit-cell">
                              <input
                                type="number"
                                min="0"
                                step={stepVal}
                                inputMode="decimal"
                                className="table-inline-input"
                                aria-label={`${getLocalizedName(item, lang)} ${t("overview.colBought")}`}
                                value={draft.purchased_qty}
                                onChange={(e) => handleAutoRowChange(item, "purchased_qty", e.target.value)}
                                onBlur={() => handleAutoRowBlur(item)}
                              />
                              <span className="small-note">{unit}</span>
                            </div>
                          </td>
                          <td>
                            <div className="inline-unit-cell">
                              <input
                                type="number"
                                min="0.01"
                                step="0.5"
                                inputMode="decimal"
                                required
                                className="table-inline-input"
                                aria-label={`${getLocalizedName(item, lang)} ${t("overview.costPerUnit")}`}
                                value={draft.unit_cost}
                                onChange={(e) => handleAutoRowChange(item, "unit_cost", e.target.value)}
                                onBlur={() => handleAutoRowBlur(item)}
                              />
                              <span className="small-note">/{unit}</span>
                            </div>
                            <div className="small-note" style={{ fontSize: "11px" }}>
                              {formatINR(item.cost_total)}
                            </div>
                          </td>
                          <td>
                            <div className="inline-unit-cell">
                              <input
                                type="number"
                                min="0"
                                step={stepVal}
                                inputMode="decimal"
                                className="table-inline-input"
                                aria-label={`${getLocalizedName(item, lang)} ${t("overview.colSold")}`}
                                value={draft.sold_qty}
                                onChange={(e) => handleAutoRowChange(item, "sold_qty", e.target.value)}
                                onBlur={() => handleAutoRowBlur(item)}
                              />
                              <span className="small-note">{unit}</span>
                            </div>
                          </td>
                          <td>
                            <div className="inline-unit-cell">
                              <input
                                type="number"
                                min="0.01"
                                step="0.5"
                                inputMode="decimal"
                                required
                                className="table-inline-input"
                                aria-label={`${getLocalizedName(item, lang)} ${t("overview.sellingPrice")}`}
                                value={draft.unit_price}
                                onChange={(e) => handleAutoRowChange(item, "unit_price", e.target.value)}
                                onBlur={() => handleAutoRowBlur(item)}
                              />
                              <span className="small-note">/{unit}</span>
                            </div>
                          </td>
                          <td>{formatQuantityUnit(item.unsold_qty, unit)}</td>
                          <td>{formatINR(item.revenue_total)}</td>
                          <td>{formatINR(item.profit)}</td>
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

      <ProfitTrendCard vendorId={vendorId} summary={summary} today={today} />

      <section className="card task-surface" aria-labelledby="stock-entry-heading">
        <div className="task-surface-head">
          <div>
            <span className="section-kicker">📦 {t("overview.saveStock")}</span>
            <h3 id="stock-entry-heading" className="heading-with-hint">
              <span>{t("overview.stockHeading")}</span>
              <InfoHint title={t("overview.stockHeading")} text={t("hint.costPerKg")} />
            </h3>
            <p className="helper-text" style={{ marginBottom: 0 }}>{t("overview.stockHelper")}</p>
          </div>
          <div className="order-actions">
            <button
              className="ghost"
              type="button"
              onClick={handleCopyPrevious}
              disabled={copyingPrev || loading}
            >
              {copyingPrev && <span className="loading-spinner inline-spinner" aria-hidden="true" />}
              {copyingPrev ? t("overview.copying") : t("overview.copyYesterday")}
            </button>
            <InfoHint title={t("overview.copyYesterday")} text={t("hint.copyYesterday")} />
          </div>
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
              <label htmlFor="stock-product">
                {t("products.productLabel")}
                <span className="req-star" aria-hidden="true">*</span>
              </label>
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
              <label htmlFor="stock-purchased">
                {t("overview.purchasedQty")}
                <span className="req-star" aria-hidden="true">*</span>
              </label>
              <input
                id="stock-purchased"
                type="number"
                min="0"
                step="0.1"
                inputMode="decimal"
                value={form.purchased_qty}
                onChange={(event) => setForm({ ...form, purchased_qty: event.target.value })}
                placeholder="e.g. 10"
                required={form.sold_qty === ""}
              />
            </div>
            <div className="field">
              <label htmlFor="stock-cost" className="heading-with-hint">
                <span>
                  {t("overview.costPerUnit")}
                  <span className="req-star" aria-hidden="true">*</span>
                </span>
                <InfoHint title={t("overview.costPerUnit")} text={t("hint.costPerKg")} />
              </label>
              <input
                id="stock-cost"
                type="number"
                min="0"
                step="0.01"
                inputMode="decimal"
                value={form.unit_cost}
                onChange={(event) => setForm({ ...form, unit_cost: event.target.value })}
                placeholder="e.g. 24.00"
                required={Number(form.purchased_qty || 0) > 0}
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
              <label htmlFor="stock-price">
                {t("overview.sellingPrice")}
                <span className="req-star" aria-hidden="true">*</span>
              </label>
              <input
                id="stock-price"
                type="number"
                min="0.01"
                step="0.01"
                inputMode="decimal"
                value={form.unit_price}
                onChange={(event) => setForm({ ...form, unit_price: event.target.value })}
                placeholder="e.g. 32.00"
                required
              />
            </div>
          </div>
          <button className="primary" type="submit" disabled={savingStock || loading || products.length === 0}>
            {savingStock && <span className="loading-spinner inline-spinner" aria-hidden="true" />}
            {savingStock ? t("overview.savingEntry") : t("overview.saveStock")}
          </button>
        </form>
      </section>

      <section className="card task-surface" aria-labelledby="procurement-heading">
        <div className="task-surface-head">
          <div>
            <span className="section-kicker">🌅 {t("overview.preOrders")}</span>
            <h3 id="procurement-heading" className="heading-with-hint">
              <span>{t("overview.procurementHeading")}</span>
              <InfoHint title={t("overview.procurementHeading")} text={t("hint.procurement")} />
            </h3>
            <p className="helper-text" style={{ marginBottom: 0 }}>{t("overview.procurementHelper")}</p>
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
            <h3 id="assistant-heading" className="heading-with-hint">
              <span>{t("overview.assistantHeading")}</span>
              <InfoHint title={t("overview.assistantHeading")} text={t("hint.copilot")} />
            </h3>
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
