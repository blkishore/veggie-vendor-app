export async function compressImageFile(file, maxWidth = 1200, quality = 0.82) {
  if (!file || !file.type?.startsWith("image/") || typeof createImageBitmap === "undefined") {
    return file;
  }
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, maxWidth / bitmap.width);
    const width = Math.max(1, Math.round(bitmap.width * scale));
    const height = Math.max(1, Math.round(bitmap.height * scale));
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(bitmap, 0, 0, width, height);
    bitmap.close();
    const blob = await new Promise((resolve) =>
      canvas.toBlob(resolve, "image/jpeg", quality)
    );
    if (!blob) return file;
    const safeBase = (file.name || "photo").replace(/\.[^.]+$/, "");
    return new File([blob], `${safeBase}.jpg`, { type: "image/jpeg" });
  } catch {
    return file;
  }
}
