export const LANGUAGES = [
  { code: "en", label: "EN" },
  { code: "ta", label: "தமிழ்" },
  { code: "hi", label: "हिन्दी" },
];

export function getLocalizedName(item, lang) {
  if (!item) return "";
  const en = item.product_name || item.product || item.name || "";
  const ta = item.product_name_ta || item.product_ta || item.name_ta;
  const hi = item.product_name_hi || item.product_hi || item.name_hi;

  if (lang === "ta" && ta) return `${ta} (${en})`;
  if (lang === "hi" && hi) return `${hi} (${en})`;
  return en;
}
