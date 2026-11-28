import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";

async function compressImageFile(file, maxWidth = 1200, quality = 0.82) {
  if (!file.type.startsWith("image/") || typeof createImageBitmap === "undefined") {
    return file;
  }
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, maxWidth / bitmap.width);
    const width = Math.max(1, Math.round(bitmap.width * scale));
    const height = Math.max(1, Math.round(bitmap.height * scale));
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(bitmap, 0, 0, width, height);
    bitmap.close();
    const blob = await new Promise((resolve) =>
      canvas.toBlob(resolve, "image/jpeg", quality)
    );
    if (!blob) return file;
    const safeBase = file.name.replace(/\.[^.]+$/, "");
    return new File([blob], `${safeBase}.jpg`, { type: "image/jpeg" });
  } catch {
    return file;
  }
}

export default function ImageGallery({ vendorId }) {
  const [images, setImages] = useState([]);
  const [url, setUrl] = useState("");
  const [caption, setCaption] = useState("");
  const [loading, setLoading] = useState(Boolean(vendorId));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const load = useCallback(async () => {
    if (!vendorId) {
      setLoading(false);
      return;
    }
    try {
      setImages(await api.getVendorPhotos(vendorId));
      setError(null);
    } catch (loadError) {
      setError(loadError.message);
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
      setNotice("Produce photo uploaded and saved.");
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
        setError("Enter a secure HTTP or HTTPS image URL.");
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
      setNotice("Image link saved to your gallery.");
    } catch (addError) {
      setError(addError.message || "Enter a valid image URL.");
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
      {error && <div className="status-message error" role="alert">{error}</div>}
      {notice && <div className="status-message success" role="status">{notice}</div>}

      <div className="field-row" style={{ alignItems: "flex-end" }}>
        <div className="field">
          <label htmlFor="gallery-caption">Caption (optional)</label>
          <input
            id="gallery-caption"
            type="text"
            placeholder="e.g. Fresh morning tomatoes"
            value={caption}
            onChange={(e) => setCaption(e.target.value)}
          />
        </div>
        {vendorId && (
          <label className="primary" style={{ cursor: saving ? "not-allowed" : "pointer" }}>
            {saving ? "Uploading…" : "Upload photo"}
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              capture="environment"
              onChange={handleFileUpload}
              disabled={saving}
              style={{ display: "none" }}
            />
          </label>
        )}
      </div>

      <form onSubmit={addImageUrl} className="gallery-form">
        <input
          type="url"
          aria-label="Image URL"
          placeholder="Or paste an HTTP/HTTPS image URL"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          required
        />
        <button className="ghost" type="submit" disabled={saving}>Add URL</button>
      </form>

      {loading ? (
        <div className="loading-state" role="status">
          <span className="loading-spinner" aria-hidden="true" />
          Loading gallery…
        </div>
      ) : images.length === 0 ? (
        <p className="empty-state">No produce photos yet. Upload a camera shot or add an image link above.</p>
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
                  Remove
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
