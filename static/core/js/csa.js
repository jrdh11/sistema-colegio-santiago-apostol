"use strict";

document.querySelectorAll("[data-back-top]").forEach(button => {
  const update = () => {
    button.hidden = window.scrollY < 400;
    if (button.hidden) return;
    const bounds = button.getBoundingClientRect();
    button.hidden = [...document.querySelectorAll('button[type="submit"], .enrollment-submit-row, input:not([type="hidden"]), select, textarea')].some(action => {
      const rect = action.getBoundingClientRect();
      return rect.width && rect.height && rect.left < bounds.right && rect.right > bounds.left && rect.top < bounds.bottom && rect.bottom > bounds.top;
    });
  };
  window.addEventListener("scroll", update, {passive: true});
  window.addEventListener("resize", update);
  button.addEventListener("click", () => {
    const target = document.getElementById("main-content");
    target?.focus({preventScroll: true});
    window.scrollTo({top: 0, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth"});
  });
  update();
});

// Mejora opcional: el formulario funciona sin JavaScript.
document.querySelectorAll("[data-password-toggle]").forEach((button) => {
  const input = document.getElementById(button.getAttribute("aria-controls"));
  if (!input) return;
  button.hidden = false;
  button.addEventListener("click", () => {
    const visible = input.type === "password";
    input.type = visible ? "text" : "password";
    button.setAttribute("aria-pressed", String(visible));
    button.setAttribute("aria-label", visible ? "Ocultar contraseña" : "Mostrar contraseña");
  });
});
