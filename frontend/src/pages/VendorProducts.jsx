import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, formatINR } from "../api.js";
import SpeechControls, { useSpeechSettings } from "../components/SpeechControls.jsx";
import { getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";
import { compressImageFile } from "../utils/imageCompress.js";
import { startVoiceCapture } from "../utils/voice.js";

const NEW_PRODUCT_VALUE = "__new__";

const initialForm = {
  product_id: "",
  new_name: "",
  new_unit: "kg",
  new_name_ta: "",
  new_name_hi: "",
  price: "",
  stock: "",
  available: true,
  image_url: "",
};

export default function VendorProducts({ vendorId }) {
  const { lang, t } = useLanguage();
  const [catalog, setCatalog] = useState([]);
  const [products, setProducts] = useState([]);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [togglingId, setTogglingId] = useState(null);
  const [form, setForm] = useState(initialForm);
  const [selectedFile, setSelectedFile] = useState(null);

  // Chat & Voice Quick-Add state
  const [chatInput, setChatInput] = useState("");
  const [chatListening, setChatListening] = useState(false);
  const [chatTranscribing, setChatTranscribing] = useState(false);
  const [chatParsing, setChatParsing] = useState(false);
  const [chatApplying, setChatApplying] = useState(false);
  const [chatMessages, setChatMessages] = useState([]);
  const [pendingChatItems, setPendingChatItems] = useState([]);
  const chatRecorderRef = useRef(null);
  const speech = useSpeechSettings(lang);

  // Gemini Vision snap state
  const [visionMode, setVisionMode] = useState("auto");
  const [visionScanning, setVisionScanning] = useState(false);
  const [visionApplying, setVisionApplying] = useState(false);
  const [visionSummary, setVisionSummary] = useState("");
  const [visionDetectedType, setVisionDetectedType] = useState("");
  const [visionScannedImageUrl, setVisionScannedImageUrl] = useState("");
  const [visionItems, setVisionItems] = useState([]);

  const previewUrl = useMemo(() => {
    if (selectedFile) return URL.createObjectURL(selectedFile);
    if (form.image_url) return api.resolveAssetUrl(form.image_url);
    return "";
  }, [selectedFile, form.image_url]);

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
  }

  async function submitChatText(rawText) {
    const msg = (rawText ?? chatInput).trim();
    if (!msg) return;
    setError(null);
    setNotice(null);
    setChatParsing(true);
    setChatMessages((prev) => [...prev, { role: "user", text: msg }]);
    if (!rawText) setChatInput("");
    try {
      const res = await api.vendorChatCatalog(vendorId, { message: msg, apply: false });
      setChatMessages((prev) => [
        ...prev,
        { role: "assistant", text: res.reply, items: res.items || [] },
      ]);
      setPendingChatItems(res.items || []);
      if (speech.autoSpeak && res.reply) {
        speech.speak(res.reply);
      }
    } catch (chatError) {
      setError(chatError.message);
    } finally {
      setChatParsing(false);
    }
  }

  function handleChatVoice() {
    if (chatListening && chatRecorderRef.current) {
      chatRecorderRef.current.stop();
      return;
    }
    setError(null);
    chatRecorderRef.current = startVoiceCapture({
      lang,
      transcribeFn: api.transcribeVoice,
      onStart: () => setChatListening(true),
      onTranscribing: (flag) => setChatTranscribing(flag),
      onEnd: () => {
        setChatListening(false);
        setChatTranscribing(false);
        chatRecorderRef.current = null;
      },
      onError: (msg) => setError(msg),
      onTranscript: (transcript) => {
        const nextText = chatInput ? `${chatInput}, ${transcript}` : transcript;
        setChatInput(nextText);
        submitChatText(nextText);
      },
    });
  }

  async function handleApplyChatItems() {
    if (pendingChatItems.length === 0) return;
    setError(null);
    setNotice(null);
    setChatApplying(true);
    try {
      const res = await api.vendorChatCatalog(vendorId, {
        items: pendingChatItems,
        apply: true,
      });
      setPendingChatItems([]);
      setChatMessages((prev) => [
        ...prev,
        { role: "assistant", text: res.reply },
      ]);
      if (speech.autoSpeak && res.reply) {
        speech.speak(res.reply);
      }
      setNotice(res.reply);
      await load();
    } catch (applyError) {
      setError(applyError.message);
    } finally {
      setChatApplying(false);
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

    setSaving(true);
    try {
      let targetProductId = isNewProduct ? null : Number(form.product_id);
      if (isNewProduct) {
        const createdProduct = await api.createProduct({
          name: form.new_name.trim(),
          unit: form.new_unit || "kg",
          ...(form.new_name_ta.trim() && { name_ta: form.new_name_ta.trim() }),
          ...(form.new_name_hi.trim() && { name_hi: form.new_name_hi.trim() }),
        });
        targetProductId = createdProduct.id;
      }

      if (selectedFile) {
        const compressed = await compressImageFile(selectedFile);
        const body = new FormData();
        body.append("product_id", String(targetProductId));
        body.append("price", String(Number(form.price)));
        body.append("available", form.available ? "true" : "false");
        if (form.stock !== "") body.append("stock", String(Number(form.stock)));
        body.append("file", compressed);
        await api.upsertVendorProduct(vendorId, body);
      } else {
        await api.upsertVendorProduct(vendorId, {
          product_id: targetProductId,
          price: Number(form.price),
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
      new_unit: "kg",
      new_name_ta: "",
      new_name_hi: "",
      price: String(item.price),
      stock: item.stock != null ? String(item.stock) : "",
      available: Boolean(item.available),
      image_url: item.image_url || "",
    });
    setSelectedFile(null);
    setNotice(null);
    setError(null);
  }

  const unitById = new Map(products.map((p) => [p.id, p.unit]));
  const isAddingNew = form.product_id === NEW_PRODUCT_VALUE || (!loading && products.length === 0);

  return (
    <div>
      <div className="section-header">
        <div>
          <h3>{t("products.heading")}</h3>
          <span className="small-note">{t("products.subheading")}</span>
        </div>
      </div>
      {error && <div className="status-message error" role="alert">{error}</div>}
      {notice && <div className="status-message success" role="status">{notice}</div>}

      <section className="card" aria-labelledby="vendor-chat-heading">
        <h4 id="vendor-chat-heading">💬 {t("chat.vendorTitle")}</h4>
        <p className="helper-text">{t("chat.vendorSub")}</p>
        <SpeechControls speech={speech} t={t} />

        {chatMessages.length > 0 && (
          <div className="chat-thread" aria-live="polite">
            {chatMessages.map((msg, idx) => (
              <div key={idx} className={`chat-bubble ${msg.role}`}>
                <div className="chat-bubble-row">
                  <div>{msg.text}</div>
                  {msg.role === "assistant" && msg.text && (
                    <button
                      type="button"
                      className="ghost chat-speak-btn"
                      aria-label={t("chat.speakReply")}
                      onClick={() => speech.speak(msg.text)}
                    >
                      🔊 {t("chat.speakReply")}
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        {pendingChatItems.length > 0 && (
          <div className="chat-items-preview" style={{ marginBottom: "14px" }}>
            {pendingChatItems.map((it, idx) => {
              const action = it.action || "upsert";
              const badgeClass =
                action === "pause"
                  ? "cancelled"
                  : action === "resume" || !it.is_new_product
                    ? "confirmed"
                    : "pending";
              const badgeLabel =
                action === "pause"
                  ? t("chat.actionPause")
                  : action === "resume"
                    ? t("chat.actionResume")
                    : it.is_new_product
                      ? t("chat.newBadge")
                      : t("chat.existingBadge");
              return (
                <div key={`${it.name}-${idx}`} className="chat-item-row">
                  <div style={{ flex: "1 1 180px" }}>
                    <div className="product-name">{getLocalizedName(it, lang)}</div>
                    <span className={`status-pill ${badgeClass}`}>
                      {badgeLabel}
                    </span>
                  </div>
                  {action !== "pause" && (
                    <div className="order-actions">
                      <input
                        aria-label={t("products.pricePerUnit")}
                        className="form-control"
                        style={{ width: "92px" }}
                        type="number"
                        min="0"
                        step="0.5"
                        placeholder="₹"
                        value={it.price ?? ""}
                        onChange={(e) => {
                          const val = e.target.value;
                          setPendingChatItems((prev) =>
                            prev.map((row, i) => (i === idx ? { ...row, price: val === "" ? null : Number(val) } : row))
                          );
                        }}
                      />
                      <input
                        aria-label={t("products.availableStock")}
                        className="form-control"
                        style={{ width: "86px" }}
                        type="number"
                        min="0"
                        step="0.5"
                        placeholder={it.unit || "kg"}
                        value={it.stock ?? ""}
                        onChange={(e) => {
                          const val = e.target.value;
                          setPendingChatItems((prev) =>
                            prev.map((row, i) => (i === idx ? { ...row, stock: val === "" ? null : Number(val) } : row))
                          );
                        }}
                      />
                      <span className="small-note">{it.unit || "kg"}</span>
                    </div>
                  )}
                </div>
              );
            })}
            <div className="button-row">
              <button
                type="button"
                className="primary"
                disabled={chatApplying}
                onClick={handleApplyChatItems}
              >
                {chatApplying
                  ? t("chat.addingAll")
                  : pendingChatItems.some((it) => it.action === "pause" || it.action === "resume")
                    ? t("chat.applyActions")
                    : t("chat.addAllCatalog")}
              </button>
              <button
                type="button"
                className="ghost"
                disabled={chatApplying}
                onClick={() => setPendingChatItems([])}
              >
                {t("common.clear")}
              </button>
            </div>
          </div>
        )}

        <form
          onSubmit={(event) => {
            event.preventDefault();
            submitChatText();
          }}
          className="gallery-form"
        >
          <input
            aria-label={t("chat.vendorTitle")}
            placeholder={t("chat.vendorPlaceholder")}
            value={chatInput}
            onChange={(event) => setChatInput(event.target.value)}
          />
          <button className="primary" type="submit" disabled={chatParsing || chatTranscribing || !chatInput.trim()}>
            {chatParsing ? t("chat.sending") : t("chat.send")}
          </button>
          <button
            className="ghost"
            type="button"
            disabled={chatParsing || chatTranscribing}
            onClick={handleChatVoice}
          >
            🎤 {chatTranscribing
              ? t("chat.transcribing")
              : chatListening
                ? t("chat.stopListening")
                : t("customer.speakList")}
          </button>
        </form>
      </section>

      <section className="card" aria-labelledby="vendor-vision-heading">
        <div className="section-header" style={{ marginBottom: "8px" }}>
          <div>
            <h4 id="vendor-vision-heading">📸 {t("vision.title")}</h4>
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

      <section className="card">
        <h4>{t("products.formHeading")}</h4>
        <form onSubmit={handleSubmit}>
          <div className="field-row">
            <div className="field">
              <label htmlFor="catalog-product">{t("products.productLabel")}</label>
              <select
                id="catalog-product"
                value={isAddingNew && products.length === 0 ? NEW_PRODUCT_VALUE : form.product_id}
                onChange={(event) => setForm({ ...form, product_id: event.target.value })}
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
              <label htmlFor="catalog-price">{t("products.pricePerUnit")}</label>
              <input
                id="catalog-price"
                type="number"
                min="0"
                step="0.01"
                inputMode="decimal"
                value={form.price}
                onChange={(event) => setForm({ ...form, price: event.target.value })}
                placeholder="e.g. 32.00"
                required
              />
            </div>
            <div className="field">
              <label htmlFor="catalog-stock">{t("products.availableStock")}</label>
              <input
                id="catalog-stock"
                type="number"
                min="0"
                step="0.1"
                inputMode="decimal"
                value={form.stock}
                onChange={(event) => setForm({ ...form, stock: event.target.value })}
                placeholder={t("common.optional")}
              />
            </div>
          </div>

          {isAddingNew && (
            <div className="field-row">
              <div className="field">
                <label htmlFor="new-product-name">{t("products.newProductName")}</label>
                <input
                  id="new-product-name"
                  type="text"
                  value={form.new_name}
                  onChange={(event) => setForm({ ...form, new_name: event.target.value })}
                  placeholder={t("products.newProductPlaceholder")}
                  required
                />
              </div>
              <div className="field" style={{ maxWidth: "170px" }}>
                <label htmlFor="new-product-unit">{t("products.unitLabel")}</label>
                <select
                  id="new-product-unit"
                  value={form.new_unit}
                  onChange={(event) => setForm({ ...form, new_unit: event.target.value })}
                >
                  <option value="kg">{t("products.unitKg")}</option>
                  <option value="bunch">{t("products.unitBunch")}</option>
                  <option value="piece">{t("products.unitPiece")}</option>
                  <option value="liter">{t("products.unitLiter")}</option>
                  <option value="pack">{t("products.unitPack")}</option>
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
              <img className="upload-preview" src={previewUrl} alt={form.new_name || "Product preview"} />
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

      <section>
        <div className="section-title-row">
          <h4>{t("products.yourListings")}</h4>
          <span className="small-note">
            {catalog.length === 1
              ? t("products.countSingle", { count: catalog.length })
              : t("products.countPlural", { count: catalog.length })}
          </span>
        </div>
        {loading ? (
          <div className="loading-state" role="status">
            <span className="loading-spinner" aria-hidden="true" />
            {t("products.loading")}
          </div>
        ) : catalog.length === 0 ? (
          <p className="empty-state">{t("products.empty")}</p>
        ) : (
          <div className="product-grid">
            {catalog.map((item) => {
              const unit = unitById.get(item.product_id) || item.unit || "unit";
              return (
                <article key={item.id} className="product-card">
                  {item.image_url && (
                    <img
                      className="product-thumb"
                      src={api.resolveAssetUrl(item.image_url)}
                      alt={getLocalizedName(item, lang)}
                      loading="lazy"
                    />
                  )}
                  <div>
                    <div className="product-name">{getLocalizedName(item, lang)}</div>
                    <div className="order-meta">
                      {t("products.perUnit", { price: formatINR(item.price), unit })}
                    </div>
                  </div>
                  <div className="quantity-controls">
                    <span className="small-note">{t("products.stockValue", { stock: item.stock ?? 0 })}</span>
                    <span className={`status-pill${item.available ? " confirmed" : " cancelled"}`}>
                      {item.available ? t("products.available") : t("products.unavailable")}
                    </span>
                  </div>
                  <div className="button-row">
                    <button
                      className="ghost"
                      type="button"
                      onClick={() => startEdit(item)}
                    >
                      {t("common.edit")}
                    </button>
                    <button
                      className="ghost"
                      type="button"
                      disabled={togglingId === item.id}
                      onClick={() => toggleAvailability(item)}
                    >
                      {item.available ? t("products.pause") : t("products.resume")}
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
