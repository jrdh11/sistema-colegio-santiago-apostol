/* Mejora progresiva: los datos académicos y la validación definitiva son del servidor. */
(() => {
  "use strict";
  const form = document.querySelector("[data-preenrollment-form]");
  if (!form) return;
  const field = name => form.elements.namedItem(name);
  const show = (container, visible) => { if (container) container.hidden = !visible; };
  const syncRequired = input => {
    if (!input.name) return;
    const label = form.querySelector(`label[for="id_${input.name}"]`);
    if (!label) return;
    let marker = label.querySelector(".field-required");
    if (!marker) {
      marker = document.createElement("span");
      marker.className = "field-required";
      marker.setAttribute("aria-hidden", "true");
      marker.textContent = " *";
      label.append(marker);
    }
    marker.hidden = !input.required || input.disabled;
  };
  form.querySelectorAll("input, select, textarea").forEach(syncRequired);
  new MutationObserver(changes => changes.forEach(change => syncRequired(change.target)))
    .observe(form, {subtree: true, attributes: true, attributeFilter: ["required", "disabled"]});
  ["telefono_propio", "encargado_telefono", "encargado_telefono_alternativo"].forEach(name => {
    const input = field(name);
    if (input) {
      input.pattern = "[0-9]{8}";
      input.addEventListener("input", () => input.setCustomValidity(input.value && !/^[0-9]{8}$/.test(input.value) ? "Ingresa un teléfono guatemalteco de ocho dígitos." : ""));
    }
  });
  const photo = field("fotografia");
  if (photo) {
    photo.addEventListener("change", () => {
      const maximum = Number(photo.dataset.maxBytes), upload = photo.files && photo.files[0];
      const overLimit = upload && Number.isFinite(maximum) && maximum > 0 && upload.size > maximum;
      photo.setCustomValidity(overLimit ? `La fotografía no debe superar ${maximum / 1024 / 1024} MiB.` : "");
    });
  }

  const birth = field("fecha_nacimiento"), age = document.getElementById("student-age");
  if (birth && age) {
    const updateAge = () => {
      const today = form.dataset.localToday, raw = birth.value;
      if (!/^\d{4}-\d{2}-\d{2}$/.test(today || "") || !/^\d{4}-\d{2}-\d{2}$/.test(raw || "")) {
        age.textContent = "Se calcula con la fecha de nacimiento"; return;
      }
      const [y, m, d] = raw.split("-").map(Number), [cy, cm, cd] = today.split("-").map(Number);
      const entered = new Date(Date.UTC(y, m - 1, d));
      if (entered.getUTCFullYear() !== y || entered.getUTCMonth() + 1 !== m || entered.getUTCDate() !== d) {
        age.textContent = "Introduce una fecha válida"; return;
      }
      if (raw > today) { age.textContent = "La fecha no puede ser futura"; return; }
      const years = cy - y - (cm < m || cm === m && cd < d ? 1 : 0);
      age.textContent = `${years} ${years === 1 ? "año" : "años"}`;
    };
    birth.max = form.dataset.localToday || "";
    birth.addEventListener("input", updateAge);
    birth.addEventListener("change", updateAge);
    form.addEventListener("sire:selected", updateAge);
    updateAge();
  }

  const relationship = field("parentesco"), relationshipOther = field("especificacion_parentesco");
  if (relationship && relationshipOther) {
    const updateRelationship = () => { const other = relationship.value === "OTRO"; show(form.querySelector("[data-other-relationship]"), other); relationshipOther.required = other; if (!other) relationshipOther.value = ""; };
    relationship.addEventListener("change", updateRelationship); updateRelationship();
  }

  const sameSchool = field("estudia_en_colegio"), transfer = field("es_traslado"), firstIngress = field("primer_ingreso_escolar"), origin = field("establecimiento_origen"), originType = field("tipo_establecimiento");
  let selectedOffer = null;
  const updateOrigin = () => {
    if (!sameSchool || !origin || !originType) return;
    const selected = Array.isArray(offers) ? offers.find(item => String(item.id) === offer?.value) : null;
    const prekindergarten = selected?.nivel.codigo === "preprimaria" && selected.grado.codigo === "prekinder";
    const firstEligible = selected && (
      selected.nivel.codigo === "preprimaria" && ["kinder", "preparatoria"].includes(selected.grado.codigo) ||
      selected.nivel.codigo === "primaria" && selected.grado.codigo === "primero"
    );
    if (firstIngress && (prekindergarten || !firstEligible)) firstIngress.checked = false;
    if (prekindergarten) { sameSchool.checked = false; if (transfer) transfer.checked = false; }
    const noPreviousSchool = prekindergarten || Boolean(firstIngress?.checked);
    const ownSchool = sameSchool.checked && !transfer?.checked;
    if (noPreviousSchool) { origin.value = ""; originType.value = ""; }
    else if (ownSchool) { origin.value = "Colegio Santiago Apóstol"; originType.value = "PRIVADO"; }
    else if (origin.value === "Colegio Santiago Apóstol") { origin.value = ""; originType.value = ""; }
    origin.required = Boolean(transfer?.checked || !noPreviousSchool && !ownSchool && selected?.requiere_procedencia);
    originType.required = origin.required || Boolean(origin.value.trim() && !ownSchool);
    origin.readOnly = ownSchool;
    show(form.querySelector("[data-origin-section]"), !prekindergarten);
    show(form.querySelector("[data-first-ingress]"), Boolean(firstEligible));
    show(form.querySelector("[data-origin-checks]"), !noPreviousSchool);
    show(form.querySelector(".enrollment-origin-fields"), !noPreviousSchool && !ownSchool);
    originType.setAttribute("aria-readonly", String(ownSchool));
  };
  if (sameSchool) sameSchool.addEventListener("change", () => { if (sameSchool.checked && firstIngress) firstIngress.checked = false; updateOrigin(); });
  if (transfer) transfer.addEventListener("change", () => { if (transfer.checked && firstIngress) firstIngress.checked = false; updateOrigin(); });
  if (firstIngress) firstIngress.addEventListener("change", () => { if (firstIngress.checked) { sameSchool.checked = false; if (transfer) transfer.checked = false; } updateOrigin(); });
  origin?.addEventListener("input", updateOrigin);

  const source = document.getElementById("academic-offers-data");
  const offer = field("oferta"), journey = field("jornada"), level = field("nivel"), career = field("carrera"), grade = field("grado");
  let offers;
  try { offers = source ? JSON.parse(source.textContent) : []; } catch { offers = []; }
  form.addEventListener("sire:selected", event => {
    const hint = document.getElementById("sire-academic-hint");
    if (hint) {
      hint.hidden = false;
      hint.textContent = event.detail.recomendacion || "Selecciona y verifica manualmente la oferta de 2027.";
    }
  });
  const paymentMode = field("modalidad_pago"), initialAmount = field("monto_pago");
  const paymentRemaining = document.getElementById("initial-payment-remaining"), paymentTotal = document.getElementById("initial-payment-total");
  const cents = raw => {
    if (!/^\d+(?:\.\d{1,2})?$/.test(String(raw || ""))) return null;
    const [whole, decimals = ""] = String(raw).split(".");
    const value = Number(whole) * 100 + Number(decimals.padEnd(2, "0"));
    return Number.isSafeInteger(value) ? value : null;
  };
  const displayMoney = value => `Q${Math.floor(value / 100)}.${String(value % 100).padStart(2, "0")}`;
  const updateInitialPayment = () => {
    if (!paymentMode || !initialAmount || !paymentRemaining) return;
    const partial = paymentMode.value === "PARCIAL";
    show(form.querySelector("[data-initial-payment-amount]"), partial);
    show(form.querySelector("[data-initial-payment-total]"), !partial);
    initialAmount.disabled = !partial;
    initialAmount.required = false;
    if (!partial) initialAmount.value = "";
    const selected = Array.isArray(offers) ? offers.find(item => String(item.id) === offer.value) : null;
    const cost = selected ? cents(selected.tarifa.inscripcion) : null;
    const amount = partial ? cents(initialAmount.value) : cost;
    const remaining = cost !== null && amount !== null ? cost - amount : cost;
    paymentRemaining.textContent = remaining !== null && remaining >= 0 ? displayMoney(remaining) : cost === null ? "Selecciona la oferta" : "Revisa el importe";
    if (paymentTotal) paymentTotal.textContent = cost !== null ? displayMoney(cost) : "Selecciona la oferta";
    if (cost !== null) initialAmount.max = displayMoney(cost).slice(1);
  };
  if (paymentMode) paymentMode.addEventListener("change", updateInitialPayment);
  if (initialAmount) initialAmount.addEventListener("input", updateInitialPayment);
  if (offer) offer.addEventListener("change", updateInitialPayment);
  if (Array.isArray(offers) && offers.length && offer && journey && level && career && grade) {
    const value = item => item == null ? "" : String(item.id);
    const rows = (key, items) => {
      const unique = new Map();
      items.forEach(item => { if (item[key]) unique.set(value(item[key]), item[key]); });
      return [...unique.values()];
    };
    const fill = (select, options, previous, label) => {
      select.replaceChildren(new Option(label, ""));
      options.forEach(item => select.add(new Option(item.nombre, value(item))));
      select.value = options.some(item => value(item) === String(previous)) ? String(previous) : "";
    };
    const initial = offers.find(item => String(item.id) === offer.value);
    const initialJourney = journey.value || (initial ? value(initial.jornada) : "");
    const initialLevel = level.value || (initial ? value(initial.nivel) : "");
    const initialCareer = career.value || (initial ? value(initial.carrera) : "");
    const initialGrade = grade.value || (initial ? value(initial.grado) : "");
    const journeyOutput = document.getElementById("academic-journey");
    const availability = document.getElementById("academic-availability");
    const feeFormat = amount => {
      const numeric = Number(amount);
      return Number.isFinite(numeric) ? `Q${numeric.toLocaleString("es-GT", {minimumFractionDigits: 2, maximumFractionDigits: 2})}` : "Selecciona la oferta";
    };
    const matchingCombination = () => offers.filter(item => value(item.nivel) === level.value && value(item.carrera) === career.value && value(item.grado) === grade.value);
    const updateOffer = () => {
      const matching = matchingCombination();
      selectedOffer = matching.find(item => value(item.jornada) === journey.value) || null;
      offer.value = selectedOffer ? String(selectedOffer.id) : "";
      const cycle = document.getElementById("academic-cycle");
      if (cycle) cycle.textContent = selectedOffer ? String(selectedOffer.ciclo.anio) : "Según la oferta académica";
      const headingCycle = document.getElementById("enrollment-cycle-heading");
      if (headingCycle) headingCycle.textContent = `Ciclo escolar ${cycle ? cycle.textContent : selectedOffer?.ciclo.anio || "según la oferta académica"}`;
      grade.setCustomValidity(grade.value && !matching.length ? "No hay una oferta disponible para esta combinación." : "");
      document.getElementById("enrollment-fee").textContent = selectedOffer ? feeFormat(selectedOffer.tarifa.inscripcion) : "Selecciona la oferta";
      document.getElementById("monthly-fee").textContent = selectedOffer ? feeFormat(selectedOffer.tarifa.mensualidad) : "Selecciona la oferta";
      if (availability) {
        const unavailable = Boolean(level.value && grade.value && !matching.length);
        availability.textContent = "No hay una oferta disponible para esta combinación.";
        show(availability, unavailable);
      }
      updateOrigin();
      updateInitialPayment();
    };
    const updateJourney = (previous = journey.value) => {
      const choices = rows("jornada", matchingCombination());
      fill(journey, choices, previous, "Selecciona la jornada");
      const multiple = choices.length > 1;
      journey.required = multiple;
      journey.disabled = !choices.length;
      if (choices.length === 1) journey.value = value(choices[0]);
      show(form.querySelector("[data-journey-select]"), multiple);
      show(form.querySelector("[data-journey-auto]"), !multiple);
      if (journeyOutput) journeyOutput.textContent = choices.length === 1 ? choices[0].nombre : "Se determina al seleccionar el grado";
      updateOffer();
    };
    const updateGrades = (previous = grade.value, previousJourney = journey.value) => {
      const matching = offers.filter(item => value(item.nivel) === level.value && value(item.carrera) === career.value);
      fill(grade, rows("grado", matching), previous, "Selecciona el grado");
      grade.disabled = !level.value || career.required && !career.value;
      grade.required = !grade.disabled;
      updateJourney(previousJourney);
    };
    const updateCareers = (previous = career.value, previousGrade = grade.value, previousJourney = journey.value) => {
      const matching = offers.filter(item => value(item.nivel) === level.value);
      const choices = rows("carrera", matching);
      fill(career, choices, previous, "Selecciona la carrera");
      career.required = matching.some(item => item.nivel.requiere_carrera);
      career.disabled = !career.required;
      show(form.querySelector("[data-career-field]"), career.required);
      updateGrades(previousGrade, previousJourney);
    };
    fill(level, rows("nivel", offers), initialLevel, "Selecciona el nivel");
    level.required = true;
    updateCareers(initialCareer, initialGrade, initialJourney);
    level.addEventListener("change", () => updateCareers("", "", ""));
    career.addEventListener("change", () => updateGrades("", ""));
    grade.addEventListener("change", () => updateJourney(""));
    journey.addEventListener("change", updateOffer);
    form.addEventListener("sire:selected", event => {
      const target = offers.find(item => String(item.id) === String(event.detail.oferta) && item.ciclo.anio === 2027);
      level.value = target ? value(target.nivel) : "";
      updateCareers(target ? value(target.carrera) : "", target ? value(target.grado) : "", target ? value(target.jornada) : "");
    });
    show(form.querySelector("[data-dependent-selectors]"), true);
    show(form.querySelector("[data-offer-fallback]"), false);
    offer.required = false;
    form.dataset.enhanced = "true";
  } else {
    // La selección completa enviada por Django sigue funcionando sin la mejora.
    updateOrigin();
  }
  updateInitialPayment();

  const submits = [...form.querySelectorAll("[data-registration-submit]")];
  const submissionStatus = form.querySelector("[data-registration-status]");
  submits.forEach(submit => {
    submit.dataset.originalLabel = submit.textContent;
    submit.addEventListener("click", () => {
      const withPayment = submit.value === "PAGO";
      const paymentConfirmation = field("confirmar_cobro");
      if (paymentConfirmation) paymentConfirmation.required = withPayment;
      if (initialAmount) initialAmount.required = withPayment && paymentMode.value === "PARCIAL";
    });
  });
  form.addEventListener("submit", event => {
    if (!form.checkValidity()) return;
    if (form.dataset.submitting === "true") { event.preventDefault(); return; }
    form.dataset.submitting = "true";
    if (submissionStatus) submissionStatus.textContent = "Procesando inscripción…";
    const submit = event.submitter || submits[0];
    const action = document.createElement("input");
    action.type = "hidden"; action.name = "accion_registro"; action.value = submit ? submit.value : "PAGO";
    action.dataset.submittedAction = "true"; form.append(action);
    submits.forEach(button => { button.disabled = true; if (button === submit) button.textContent = "Procesando inscripción…"; });
  });
  form.addEventListener("invalid", event => {
    if (submissionStatus) submissionStatus.textContent = "Revisa el campo señalado antes de inscribir.";
    if (event.target.getClientRects().length) setTimeout(() => event.target.scrollIntoView({block: "center"}), 0);
  }, true);
  window.addEventListener("pageshow", () => {
    form.dataset.submitting = "false";
    if (submissionStatus) submissionStatus.textContent = "";
    form.querySelectorAll("[data-submitted-action]").forEach(input => input.remove());
    submits.forEach(submit => { submit.disabled = false; submit.textContent = submit.dataset.originalLabel; });
  });
})();
