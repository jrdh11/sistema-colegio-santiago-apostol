(() => {
  const photo = document.querySelector("[data-record-photo]");
  const empty = document.querySelector("[data-photo-empty]");
  const unavailable = () => { if (photo) photo.hidden = true; if (empty) empty.hidden = false; };
  photo?.addEventListener("error", unavailable);
  if (photo?.complete && !photo.naturalWidth) unavailable();
  const link=document.querySelector('[data-photo-enlarge]');
  const dialog=document.querySelector('[data-photo-dialog]');
  if(link&&dialog&&typeof dialog.showModal==='function'){
    link.addEventListener('click',event=>{
      if(photo.hidden)return;
      event.preventDefault();dialog.querySelector('img').src=photo.src;dialog.showModal();
    });
    dialog.querySelector('[data-photo-close]').addEventListener('click',()=>dialog.close());
    dialog.addEventListener('click',event=>{if(event.target===dialog)dialog.close();});
    dialog.addEventListener('close',()=>link.focus());
  }
})();
