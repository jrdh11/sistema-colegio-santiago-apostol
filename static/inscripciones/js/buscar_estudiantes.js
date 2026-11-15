/* La búsqueda GET sigue disponible cuando JavaScript está deshabilitado. */
(() => {
  "use strict";
  const form = document.querySelector("[data-student-search]");
  const input = form?.querySelector('[name="q"]');
  const status = document.querySelector("[data-student-search-status]");
  if (!form || !input || !status || !window.fetch || !window.DOMParser) return;

  let timer;
  let controller;
  let generation = 0;
  const buscar = async (query, current) => {
    controller = new AbortController();
    const results = document.getElementById("student-search-results");
    const url = new URL(form.action, window.location.href);
    url.searchParams.set("q", query);
    results.setAttribute("aria-busy", "true");
    status.textContent = "Buscando expedientes…";
    try {
      const response = await fetch(url, {
        credentials: "same-origin", cache: "no-store", signal: controller.signal,
      });
      if (!response.ok || response.redirected) throw new Error("search_failed");
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      const updated = page.getElementById("student-search-results");
      if (!updated) throw new Error("missing_results");
      if (current !== generation) return;
      results.replaceWith(updated);
      window.history.replaceState(null, "", url);
      status.textContent = "Resultados actualizados.";
    } catch (error) {
      if (current !== generation || error.name === "AbortError") return;
      status.textContent = "No se pudo actualizar. Usa el botón Buscar.";
    } finally {
      if (current === generation) {
        document.getElementById("student-search-results")?.removeAttribute("aria-busy");
      }
    }
  };

  input.addEventListener("input", () => {
    window.clearTimeout(timer);
    controller?.abort();
    const current = ++generation;
    timer = window.setTimeout(() => buscar(input.value.trim(), current), 300);
  });
})();
