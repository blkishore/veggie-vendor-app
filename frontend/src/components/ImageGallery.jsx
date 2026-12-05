import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { useLanguage } from "../context/LanguageContext.jsx";
import { compressImageFile } from "../utils/imageCompress.js";

export default function ImageGallery({ vendorId }) {
  const { t } = useLanguage();
  const [images, setImages] = useState([]);
  const [url, setUrl] = useState("");
  const [caption, setCaption] = useState("");
  const [loading, setLoading] = useState(Boolean(vendorId));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [notice, setNotice] = useState(null);

  const load = useCallback(async () => {
    if (!vendorId) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      setImages(await api.getVendorPhotos(vendorId));
      setError(null);
      setLoadError(null);
    } catch (loadError) {
      setError(loadError.message || "");
      setLoadError(true);
    } finally {
      setLoading(false);
    }
  }, [vendorId]);

  useEffect(() => {
    load();
  }, [load]);

  async function handleFileUpload(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file || !vendorId) return;
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      const compressed = await compressImageFile(file);
      const saved = await api.uploadVendorPhotoFile(vendorId, compressed, caption.trim());
      setImages((previous) => [saved, ...previous]);
      setCaption("");
      setNotice(t("gallery.uploaded"));
    } catch (uploadError) {
      setError(uploadError.message);
    } finally {
      setSaving(false);
    }
  }

  async function addImageUrl(event) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    try {
      const imageUrl = new URL(url);
      if (!["http:", "https:"].includes(imageUrl.protocol)) {
        setError(t("gallery.invalidUrl"));
        return;
      }
      if (!vendorId) {
        setImages((previous) => [{ id: `${Date.now()}-${url}`, url: imageUrl.href, caption }, ...previous]);
        setUrl("");
        setCaption("");
        return;
      }
      setSaving(true);
      const saved = await api.addVendorPhotoUrl(vendorId, imageUrl.href, caption.trim());
      setImages((previous) => [saved, ...previous]);
      setUrl("");
      setCaption("");
      setNotice(t("gallery.urlSaved"));
    } catch (addError) {
      setError(addError.message || t("gallery.invalidUrl"));
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(photoId) {
    setError(null);
    setNotice(null);
    try {
      if (vendorId && typeof photoId === "number") {
        await api.deleteVendorPhoto(vendorId, photoId);
      }
      setImages((previous) => previous.filter((img) => img.id !== photoId));
    } catch (delError) {
      setError(delError.message);
    }
  }

  return (
    <div>
      {(error || loadError) && (
        <div className="status-message error" role="alert">
          {error || (loadError && t("gallery.loadFailed"))}
          {loadError && (
            <button type="button" className="ghost" onClick={load} disabled={loading} style={{ marginLeft: "8px" }}>
              {t("common.refresh")}
            </button>
          )}
        </div>
      )}
      {notice && <div className="status-message success" role="status">{notice}</div>}

      <div className="field-row" style={{ alignItems: "flex-end" }}>
        <div className="field">
          <label htmlFor="gallery-caption">{t("gallery.captionLabel")}</label>
          <input
            id="gallery-caption"
            type="text"
            placeholder={t("gallery.captionPlaceholder")}
            value={caption}
            onChange={(e) => setCaption(e.target.value)}
          />
        </div>
        {vendorId && (
          <div className="button-row">
            <label className="primary" style={{ cursor: saving ? "not-allowed" : "pointer" }}>
              {saving ? t("gallery.uploading") : `📷 ${t("common.camera")}`}
              <input
                type="file"
                accept="image/*"
                capture="environment"
                onChange={handleFileUpload}
                disabled={saving}
                style={{ display: "none" }}
              />
            </label>
            <label className="ghost camera-trigger" style={{ cursor: saving ? "not-allowed" : "pointer" }}>
              🖼️ {t("common.gallery")}
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                onChange={handleFileUpload}
                disabled={saving}
                style={{ display: "none" }}
              />
            </label>
          </div>
        )}
      </div>

      <form onSubmit={addImageUrl} className="gallery-form">
        <input
          type="url"
          aria-label="Image URL"
          placeholder={t("gallery.urlPlaceholder")}
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          required
        />
        <button className="ghost" type="submit" disabled={saving}>{t("gallery.addUrl")}</button>
      </form>

      {loading ? (
        <div className="loading-state" role="status">
          <span className="loading-spinner" aria-hidden="true" />
          {t("gallery.loading")}
        </div>
      ) : loadError ? null : images.length === 0 ? (
        <p className="empty-state">{t("gallery.empty")}</p>
      ) : (
        <div className="gallery-grid">
          {images.map((img) => (
            <div className="gallery-item" key={img.id}>
              <img src={api.resolveAssetUrl(img.url)} alt={img.caption || "Produce photo"} loading="lazy" />
              <div className="gallery-meta">
                <span className="small-note">{img.caption || "Produce photo"}</span>
                <button
                  type="button"
                  className="text-button"
                  onClick={() => handleDelete(img.id)}
                >
                  {t("common.remove")}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
