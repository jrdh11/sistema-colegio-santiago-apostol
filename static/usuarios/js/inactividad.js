(() => {
  "use strict";
  const script = document.currentScript;
  if (!script) return;
  const idle = Number(script.dataset.idleSeconds) * 1000;
  const activityKey = `csa:actividad:${script.dataset.userId}`;
  const logoutKey = `csa:salida:${script.dataset.userId}`;
  const started = Date.now();
  let localActivity = started;
  let lastSync = started;
  let finishing = false;

  const stored = key => {
    try { return Number(localStorage.getItem(key)) || 0; } catch { return 0; }
  };
  const save = (key, value) => {
    try { localStorage.setItem(key, String(value)); } catch { /* Una pestaña sigue protegida por el servidor. */ }
  };
  const latest = () => Math.max(localActivity, stored(activityKey));
  save(activityKey, started);

  const finish = async () => {
    if (finishing) return;
    finishing = true;
    save(logoutKey, Date.now());
    try {
      await fetch(script.dataset.logoutUrl, {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: {"X-CSRFToken": script.dataset.csrf, "X-Requested-With": "XMLHttpRequest"}
      });
    } catch { /* El siguiente acceso seguirá sujeto al vencimiento del servidor. */ }
    location.replace(script.dataset.loginUrl);
  };
  const check = () => {
    if (finishing) return true;
    if (stored(logoutKey) > started || Date.now() - latest() >= idle) {
      finish();
      return true;
    }
    return false;
  };
  const sync = async () => {
    try {
      const response = await fetch(script.dataset.activityUrl, {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: {"X-CSRFToken": script.dataset.csrf, "X-Requested-With": "XMLHttpRequest"}
      });
      if (!response.ok || response.redirected) finish();
    } catch { /* La próxima interacción o navegación comprobará la sesión. */ }
  };
  const interaction = event => {
    if (!event.isTrusted || check()) return;
    const now = Date.now();
    localActivity = now;
    save(activityKey, now);
    if (now - lastSync >= 30000) {
      lastSync = now;
      sync();
    }
  };

  for (const name of ["keydown", "pointerdown", "touchstart", "wheel", "input"])
    addEventListener(name, interaction, {passive: true, capture: true});
  addEventListener("storage", event => {
    if (event.key === logoutKey) check();
  });
  addEventListener("pageshow", check);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) check(); });
  setInterval(check, 15000);
  document.addEventListener("submit", event => {
    if (event.target.action === new URL(script.dataset.logoutUrl, location.href).href)
      save(logoutKey, Date.now());
  }, true);
})();
