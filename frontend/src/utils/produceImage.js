export function buildDefaultProduceImagePath(item, { svgOnly = false } = {}) {
  const name = (
    item?.product_name ||
    item?.product ||
    item?.name ||
    "Fresh Produce"
  ).trim();
  const category = (item?.category || "vegetable").trim().toLowerCase() || "vegetable";
  const params = new URLSearchParams({ name, category });
  if (svgOnly) params.set("format", "svg");
  return `/api/produce-image?${params.toString()}`;
}

export function resolveProduceImageUrl(item, resolveAssetUrl = (u) => u) {
  const candidate =
    item?.image_url ||
    item?.effective_image_url ||
    item?.default_image_url ||
    buildDefaultProduceImagePath(item);
  return resolveAssetUrl(candidate);
}

export function handleProduceImageError(event, item, resolveAssetUrl = (u) => u) {
  const img = event?.currentTarget;
  if (!img || img.dataset?.fallbackApplied === "1") return;
  if (img.dataset) {
    img.dataset.fallbackApplied = "1";
  }
  img.src = resolveAssetUrl(buildDefaultProduceImagePath(item, { svgOnly: true }));
}
