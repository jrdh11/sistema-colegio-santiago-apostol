(() => {
  "use strict";
  document.querySelector("[data-report-print]")?.addEventListener("click", () => window.print());
  const form = document.querySelector("[data-enrollment-filters]");
  if (!form) return;
  const catalog = document.getElementById("pre03-ofertas-filtro");
  const ofertas = catalog ? JSON.parse(catalog.textContent) : [];
  const names = ["ciclo_escolar", "jornada", "nivel", "carrera", "grado"];
  const inputs = Object.fromEntries(names.map(name => [name, form.elements.namedItem(name)]));
  const coincide = oferta => names.every(name => !inputs[name]?.value ||
    Number(inputs[name].value) === oferta[`${name}_id`]);
  const limpiarIncompatibles = cambiado => {
    if (!ofertas.length || ofertas.some(coincide)) return;
    for (const name of ["grado", "carrera", "jornada", "nivel", "ciclo_escolar"]) {
      if (name !== cambiado && inputs[name]?.value) {
        const previo = inputs[name].value;
        inputs[name].value = "";
        if (ofertas.some(coincide)) return;
        if (name === "ciclo_escolar") inputs[name].value = previo;
      }
    }
  };
  let timer;
  form.querySelectorAll("select").forEach(select => select.addEventListener("change", () => {
    clearTimeout(timer);
    if (inputs[select.name]) limpiarIncompatibles(select.name);
    form.requestSubmit();
  }));
  form.elements.namedItem("q")?.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => form.requestSubmit(), 350);
  });
})();
