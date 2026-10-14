/* Previsualización en centavos; el servidor valida autorización y saldo. */
(() => {
  "use strict";
  const form = document.querySelector("[data-monthly-preview]");
  const cents = raw => {
    if (!/^\d+(?:\.\d{1,2})?$/.test(String(raw || ""))) return null;
    const [whole, decimals = ""] = String(raw).split(".");
    const value = Number(whole) * 100 + Number(decimals.padEnd(2, "0"));
    return Number.isSafeInteger(value) ? value : null;
  };
  if (form) {
    const balance = cents(form.dataset.saldo), input = form.elements.namedItem("monto");
    const output = document.getElementById("monthly-preview-balance");
    const update = () => {
      const amount = cents(input.value), remaining = amount === null || balance === null ? balance : balance - amount;
      output.textContent = remaining === null || remaining < 0 ? "Revisa el importe"
        : `Q${Math.floor(remaining / 100)}.${String(remaining % 100).padStart(2, "0")}`;
    };
    input.addEventListener("input", update); update();
  }
  document.querySelectorAll("[data-monthly-submit]").forEach(current => {
    const button = current.querySelector('[type="submit"]'), label = button.textContent;
    current.addEventListener("submit", event => {
      if (!current.checkValidity()) return;
      if (current.dataset.submitting === "true") { event.preventDefault(); return; }
      current.dataset.submitting = "true"; button.disabled = true; button.textContent = "Procesando…";
    });
    window.addEventListener("pageshow", () => {
      current.dataset.submitting = "false"; button.disabled = false; button.textContent = label;
    });
  });
})();
