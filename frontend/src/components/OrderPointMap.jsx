import { useLanguage } from "../context/LanguageContext.jsx";

const DELIVERY_STEPS = ["placed", "accepted", "packing", "out_for_delivery", "delivered"];
const PICKUP_STEPS = ["placed", "accepted", "packing", "ready_for_pickup", "delivered"];

/**
 * Connected milestone point-map tracker (`placed` -> `accepted` -> `packing` -> `ready`/`out` -> `delivered`).
 * Vendors can click upcoming stations when `interactive` is true.
 */
export default function OrderPointMap({
  mode = "pickup",
  stage = "placed",
  status = "pending",
  interactive = false,
  busyStage = null,
  disabled = false,
  onSelectStage,
}) {
  const { t } = useLanguage();
  if (status === "cancelled" || stage === "cancelled") {
    return null;
  }

  const steps = mode === "delivery" ? DELIVERY_STEPS : PICKUP_STEPS;
  const normalizedStage =
    status === "fulfilled"
      ? "delivered"
      : stage && steps.includes(stage)
        ? stage
        : status === "accepted"
          ? "accepted"
          : "placed";
  const currentIdx = Math.max(0, steps.indexOf(normalizedStage));
  const fillPct = Math.round((currentIdx / Math.max(steps.length - 1, 1)) * 100);

  return (
    <div className="point-map" role="list" aria-label={t("tracking.progressLabel")}>
      <div className="point-map-rail" aria-hidden="true">
        <div className="point-map-rail-fill" style={{ width: `${fillPct}%` }} />
      </div>
      {steps.map((stepKey, idx) => {
        const done = currentIdx >= idx;
        const isCurrent = currentIdx === idx;
        const isBusy = busyStage === stepKey;
        const clickable =
          interactive &&
          typeof onSelectStage === "function" &&
          status === "accepted" &&
          (stepKey === "packing" || stepKey === "out_for_delivery" || stepKey === "ready_for_pickup");

        return (
          <div
            key={stepKey}
            role="listitem"
            className={`point-map-node${done ? " done" : ""}${isCurrent ? " current" : ""}${clickable ? " clickable" : ""}`}
          >
            {clickable ? (
              <button
                type="button"
                className="point-map-dot-btn"
                disabled={disabled || isBusy}
                aria-label={t(`tracking.stage.${stepKey}`)}
                aria-current={isCurrent ? "step" : undefined}
                onClick={() => onSelectStage(stepKey)}
              >
                {isBusy ? (
                  <span className="loading-spinner inline-spinner" aria-hidden="true" />
                ) : done ? (
                  "✓"
                ) : (
                  idx + 1
                )}
              </button>
            ) : (
              <span
                className="point-map-dot"
                aria-current={isCurrent ? "step" : undefined}
              >
                {done ? "✓" : idx + 1}
              </span>
            )}
            <span className="point-map-label">{t(`tracking.stage.${stepKey}`)}</span>
          </div>
        );
      })}
    </div>
  );
}
