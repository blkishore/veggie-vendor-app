import { Link } from "react-router-dom";
import AppHeader from "../components/AppHeader.jsx";
import { useAuth } from "../context/AuthContext.jsx";

export default function LegalPage({ kind = "deletion" }) {
  const { auth, logout } = useAuth();
  const isPrivacy = kind === "privacy";

  return (
    <div className="app-shell">
      <AppHeader user={auth?.user} onLogout={logout} />
      <main>
        <section className="card task-surface" style={{ maxWidth: "780px", margin: "12px auto" }}>
          <span className="section-kicker">{isPrivacy ? "Privacy" : "Data Deletion"}</span>
          <h2>{isPrivacy ? "Veggie Vendor Privacy Policy" : "Veggie Vendor Data Deletion Instructions"}</h2>

          {isPrivacy ? (
            <>
              <p className="helper-text">
                Veggie Vendor collects only the information needed to operate local produce stalls, orders,
                inventory logs, and delivery/pickup alerts:
              </p>
              <ul>
                <li><strong>Account details:</strong> Name, phone number, role (vendor or customer), and stall details.</li>
                <li><strong>Orders &amp; Ledger:</strong> Orders, pre-orders, stock logs, and optional payment/credit notes.</li>
                <li><strong>Media &amp; Voice:</strong> Photos and voice clips uploaded voluntarily for stall listings, mandi bill scans, or voice-to-list transcription.</li>
                <li><strong>Notifications:</strong> Optional device push tokens and WhatsApp/SMS delivery alerts.</li>
              </ul>
              <p>
                We never sell personal data to third parties. To request deletion of your account and data at any time,
                follow the steps on the <Link to="/data-deletion">Data Deletion Instructions</Link> page.
              </p>
            </>
          ) : (
            <>
              <p className="helper-text">
                You may request permanent deletion of your Veggie Vendor account and all associated personal data
                (profile, phone number, orders, messages, saved photos, and notification tokens) at any time.
              </p>
              <ol>
                <li>
                  <strong>In-App Request:</strong> Sign in, open <Link to="/support">Support &amp; Feedback</Link>, select
                  <em> Account Support</em>, and submit <em>"Delete my account and data"</em> along with your registered
                  phone number and role (Customer or Vendor).
                </li>
                <li>
                  <strong>Direct Request:</strong> If you cannot access the app (or used WhatsApp notifications), message
                  our support channel with your registered phone number requesting data deletion.
                </li>
                <li>
                  <strong>Processing Time:</strong> Verified deletion requests purge your SQL and cloud profile records,
                  notification tokens, and uploaded media within <strong>7 days</strong>.
                </li>
              </ol>
            </>
          )}
        </section>
      </main>
    </div>
  );
}
