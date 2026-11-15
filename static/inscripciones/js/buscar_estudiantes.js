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
  const mostrarEstado = message => {
    const results = document.getElementById("student-search-results");
    const title = document.createElement("h3");
    title.id = "search-results-title";
    title.className = "section-title";
    title.textContent = "Expedientes";
    const detail = document.createElement("p");
    detail.className = "enrollment-empty";
    detail.textContent = message;
    results.replaceChildren(title, detail);
    return results;
  };
  const buscar = async (url, current) => {
    controller = new AbortController();
    try {
      const response = await fetch(url, {
        credentials: "same-origin", cache: "no-store", signal: controller.signal,
      });
      if (!response.ok || response.redirected) throw new Error("search_failed");
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      const updated = page.getElementById("student-search-results");
      if (!updated) throw new Error("missing_results");
      if (current !== generation) return;
      document.getElementById("student-search-results").replaceWith(updated);
      status.textContent = "Resultados actualizados.";
    } catch (error) {
      if (current !== generation || error.name === "AbortError") return;
      mostrarEstado("No se pudieron cargar los expedientes de esta consulta.");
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
    const url = new URL(form.action, window.location.href);
    if (input.value.trim()) url.searchParams.set("q", input.value.trim());
    else url.searchParams.delete("q");
    window.history.replaceState(null, "", url);
    mostrarEstado("Buscando expedientes…").setAttribute("aria-busy", "true");
    status.textContent = "Buscando expedientes…";
    timer = window.setTimeout(() => buscar(url, current), 300);
  });
})();
