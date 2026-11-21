/* Cámara y búsqueda progresivas. No persiste fotos ni contactos en almacenamiento web. */
(() => {
  "use strict";
  const form = document.querySelector("[data-preenrollment-form]");
  if (!form) return;
  const field = name => form.elements.namedItem(name);
  const sire = form.querySelector("[data-sire-search]");
  if (sire) {
    const queryInput = field("nombres");
    const results = sire.querySelector("[data-sire-results]");
    const status = sire.querySelector("[data-sire-status]");
    const selection = field("sire_seleccion");
    let serial = 0, timer;
    let originalSurnames = selection.value ? field("apellidos")?.value.trim() : "";
    const clearSelection = () => { selection.value = ""; originalSurnames = ""; results.replaceChildren(); };
    ["nombres", "fecha_nacimiento", "codigo_personal", "sexo", "cui"].forEach(name => {
      field(name)?.addEventListener("input", clearSelection);
    });
    ["primer_apellido", "segundo_apellido"].forEach(name => {
      field(name)?.addEventListener("input", () => { if (!selection.value || !originalSurnames) clearSelection(); });
    });
    queryInput?.addEventListener("input", () => {
      clearTimeout(timer); const current = ++serial, q = queryInput.value.trim();
      results.replaceChildren();
      if (q.length < 3) { status.textContent = "Escribe al menos tres caracteres para buscar antecedentes."; return; }
      status.textContent = "Buscando antecedentes…";
      timer = setTimeout(async () => {
        try {
          const params = new URLSearchParams({q, token: field("token_registro").value});
          const response = await fetch(`${sire.dataset.url}?${params}`, {credentials: "same-origin", cache: "no-store"});
          if (!response.ok || response.redirected) throw new Error();
          const data = await response.json();
          if (serial !== current) return;
          results.replaceChildren();
          data.resultados.forEach(item => {
            const li = document.createElement("li"), button = document.createElement("button");
            button.type = "button"; button.className = "enrollment-button enrollment-button-secondary";
            const antecedente = item.tipo === "SIRE" && item.nivel_2026 && item.grado_2026
              ? ` · ${item.nivel_2026} ${item.grado_2026}${item.grado_csa_2026 ? ` (${item.grado_csa_2026} CSA)` : ""}${item.carrera_2026 ? ` · ${item.carrera_2026}` : ""} (2026)` : "";
            button.textContent = `${item.nombres} ${item.apellidos} · ${item.codigo || "sin código"} · ${item.tipo}${antecedente}`;
            button.disabled = !item.seleccionable;
            if (!item.seleccionable) {
              const reason = document.createElement("small");
              reason.className = "d-block text-danger mt-1";
              reason.textContent = item.motivo_no_seleccionable || "Antecedente pendiente de revisión.";
              li.append(reason);
              if (item.revision_url) {
                const review = document.createElement("a");
                review.href = item.revision_url;
                review.className = "d-inline-block mt-1";
                review.textContent = "Revisar identidad SIRE";
                li.append(review);
              }
            }
            button.addEventListener("click", () => {
              ++serial; clearTimeout(timer);
              if (item.tipo === "EXPEDIENTE") {
                window.location.assign(`${window.location.pathname}?estudiante=${encodeURIComponent(item.expediente)}`);
                return;
              }
              const values = {nombres: item.nombres, primer_apellido: item.primer_apellido,
                segundo_apellido: item.segundo_apellido, fecha_nacimiento: item.fecha_nacimiento,
                codigo_personal: item.codigo, cui: item.cui || "", sexo: item.sexo,
                apellidos: ""};
              for (const [name, value] of Object.entries(values)) if (field(name)) field(name).value = value;
              const ownSchool = field("estudia_en_colegio"), ingress = field("tipo_ingreso");
              const transfer = field("es_traslado"), firstIngress = field("primer_ingreso_escolar");
              if (transfer) transfer.checked = false;
              if (firstIngress) firstIngress.checked = false;
              if (ownSchool) { ownSchool.checked = Boolean(item.estudia_en_colegio); ownSchool.dispatchEvent(new Event("change", {bubbles: true})); }
              if (ingress) { ingress.value = item.estudia_en_colegio ? "REINGRESO" : ""; ingress.dispatchEvent(new Event("change", {bubbles: true})); }
              const origin = field("establecimiento_origen"), originType = field("tipo_establecimiento");
              if (!item.estudia_en_colegio && origin) origin.value = item.establecimiento_origen || "";
              if (!item.estudia_en_colegio && originType) originType.value = item.tipo_establecimiento || "";
              origin?.dispatchEvent(new Event("input", {bubbles: true}));
              const originStatus = form.querySelector("[data-sire-origin-status]");
              if (originStatus) {
                originStatus.hidden = Boolean(item.estudia_en_colegio);
                originStatus.textContent = !item.establecimiento_origen
                  ? "El antecedente SIRE no indica el establecimiento de origen; complétalo manualmente junto con su tipo."
                  : !item.tipo_establecimiento
                    ? "Verifica y completa manualmente el tipo de establecimiento de origen."
                    : "";
                originStatus.hidden = originStatus.hidden || !originStatus.textContent;
              }
              field("fecha_nacimiento")?.dispatchEvent(new Event("input", {bubbles: true}));
              form.dispatchEvent(new CustomEvent("sire:selected", {detail: {
                oferta: item.oferta_sugerida, recomendacion: item.recomendacion
              }}));
              originalSurnames = item.apellidos;
              selection.value = item.seleccion; results.replaceChildren();
              status.textContent = item.revisar_apellidos
                ? "Antecedente seleccionado. Revisa la separación de los apellidos compuestos y completa los datos faltantes."
                : "Antecedente seleccionado. Verifica identidad, procedencia y grado antes de inscribir.";
            });
            li.prepend(button); results.append(li);
          });
          status.textContent = data.resultados.length ? "Selecciona el antecedente correcto." : "Sin antecedentes coincidentes.";
        } catch { if (serial === current) status.textContent = "No se pudo consultar la precarga."; }
      }, 300);
    });
  }
  const search = form.querySelector("[data-guardian-search]");
  if (search) {
    const input = field("encargado_nombres");
    const status = search.querySelector("[data-guardian-status]");
    const list = search.querySelector("[data-guardian-results]");
    const next = search.querySelector("[data-guardian-next]");
    const clear = search.querySelector("[data-guardian-clear]");
    const shared = search.querySelector("[data-guardian-shared]");
    const selection = field("encargado_seleccion");
    const family = field("familia");
    const familyStatus = form.querySelector("[data-guardian-family-status]");
    const cui = field("encargado_cui");
    const cuiWrap = form.querySelector("[data-guardian-cui]");
    const cuiStatus = form.querySelector("[data-guardian-cui-status]");
    const fullName = field("encargado_nombre_completo");
    const surnameFields = [field("encargado_primer_apellido"), field("encargado_segundo_apellido")];
    const resetFamilies = () => {
      if (family) family.replaceChildren(new Option("Crear familia independiente", ""));
      if (familyStatus) familyStatus.textContent = "";
    };
    const phones = ["telefono", "telefono_alternativo"];
    let page = 1, query = "", generation = 0, timer;
    input.setAttribute("aria-controls", "guardian-results");
    input.setAttribute("aria-expanded", "false");
    const resetResults = () => { list.replaceChildren(); next.hidden = true; input.setAttribute("aria-expanded", "false"); };
    const lock = selected => {
      phones.forEach(name => { field(`encargado_${name}`).readOnly = selected; });
      surnameFields.forEach(item => { item.readOnly = selected; });
      if (surnameFields[0]) surnameFields[0].required = !selected;
      if (cui) cui.required = !selected;
      if (cuiWrap) cuiWrap.hidden = selected && !cuiWrap.querySelector(".enrollment-field-error");
      clear.hidden = shared.hidden = !selected;
    };
    const invalidate = () => {
      ++generation; clearTimeout(timer); resetResults();
      resetFamilies();
      if (selection.value) {
        selection.value = ""; lock(false);
        phones.forEach(name => { field(`encargado_${name}`).value = ""; });
        surnameFields.forEach(item => { item.value = ""; });
        if (cui) cui.value = "";
        if (cuiStatus) cuiStatus.textContent = "";
        fullName.value = "";
        status.textContent = "Selección anterior descartada. Selecciona otra persona o completa los datos de un encargado nuevo.";
      }
    };
    lock(Boolean(selection.value));
    if (selection.value) {
      status.textContent = "Encargado registrado seleccionado. Revisa la relación con este estudiante.";
      if (cuiStatus) cuiStatus.textContent = "No ingreses de nuevo el CUI; si falta en el registro, el formulario indicará el procedimiento autorizado.";
      if (familyStatus) familyStatus.textContent = family.options.length > 1 ? "Elige una familia vinculada o crea una independiente." : "No hay familias vinculadas; se creará una independiente.";
    }
    const find = async (more = false) => {
      if (!more) { page = 1; query = input.value.trim().slice(0, 100); }
      const request = ++generation;
      resetResults();
      if (query.length < 3) return;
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
          button.textContent = `${contact.nombre_completo} · ${contact.telefono} · Contacto ${contact.referencia}`;
          button.addEventListener("click", () => {
            ++generation; clearTimeout(timer);
            input.value = contact.nombres || contact.nombre_completo;
            fullName.value = contact.nombre_completo;
            field("encargado_primer_apellido").value = contact.primer_apellido;
            field("encargado_segundo_apellido").value = contact.segundo_apellido;
            phones.forEach(name => { field(`encargado_${name}`).value = contact[name]; field(`encargado_${name}`).dispatchEvent(new Event("input")); });
            if (cui) cui.value = "";
            selection.value = contact.seleccion; lock(true);
            resetFamilies();
            if (family) contact.familias.forEach(item => family.add(new Option(item.nombre, item.id)));
            if (familyStatus) familyStatus.textContent = contact.familias.length ? `Hay ${contact.familias.length} familia(s) vinculada(s). Elige una o crea una independiente.` : "No hay familias vinculadas; se creará una independiente.";
            if (cuiStatus) cuiStatus.textContent = contact.cui_registrado ? "Se utilizará el CUI registrado; no lo ingreses nuevamente." : "Este encargado no tiene CUI. Debe completarse mediante el procedimiento autorizado antes de inscribir.";
            field("parentesco").value = ""; field("especificacion_parentesco").value = "";
            field("parentesco").dispatchEvent(new Event("change"));
            resetResults();
            status.textContent = "Encargado registrado seleccionado. No se modificará su información compartida.";
            field("parentesco").focus();
          });
          li.append(button); list.append(li);
        });
        next.hidden = !data.siguiente;
        input.setAttribute("aria-expanded", String(data.resultados.length > 0));
        status.textContent = data.resultados.length ? `Página ${page}. Selecciona el contacto correcto o continúa como nuevo.` : "Sin coincidencias. Puedes registrar un encargado nuevo.";
      } catch { if (request === generation) status.textContent = "No se pudo consultar. Puedes registrar manualmente un encargado nuevo o revisar tu sesión."; }
    };
    input.addEventListener("input", () => { invalidate(); timer = setTimeout(() => find(), 300); });
    input.addEventListener("keydown", event => {
      if (event.key === "ArrowDown" && list.firstElementChild) { event.preventDefault(); list.querySelector("button").focus(); }
      if (event.key === "Enter" && !selection.value) { event.preventDefault(); clearTimeout(timer); find(); }
      if (event.key === "Escape") { ++generation; clearTimeout(timer); resetResults(); }
    });
    list.addEventListener("keydown", event => {
      const buttons = [...list.querySelectorAll("button")], index = buttons.indexOf(document.activeElement);
      if (event.key === "Escape") { ++generation; resetResults(); input.focus(); }
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const target = index + (event.key === "ArrowDown" ? 1 : -1);
        (buttons[target] || input).focus();
      }
    });
    next.addEventListener("click", () => { page++; find(true); });
    clear.addEventListener("click", () => { invalidate(); input.value = ""; input.focus(); });
  }

  const photo = field("fotografia"), root = form.querySelector("[data-photo-capture]");
  if (!photo || !root || photo.disabled) return;
  root.hidden = false;
  root.querySelector("[data-camera-open]").disabled = false;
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

  if (form.hasAttribute("data-photo-only")) return;

  // Con foto, conserva el File en memoria ante errores del servidor; nunca usa base64 ni almacenamiento persistente.
  form.addEventListener("submit", async event => {
    cancel();
    if (!form.checkValidity() || event.defaultPrevented) return;
    event.preventDefault();
    const submissionStatus = form.querySelector("[data-registration-status]");
    let finished = false;
    const reset = () => {
      form.dataset.submitting = "false";
      form.querySelectorAll("[data-submitted-action]").forEach(item => item.remove());
      form.querySelectorAll("[data-registration-submit]").forEach(button => { button.disabled = false; button.textContent = button.dataset.originalLabel; });
    };
    try {
      const response = await fetch(form.action, {method: "POST", body: new FormData(form), credentials: "same-origin", cache: "no-store"});
      if (!response.ok) throw new Error();
      if (response.redirected) { finished = true; window.location.assign(response.url); return; }
      const html = new DOMParser().parseFromString(await response.text(), "text/html");
      if (html.querySelector("[data-initial-delivery]")) {
        // La primera respuesta privada contiene claves de entrega única; nunca se vuelve a solicitar por GET.
        document.replaceChild(document.adoptNode(html.documentElement), document.documentElement);
        document.querySelectorAll("script[src]").forEach(original => {
          const script = document.createElement("script");
          script.src = original.src;
          original.replaceWith(script);
        });
        finished = true;
        return;
      }
      const errors = html.querySelector("#form-errors");
      const review = html.querySelector('#integrated-review');
      if (!errors && !review?.querySelector('[name=revision_cobro]')) throw new Error();
      document.querySelector("#form-errors")?.remove(); if(errors) form.before(errors);
      if (review) form.querySelector('#integrated-review')?.replaceWith(review);
      form.querySelector('[name=confirmar_cobro]')?.setAttribute('required', '');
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
      const message = errors ? "Revisa los errores. La fotografía seleccionada se conserva en este formulario." : "Comprueba el total actualizado y confirma el efectivo completo.";
      status.textContent = message;
      if (submissionStatus) submissionStatus.textContent = message;
      (errors || form.querySelector('#integrated-review'))?.focus();
    } catch {
      const message = "No se pudo confirmar el resultado. Conservamos tus datos y fotografía; reintenta la misma solicitud para evitar duplicados.";
      status.textContent = message;
      if (submissionStatus) { submissionStatus.textContent = message; submissionStatus.focus(); }
    }
    finally { if (!finished) { reset(); form.dispatchEvent(new Event('csa:review')); } }
  });
})();
