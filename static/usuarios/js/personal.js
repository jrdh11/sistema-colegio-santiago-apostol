/* Evita conservar la credencial en el DOM al abandonar la respuesta privada. */
(() => {
  "use strict";
  const retirarCredencial = () => {
    document.querySelectorAll("[data-temporary-credential]").forEach((element) => {
      element.textContent = "Contraseña retirada.";
    });
  };
  window.addEventListener("pagehide", retirarCredencial);
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) retirarCredencial();
  });
})();
