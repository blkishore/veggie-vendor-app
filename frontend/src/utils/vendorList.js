/**
 * Merge all database vendors with optional nearby distance metadata without dropping any DB vendors.
 * Nearby vendors (with numeric distance_km) sort first by distance, followed by remaining DB vendors.
 */
export function mergeAndSortVendors(allVendors = [], nearbyVendors = []) {
  const byId = new Map();

  for (const raw of Array.isArray(nearbyVendors) ? nearbyVendors : []) {
    if (!raw || raw.id == null) continue;
    byId.set(String(raw.id), { ...raw });
  }

  const merged = [];
  const seen = new Set();

  for (const raw of Array.isArray(allVendors) ? allVendors : []) {
    if (!raw || raw.id == null) continue;
    const key = String(raw.id);
    seen.add(key);
    const nearby = byId.get(key);
    merged.push(
      nearby
        ? {
            ...raw,
            distance_km: nearby.distance_km ?? raw.distance_km ?? null,
            open_now: nearby.open_now ?? raw.open_now,
          }
        : { ...raw }
    );
  }

  for (const [key, nearby] of byId.entries()) {
    if (!seen.has(key)) {
      merged.push(nearby);
    }
  }

  return merged.sort((a, b) => {
    const aHasDist = typeof a.distance_km === "number" && Number.isFinite(a.distance_km);
    const bHasDist = typeof b.distance_km === "number" && Number.isFinite(b.distance_km);
    if (aHasDist && bHasDist && a.distance_km !== b.distance_km) {
      return a.distance_km - b.distance_km;
    }
    if (aHasDist !== bHasDist) return aHasDist ? -1 : 1;

    const aAvail = a.available !== false ? 0 : 1;
    const bAvail = b.available !== false ? 0 : 1;
    if (aAvail !== bAvail) return aAvail - bAvail;

    return String(a.name || "").localeCompare(String(b.name || ""));
  });
}
