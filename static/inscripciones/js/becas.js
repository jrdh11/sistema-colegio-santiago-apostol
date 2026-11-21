"use strict";
document.addEventListener("DOMContentLoaded", () => {
  const control = document.getElementById("id_estudiante_becado");
  const campos = document.querySelector("[data-beca-interna]");
  if (!campos) return;
  const radios = [...campos.querySelectorAll('[name="beca_modalidad"], [name="modalidad"]')];
  const porcentaje = campos.querySelector('[name="beca_porcentaje"], [name="porcentaje"]');
  const monto = campos.querySelector('[name="beca_monto_fijo"], [name="monto_fijo"]');
  const inicio = campos.querySelector('[name="beca_mes_inicial"]');
  const fin = campos.querySelector('[name="beca_mes_final"]');
  const motivo = campos.querySelector('[name="beca_motivo"]');
  const oferta = document.querySelector('[name="oferta"]');
  const ofertas = JSON.parse(document.getElementById("academic-offers-data")?.textContent || "[]");
  const centavos = valor => {
    const [entero, fraccion = ""] = String(valor).split(".");
    return Number(entero) * 100 + Number((fraccion + "00").slice(0, 2));
  };
  const tarifa = () => {
    if (oferta) {
      const fila = ofertas.find(item => String(item.id) === oferta.value);
      return fila ? centavos(fila.tarifa.mensualidad) : 0;
    }
    return centavos(campos.dataset.becaTarifa || "0");
  };
  const actualizar = () => {
    const visible = !control || control.checked;
    campos.hidden = !visible;
    const modalidad = radios.find(input => input.checked)?.value || "";
    campos.querySelectorAll("input,select,textarea").forEach(input => {
      input.disabled = !visible;
    });
    radios.forEach(input => { input.required = visible; });
    [inicio, fin, motivo].forEach(input => { if (input) input.required = visible; });
    for (const [input, activa] of [[porcentaje, modalidad === "PORCENTAJE"], [monto, modalidad === "MONTO_FIJO"]]) {
      if (!input) continue;
      input.closest(".enrollment-field").hidden = visible && !activa;
      input.disabled = !visible || !activa;
      input.required = visible && activa;
    }
    const mensual = tarifa();
    const valorPorcentaje = Number(porcentaje?.value || 0);
    const valorMonto = Number(monto?.value || 0);
    const equivalentePorcentaje = document.querySelector("[data-beca-equiv-porcentaje]");
    const equivalenteMonto = document.querySelector("[data-beca-equiv-monto]");
    if (equivalentePorcentaje) equivalentePorcentaje.textContent = mensual > 0 && Number.isInteger(valorPorcentaje) && valorPorcentaje > 0
      ? "Descuento: Q" + (Math.round(mensual * valorPorcentaje / 100) / 100).toFixed(2) : "";
    if (equivalenteMonto) equivalenteMonto.textContent = mensual > 0 && Number.isInteger(valorMonto) && valorMonto > 0
      ? "Equivale a " + (valorMonto * 10000 / mensual).toFixed(2) + "% de la mensualidad." : "";
  };
  control?.addEventListener("change", actualizar);
  radios.forEach(radio => radio.addEventListener("change", () => {
    if (radio.value === "PORCENTAJE" && monto) monto.value = "";
    if (radio.value === "MONTO_FIJO" && porcentaje) porcentaje.value = "";
    actualizar();
  }));
  porcentaje?.addEventListener("input", actualizar);
  monto?.addEventListener("input", actualizar);
  oferta?.addEventListener("change", actualizar);
  actualizar();
});
