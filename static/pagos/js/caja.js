/* Conteo informativo en centavos enteros; el servidor recalcula y autoriza. */
(() => {
  "use strict";
  const count = document.querySelector("[data-caja-arqueo]");
  if (count) {
    const cents = raw => {
      if (!/^\d+(?:\.\d{1,2})?$/.test(String(raw || ""))) return null;
      const [whole, decimals = ""] = String(raw).split(".");
      return BigInt(whole) * 100n + BigInt(decimals.padEnd(2, "0"));
    };
    const money = value => {
      const absolute = value < 0n ? -value : value;
      return `${value < 0n ? "\u2212" : ""}Q${absolute / 100n}.${String(absolute % 100n).padStart(2, "0")}`;
    };
    const rows = [...count.querySelectorAll("[data-denomination-row]")];
    const expected = cents(count.dataset.esperado);
    const outputs = {
      BILLETE: document.getElementById("caja-total-billetes"),
      MONEDA: document.getElementById("caja-total-monedas"),
      total: document.getElementById("caja-total-contado"),
      difference: document.getElementById("caja-count-difference"),
      result: document.getElementById("caja-count-result"),
    };
    const invalid = document.getElementById("caja-count-invalid");
    const update = () => {
      const totals = { BILLETE: 0n, MONEDA: 0n };
      let valid = expected !== null;
      rows.forEach(row => {
        const input = row.querySelector("input");
        const raw = input.value.trim();
        const amount = raw === "" ? 0n : /^\d+$/.test(raw) ? BigInt(raw) : null;
        const rowValid = amount !== null && amount <= 1000000000n && !input.validity.badInput;
        const subtotal = row.querySelector("[data-denomination-subtotal]");
        if (!rowValid) { valid = false; subtotal.textContent = "\u2014"; return; }
        const value = BigInt(row.dataset.centavos) * amount;
        totals[row.dataset.tipo] += value;
        subtotal.textContent = money(value);
      });
      invalid.hidden = valid;
      if (!valid) {
        Object.values(outputs).forEach(output => { output.textContent = "\u2014"; });
        outputs.result.classList.remove("caja-count-balanced", "caja-count-shortage", "caja-count-surplus");
        return;
      }
      const total = totals.BILLETE + totals.MONEDA;
      const difference = total - expected;
      outputs.BILLETE.textContent = money(totals.BILLETE);
      outputs.MONEDA.textContent = money(totals.MONEDA);
      outputs.total.textContent = money(total);
      outputs.difference.textContent = money(difference);
      outputs.result.textContent = difference > 0n ? "Sobrante" : difference < 0n ? "Faltante" : "Cuadrado";
      outputs.result.classList.remove("caja-count-balanced", "caja-count-shortage", "caja-count-surplus");
      outputs.result.classList.add(difference > 0n ? "caja-count-surplus" : difference < 0n ? "caja-count-shortage" : "caja-count-balanced");
    };
    count.addEventListener("input", event => {
      if (event.target.closest("[data-denomination-row]")) update();
    });
    update();
  }
  document.querySelectorAll("[data-caja-submit]").forEach(form => {
    const button = form.querySelector('[type="submit"]'), label = button.textContent;
    form.addEventListener("submit", event => {
      if (!form.checkValidity()) return;
      if (form.dataset.submitting === "true") { event.preventDefault(); return; }
      form.dataset.submitting = "true"; button.disabled = true; button.textContent = "Procesando\u2026";
    });
    window.addEventListener("pageshow", () => {
      form.dataset.submitting = "false"; button.disabled = false; button.textContent = label;
    });
  });
})();
