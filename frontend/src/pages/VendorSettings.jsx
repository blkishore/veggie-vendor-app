import { useEffect, useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../context/AuthContext.jsx";

export default function VendorSettings({ vendorId, profile }) {
  const { updateProfile } = useAuth();
  const [form, setForm] = useState({
    name: profile?.name || "",
    opening_hours: profile?.opening_hours || "09:00-21:00",
    category: profile?.category || "vegetable",
    upi_id: profile?.upi_id || "",
    available: profile?.available ?? true,
    is_mobile: profile?.is_mobile ?? false,
  });
  const [saving, setSaving] = useState(false);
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
    setSaving(true);
    try {
      const updated = await api.updateVendor(vendorId, {
        name: form.name.trim(),
        opening_hours: form.opening_hours.trim(),
        category: form.category,
        upi_id: form.upi_id.trim(),
        available: form.available,
        is_mobile: form.is_mobile,
      });
      updateProfile(updated);
      setNotice("Business settings updated.");
    } catch (saveError) {
      setError(saveError.message);
    } finally {
      setSaving(false);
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
      setNotice(`Updated stall GPS to ${updated.location_lat}, ${updated.location_lng}.`);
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
      setNotice("Storefront link copied to clipboard.");
    } catch {
      setNotice(`Storefront link: ${storefrontUrl}`);
    }
  }

  return (
    <div>
      <div className="section-header">
        <div>
          <h3>Business settings</h3>
          <span className="small-note">Manage your store visibility, hours, and cart details.</span>
        </div>
      </div>

      {error && <div className="status-message error" role="alert">{error}</div>}
      {notice && <div className="status-message success" role="status">{notice}</div>}

      <form onSubmit={handleSave} aria-busy={saving}>
        <div className="field-row">
          <div className="field">
            <label htmlFor="settings-name">Business name</label>
            <input
              id="settings-name"
              value={form.name}
              onChange={(event) => setForm({ ...form, name: event.target.value })}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="settings-hours">Opening hours (24h HH:MM-HH:MM)</label>
            <input
              id="settings-hours"
              value={form.opening_hours}
              onChange={(event) => setForm({ ...form, opening_hours: event.target.value })}
              placeholder="09:00-21:00"
              required
            />
          </div>
          <div className="field">
            <label htmlFor="settings-category">Category</label>
            <select
              id="settings-category"
              value={form.category}
              onChange={(event) => setForm({ ...form, category: event.target.value })}
            >
              <option value="vegetable">Vegetables</option>
              <option value="fruits">Fruits</option>
              <option value="other">Mixed produce</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="settings-upi">UPI ID (for customer pay links)</label>
            <input
              id="settings-upi"
              value={form.upi_id}
              onChange={(event) => setForm({ ...form, upi_id: event.target.value })}
              placeholder="e.g. stallname@upi"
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
            <span>Store is open and accepting orders</span>
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={form.is_mobile}
              onChange={(event) => setForm({ ...form, is_mobile: event.target.checked })}
            />
            <span>Mobile cart vendor</span>
          </label>
        </div>

        <div className="profile-grid" style={{ margin: "18px 0" }}>
          <div>
            <div className="field-label">Contact phone</div>
            <div className="profile-value">{profile?.phone || "Not provided"}</div>
          </div>
          <div>
            <div className="field-label">Cart QR code</div>
            <div className="profile-value">{profile?.cart_qr_code || "Not assigned"}</div>
          </div>
          <div>
            <div className="field-label">Live GPS coordinates</div>
            <div className="profile-value">
              {profile?.location_lat != null && profile?.location_lng != null
                ? `${profile.location_lat}, ${profile.location_lng}`
                : "Not set"}
            </div>
          </div>
        </div>

        <div className="button-row">
          <button className="primary" type="submit" disabled={saving}>
            {saving ? "Saving settings…" : "Save settings"}
          </button>
          <button
            className="ghost"
            type="button"
            onClick={handleUpdateGps}
            disabled={locating}
          >
            {locating ? "Updating GPS…" : "Update stall GPS from current location"}
          </button>
        </div>
      </form>

      <hr className="divider" />

      <section>
        <div className="section-header">
          <div>
            <h3>Storefront QR code</h3>
            <span className="small-note">Print and stick this on your cart so customers jump straight to your produce list.</span>
          </div>
          <button className="ghost" type="button" onClick={handleCopyLink}>
            Copy storefront link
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
