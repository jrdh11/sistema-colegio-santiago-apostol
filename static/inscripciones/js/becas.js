"use strict";
document.addEventListener("DOMContentLoaded", () => {
  const control = document.getElementById("id_estudiante_becado");
  const campos = document.querySelector("[data-beca-campos]");
  if (!control || !campos) return;
  const actualizar = () => {
    campos.hidden = !control.checked;
    campos.querySelectorAll("input,select,textarea").forEach(c => { c.disabled = !control.checked; });
  };
  control.addEventListener("change", actualizar);
  actualizar();
});
