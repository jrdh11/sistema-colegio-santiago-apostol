/* Conteo informativo en centavos; el servidor vuelve a calcular y autorizar. */
(() => {
  "use strict";
  const cents = raw => {
    if (!/^\d+(?:\.\d{1,2})?$/.test(String(raw || ""))) return null;
    const [whole, decimals = ""] = String(raw).split(".");
    const value = Number(whole) * 100 + Number(decimals.padEnd(2, "0"));
    return Number.isSafeInteger(value) ? value : null;
  };
  const count = document.querySelector("[data-caja-arqueo]");
  if (count) {
    const input = count.elements.namedItem("total_contado"), expected = cents(count.dataset.esperado);
    const output = document.getElementById("caja-count-difference");
    const update = () => {
      const actual = cents(input.value);
      if (actual === null || expected === null) { output.textContent = "Ingresa el efectivo contado"; return; }
      const difference = actual - expected, absolute = Math.abs(difference);
      const state = difference > 0 ? "Sobrante" : difference < 0 ? "Faltante" : "Cuadrado";
      output.textContent = `${difference < 0 ? "−" : ""}Q${Math.floor(absolute / 100)}.${String(absolute % 100).padStart(2, "0")} · ${state}`;
    };
    input.addEventListener("input", update); update();
  }
  document.querySelectorAll("[data-caja-submit]").forEach(form => {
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
