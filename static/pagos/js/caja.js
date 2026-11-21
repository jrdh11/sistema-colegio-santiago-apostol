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
    const withdrawal = count.querySelector("[data-caja-retiro]");
    const withdrawalToggle = withdrawal?.querySelector('[name="retirar_deposito"]');
    const withdrawalFields = withdrawal?.querySelector("[data-caja-retiro-fields]");
    const withdrawalAmount = withdrawal?.querySelector('[name="monto_retiro"]');
    const withdrawalBank = withdrawal?.querySelector('[name="entidad_financiera"]');
    const withdrawalNote = withdrawal?.querySelector('[name="observaciones_retiro"]');
    const withdrawalLimit = withdrawal?.querySelector("[data-caja-retiro-maximo]");
    const withdrawalUnavailable = withdrawal?.querySelector("[data-caja-retiro-no-disponible]");
    let withdrawalChoiceEdited = count.dataset.cajaPosted === "true";
    let withdrawalAmountEdited = count.dataset.cajaPosted === "true";
    const withdrawalSummary = withdrawal ? {
      counted: withdrawal.querySelector("[data-caja-contado-resumen]"),
      amount: withdrawal.querySelector("[data-caja-retiro-resumen]"),
      remaining: withdrawal.querySelector("[data-caja-restante-resumen]"),
    } : null;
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
        if (withdrawalSummary) Object.values(withdrawalSummary).forEach(output => { output.textContent = "\u2014"; });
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
      if (withdrawalSummary) {
        const maximum = (total < expected ? total : expected) - 50000n;
        const available = maximum > 0n ? maximum : 0n;
        withdrawalAmount.max = `${available / 100n}.${String(available % 100n).padStart(2, "0")}`;
        withdrawalLimit.textContent = money(available);
        withdrawalUnavailable.hidden = available > 0n;
        if (available === 0n) {
          withdrawalToggle.checked = false;
          withdrawalFields.hidden = true;
          withdrawalAmount.value = "";
          withdrawalAmountEdited = false;
          withdrawalBank.value = "";
          withdrawalNote.value = "";
        } else if (!withdrawalChoiceEdited) {
          withdrawalToggle.checked = true;
          withdrawalFields.hidden = false;
        }
        if (withdrawalToggle.checked && !withdrawalAmountEdited) {
          withdrawalAmount.value = withdrawalAmount.max;
        }
        if (withdrawalToggle.checked && !withdrawalBank.value) {
          withdrawalBank.value = withdrawalBank.querySelector('option:not([value=""])')?.value || "";
        }
        withdrawalAmount.required = withdrawalToggle.checked;
        withdrawalBank.required = withdrawalToggle.checked;
        const amount = withdrawalToggle.checked ? cents(withdrawalAmount.value) : 0n;
        withdrawalSummary.counted.textContent = money(total);
        withdrawalSummary.amount.textContent = amount === null ? "\u2014" : money(amount);
        withdrawalSummary.remaining.textContent = amount === null ? "\u2014" : money(total - amount);
      }
    };
    count.addEventListener("input", event => {
      if (event.target === withdrawalAmount) withdrawalAmountEdited = true;
      if (event.target.closest("[data-denomination-row]") || event.target === withdrawalAmount) update();
    });
    if (withdrawalToggle) {
      const toggleWithdrawal = () => {
        withdrawalChoiceEdited = true;
        if (withdrawalToggle.checked) withdrawalAmountEdited = false;
        withdrawalFields.hidden = !withdrawalToggle.checked;
        withdrawalAmount.required = withdrawalToggle.checked;
        withdrawalBank.required = withdrawalToggle.checked;
        if (!withdrawalToggle.checked) {
          withdrawalAmount.value = "";
          withdrawalBank.value = "";
          withdrawalNote.value = "";
        }
        update();
      };
      withdrawalToggle.addEventListener("change", toggleWithdrawal);
      withdrawalFields.hidden = !withdrawalToggle.checked;
      withdrawalAmount.required = withdrawalToggle.checked;
      withdrawalBank.required = withdrawalToggle.checked;
    }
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
