import React from "react";
import ReactDOM from "react-dom/client";
import { Capacitor } from "@capacitor/core";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

// Native Android APK assets are bundled locally; clear any stale WebView service worker caches across APK updates.
if (
  typeof window !== "undefined" &&
  typeof Capacitor?.isNativePlatform === "function" &&
  Capacitor.isNativePlatform()
) {
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.getRegistrations().then((regs) => {
      regs.forEach((reg) => reg.unregister());
    }).catch(() => {});
  }
  if ("caches" in window) {
    caches.keys().then((keys) => {
      keys.forEach((key) => caches.delete(key));
    }).catch(() => {});
  }
} else if (typeof window !== "undefined" && "serviceWorker" in navigator) {
  let refreshing = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (refreshing) return;
    refreshing = true;
    window.location.reload();
  });
}
import { AuthProvider } from "./context/AuthContext.jsx";
import { LanguageProvider } from "./context/LanguageContext.jsx";
import App from "./App.jsx";
import VendorApp from "./pages/VendorApp.jsx";
import VendorPage from "./pages/VendorPage.jsx";
import CustomerApp from "./pages/CustomerApp.jsx";
import CustomerPage from "./pages/CustomerPage.jsx";
import CustomerCartPage from "./pages/CustomerCartPage.jsx";
import CustomerPaymentPage from "./pages/CustomerPaymentPage.jsx";
import CustomerBillPage from "./pages/CustomerBillPage.jsx";
import ProfileRoute from "./pages/ProfileRoute.jsx";
import TrackOrderPage from "./pages/TrackOrderPage.jsx";
import SupportPage from "./pages/SupportPage.jsx";
import "./index.css";

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <LanguageProvider>
      <AuthProvider>
        <BrowserRouter>
        <Routes>
          <Route path="/" element={<App />} />
          <Route path="/vendor/*" element={<VendorApp />}>
            <Route index element={<Navigate to="overview" replace />} />
            <Route path="main" element={<Navigate to="/vendor/overview" replace />} />
            <Route path="dashboard" element={<Navigate to="/vendor/overview" replace />} />
            <Route path="overview" element={<VendorPage activeTab="overview" />} />
            <Route path="orders" element={<VendorPage activeTab="orders" />} />
            <Route path="products" element={<VendorPage activeTab="products" />} />
            <Route path="gallery" element={<VendorPage activeTab="gallery" />} />
            <Route path="settings" element={<VendorPage activeTab="settings" />} />
            <Route path="support" element={<VendorPage activeTab="support" />} />
            <Route path="*" element={<Navigate to="overview" replace />} />
          </Route>
          <Route path="/customer/*" element={<CustomerApp />}>
            <Route index element={<Navigate to="main" replace />} />
            <Route path="main" element={<CustomerPage />} />
            <Route path="cart" element={<CustomerCartPage />} />
            <Route path="payment" element={<CustomerPaymentPage />} />
            <Route path="bill" element={<CustomerBillPage />} />
            <Route path="*" element={<Navigate to="main" replace />} />
          </Route>
          <Route path="/track/:trackingCode" element={<TrackOrderPage />} />
          <Route path="/profile" element={<ProfileRoute />} />
          <Route path="/support" element={<SupportPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
      </AuthProvider>
    </LanguageProvider>
  </React.StrictMode>
);
