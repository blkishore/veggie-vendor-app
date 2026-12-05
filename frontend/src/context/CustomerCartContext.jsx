import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { api } from "../api.js";
import { mergeAndSortVendors } from "../utils/vendorList.js";

const CustomerCartContext = createContext(null);
const CART_STORAGE_PREFIX = "veggie_customer_cart_v2";

function storageKeyForBuyer(buyerId) {
  return `${CART_STORAGE_PREFIX}_${buyerId || "guest"}`;
}

function readStoredState(buyerId) {
  try {
    if (typeof sessionStorage === "undefined") return {};
    const raw = sessionStorage.getItem(storageKeyForBuyer(buyerId));
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

export function CustomerCartProvider({ buyerId, preferredVendorId, defaultCustomerName, defaultCustomerPhone, children }) {
  const location = useLocation();
  const initial = useMemo(() => readStoredState(buyerId), [buyerId]);
  const [vendors, setVendors] = useState([]);
  const [loadingVendors, setLoadingVendors] = useState(true);
  const [refreshingVendors, setRefreshingVendors] = useState(false);
  const [vendorError, setVendorError] = useState(null);
  const lastVendorFetchRef = useRef(0);
  const [currentVendorId, setCurrentVendorId] = useState(
    String(initial.vendorId || preferredVendorId || "")
  );
  const [products, setProducts] = useState([]);
  const [allCatalogProducts, setAllCatalogProducts] = useState([]);
  const [loadingCatalog, setLoadingCatalog] = useState(
    Boolean(initial.vendorId || preferredVendorId)
  );
  const [catalogError, setCatalogError] = useState(null);
  const [quantities, setQuantities] = useState(initial.quantities || {});
  const [checkoutDetails, setCheckoutDetails] = useState({
    orderMode: initial.checkoutDetails?.orderMode || "pickup",
    customerName: initial.checkoutDetails?.customerName || defaultCustomerName || "",
    contactPhone: initial.checkoutDetails?.contactPhone || defaultCustomerPhone || "",
    deliveryAddress: initial.checkoutDetails?.deliveryAddress || "",
    pickupSlot: initial.checkoutDetails?.pickupSlot || "Within 30 mins",
    orderNote: initial.checkoutDetails?.orderNote || "",
    paymentMode: initial.checkoutDetails?.paymentMode || "upi",
    upiRef: "",
  });
  const [latestBill, setLatestBill] = useState(initial.latestBill || null);

  useEffect(() => {
    const scoped = readStoredState(buyerId);
    setCurrentVendorId(String(scoped.vendorId || preferredVendorId || ""));
    setQuantities(scoped.quantities || {});
    setLatestBill(scoped.latestBill || null);
    setCheckoutDetails({
      orderMode: scoped.checkoutDetails?.orderMode || "pickup",
      customerName: scoped.checkoutDetails?.customerName || defaultCustomerName || "",
      contactPhone: scoped.checkoutDetails?.contactPhone || defaultCustomerPhone || "",
      deliveryAddress: scoped.checkoutDetails?.deliveryAddress || "",
      pickupSlot: scoped.checkoutDetails?.pickupSlot || "Within 30 mins",
      orderNote: scoped.checkoutDetails?.orderNote || "",
      paymentMode: scoped.checkoutDetails?.paymentMode || "upi",
      upiRef: "",
    });
  }, [buyerId, preferredVendorId, defaultCustomerName, defaultCustomerPhone]);

  useEffect(() => {
    try {
      if (typeof sessionStorage === "undefined") return;
      sessionStorage.setItem(
        storageKeyForBuyer(buyerId),
        JSON.stringify({
          vendorId: currentVendorId,
          quantities,
          checkoutDetails: { ...checkoutDetails, upiRef: "" },
          latestBill,
        })
      );
    } catch {
      // Ignore storage quota issues
    }
  }, [buyerId, currentVendorId, quantities, checkoutDetails, latestBill]);

  const loadVendors = useCallback(async ({ force = false } = {}) => {
    const now = Date.now();
    if (!force && lastVendorFetchRef.current && now - lastVendorFetchRef.current < 1500) {
      return;
    }
    lastVendorFetchRef.current = now;
    setRefreshingVendors(true);
    try {
      const coordsPromise =
        typeof navigator !== "undefined" && navigator.geolocation
          ? new Promise((resolve, reject) =>
              navigator.geolocation.getCurrentPosition(
                (pos) => resolve({ lat: pos.coords.latitude, lng: pos.coords.longitude }),
                reject,
                { timeout: 2500, maximumAge: 60000 }
              )
            ).catch(() => null)
          : Promise.resolve(null);

      const [allVendors, coords] = await Promise.all([
        api.listVendors(),
        coordsPromise,
      ]);

      let nearby = [];
      if (coords) {
        nearby = await api.listNearbyVendors(coords.lat, coords.lng, 50).catch(() => []);
      }

      const vendorList = mergeAndSortVendors(allVendors, nearby);
      setVendors(vendorList);
      setVendorError(null);
      setCurrentVendorId((prev) => {
        const matched = vendorList.find(
          (v) => String(v.id) === String(prev || preferredVendorId)
        );
        return String(matched?.id || vendorList[0]?.id || "");
      });
    } catch (err) {
      setVendorError(err?.message || "Failed to load vendors");
    } finally {
      setLoadingVendors(false);
      setRefreshingVendors(false);
    }
  }, [preferredVendorId]);

  const refreshVendors = useCallback(() => loadVendors({ force: true }), [loadVendors]);

  const refreshCatalog = useCallback(async () => {
    if (!currentVendorId) {
      setProducts([]);
      setAllCatalogProducts([]);
      setCatalogError(null);
      setLoadingCatalog(false);
      return;
    }
    setLoadingCatalog(true);
    setCatalogError(null);
    try {
      const [catalog, allProducts] = await Promise.all([
        api.getVendorCatalog(currentVendorId),
        api.getProducts(),
      ]);
      setAllCatalogProducts(allProducts);
      const byId = new Map(allProducts.map((p) => [p.id, p]));
      setProducts(
        catalog
          .filter((item) => item.available)
          .map((item) => {
            const master = byId.get(item.product_id);
            return {
              ...item,
              unit: item.unit || master?.unit || "kg",
              category: item.category || master?.category || "vegetable",
            };
          })
      );
    } catch (error) {
      setProducts([]);
      setAllCatalogProducts([]);
      setCatalogError(error?.message || "Failed to load this vendor's catalog.");
    } finally {
      setLoadingCatalog(false);
    }
  }, [currentVendorId]);

  useEffect(() => {
    loadVendors({ force: true });
  }, [loadVendors, location.pathname]);

  useEffect(() => {
    refreshCatalog();
  }, [refreshCatalog]);

  useEffect(() => {
    if (typeof window === "undefined") return undefined;
    const handleForegroundRefresh = () => {
      if (typeof document === "undefined" || document.visibilityState === "visible") {
        loadVendors();
        refreshCatalog();
      }
    };
    window.addEventListener("focus", handleForegroundRefresh);
    document?.addEventListener("visibilitychange", handleForegroundRefresh);
    return () => {
      window.removeEventListener("focus", handleForegroundRefresh);
      document?.removeEventListener("visibilitychange", handleForegroundRefresh);
    };
  }, [loadVendors, refreshCatalog]);

  const chooseVendor = useCallback((nextVendorId) => {
    setCurrentVendorId(String(nextVendorId || ""));
    setQuantities({});
    setLatestBill(null);
  }, []);

  const adjustQuantity = useCallback((productId, delta, step = 1, maxStock = null) => {
    setQuantities((previous) => {
      const current = Number(previous[productId] || 0);
      let next = Math.max(0, Math.round((current + delta * step) * 100) / 100);
      if (maxStock && maxStock > 0) {
        next = Math.min(next, maxStock);
      }
      if (next <= 0) {
        const copy = { ...previous };
        delete copy[productId];
        return copy;
      }
      return { ...previous, [productId]: next };
    });
  }, []);

  const setPresetQuantity = useCallback((productId, targetQty, maxStock = null) => {
    setQuantities((previous) => {
      const current = Number(previous[productId] || 0);
      let next = Math.abs(current - targetQty) < 0.001 ? 0 : targetQty;
      if (maxStock && maxStock > 0) {
        next = Math.min(next, maxStock);
      }
      if (next <= 0) {
        const copy = { ...previous };
        delete copy[productId];
        return copy;
      }
      return { ...previous, [productId]: next };
    });
  }, []);

  const removeFromCart = useCallback((productId) => {
    setQuantities((previous) => {
      const copy = { ...previous };
      delete copy[productId];
      return copy;
    });
  }, []);

  const clearCart = useCallback(() => {
    setQuantities({});
  }, []);

  const currentVendor = useMemo(
    () => vendors.find((v) => Number(v.id) === Number(currentVendorId)) || null,
    [vendors, currentVendorId]
  );

  const cartItems = useMemo(() => {
    return Object.entries(quantities)
      .filter(([, qty]) => Number(qty) > 0)
      .map(([pidStr, qty]) => {
        const pid = Number(pidStr);
        const product = products.find((p) => Number(p.product_id) === pid);
        const master = product || allCatalogProducts.find((p) => Number(p.id) === pid);
        const unitPrice = Number(product?.price || 0);
        const quantity = Number(qty);
        return {
          product_id: pid,
          product,
          product_name: product?.product_name || master?.name || `Item #${pid}`,
          product_name_ta: product?.product_name_ta || master?.name_ta,
          product_name_hi: product?.product_name_hi || master?.name_hi,
          unit: product?.unit || master?.unit || "kg",
          category: product?.category || master?.category || "vegetable",
          image_url: product?.image_url || null,
          maxStock: product?.stock > 0 ? Number(product.stock) : null,
          price: unitPrice,
          quantity,
          lineTotal: Math.round(unitPrice * quantity * 100) / 100,
        };
      });
  }, [quantities, products, allCatalogProducts]);

  const cartTotal = useMemo(
    () => Math.round(cartItems.reduce((sum, it) => sum + it.lineTotal, 0) * 100) / 100,
    [cartItems]
  );

  return (
    <CustomerCartContext.Provider
      value={{
        buyerId,
        vendors,
        loadingVendors,
        refreshingVendors,
        vendorError,
        refreshVendors,
        currentVendorId,
        currentVendor,
        setCurrentVendorId,
        chooseVendor,
        products,
        allCatalogProducts,
        loadingCatalog,
        catalogError,
        refreshCatalog,
        quantities,
        setQuantities,
        adjustQuantity,
        setPresetQuantity,
        removeFromCart,
        clearCart,
        cartItems,
        cartTotal,
        checkoutDetails,
        setCheckoutDetails,
        latestBill,
        setLatestBill,
      }}
    >
      {children}
    </CustomerCartContext.Provider>
  );
}

export function useCustomerCart() {
  const ctx = useContext(CustomerCartContext);
  if (!ctx) throw new Error("useCustomerCart must be used within CustomerCartProvider");
  return ctx;
}
