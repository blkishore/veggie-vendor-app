import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, formatINR, todayISO } from "../api.js";
import CategorySlider from "../components/CategorySlider.jsx";
import InfoHint from "../components/InfoHint.jsx";
import SpeechControls, { useSpeechSettings } from "../components/SpeechControls.jsx";
import VendorCatalogChatCard from "../components/VendorCatalogChatCard.jsx";
import { getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";
import { compressImageFile } from "../utils/imageCompress.js";
import { handleProduceImageError, resolveProduceImageUrl } from "../utils/produceImage.js";

const NEW_PRODUCT_VALUE = "__new__";

const initialForm = {
  product_id: "",
  new_name: "",
  new_unit: "kg",
  new_category: "vegetable",
  new_name_ta: "",
  new_name_hi: "",
  price: "",
  stock: "",
  available: true,
  image_url: "",
};

export default function VendorProducts({ vendorId, onCatalogUpdated }) {
  const { lang, t } = useLanguage();
  const [catalog, setCatalog] = useState([]);
  const [products, setProducts] = useState([]);
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [togglingId, setTogglingId] = useState(null);
  const [addingTodayId, setAddingTodayId] = useState(null);
  const [cardEdits, setCardEdits] = useState({});
  const [savingCardId, setSavingCardId] = useState(null);
  const [fetchingPrice, setFetchingPrice] = useState(false);
  const [fetchingImage, setFetchingImage] = useState(false);
  const [priceHint, setPriceHint] = useState("");
  const cardTimersRef = useRef({});
  const dirtyCardsRef = useRef({});
  const [form, setForm] = useState(initialForm);
  const [selectedFile, setSelectedFile] = useState(null);
  const speech = useSpeechSettings(lang);

  // Gemini Vision snap state
  const [visionMode, setVisionMode] = useState("auto");
  const [visionScanning, setVisionScanning] = useState(false);
  const [visionApplying, setVisionApplying] = useState(false);
  const [visionSummary, setVisionSummary] = useState("");
  const [visionDetectedType, setVisionDetectedType] = useState("");
  const [visionScannedImageUrl, setVisionScannedImageUrl] = useState("");
  const [visionItems, setVisionItems] = useState([]);

  const selectedMasterProduct = useMemo(
    () => products.find((p) => String(p.id) === String(form.product_id)) || null,
    [products, form.product_id]
  );

  const previewTargetItem = useMemo(() => {
    const nm = form.product_id === NEW_PRODUCT_VALUE ? form.new_name.trim() : selectedMasterProduct?.name || "";
    if (!nm) return null;
    const cat = form.product_id === NEW_PRODUCT_VALUE ? form.new_category : selectedMasterProduct?.category || "vegetable";
    return {
      name: nm,
      category: cat,
      default_image_url: selectedMasterProduct?.default_image_url,
    };
  }, [form.product_id, form.new_name, form.new_category, selectedMasterProduct]);

  const previewUrl = useMemo(() => {
    if (selectedFile) return URL.createObjectURL(selectedFile);
    if (form.image_url) return api.resolveAssetUrl(form.image_url);
    if (previewTargetItem) return resolveProduceImageUrl(previewTargetItem, api.resolveAssetUrl);
    return "";
  }, [selectedFile, form.image_url, previewTargetItem]);

  useEffect(() => {
    return () => {
      if (previewUrl && previewUrl.startsWith("blob:")) {
        URL.revokeObjectURL(previewUrl);
      }
    };
  }, [previewUrl]);

  const load = useCallback(async () => {
    try {
      const [catalogItems, productList] = await Promise.all([
        api.getVendorCatalog(vendorId),
        api.getProducts(),
      ]);
      setCatalog(catalogItems);
      setProducts(productList);
      setError(null);
    } catch (loadError) {
      setError(loadError.message);
    } finally {
      setLoading(false);
    }
  }, [vendorId]);

  useEffect(() => {
    if (vendorId) load();
  }, [vendorId, load]);

  function handleFilePick(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setSelectedFile(file);
    setError(null);
  }

  function resetForm() {
    setForm(initialForm);
    setSelectedFile(null);
    setPriceHint("");
  }

  async function handleAutoFindImage() {
    const isCustom = form.product_id === NEW_PRODUCT_VALUE;
    const nm = isCustom ? form.new_name.trim() : selectedMasterProduct?.name || "";
    const cat = isCustom ? form.new_category : selectedMasterProduct?.category || "vegetable";
    if (!nm) return;
    setFetchingImage(true);
    setError(null);
    try {
      const info = await api.lookupProduceImage(nm, cat);
      const picked = info?.image_url || info?.default_image_url || "";
      if (picked) {
        setSelectedFile(null);
        setForm((prev) => ({ ...prev, image_url: picked }));
      }
    } catch (lookupErr) {
      setError(lookupErr.message);
    } finally {
      setFetchingImage(false);
    }
  }

  async function suggestMarketPrice(name, unit, forceOverwrite = false) {
    const targetName = (name || "").trim();
    if (!targetName) return;
    setFetchingPrice(true);
    try {
      const info = await api.getMarketPrice(targetName, unit || "kg");
      if (info?.price != null) {
        setForm((prev) => {
          if (!forceOverwrite && prev.price !== "") return prev;
          return { ...prev, price: String(info.price) };
        });
        setPriceHint(
          info.source === "live_web"
            ? t("products.autoPriceLive", { price: formatINR(info.price), unit: info.unit || unit })
            : t("products.autoPriceBaseline", { price: formatINR(info.price), unit: info.unit || unit })
        );
      }
    } catch {
      // Non-fatal fallback: vendor can enter manually
    } finally {
      setFetchingPrice(false);
    }
  }

  async function handleVisionScanPick(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setError(null);
    setNotice(null);
    setVisionScanning(true);
    try {
      const compressed = await compressImageFile(file);
      const res = await api.vendorVisionScan(vendorId, compressed, visionMode, true);
      setVisionSummary(res.summary || "");
      setVisionDetectedType(res.detected_type || "produce_photo");
      setVisionScannedImageUrl(res.scanned_image_url || "");
      setVisionItems(res.items || []);
      if (speech.autoSpeak && res.summary) {
        speech.speak(res.summary);
      }
    } catch (scanError) {
      setError(scanError.message);
    } finally {
      setVisionScanning(false);
    }
  }

  async function handleVisionApply(target = "catalog") {
    if (visionItems.length === 0) return;
    setError(null);
    setNotice(null);
    setVisionApplying(true);
    try {
      const res = await api.vendorVisionApply(vendorId, {
        target,
        scanned_image_url:
          visionDetectedType === "mandi_bill" ? "" : visionScannedImageUrl || "",
        items: visionItems,
      });
      setVisionItems([]);
      setVisionSummary("");
      setVisionScannedImageUrl("");
      setNotice(t("vision.appliedNotice", { count: res.applied_count || 0 }));
      await load();
    } catch (applyError) {
      setError(applyError.message);
    } finally {
      setVisionApplying(false);
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError(null);
    setNotice(null);

    const isNewProduct = form.product_id === NEW_PRODUCT_VALUE || products.length === 0;
    if (isNewProduct && !form.new_name.trim()) {
      setError(t("products.newProductRequired"));
      return;
    }
    const stockTrimmed = String(form.stock ?? "").trim();
    const stockValue = stockTrimmed === "" ? Number.NaN : Number(stockTrimmed);
    if (!Number.isFinite(stockValue) || stockValue < 0) {
      setError(t("products.stockRequired"));
      return;
    }

    setSaving(true);
    try {
      let finalPrice = null;
      if (form.price.trim() !== "") {
        finalPrice = Number(form.price);
        if (!Number.isFinite(finalPrice) || finalPrice <= 0) {
          setError(t("products.priceRequired"));
          return;
        }
      } else {
        const selectedProduct = products.find((p) => String(p.id) === String(form.product_id));
        const lookupName = isNewProduct ? form.new_name.trim() : selectedProduct?.name || "";
        const lookupUnit = isNewProduct ? form.new_unit || "kg" : selectedProduct?.unit || "kg";
        try {
          const market = await api.getMarketPrice(lookupName, lookupUnit);
          const marketPrice = Number(market?.price);
          if (market?.price == null || !Number.isFinite(marketPrice) || marketPrice <= 0) {
            setError(t("products.priceRequired"));
            return;
          }
          finalPrice = marketPrice;
        } catch {
          setError(t("products.priceRequired"));
          return;
        }
      }

      let targetProductId = isNewProduct ? null : Number(form.product_id);
      if (isNewProduct) {
        const createdProduct = await api.createProduct({
          name: form.new_name.trim(),
          unit: form.new_unit || "kg",
          category: form.new_category || "vegetable",
          ...(form.new_name_ta.trim() && { name_ta: form.new_name_ta.trim() }),
          ...(form.new_name_hi.trim() && { name_hi: form.new_name_hi.trim() }),
        });
        targetProductId = createdProduct.id;
      }

      if (selectedFile) {
        const compressed = await compressImageFile(selectedFile);
        const body = new FormData();
        body.append("product_id", String(targetProductId));
        body.append("price", String(finalPrice));
        body.append("available", form.available ? "true" : "false");
        if (form.stock !== "") body.append("stock", String(Number(form.stock)));
        body.append("file", compressed);
        await api.upsertVendorProduct(vendorId, body);
      } else {
        await api.upsertVendorProduct(vendorId, {
          product_id: targetProductId,
          price: finalPrice,
          available: form.available,
          ...(form.stock !== "" && { stock: Number(form.stock) }),
          image_url: form.image_url.trim(),
        });
      }

      resetForm();
      setNotice(t("products.savedNotice"));
      await load();
    } catch (saveError) {
      setError(saveError.message);
    } finally {
      setSaving(false);
    }
  }

  async function toggleAvailability(item) {
    setError(null);
    setNotice(null);
    setTogglingId(item.id);
    try {
      await api.upsertVendorProduct(vendorId, {
        product_id: item.product_id,
        price: item.price,
        available: !item.available,
      });
      setNotice(
        t("products.markedAs", {
          name: getLocalizedName(item, lang),
          status: !item.available ? t("products.available") : t("products.unavailable"),
        })
      );
      await load();
    } catch (toggleError) {
      setError(toggleError.message);
    } finally {
      setTogglingId(null);
    }
  }

  function startEdit(item) {
    setForm({
      product_id: String(item.product_id),
      new_name: "",
      new_unit: item.unit || "kg",
      new_category: item.category || "vegetable",
      new_name_ta: "",
      new_name_hi: "",
      price: String(item.price),
      stock: item.stock != null ? String(item.stock) : "",
      available: Boolean(item.available),
      image_url: item.image_url || "",
    });
    setSelectedFile(null);
    setPriceHint("");
    setNotice(null);
    setError(null);
  }

  useEffect(() => {
    setCardEdits((prev) => {
      const next = { ...prev };
      for (const item of catalog) {
        if (!dirtyCardsRef.current[item.id]) {
          next[item.id] = {
            price: String(item.price ?? 0),
            stock: String(item.stock ?? 0),
          };
        }
      }
      return next;
    });
  }, [catalog]);

  useEffect(() => {
    const timers = cardTimersRef.current;
    return () => {
      Object.values(timers).forEach((id) => clearTimeout(id));
    };
  }, []);

  async function commitCardEdit(item, draft) {
    if (cardTimersRef.current[item.id]) {
      clearTimeout(cardTimersRef.current[item.id]);
      delete cardTimersRef.current[item.id];
    }
    const priceValue = draft.price.trim() === "" ? Number.NaN : Number(draft.price);
    if (!Number.isFinite(priceValue) || priceValue <= 0) {
      setError(t("products.priceRequired"));
      return;
    }
    setSavingCardId(item.id);
    setError(null);
    try {
      const safeStock = Math.max(0, Number.isFinite(Number(draft.stock)) ? Number(draft.stock) : 0);
      await api.upsertVendorProduct(vendorId, {
        product_id: item.product_id,
        price: priceValue,
        stock: safeStock,
        available: Boolean(item.available),
      });
      delete dirtyCardsRef.current[item.id];
      setNotice(t("overview.autoSavedBadge"));
      await load();
      if (onCatalogUpdated) await onCatalogUpdated();
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingCardId(null);
    }
  }

  function handleCardFieldChange(item, field, value) {
    const base = cardEdits[item.id] || {
      price: String(item.price ?? 0),
      stock: String(item.stock ?? 0),
    };
    const nextDraft = { ...base, [field]: value };
    dirtyCardsRef.current[item.id] = true;
    setCardEdits((prev) => ({ ...prev, [item.id]: nextDraft }));
    if (cardTimersRef.current[item.id]) clearTimeout(cardTimersRef.current[item.id]);
    cardTimersRef.current[item.id] = setTimeout(() => {
      commitCardEdit(item, nextDraft);
    }, 650);
  }

  async function handleAddProductToToday(item) {
    setAddingTodayId(item.id);
    setError(null);
    setNotice(null);
    try {
      const qty = Number(cardEdits[item.id]?.stock ?? item.stock ?? 0) || 1;
      const sellPrice = Number(cardEdits[item.id]?.price ?? item.price ?? 0);
      const priceDraft = String(cardEdits[item.id]?.price ?? item.price ?? "").trim();
      if (!priceDraft || !Number.isFinite(sellPrice) || sellPrice <= 0) {
        setError(t("products.priceRequired"));
        return;
      }
      await api.addStockEntry({
        vendor_id: vendorId,
        product_id: item.product_id,
        stock_date: todayISO(),
        purchased_qty: qty,
        unit_price: sellPrice,
      });
      setNotice(t("products.addedToday", { name: getLocalizedName(item, lang) }));
      if (onCatalogUpdated) await onCatalogUpdated();
    } catch (err) {
      setError(err.message);
    } finally {
      setAddingTodayId(null);
    }
  }

  const unitById = new Map(products.map((p) => [p.id, p.unit]));
  const isAddingNew = form.product_id === NEW_PRODUCT_VALUE || (!loading && products.length === 0);

  return (
    <div>
      <div className="section-header">
        <div>
          <h3 className="heading-with-hint">
            <span>🛒 {t("products.heading")}</span>
            <InfoHint title={t("products.heading")} text={t("hint.productsCatalog")} />
          </h3>
          <span className="small-note">{t("products.subheading")}</span>
        </div>
      </div>
      {error && <div className="status-message error" role="alert">{error}</div>}
      {notice && <div className="status-message success" role="status">{notice}</div>}

      <VendorCatalogChatCard
        vendorId={vendorId}
        onApplied={async (res) => {
          if (Array.isArray(res?.products)) setProducts(res.products);
          await load();
          if (onCatalogUpdated) await onCatalogUpdated();
        }}
        onCategoryDetected={(cat) => {
          if (categoryFilter !== "all" && cat && categoryFilter !== cat) {
            setCategoryFilter(cat);
          }
        }}
      />

      <section className="card" aria-labelledby="vendor-vision-heading">
        <div className="section-header" style={{ marginBottom: "8px" }}>
          <div>
            <h4 id="vendor-vision-heading" className="heading-with-hint">
              <span>📸 {t("vision.title")}</span>
              <InfoHint title={t("vision.title")} text={t("hint.visionScan")} />
            </h4>
            <p className="helper-text" style={{ marginBottom: 0 }}>{t("vision.sub")}</p>
          </div>
          <select
            aria-label={t("vision.title")}
            className="form-control"
            style={{ width: "auto" }}
            value={visionMode}
            disabled={visionScanning}
            onChange={(e) => setVisionMode(e.target.value)}
          >
            <option value="auto">{t("vision.modeAuto")}</option>
            <option value="catalog">{t("vision.modeCatalog")}</option>
            <option value="bill">{t("vision.modeBill")}</option>
          </select>
        </div>

        <div className="button-row" style={{ marginTop: "10px", marginBottom: visionItems.length > 0 ? "12px" : 0 }}>
          <label className="primary" style={{ cursor: visionScanning ? "not-allowed" : "pointer" }}>
            {visionScanning ? t("vision.scanning") : `📷 ${t("common.camera")}`}
            <input
              type="file"
              accept="image/*"
              capture="environment"
              onChange={handleVisionScanPick}
              disabled={visionScanning}
              style={{ display: "none" }}
            />
          </label>
          <label className="ghost camera-trigger" style={{ cursor: visionScanning ? "not-allowed" : "pointer" }}>
            🖼️ {t("common.gallery")}
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              onChange={handleVisionScanPick}
              disabled={visionScanning}
              style={{ display: "none" }}
            />
          </label>
        </div>

        {(visionSummary || visionItems.length > 0) && (
          <div className="chat-items-preview">
            <div className="order-actions" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
              <span className="status-pill confirmed">
                {visionDetectedType === "mandi_bill" ? t("vision.detectedBill") : t("vision.detectedProduce")}
              </span>
              {visionSummary && <span className="small-note">{visionSummary}</span>}
            </div>
            {visionScannedImageUrl && (
              <img
                className="upload-preview"
                src={api.resolveAssetUrl(visionScannedImageUrl)}
                alt={t("vision.title")}
              />
            )}
            {visionItems.map((it, idx) => (
              <div key={`${it.name}-${idx}`} className="chat-item-row">
                <div style={{ flex: "1 1 170px" }}>
                  <div className="product-name">{getLocalizedName(it, lang)}</div>
                  <span className={`status-pill ${it.is_new_product ? "pending" : "confirmed"}`}>
                    {it.is_new_product ? t("chat.newBadge") : t("chat.existingBadge")}
                  </span>
                </div>
                <div className="order-actions" style={{ flexWrap: "wrap" }}>
                  <input
                    aria-label={t("vision.costPerUnit")}
                    className="form-control"
                    style={{ width: "86px" }}
                    type="number"
                    min="0"
                    step="0.5"
                    placeholder="Cost ₹"
                    value={it.unit_cost ?? ""}
                    onChange={(e) => {
                      const val = e.target.value;
                      setVisionItems((prev) =>
                        prev.map((row, i) => (i === idx ? { ...row, unit_cost: val === "" ? 0 : Number(val) } : row))
                      );
                    }}
                  />
                  <input
                    aria-label={t("products.pricePerUnit")}
                    className="form-control"
                    style={{ width: "86px" }}
                    type="number"
                    min="0"
                    step="0.5"
                    placeholder="Sell ₹"
                    value={it.price ?? ""}
                    onChange={(e) => {
                      const val = e.target.value;
                      setVisionItems((prev) =>
                        prev.map((row, i) => (i === idx ? { ...row, price: val === "" ? 0 : Number(val) } : row))
                      );
                    }}
                  />
                  <input
                    aria-label={t("products.availableStock")}
                    className="form-control"
                    style={{ width: "82px" }}
                    type="number"
                    min="0"
                    step="0.5"
                    placeholder={it.unit || "kg"}
                    value={it.stock ?? it.quantity ?? ""}
                    onChange={(e) => {
                      const val = e.target.value;
                      setVisionItems((prev) =>
                        prev.map((row, i) => (i === idx ? { ...row, stock: val === "" ? 0 : Number(val), quantity: val === "" ? 0 : Number(val) } : row))
                      );
                    }}
                  />
                  <span className="small-note">{it.unit || "kg"}</span>
                </div>
              </div>
            ))}
            <div className="button-row">
              <button
                type="button"
                className="primary"
                disabled={visionApplying || visionItems.length === 0}
                onClick={() => handleVisionApply("catalog")}
              >
                {visionApplying ? t("vision.applying") : t("vision.addToCatalog")}
              </button>
              <button
                type="button"
                className="ghost"
                disabled={visionApplying || visionItems.length === 0}
                onClick={() => handleVisionApply("both")}
              >
                {t("vision.saveCatalogAndStock")}
              </button>
              <button
                type="button"
                className="ghost"
                disabled={visionApplying}
                onClick={() => {
                  setVisionItems([]);
                  setVisionSummary("");
                  setVisionScannedImageUrl("");
                }}
              >
                {t("common.clear")}
              </button>
            </div>
          </div>
        )}
      </section>

      <section className="card task-surface">
        <div className="task-surface-head">
          <div>
            <span className="section-kicker">➕ {t("products.saveListing")}</span>
            <h4 style={{ marginBottom: 0 }}>{t("products.formHeading")}</h4>
          </div>
        </div>
        <form onSubmit={handleSubmit}>
          <div className="field-row">
            <div className="field">
              <label htmlFor="catalog-product">
                {t("products.productLabel")}
                <span className="req-star" aria-hidden="true">*</span>
              </label>
              <select
                id="catalog-product"
                value={isAddingNew && products.length === 0 ? NEW_PRODUCT_VALUE : form.product_id}
                onChange={(event) => {
                  const val = event.target.value;
                  setPriceHint("");
                  setForm((prev) => ({ ...prev, product_id: val, price: val === NEW_PRODUCT_VALUE ? prev.price : "" }));
                  if (val && val !== NEW_PRODUCT_VALUE) {
                    const chosen = products.find((p) => String(p.id) === val);
                    if (chosen) suggestMarketPrice(chosen.name, chosen.unit, true);
                  }
                }}
                required
              >
                <option value="" disabled>{t("overview.selectProduct")}</option>
                {products.map((product) => (
                  <option key={product.id} value={product.id}>
                    {getLocalizedName(product, lang)} ({product.unit})
                  </option>
                ))}
                <option value={NEW_PRODUCT_VALUE}>{t("products.addNewOption")}</option>
              </select>
            </div>
            <div className="field">
              <div className="password-label-row">
                <label htmlFor="catalog-price">
                  {t("products.pricePerUnit")}
                  <span className="req-star" aria-hidden="true">*</span>
                </label>
                <button
                  type="button"
                  className="text-button"
                  disabled={fetchingPrice}
                  onClick={() => {
                    const chosen = products.find((p) => String(p.id) === String(form.product_id));
                    const nm = isAddingNew ? form.new_name : chosen?.name;
                    const un = isAddingNew ? form.new_unit : chosen?.unit;
                    suggestMarketPrice(nm, un, true);
                  }}
                >
                  {fetchingPrice ? t("common.pleaseWait") : `🌐 ${t("products.fetchAutoPrice")}`}
                </button>
              </div>
              <input
                id="catalog-price"
                type="number"
                min="0.01"
                step="0.01"
                inputMode="decimal"
                value={form.price}
                onChange={(event) => setForm({ ...form, price: event.target.value })}
                placeholder={t("products.priceAutoPlaceholder")}
                required
              />
              {priceHint && <span className="small-note">{priceHint}</span>}
            </div>
            <div className="field">
              <label htmlFor="catalog-stock">
                {t("products.availableStock")}
                <span className="req-star" aria-hidden="true">*</span>
              </label>
              <input
                id="catalog-stock"
                type="number"
                min="0"
                step="0.1"
                inputMode="decimal"
                value={form.stock}
                onChange={(event) => setForm({ ...form, stock: event.target.value })}
                placeholder="e.g. 10"
                required
              />
            </div>
          </div>

          {isAddingNew && (
            <>
              <div style={{ marginBottom: "10px" }}>
                <span className="field-label" style={{ display: "block", marginBottom: "6px" }}>
                  {t("products.categorySliderAria")}
                </span>
                <CategorySlider
                  value={form.new_category}
                  onChange={(cat) => setForm((p) => ({ ...p, new_category: cat }))}
                  showAll={false}
                  allowEssentials={true}
                />
              </div>
              <div className="field-row">
                <div className="field">
                  <label htmlFor="new-product-name">
                    {t("products.newProductName")}
                    <span className="req-star" aria-hidden="true">*</span>
                  </label>
                  <input
                    id="new-product-name"
                    type="text"
                    value={form.new_name}
                    onChange={(event) => setForm({ ...form, new_name: event.target.value })}
                    onBlur={() => {
                      if (form.new_name.trim() && form.price === "") {
                        suggestMarketPrice(form.new_name.trim(), form.new_unit, false);
                      }
                    }}
                    placeholder={t("products.newProductPlaceholder")}
                    required
                  />
                </div>
                <div className="field" style={{ maxWidth: "170px" }}>
                  <label htmlFor="new-product-unit">{t("products.unitLabel")}</label>
                  <select
                    id="new-product-unit"
                    value={form.new_unit}
                    onChange={(event) => {
                      const nextUnit = event.target.value;
                      setForm((prev) => ({ ...prev, new_unit: nextUnit }));
                      if (form.new_name.trim() && (form.price === "" || priceHint)) {
                        suggestMarketPrice(form.new_name.trim(), nextUnit, true);
                      }
                    }}
                  >
                    <option value="kg">{t("products.unitKg")}</option>
                    <option value="piece">{t("products.unitPiece")}</option>
                    <option value="bunch">{t("products.unitBunch")}</option>
                    <option value="pack">{t("products.unitPack")}</option>
                    <option value="liter">{t("products.unitLiter")}</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="new-product-ta">{t("products.nameTaOptional")}</label>
                  <input
                    id="new-product-ta"
                    type="text"
                    value={form.new_name_ta}
                    onChange={(event) => setForm({ ...form, new_name_ta: event.target.value })}
                  />
                </div>
                <div className="field">
                  <label htmlFor="new-product-hi">{t("products.nameHiOptional")}</label>
                  <input
                    id="new-product-hi"
                    type="text"
                    value={form.new_name_hi}
                    onChange={(event) => setForm({ ...form, new_name_hi: event.target.value })}
                  />
                </div>
              </div>
            </>
          )}

          <div className="field" style={{ marginBottom: "14px" }}>
            <label>{t("products.imageLabel")}</label>
            <div className="button-row" style={{ marginBottom: "8px" }}>
              <label className="ghost camera-trigger" style={{ cursor: saving ? "not-allowed" : "pointer" }}>
                📷 {t("common.camera")}
                <input
                  type="file"
                  accept="image/*"
                  capture="environment"
                  onChange={handleFilePick}
                  disabled={saving}
                  style={{ display: "none" }}
                />
              </label>
              <label className="ghost camera-trigger" style={{ cursor: saving ? "not-allowed" : "pointer" }}>
                🖼️ {t("common.gallery")}
                <input
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  onChange={handleFilePick}
                  disabled={saving}
                  style={{ display: "none" }}
                />
              </label>
              <button
                type="button"
                className="ghost"
                disabled={saving || fetchingImage || (!selectedMasterProduct && !form.new_name.trim())}
                onClick={handleAutoFindImage}
              >
                {fetchingImage ? t("common.pleaseWait") : `🌐 ${t("products.autoFindImage")}`}
              </button>
              {(selectedFile || form.image_url) && (
                <button
                  className="ghost"
                  type="button"
                  onClick={() => {
                    setSelectedFile(null);
                    setForm({ ...form, image_url: "" });
                  }}
                >
                  {t("products.removeImage")}
                </button>
              )}
            </div>
            <input
              type="url"
              aria-label={t("products.imageLabel")}
              value={form.image_url}
              onChange={(event) => {
                setSelectedFile(null);
                setForm({ ...form, image_url: event.target.value });
              }}
              placeholder={t("products.imageUrlPlaceholder")}
            />
            {selectedFile && (
              <span className="small-note">{t("products.imageSelected", { name: selectedFile.name })}</span>
            )}
            {previewUrl && (
              <>
                <img
                  className="upload-preview"
                  src={previewUrl}
                  alt={form.new_name || selectedMasterProduct?.name || "Product preview"}
                  onError={(event) => {
                    if (previewTargetItem) {
                      handleProduceImageError(event, previewTargetItem, api.resolveAssetUrl);
                    }
                  }}
                />
                {!selectedFile && !form.image_url && (
                  <span className="small-note">{t("products.defaultImageNote")}</span>
                )}
              </>
            )}
          </div>

          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={form.available}
              onChange={(event) => setForm({ ...form, available: event.target.checked })}
            />
            <span>{t("products.availableCheck")}</span>
          </label>
          <div className="button-row" style={{ marginTop: "14px" }}>
            <button className="primary" type="submit" disabled={saving || loading}>
              {saving && <span className="loading-spinner inline-spinner" aria-hidden="true" />}
              {saving ? t("products.savingListing") : t("products.saveListing")}
            </button>
            {(form.product_id || selectedFile || form.image_url) && (
              <button className="ghost" type="button" onClick={resetForm}>
                {t("common.clear")}
              </button>
            )}
          </div>
        </form>
      </section>

      <section className="card task-surface">
        <div className="task-surface-head">
          <div>
            <span className="section-kicker">🥕 {t("nav.products")}</span>
            <h4 style={{ marginBottom: 0 }}>{t("products.yourListings")}</h4>
          </div>
          <span className="status-pill confirmed">
            {catalog.length === 1
              ? t("products.countSingle", { count: catalog.length })
              : t("products.countPlural", { count: catalog.length })}
          </span>
        </div>
        {catalog.length > 0 && (() => {
          const categoryCounts = {
            all: catalog.length,
            vegetable: catalog.filter((it) => (it.category || "vegetable") === "vegetable").length,
            fruits: catalog.filter((it) => (it.category || "vegetable") === "fruits").length,
            essentials: catalog.filter((it) => (it.category || "vegetable") === "essentials").length,
          };
          const categoryLabel = (cat) => {
            const k = `products.cat.${cat}`;
            return t(k) === k ? cat : t(k);
          };
          const filteredCatalog =
            categoryFilter === "all"
              ? catalog
              : catalog.filter((item) => (item.category || "vegetable") === categoryFilter);
          return (
            <>
              <CategorySlider
                value={categoryFilter}
                onChange={setCategoryFilter}
                counts={categoryCounts}
                showAll={true}
                allowEssentials={categoryCounts.essentials > 0}
              />
              <div className="product-grid">
                {filteredCatalog.map((item) => {
                  const unit = unitById.get(item.product_id) || item.unit || "unit";
                  const cat = item.category || "vegetable";
                  const draft = cardEdits[item.id] || {
                    price: String(item.price ?? 0),
                    stock: String(item.stock ?? 0),
                  };
                  const isCardSaving = savingCardId === item.id;
                  const numericStock = Number(item.stock ?? 0);
                  const isLowStock = numericStock <= 5;
                  return (
                    <article key={item.id} className="product-card modern-product-card">
                      <div className="produce-media">
                        <img
                          className="product-thumb"
                          src={resolveProduceImageUrl(item, api.resolveAssetUrl)}
                          alt={getLocalizedName(item, lang)}
                          loading="lazy"
                          onError={(event) => handleProduceImageError(event, item, api.resolveAssetUrl)}
                        />
                        <div className="produce-media-top">
                          <span className="produce-cat-pill">{categoryLabel(cat)}</span>
                          <span className={`status-pill${item.available ? " confirmed" : " cancelled"}`}>
                            {item.available ? t("products.available") : t("products.unavailable")}
                          </span>
                        </div>
                      </div>
                      <div className="produce-body">
                        <div className="product-name heading-with-hint">
                          <span>{getLocalizedName(item, lang)}</span>
                          {isCardSaving && <span className="loading-spinner inline-spinner" aria-hidden="true" />}
                        </div>
                        <div className="produce-price-row">
                          <span>
                            <strong className="produce-price-main">{formatINR(item.price)}</strong>{" "}
                            <span className="produce-price-unit">/ {unit}</span>
                          </span>
                          <span className={`stock-badge${isLowStock ? " is-low" : ""}`}>
                            {t("products.stockValue", { stock: numericStock })}
                          </span>
                        </div>
                      </div>
                      <div className="field-row" style={{ marginBottom: 0, gap: "8px" }}>
                        <label className="field" style={{ gap: "3px" }}>
                          <span className="small-note">₹ / {unit}</span>
                          <input
                            type="number"
                            min="0"
                            step="0.5"
                            inputMode="decimal"
                            className="table-inline-input"
                            style={{ width: "100%" }}
                            aria-label={`${getLocalizedName(item, lang)} price`}
                            value={draft.price}
                            onChange={(e) => handleCardFieldChange(item, "price", e.target.value)}
                            onBlur={() => {
                              if (dirtyCardsRef.current[item.id]) commitCardEdit(item, draft);
                            }}
                          />
                        </label>
                        <label className="field" style={{ gap: "3px" }}>
                          <span className="small-note">{t("products.availableStock")} ({unit})</span>
                          <input
                            type="number"
                            min="0"
                            step="0.25"
                            inputMode="decimal"
                            className="table-inline-input"
                            style={{ width: "100%" }}
                            aria-label={`${getLocalizedName(item, lang)} stock`}
                            value={draft.stock}
                            onChange={(e) => handleCardFieldChange(item, "stock", e.target.value)}
                            onBlur={() => {
                              if (dirtyCardsRef.current[item.id]) commitCardEdit(item, draft);
                            }}
                          />
                        </label>
                      </div>
                      <div className="button-row">
                        <button
                          className="ghost"
                          type="button"
                          disabled={addingTodayId === item.id}
                          onClick={() => handleAddProductToToday(item)}
                        >
                          {addingTodayId === item.id && (
                            <span className="loading-spinner inline-spinner" aria-hidden="true" />
                          )}
                          {t("products.addToToday")}
                        </button>
                        <button
                          className="ghost"
                          type="button"
                          disabled={togglingId === item.id}
                          onClick={() => toggleAvailability(item)}
                        >
                          {togglingId === item.id && (
                            <span className="loading-spinner inline-spinner" aria-hidden="true" />
                          )}
                          {item.available ? t("products.pause") : t("products.resume")}
                        </button>
                        <button
                          className="ghost"
                          type="button"
                          onClick={() => startEdit(item)}
                        >
                          {t("common.edit")}
                        </button>
                      </div>
                    </article>
                  );
                })}
              </div>
            </>
          );
        })()}
        {loading && (
          <div className="loading-state" role="status">
            <span className="loading-spinner" aria-hidden="true" />
            {t("products.loading")}
          </div>
        )}
        {!loading && catalog.length === 0 && (
          <p className="empty-state">{t("products.empty")}</p>
        )}
      </section>
    </div>
  );
}
