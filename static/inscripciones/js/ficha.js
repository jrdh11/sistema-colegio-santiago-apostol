(() => {
  const photo = document.querySelector("[data-record-photo]");
  const empty = document.querySelector("[data-photo-empty]");
  const unavailable = () => { if (photo) photo.hidden = true; if (empty) empty.hidden = false; };
  photo?.addEventListener("error", unavailable);
  if (photo?.complete && !photo.naturalWidth) unavailable();
})();
