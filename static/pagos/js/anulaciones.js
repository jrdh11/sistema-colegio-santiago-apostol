/* Evita reenvíos accidentales; la idempotencia se valida en el servidor. */
(() => {
  "use strict";
  document.querySelectorAll("[data-annulment-submit]").forEach(form => {
    const button = form.querySelector('[type="submit"]'), label = button.textContent;
    form.addEventListener("submit", event => {
      if (!form.checkValidity()) return;
      if (form.dataset.submitting === "true") { event.preventDefault(); return; }
      form.dataset.submitting = "true"; button.disabled = true; button.textContent = "Procesando…";
    });
    window.addEventListener("pageshow", () => {
      form.dataset.submitting = "false"; button.disabled = false; button.textContent = label;
    });
  });
})();
