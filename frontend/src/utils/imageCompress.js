export async function compressImageFile(file, maxWidth = 1200, quality = 0.82) {
  if (!file) return file;
  const safeBase = ((file.name || "photo").replace(/\.[^.]+$/, "")) || "photo";

  async function canvasToJpeg(source, width, height) {
    const scale = Math.min(1, maxWidth / Math.max(width, 1));
    const outW = Math.max(1, Math.round(width * scale));
    const outH = Math.max(1, Math.round(height * scale));
    const canvas = document.createElement("canvas");
    canvas.width = outW;
    canvas.height = outH;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(source, 0, 0, outW, outH);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
    if (!blob) return null;
    return new File([blob], `${safeBase}.jpg`, { type: "image/jpeg" });
  }

  try {
    if (typeof createImageBitmap !== "undefined") {
      const bitmap = await createImageBitmap(file);
      try {
        const converted = await canvasToJpeg(bitmap, bitmap.width, bitmap.height);
        if (converted) return converted;
      } finally {
        bitmap.close?.();
      }
    }
  } catch {
    // Fall back to HTMLImageElement below for Android content URIs / empty mime types
  }

  if (typeof Image !== "undefined" && typeof URL !== "undefined") {
    try {
      const objectUrl = URL.createObjectURL(file);
      try {
        const img = await new Promise((resolve, reject) => {
          const el = new Image();
          el.onload = () => resolve(el);
          el.onerror = reject;
          el.src = objectUrl;
        });
        const converted = await canvasToJpeg(img, img.naturalWidth || img.width, img.naturalHeight || img.height);
        if (converted) return converted;
      } finally {
        URL.revokeObjectURL(objectUrl);
      }
    } catch {
      // Return original file as last resort
    }
  }

  return file;
}
