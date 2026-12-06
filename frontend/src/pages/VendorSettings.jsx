import { useEffect, useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../context/AuthContext.jsx";
import { useLanguage } from "../context/LanguageContext.jsx";
import { compressImageFile } from "../utils/imageCompress.js";

export default function VendorSettings({ vendorId, profile }) {
  const { updateProfile } = useAuth();
  const { t } = useLanguage();
  const [form, setForm] = useState({
    name: profile?.name || "",
    opening_hours: profile?.opening_hours || "09:00-21:00",
    category: profile?.category || "vegetable",
    upi_id: profile?.upi_id || "",
    available: profile?.available ?? true,
    is_mobile: profile?.is_mobile ?? false,
  });
  const [qrUrlInput, setQrUrlInput] = useState("");
  const [saving, setSaving] = useState(false);
  const [savingQr, setSavingQr] = useState(false);
  const [locating, setLocating] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  useEffect(() => {
    if (profile) {
      setForm({
        name: profile.name || "",
        opening_hours: profile.opening_hours || "09:00-21:00",
        category: profile.category || "vegetable",
        upi_id: profile.upi_id || "",
        available: profile.available ?? true,
        is_mobile: profile.is_mobile ?? false,
      });
    }
  }, [profile]);

  async function handleSave(event) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!form.name.trim()) {
      setError(t("settings.businessNameRequired"));
      return;
    }
    const hoursTrimmed = form.opening_hours.trim();
    if (!/^\d{1,2}:\d{2}\s*-\s*\d{1,2}:\d{2}$/.test(hoursTrimmed)) {
      setError(t("settings.openingHoursInvalid"));
      return;
    }
    setSaving(true);
    try {
      const updated = await api.updateVendor(vendorId, {
        name: form.name.trim(),
        opening_hours: hoursTrimmed,
        category: form.category,
        upi_id: form.upi_id.trim(),
        available: form.available,
        is_mobile: form.is_mobile,
      });
      updateProfile(updated);
      setNotice(t("settings.updated"));
    } catch (saveError) {
      setError(saveError.message);
    } finally {
      setSaving(false);
    }
  }

  async function handlePaymentQrUpload(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setError(null);
    setNotice(null);
    setSavingQr(true);
    try {
      const compressed = await compressImageFile(file);
      const updated = await api.uploadVendorPaymentQrFile(vendorId, compressed);
      updateProfile(updated);
      setNotice(t("settings.paymentQrSaved"));
    } catch (uploadError) {
      setError(uploadError.message);
    } finally {
      setSavingQr(false);
    }
  }

  async function handlePaymentQrUrlSave(event) {
    event.preventDefault();
    if (!qrUrlInput.trim()) return;
    setError(null);
    setNotice(null);
    setSavingQr(true);
    try {
      const updated = await api.setVendorPaymentQrUrl(vendorId, qrUrlInput.trim());
      updateProfile(updated);
      setQrUrlInput("");
      setNotice(t("settings.paymentQrSaved"));
    } catch (qrError) {
      setError(qrError.message);
    } finally {
      setSavingQr(false);
    }
  }

  async function handleRemovePaymentQr() {
    setError(null);
    setNotice(null);
    setSavingQr(true);
    try {
      const updated = await api.deleteVendorPaymentQr(vendorId);
      updateProfile(updated);
      setNotice(t("settings.paymentQrRemoved"));
    } catch (removeError) {
      setError(removeError.message);
    } finally {
      setSavingQr(false);
    }
  }

  async function handleUpdateGps() {
    setError(null);
    setNotice(null);
    if (!navigator.geolocation) {
      setError("Geolocation is not supported in this browser.");
      return;
    }
    setLocating(true);
    try {
      const coords = await new Promise((resolve, reject) =>
        navigator.geolocation.getCurrentPosition(
          (pos) => resolve({ lat: pos.coords.latitude, lng: pos.coords.longitude }),
          reject,
          { enableHighAccuracy: true, timeout: 8000 }
        )
      );
      const updated = await api.updateVendor(vendorId, {
        location_lat: Number(coords.lat.toFixed(6)),
        location_lng: Number(coords.lng.toFixed(6)),
      });
      updateProfile(updated);
      setNotice(t("settings.gpsUpdated", { lat: updated.location_lat, lng: updated.location_lng }));
    } catch (gpsError) {
      setError(gpsError.message || "Couldn't read your current GPS location.");
    } finally {
      setLocating(false);
    }
  }

  const storefrontUrl = `${window.location.origin}/customer/main?vendor=${vendorId}`;
  const qrUrl = api.getVendorQrUrl(vendorId, window.location.origin);

  async function handleCopyLink() {
    try {
      await navigator.clipboard.writeText(storefrontUrl);
      setNotice(t("settings.linkCopied"));
    } catch {
      setNotice(storefrontUrl);
    }
  }

  return (
    <div>
      <div className="section-header">
        <div>
          <h3>{t("settings.heading")}</h3>
          <span className="small-note">{t("settings.subheading")}</span>
        </div>
      </div>

      {error && <div className="status-message error" role="alert">{error}</div>}
      {notice && <div className="status-message success" role="status">{notice}</div>}

      <form onSubmit={handleSave} aria-busy={saving}>
        <div className="field-row">
          <div className="field">
            <label htmlFor="settings-name">
              {t("settings.businessName")}
              <span className="req-star" aria-hidden="true">*</span>
            </label>
            <input
              id="settings-name"
              value={form.name}
              onChange={(event) => setForm({ ...form, name: event.target.value })}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="settings-hours">
              {t("settings.openingHours")}
              <span className="req-star" aria-hidden="true">*</span>
            </label>
            <input
              id="settings-hours"
              value={form.opening_hours}
              onChange={(event) => setForm({ ...form, opening_hours: event.target.value })}
              placeholder="09:00-21:00"
              pattern="\d{1,2}:\d{2}\s*-\s*\d{1,2}:\d{2}"
              required
            />
          </div>
          <div className="field">
            <label htmlFor="settings-category">{t("settings.category")}</label>
            <select
              id="settings-category"
              value={form.category}
              onChange={(event) => setForm({ ...form, category: event.target.value })}
            >
              <option value="vegetable">{t("settings.catVeg")}</option>
              <option value="fruits">{t("settings.catFruits")}</option>
              <option value="other">{t("settings.catMixed")}</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="settings-upi">{t("settings.upiId")}</label>
            <input
              id="settings-upi"
              value={form.upi_id}
              onChange={(event) => setForm({ ...form, upi_id: event.target.value })}
              placeholder={t("settings.upiPlaceholder")}
            />
          </div>
        </div>

        <div className="settings-toggles">
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={form.available}
              onChange={(event) => setForm({ ...form, available: event.target.checked })}
            />
            <span>{t("settings.storeOpen")}</span>
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={form.is_mobile}
              onChange={(event) => setForm({ ...form, is_mobile: event.target.checked })}
            />
            <span>{t("settings.mobileCart")}</span>
          </label>
        </div>

        <div className="profile-grid" style={{ margin: "18px 0" }}>
          <div>
            <div className="field-label">{t("settings.contactPhone")}</div>
            <div className="profile-value">{profile?.phone || t("settings.notProvided")}</div>
          </div>
          <div>
            <div className="field-label">{t("settings.cartQrCode")}</div>
            <div className="profile-value">{profile?.cart_qr_code || t("settings.notAssigned")}</div>
          </div>
          <div>
            <div className="field-label">{t("settings.liveGps")}</div>
            <div className="profile-value">
              {profile?.location_lat != null && profile?.location_lng != null
                ? `${profile.location_lat}, ${profile.location_lng}`
                : t("settings.notSet")}
            </div>
          </div>
        </div>

        <div className="button-row">
          <button className="primary" type="submit" disabled={saving}>
            {saving ? t("settings.savingSettings") : t("settings.saveSettings")}
          </button>
          <button
            className="ghost"
            type="button"
            onClick={handleUpdateGps}
            disabled={locating}
          >
            {locating ? t("settings.updatingGps") : t("settings.updateGps")}
          </button>
        </div>
      </form>

      <hr className="divider" />

      <section>
        <div className="section-header">
          <div>
            <h3>{t("settings.paymentQrHeading")}</h3>
            <span className="small-note">{t("settings.paymentQrHint")}</span>
          </div>
        </div>

        <div className="button-row" style={{ marginBottom: "12px" }}>
          <label className="primary" style={{ cursor: savingQr ? "not-allowed" : "pointer" }}>
            {savingQr ? t("gallery.uploading") : `📷 ${t("common.camera")}`}
            <input
              type="file"
              accept="image/*"
              capture="environment"
              onChange={handlePaymentQrUpload}
              disabled={savingQr}
              style={{ display: "none" }}
            />
          </label>
          <label className="ghost camera-trigger" style={{ cursor: savingQr ? "not-allowed" : "pointer" }}>
            🖼️ {t("common.gallery")}
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              onChange={handlePaymentQrUpload}
              disabled={savingQr}
              style={{ display: "none" }}
            />
          </label>
          {profile?.payment_qr_url && (
            <button className="ghost" type="button" onClick={handleRemovePaymentQr} disabled={savingQr}>
              {t("settings.removePaymentQr")}
            </button>
          )}
        </div>

        <form onSubmit={handlePaymentQrUrlSave} className="gallery-form">
          <input
            type="url"
            aria-label={t("settings.paymentQrHeading")}
            placeholder={t("settings.paymentQrUrlPlaceholder")}
            value={qrUrlInput}
            onChange={(event) => setQrUrlInput(event.target.value)}
            required
          />
          <button className="ghost" type="submit" disabled={savingQr}>{t("settings.savePaymentQrUrl")}</button>
        </form>

        {profile?.payment_qr_url && (
          <div className="qr-box">
            <img
              src={api.resolveAssetUrl(profile.payment_qr_url)}
              alt={t("settings.paymentQrHeading")}
              className="payment-qr-img"
            />
          </div>
        )}
      </section>

      <hr className="divider" />

      <section>
        <div className="section-header">
          <div>
            <h3>{t("settings.storefrontQrHeading")}</h3>
            <span className="small-note">{t("settings.storefrontQrSub")}</span>
          </div>
          <button className="ghost" type="button" onClick={handleCopyLink}>
            {t("settings.copyLink")}
          </button>
        </div>
        <div className="qr-box">
          <img src={qrUrl} alt={`QR code for ${profile?.name || "vendor"}`} width={180} height={180} />
        </div>
        <p className="small-note" style={{ marginTop: "8px" }}>{storefrontUrl}</p>
      </section>
    </div>
  );
}
