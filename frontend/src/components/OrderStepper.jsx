import { useNavigate } from "react-router-dom";
import { useLanguage } from "../context/LanguageContext.jsx";

export default function OrderStepper({ activeStep = 1, canVisitCart = false, canVisitPayment = false, hasBill = false }) {
  const { t } = useLanguage();
  const navigate = useNavigate();

  const steps = [
    { num: 1, key: "flow.stepShop", icon: "🛍️", path: "/customer/main", enabled: true },
    { num: 2, key: "flow.stepCart", icon: "🧺", path: "/customer/cart", enabled: canVisitCart || activeStep >= 2 },
    { num: 3, key: "flow.stepPayment", icon: "💳", path: "/customer/payment", enabled: canVisitPayment || activeStep >= 3 },
    { num: 4, key: "flow.stepBill", icon: "🧾", path: "/customer/bill", enabled: hasBill || activeStep === 4 },
  ];

  return (
    <nav className="order-stepper" aria-label={t("flow.stepperAria")}>
      {steps.map((step, idx) => {
        const done = activeStep > step.num;
        const current = activeStep === step.num;
        const clickable = step.enabled && !current && activeStep < 4;
        return (
          <div key={step.num} className="order-stepper-item">
            <button
              type="button"
              className={`order-stepper-btn${current ? " is-current" : ""}${done ? " is-done" : ""}`}
              disabled={!clickable}
              onClick={() => clickable && navigate(step.path)}
            >
              <span className="order-stepper-dot" aria-hidden="true">
                {done ? "✓" : step.icon}
              </span>
              <span className="order-stepper-label">{t(step.key)}</span>
            </button>
            {idx < steps.length - 1 && (
              <span className={`order-stepper-line${done ? " is-done" : ""}`} aria-hidden="true" />
            )}
          </div>
        );
      })}
    </nav>
  );
}
