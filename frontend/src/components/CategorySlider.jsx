import { useLanguage } from "../context/LanguageContext.jsx";

/**
 * Animated 2-place category slider separating Vegetables and Fruits cleanly,
 * with an optional All pill so essentials (e.g. eggs/milk) remain 1 tap away.
 */
export default function CategorySlider({
  value = "all",
  onChange,
  counts = {},
  showAll = true,
  allowEssentials = false,
  ariaLabel,
}) {
  const { t } = useLanguage();
  const vegCount = counts.vegetable ?? counts.vegetables ?? null;
  const fruitCount = counts.fruits ?? counts.fruit ?? null;
  const essentialsCount = counts.essentials ?? null;
  const totalCount =
    counts.all ??
    (vegCount !== null || fruitCount !== null
      ? Number(vegCount || 0) + Number(fruitCount || 0) + Number(essentialsCount || 0)
      : null);

  const isFruit = value === "fruits";
  const sliderActive = value === "vegetable" || value === "fruits";

  return (
    <div className="cat-slider-wrap" role="group" aria-label={ariaLabel || t("products.categorySliderAria")}>
      {showAll && (
        <button
          type="button"
          className={`cat-all-pill${value === "all" ? " is-active" : ""}`}
          onClick={() => onChange?.("all")}
        >
          ✨ {t("products.categoryAll")}
          {totalCount !== null ? ` (${totalCount})` : ""}
        </button>
      )}
      <div
        className={`cat-slider${isFruit ? " is-fruits" : ""}${sliderActive ? " has-selection" : ""}`}
        role="tablist"
        aria-label={ariaLabel || t("products.categorySliderAria")}
      >
        <span className="cat-slider-thumb" aria-hidden="true" />
        <button
          type="button"
          role="tab"
          aria-selected={value === "vegetable"}
          className={`cat-slider-option${value === "vegetable" ? " is-active" : ""}`}
          onClick={() => onChange?.("vegetable")}
        >
          <span aria-hidden="true">🥬</span>
          <span>
            {t("products.cat.vegetable")}
            {vegCount !== null ? ` (${vegCount})` : ""}
          </span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={value === "fruits"}
          className={`cat-slider-option${value === "fruits" ? " is-active" : ""}`}
          onClick={() => onChange?.("fruits")}
        >
          <span aria-hidden="true">🍎</span>
          <span>
            {t("products.cat.fruits")}
            {fruitCount !== null ? ` (${fruitCount})` : ""}
          </span>
        </button>
      </div>
      {(allowEssentials || (essentialsCount !== null && essentialsCount > 0)) && (
        <button
          type="button"
          className={`cat-all-pill${value === "essentials" ? " is-active" : ""}`}
          onClick={() => onChange?.("essentials")}
        >
          🥚 {t("products.cat.essentials")}
          {essentialsCount !== null ? ` (${essentialsCount})` : ""}
        </button>
      )}
    </div>
  );
}
