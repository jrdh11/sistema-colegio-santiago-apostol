/* Los importes aquí son informativos; el servidor confirma cada saldo. */
(() => {
  "use strict";
  const print = document.querySelector("[data-print-receipt]");
  if (print) print.addEventListener("click", () => window.print());
  const form = document.querySelector("[data-payment-form]");
  if (!form) return;
  const input = form.elements.namedItem("monto"), output = document.getElementById("payment-remaining");
  const cents = raw => {
    if (!/^\d+(?:\.\d{1,2})?$/.test(String(raw || ""))) return null;
    const [whole, decimals = ""] = String(raw).split(".");
    const value = Number(whole) * 100 + Number(decimals.padEnd(2, "0"));
    return Number.isSafeInteger(value) ? value : null;
  };
  const display = value => `Q${Math.floor(value / 100)}.${String(value % 100).padStart(2, "0")}`;
  const balance = cents(form.dataset.saldo);
  const update = () => {
    const amount = cents(input.value), remaining = balance !== null && amount !== null ? balance - amount : balance;
    if (output) output.textContent = remaining !== null && remaining >= 0 ? display(remaining) : "Revisa el importe";
  };
  input.addEventListener("input", update); update();
  const submit = form.querySelector("[data-payment-submit]"), label = submit ? submit.textContent : "";
  form.addEventListener("submit", event => {
    if (!form.checkValidity()) return;
    if (form.dataset.submitting === "true") { event.preventDefault(); return; }
    form.dataset.submitting = "true";
    if (submit) { submit.disabled = true; submit.textContent = "Confirmando…"; }
  });
  window.addEventListener("pageshow", () => {
    form.dataset.submitting = "false";
    if (submit) { submit.disabled = false; submit.textContent = label; }
  });
})();
