import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api } from "../api.js";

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
  const initial = useMemo(() => readStoredState(buyerId), [buyerId]);
  const [vendors, setVendors] = useState([]);
  const [loadingVendors, setLoadingVendors] = useState(true);
  const [currentVendorId, setCurrentVendorId] = useState(
    String(initial.vendorId || preferredVendorId || "")
  );
  const [products, setProducts] = useState([]);
  const [allCatalogProducts, setAllCatalogProducts] = useState([]);
  const [loadingCatalog, setLoadingCatalog] = useState(false);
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

  useEffect(() => {
    let active = true;
    async function loadVendors() {
      let vendorList = [];
      try {
        if (typeof navigator !== "undefined" && navigator.geolocation) {
          const coords = await new Promise((resolve, reject) =>
            navigator.geolocation.getCurrentPosition(
              (pos) => resolve({ lat: pos.coords.latitude, lng: pos.coords.longitude }),
              reject,
              { timeout: 2500 }
            )
          ).catch(() => null);
          if (coords) {
            const nearby = await api.listNearbyVendors(coords.lat, coords.lng, 10);
            if (nearby.length > 0) vendorList = nearby;
          }
        }
        if (vendorList.length === 0) {
          vendorList = await api.listVendors();
        }
        if (!active) return;
        setVendors(vendorList);
        setCurrentVendorId((prev) => {
          const matched = vendorList.find((v) => String(v.id) === String(prev || preferredVendorId));
          return String(matched?.id || vendorList[0]?.id || "");
        });
      } catch {
        // Non-fatal vendor lookup error handled by consumer pages
      } finally {
        if (active) setLoadingVendors(false);
      }
    }
    loadVendors();
    return () => {
      active = false;
    };
  }, [preferredVendorId]);

  useEffect(() => {
    if (!currentVendorId) {
      setProducts([]);
      return undefined;
    }
    let active = true;
    async function loadCatalog() {
      setLoadingCatalog(true);
      try {
        const [catalog, allProducts] = await Promise.all([
          api.getVendorCatalog(currentVendorId),
          api.getProducts(),
        ]);
        if (!active) return;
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
      } catch {
        // Non-fatal
      } finally {
        if (active) setLoadingCatalog(false);
      }
    }
    loadCatalog();
    return () => {
      active = false;
    };
  }, [currentVendorId]);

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
        currentVendorId,
        currentVendor,
        setCurrentVendorId,
        chooseVendor,
        products,
        allCatalogProducts,
        loadingCatalog,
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
