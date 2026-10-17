"use strict";
(() => {
  const form = document.querySelector("[data-identity-form]");
  if (!form) return;
  const input = form.querySelector('input[type="file"]');
  const preview = form.querySelector("[data-identity-preview]");
  const image = form.querySelector("[data-identity-preview-image]");
  const error = form.querySelector("[data-identity-preview-error]");
  let previewUrl;
  const clearPreview = () => {
    preview.hidden = true;
    image.onload = null;
    image.onerror = null;
    image.removeAttribute("src");
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = undefined;
    error.hidden = true;
    error.textContent = "";
  };
  input.addEventListener("change", () => {
    clearPreview();
    form.querySelector('input[name="confirmar"]').checked = false;
    const file = input.files[0];
    if (!file) return;
    if (!["image/png", "image/jpeg"].includes(file.type) || file.size > 2 * 1024 * 1024) {
      error.textContent = "Selecciona una imagen PNG o JPEG de hasta 2 MiB.";
      error.hidden = false;
      return;
    }
    previewUrl = URL.createObjectURL(file);
    image.onload = () => {
      if (image.naturalWidth > 4096 || image.naturalHeight > 4096 || image.naturalWidth * image.naturalHeight > 8000000) {
        clearPreview();
        error.textContent = "La imagen supera las dimensiones permitidas: 4096 píxeles por lado y 8 millones de píxeles en total.";
        error.hidden = false;
        return;
      }
      preview.hidden = false;
    };
    image.onerror = () => {
      clearPreview();
      error.textContent = "No se pudo mostrar esta imagen. Selecciona un PNG o JPEG válido.";
      error.hidden = false;
    };
    image.src = previewUrl;
  });
  window.addEventListener("pagehide", clearPreview);
})();
