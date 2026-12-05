/**
 * Shrink a photo on the phone before upload: longest side 1024px, JPEG quality 0.7.
 * A 3-4 MB camera photo usually becomes 100-250 KB, which matters on 2G/3G.
 * @param {File} file
 * @returns {Promise<{blob: Blob, originalKb: number, compressedKb: number, url: string}>}
 */
export async function compressImage(file, maxSide = 1024, quality = 0.7) {
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
  const w = Math.round(bitmap.width * scale);
  const h = Math.round(bitmap.height * scale);

  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  canvas.getContext("2d").drawImage(bitmap, 0, 0, w, h);
  bitmap.close?.();

  const blob = await new Promise((resolve, reject) =>
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("Could not compress image"))), "image/jpeg", quality)
  );
  return {
    blob,
    originalKb: Math.round(file.size / 1024),
    compressedKb: Math.round(blob.size / 1024),
    url: URL.createObjectURL(blob),
  };
}
