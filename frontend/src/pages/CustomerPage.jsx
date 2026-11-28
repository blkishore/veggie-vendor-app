import { useNavigate, useOutletContext } from "react-router-dom";
import BuyerList from "./BuyerList.jsx";
import { useLanguage } from "../context/LanguageContext.jsx";

export default function CustomerPage() {
  const { auth } = useOutletContext() || {};
  const { t } = useLanguage();
  const navigate = useNavigate();
  const buyer = auth?.profile;

  if (!buyer?.id) {
    return (
      <main>
        <div className="card">
          <h2>{t("guard.customerUnavailable")}</h2>
          <p className="helper-text">{t("guard.customerUnavailableDesc")}</p>
          <button className="primary" type="button" onClick={() => navigate("/")}>
            {t("common.returnHome")}
          </button>
        </div>
      </main>
    );
  }

  return (
    <main>
      <BuyerList
        vendorId={buyer.preferred_vendor_id}
        buyerId={buyer.id}
        buyerName={buyer.name || auth.user.name}
      />
    </main>
  );
}
