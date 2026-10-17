/* Mejora progresiva: sin JavaScript todos los filtros permanecen disponibles. */
(() => {
  "use strict";
  const form = document.querySelector("[data-enrollment-filters]");
  if (!form) return;
  const groups = [...form.querySelectorAll("[data-filter-extra]")];
  const toggle = form.querySelector("[data-filter-toggle]");
  const mobile = window.matchMedia("(max-width: 991.98px)");
  let expanded = groups.some(group => group.querySelector('[role="alert"]'));

  const update = () => {
    toggle.hidden = !mobile.matches;
    form.dataset.mobileFilters = String(mobile.matches);
    const hide = mobile.matches && !expanded;
    groups.forEach(group => {
      if (hide && group.contains(document.activeElement)) toggle.focus();
      group.hidden = hide;
    });
    toggle.setAttribute("aria-expanded", String(!hide));
  };
  toggle.addEventListener("click", () => {
    expanded = !expanded;
    update();
  });
  mobile.addEventListener("change", update);
  update();
})();
