import { useEffect, useState } from "react";
import { api, formatINR } from "../api.js";
import { getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";

function escapeCsv(value) {
  const str = String(value ?? "");
  return /[",\n]/.test(str) ? `"${str.replace(/"/g, '""')}"` : str;
}

export default function ProfitTrendCard({ vendorId, summary, today }) {
  const { lang, t } = useLanguage();
  const [weekly, setWeekly] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    if (!vendorId) return undefined;
    setLoading(true);
    api.getWeeklySummary(vendorId)
      .then((res) => {
        if (active) setWeekly(res);
      })
      .catch(() => {
        if (active) setWeekly(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [vendorId, summary]);

  function handleExportCsv() {
    const rows = [
      ["Section", "Date/Item", "Purchased/Unit", "Sold/Cost", "Revenue (INR)", "Profit (INR)"],
    ];
    if (summary?.items?.length) {
      for (const item of summary.items) {
        rows.push([
          `Today (${today})`,
          getLocalizedName(item, lang),
          `${item.purchased_qty ?? 0} ${item.unit || "kg"}`,
          `${item.sold_qty ?? 0} ${item.unit || "kg"}`,
          Number(item.revenue_total || 0).toFixed(2),
          Number(item.profit || 0).toFixed(2),
        ]);
      }
    }
    if (weekly?.days?.length) {
      for (const d of weekly.days) {
        rows.push([
          "7-Day Trend",
          d.date,
          "-",
          Number(d.cost || 0).toFixed(2),
          Number(d.revenue || 0).toFixed(2),
          Number(d.profit || 0).toFixed(2),
        ]);
      }
    }
    const csvText = rows.map((r) => r.map(escapeCsv).join(",")).join("\r\n");
    const blob = new Blob([csvText], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `veggie-vendor-sales-${today}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }

  const days = weekly?.days || [];
  const maxBar = Math.max(
    1,
    ...days.map((d) => Math.max(Number(d.revenue || 0), Math.abs(Number(d.profit || 0))))
  );

  return (
    <section className="card task-surface" aria-labelledby="weekly-trend-heading">
      <div className="task-surface-head">
        <div>
          <span className="section-kicker">📈 {t("overview.weeklyTrendKicker")}</span>
          <h3 id="weekly-trend-heading">{t("overview.weeklyTrendHeading")}</h3>
          <span className="small-note">{t("overview.weeklyTrendSub")}</span>
        </div>
        <button
          type="button"
          className="ghost btn-compact"
          onClick={handleExportCsv}
          disabled={!summary && !weekly}
        >
          📥 {t("overview.exportCsv")}
        </button>
      </div>

      {loading && !weekly ? (
        <div className="loading-state" role="status">
          <span className="loading-spinner" aria-hidden="true" />
          {t("common.loading")}
        </div>
      ) : days.length === 0 ? (
        <p className="empty-state">{t("overview.emptySummary")}</p>
      ) : (
        <>
          <div className="trend-chart-wrap" aria-label={t("overview.weeklyTrendHeading")}>
            <svg viewBox="0 0 364 148" className="trend-svg-chart" role="img">
              {days.map((day, idx) => {
                const x = idx * 52 + 8;
                const rev = Math.max(0, Number(day.revenue || 0));
                const prof = Number(day.profit || 0);
                const revH = Math.max(2, Math.round((rev / maxBar) * 96));
                const profH = Math.max(2, Math.round((Math.abs(prof) / maxBar) * 96));
                const label = day.date.slice(5);
                return (
                  <g key={day.date} transform={`translate(${x}, 0)`}>
                    <rect
                      x="4"
                      y={114 - revH}
                      width="14"
                      height={revH}
                      rx="4"
                      fill="#9fd3ad"
                    >
                      <title>{`${day.date} ${t("overview.revenue")}: ${formatINR(rev)}`}</title>
                    </rect>
                    <rect
                      x="20"
                      y={114 - profH}
                      width="14"
                      height={profH}
                      rx="4"
                      fill={prof < 0 ? "#c84b3b" : "#1f5a3e"}
                    >
                      <title>{`${day.date} ${t("overview.profit")}: ${formatINR(prof)}`}</title>
                    </rect>
                    <text
                      x="19"
                      y="134"
                      textAnchor="middle"
                      fontSize="9.5"
                      fill="currentColor"
                      opacity="0.72"
                    >
                      {label}
                    </text>
                  </g>
                );
              })}
            </svg>
            <div className="trend-legend">
              <span><i className="trend-swatch swatch-rev" /> {t("overview.revenue")} ({formatINR(weekly.total_revenue)})</span>
              <span><i className="trend-swatch swatch-prof" /> {t("overview.profit")} ({formatINR(weekly.total_profit)})</span>
            </div>
          </div>

          {(weekly.best_items?.length > 0 || weekly.worst_items?.length > 0) && (
            <div className="best-worst-strip">
              {weekly.best_items?.length > 0 && (
                <div className="best-worst-box">
                  <div className="small-note" style={{ fontWeight: 700, marginBottom: "6px" }}>
                    🏆 {t("overview.topEarners")}
                  </div>
                  <div className="order-actions" style={{ flexWrap: "wrap" }}>
                    {weekly.best_items.map((item) => (
                      <span key={`best-${item.product_id}`} className="status-pill confirmed">
                        {getLocalizedName({ name: item.product_name, name_ta: item.product_name_ta, name_hi: item.product_name_hi }, lang)}: {formatINR(item.profit)}
                      </span>
                    ))}
                  </div>
                </div>
              )}
              {weekly.worst_items?.length > 0 && (
                <div className="best-worst-box">
                  <div className="small-note" style={{ fontWeight: 700, marginBottom: "6px" }}>
                    ⚠️ {t("overview.lowestMargin")}
                  </div>
                  <div className="order-actions" style={{ flexWrap: "wrap" }}>
                    {weekly.worst_items.map((item) => (
                      <span key={`worst-${item.product_id}`} className={`status-pill ${item.profit < 0 ? "cancelled" : "pending"}`}>
                        {getLocalizedName({ name: item.product_name, name_ta: item.product_name_ta, name_hi: item.product_name_hi }, lang)}: {formatINR(item.profit)}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}
