import { useCallback, useEffect, useState } from "react";
import { useNavigate, useOutletContext } from "react-router-dom";
import { api, todayISO } from "../api.js";
import DashboardLayout from "../components/DashboardLayout.jsx";
import { useLanguage } from "../context/LanguageContext.jsx";
import VendorOverview from "./VendorOverview.jsx";
import VendorOrders from "./VendorOrders.jsx";
import VendorProducts from "./VendorProducts.jsx";
import VendorGalleryPage from "./VendorGalleryPage.jsx";
import VendorSettings from "./VendorSettings.jsx";
import SupportFeedbackPanel from "../components/SupportFeedbackPanel.jsx";
import VendorVoiceFab from "../components/VendorVoiceFab.jsx";

export default function VendorDashboard({
  vendorId,
  vendorName,
  user,
  profile,
  activeTab = "overview",
}) {
  const outlet = useOutletContext() || {};
  const auth = outlet.auth || { user, profile };
  const navigate = useNavigate();
  const { t } = useLanguage();
  const [products, setProducts] = useState([]);
  const [summary, setSummary] = useState(null);
  const [procurement, setProcurement] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [lastUpdated, setLastUpdated] = useState(null);

  const today = todayISO();
  const tomorrow = todayISO(1);

  const loadAll = useCallback(async () => {
    try {
      const [productList, summaryData, procurementData] = await Promise.all([
        api.getProducts(),
        api.getSummary(vendorId, today),
        api.getProcurementList(vendorId, tomorrow),
      ]);
      setProducts(productList);
      setSummary(summaryData);
      setProcurement(procurementData.procurement_list || []);
      setLastUpdated(new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }));
      setError(null);
    } catch (loadError) {
      setError(loadError.message);
    } finally {
      setLoading(false);
    }
  }, [vendorId, today, tomorrow]);

  useEffect(() => {
    if (!vendorId) {
      setLoading(false);
      return undefined;
    }
    loadAll();
    const intervalId = setInterval(() => {
      if (document.visibilityState === "visible") loadAll();
    }, 60000);
    return () => clearInterval(intervalId);
  }, [vendorId, loadAll]);

  return (
    <DashboardLayout
      title={vendorName || t("dashboard.defaultTitle")}
      user={auth?.user}
      profile={auth?.profile}
      activeTab={activeTab}
      onNavigate={(tab) => {
        setError(null);
        navigate(`/vendor/${tab}`);
      }}
    >
      <section className="page-hero-band" aria-label={vendorName || t("dashboard.defaultTitle")}>
        <div className="section-header" style={{ marginBottom: "12px" }}>
          <div>
            <span className="section-kicker">🌿 {vendorName || t("dashboard.defaultTitle")}</span>
            <h3 style={{ margin: "2px 0 4px" }}>{t("dashboard.subtitle")}</h3>
          </div>
          {lastUpdated && (
            <span className="stock-badge">
              🕒 {t("overview.lastRefreshed", { time: lastUpdated })}
            </span>
          )}
        </div>
        <div className="mode-tabs" role="tablist" aria-label={t("dashboard.defaultTitle")} style={{ marginBottom: 0 }}>
          {[
            ["overview", "📊", t("nav.overview")],
            ["orders", "🛎️", t("nav.orders")],
            ["products", "🥕", t("nav.products")],
            ["gallery", "🖼️", t("nav.gallery")],
            ["settings", "⚙️", t("nav.settings")],
          ].map(([tabId, icon, label]) => (
            <button
              key={tabId}
              type="button"
              role="tab"
              aria-selected={activeTab === tabId}
              className={`mode-tab${activeTab === tabId ? " active" : ""}`}
              onClick={() => {
                setError(null);
                navigate(`/vendor/${tabId}`);
              }}
            >
              {icon} {label}
            </button>
          ))}
        </div>
      </section>

      {error && <div className="status-message error" role="alert">{error}</div>}

      {activeTab === "overview" && (
        <VendorOverview
          vendorId={vendorId}
          today={today}
          products={products}
          summary={summary}
          procurement={procurement}
          loading={loading}
          lastUpdated={lastUpdated}
          onRefresh={loadAll}
        />
      )}
      {activeTab === "orders" && (
        <VendorOrders vendorId={vendorId} tomorrow={tomorrow} onOrderChange={loadAll} />
      )}
      {activeTab === "products" && (
        <VendorProducts vendorId={vendorId} onCatalogUpdated={loadAll} />
      )}
      {activeTab === "gallery" && (
        <section className="card">
          <VendorGalleryPage vendorId={vendorId} />
        </section>
      )}
      {activeTab === "settings" && (
        <section className="card">
          <VendorSettings vendorId={vendorId} profile={auth?.profile || profile} />
        </section>
      )}
      {activeTab === "support" && (
        <SupportFeedbackPanel pageContext="vendor-dashboard" />
      )}
      <VendorVoiceFab vendorId={vendorId} onStockUpdated={loadAll} />
    </DashboardLayout>
  );
}
