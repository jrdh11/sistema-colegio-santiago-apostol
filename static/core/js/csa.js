"use strict";

document.querySelectorAll("[data-back-top]").forEach(button => {
  const update = () => {
    button.hidden = window.scrollY < 180;
    if (button.hidden) return;
    const actions=[...document.querySelectorAll('button:not([data-back-top]), a, label, .field-help, [data-integrated-estimate], #integrated-review, .enrollment-submit-row, input:not([type="hidden"]), select, textarea')];
    let available=false;
    for(let bottom=16;bottom<Math.min(innerHeight-80,350);bottom+=52){
      button.style.bottom=`${bottom}px`;
      const bounds=button.getBoundingClientRect();
      const overlaps=actions.some(action=>{
        const rect=action.getBoundingClientRect();
        return rect.width&&rect.height&&rect.left<bounds.right&&rect.right>bounds.left&&rect.top<bounds.bottom&&rect.bottom>bounds.top;
      });
      if(!overlaps){available=true;break;}
    }
    button.hidden=!available;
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
