/* Cámara y búsqueda progresivas. No persiste fotos ni contactos en almacenamiento web. */
(() => {
  "use strict";
  const form = document.querySelector("[data-preenrollment-form]");
  if (!form) return;
  const field = name => form.elements.namedItem(name);
  const search = form.querySelector("[data-guardian-search]");
  if (search) {
    const input = search.querySelector("#guardian-query");
    const status = search.querySelector("[data-guardian-status]");
    const list = search.querySelector("[data-guardian-results]");
    const next = search.querySelector("[data-guardian-next]");
    const clear = search.querySelector("[data-guardian-clear]");
    const shared = search.querySelector("[data-guardian-shared]");
    const selection = field("encargado_seleccion");
    const names = ["nombres", "apellidos", "telefono", "telefono_alternativo"];
    let page = 1, query = "", generation = 0;
    const lock = selected => {
      names.forEach(name => { field(`encargado_${name}`).readOnly = selected; });
      clear.hidden = shared.hidden = !selected;
    };
    search.hidden = false;
    lock(Boolean(selection.value));
    if (selection.value) status.textContent = "Encargado registrado seleccionado. Revisa la relación con este estudiante.";
    const find = async (more = false) => {
      if (!more) { page = 1; query = input.value.trim(); }
      const request = ++generation;
      next.hidden = true; list.replaceChildren();
      if (query.length < 3) { status.textContent = "Escribe al menos tres caracteres."; return; }
      status.textContent = "Buscando…";
      const params = new URLSearchParams({q: query, page, token_registro: field("token_registro").value});
      try {
        const response = await fetch(`${search.dataset.url}?${params}`, {credentials: "same-origin", cache: "no-store"});
        if (!response.ok || response.redirected) throw new Error();
        const data = await response.json();
        if (request !== generation) return;
        data.resultados.forEach(contact => {
          const li = document.createElement("li"), button = document.createElement("button");
          button.type = "button"; button.className = "enrollment-button enrollment-button-secondary";
          button.textContent = `${contact.nombres} ${contact.apellidos} · ${contact.telefono}`;
          button.addEventListener("click", () => {
            ++generation;
            names.forEach(name => {
              field(`encargado_${name}`).value = contact[name];
              field(`encargado_${name}`).dispatchEvent(new Event("input"));
            });
            selection.value = contact.seleccion; lock(true);
            field("parentesco").value = ""; field("especificacion_parentesco").value = "";
            field("parentesco").dispatchEvent(new Event("change"));
            list.replaceChildren(); next.hidden = true;
            status.textContent = "Encargado registrado seleccionado. No se modificará su información compartida.";
            field("parentesco").focus();
          });
          li.append(button); list.append(li);
        });
        next.hidden = !data.siguiente;
        status.textContent = data.resultados.length ? `Página ${page}. Selecciona el contacto correcto.` : "Sin coincidencias. Puedes registrar un encargado nuevo.";
      } catch { if (request === generation) status.textContent = "No se pudo consultar. Revisa tu sesión e intenta nuevamente."; }
    };
    search.querySelector("[data-guardian-find]").addEventListener("click", () => find());
    input.addEventListener("keydown", event => { if (event.key === "Enter") { event.preventDefault(); find(); } });
    next.addEventListener("click", () => { page++; find(true); });
    clear.addEventListener("click", () => {
      ++generation; selection.value = ""; lock(false);
      names.forEach(name => { field(`encargado_${name}`).value = ""; field(`encargado_${name}`).dispatchEvent(new Event("input")); });
      status.textContent = "Busca otro contacto o completa los datos de un encargado nuevo.";
      input.focus();
    });
  }

  const photo = field("fotografia"), root = form.querySelector("[data-photo-capture]");
  if (!photo || !root || photo.disabled) return;
  root.hidden = false;
  const get = name => root.querySelector(`[data-${name}]`);
  const panel = get("camera-panel"), video = get("camera-video"), preview = get("camera-preview");
  const saved = get("photo-preview"), status = get("photo-status");
  let stream = null, pending = null, previewURL = null, savedURL = null, generation = 0;
  const stop = () => { if (stream) stream.getTracks().forEach(track => track.stop()); stream = null; video.srcObject = null; };
  const discard = () => { pending = null; if (previewURL) URL.revokeObjectURL(previewURL); previewURL = null; preview.removeAttribute("src"); preview.hidden = true; };
  const cancel = () => { ++generation; stop(); discard(); panel.hidden = true; get("camera-open").disabled = false; };
  const refresh = () => {
    if (savedURL) URL.revokeObjectURL(savedURL);
    savedURL = null; saved.hidden = true; saved.removeAttribute("src");
    const file = photo.files[0];
    if (file && ["image/jpeg", "image/png"].includes(file.type) && file.size <= Number(photo.dataset.maxBytes)) {
      savedURL = URL.createObjectURL(file); saved.src = savedURL; saved.hidden = false;
      status.textContent = "Fotografía seleccionada. Se guardará únicamente al confirmar el formulario.";
    }
  };
  photo.addEventListener("change", () => { cancel(); refresh(); });
  get("photo-upload").addEventListener("click", () => { cancel(); photo.click(); });
  const open = async () => {
    cancel();
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      status.textContent = "La cámara requiere HTTPS o localhost y un navegador compatible. Puedes subir una fotografía."; return;
    }
    if (typeof DataTransfer === "undefined") { status.textContent = "Este navegador no permite adjuntar la captura. Utiliza Subir fotografía."; return; }
    const request = ++generation;
    panel.hidden = false; video.hidden = false; get("camera-open").disabled = true;
    get("camera-confirm").hidden = get("camera-repeat").hidden = true;
    get("camera-capture").hidden = false; get("camera-capture").disabled = true;
    status.textContent = "Permite el acceso a la cámara para tomar la fotografía.";
    try {
      const acquired = await navigator.mediaDevices.getUserMedia({audio: false, video: {facingMode: "user", width: {ideal: 1280}, height: {ideal: 960}}});
      if (request !== generation) { acquired.getTracks().forEach(track => track.stop()); return; }
      stream = acquired; video.srcObject = stream; await video.play();
      if (request !== generation) return;
      get("camera-capture").disabled = false; status.textContent = "Cámara activa. Captura cuando la imagen sea adecuada.";
    } catch (error) {
      if (request !== generation) return;
      cancel();
      status.textContent = error.name === "NotAllowedError" ? "Permiso de cámara denegado. Puedes permitirlo en el navegador o subir una fotografía." : error.name === "NotFoundError" ? "No se encontró una cámara. Puedes subir una fotografía." : "No se pudo activar la cámara. Revisa si otra aplicación la utiliza o sube una fotografía.";
    }
  };
  get("camera-open").addEventListener("click", open);
  get("camera-repeat").addEventListener("click", open);
  get("camera-cancel").addEventListener("click", () => { cancel(); status.textContent = "Captura cancelada. La fotografía seleccionada anteriormente se conserva."; get("camera-open").focus(); });
  get("camera-capture").addEventListener("click", async () => {
    if (!video.videoWidth || !video.videoHeight || !stream) return;
    const request = generation, canvas = document.createElement("canvas");
    const scale = Math.min(1, 1280 / Math.max(video.videoWidth, video.videoHeight));
    canvas.width = Math.round(video.videoWidth * scale); canvas.height = Math.round(video.videoHeight * scale);
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", .88));
    if (request !== generation || !blob) return;
    stop(); discard(); pending = new File([blob], "captura.jpg", {type: "image/jpeg"});
    previewURL = URL.createObjectURL(pending); preview.src = previewURL; preview.hidden = false; video.hidden = true;
    get("camera-capture").hidden = true; get("camera-confirm").hidden = get("camera-repeat").hidden = false;
    status.textContent = "Revisa la captura y selecciona Usar fotografía o Repetir.";
  });
  get("camera-confirm").addEventListener("click", () => {
    if (!pending) return;
    try {
      const transfer = new DataTransfer(); transfer.items.add(pending); photo.files = transfer.files;
      photo.dispatchEvent(new Event("change"));
    } catch { cancel(); status.textContent = "No se pudo adjuntar la captura. Utiliza Subir fotografía."; }
  });
  panel.addEventListener("keydown", event => { if (event.key === "Escape") { cancel(); get("camera-open").focus(); } });
  window.addEventListener("pagehide", () => { cancel(); if (savedURL) URL.revokeObjectURL(savedURL); });
  window.addEventListener("pageshow", refresh);
  document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); });

  form.addEventListener("submit", event => {
    if (!pending) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    status.textContent = "La captura todavía no está adjunta. Selecciona Usar fotografía o Cancelar antes de guardar.";
    get("camera-confirm").focus();
  }, true);

  // Con foto, conserva el File en memoria ante errores del servidor; nunca usa base64 ni almacenamiento persistente.
  form.addEventListener("submit", async event => {
    cancel();
    if (!photo.files.length || !form.checkValidity() || event.defaultPrevented) return;
    event.preventDefault();
    const reset = () => {
      form.dataset.submitting = "false";
      form.querySelectorAll("[data-submitted-action]").forEach(item => item.remove());
      form.querySelectorAll("[data-registration-submit]").forEach(button => { button.disabled = false; button.textContent = button.dataset.originalLabel; });
    };
    try {
      const response = await fetch(form.action, {method: "POST", body: new FormData(form), credentials: "same-origin", cache: "no-store"});
      if (response.redirected) { window.location.assign(response.url); return; }
      const html = new DOMParser().parseFromString(await response.text(), "text/html");
      const errors = html.querySelector("#form-errors");
      if (!errors) throw new Error();
      document.querySelector("#form-errors")?.remove(); form.before(errors);
      const confirmation = html.querySelector(".enrollment-confirmation");
      if (confirmation && !form.querySelector(".enrollment-confirmation")) {
        form.querySelector(".enrollment-submit-row").before(confirmation);
      }
      form.querySelectorAll("[aria-invalid]").forEach(input => input.removeAttribute("aria-invalid"));
      html.querySelectorAll("[aria-invalid=true]").forEach(input => {
        if (input.name && field(input.name)) field(input.name).setAttribute("aria-invalid", "true");
      });
      const notice = html.querySelector("#registration-cash-notice");
      if (notice) document.querySelector("#registration-cash-notice")?.replaceWith(notice);
      status.textContent = "Revisa los errores. La fotografía seleccionada se conserva en este formulario.";
      errors.focus();
    } catch { status.textContent = "No se pudo confirmar el resultado. Conservamos tus datos y fotografía; reintenta la misma solicitud para evitar duplicados."; }
    finally { reset(); }
  });
})();
