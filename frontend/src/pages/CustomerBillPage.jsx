import { useNavigate } from "react-router-dom";
import DigitalBillCard from "../components/DigitalBillCard.jsx";
import OrderStepper from "../components/OrderStepper.jsx";
import { useCustomerCart } from "../context/CustomerCartContext.jsx";
import { useLanguage } from "../context/LanguageContext.jsx";

export default function CustomerBillPage() {
  const { t } = useLanguage();
  const navigate = useNavigate();
  const { latestBill, setLatestBill, checkoutDetails } = useCustomerCart();

  return (
    <main>
      <OrderStepper activeStep={4} hasBill={Boolean(latestBill)} />

      {!latestBill ? (
        <section className="card" style={{ textAlign: "center", padding: "36px 20px" }}>
          <div style={{ fontSize: "40px", marginBottom: "8px" }}>🧾</div>
          <h3>{t("bill.noActiveBill")}</h3>
          <p className="helper-text">{t("customer.selectedWillAppear")}</p>
          <button
            type="button"
            className="primary"
            style={{ width: "auto" }}
            onClick={() => navigate("/customer/main")}
          >
            🛍️ {t("cart.browseStore")}
          </button>
        </section>
      ) : (
        <DigitalBillCard
          bill={latestBill}
          buyerName={checkoutDetails.customerName}
          onStartAnother={() => {
            setLatestBill(null);
            navigate("/customer/main");
          }}
        />
      )}
    </main>
  );
}
