/* Mejora progresiva: sin JavaScript todos los filtros permanecen disponibles. */
(() => {
  "use strict";
  const form = document.querySelector("[data-enrollment-filters]");
  if (!form) return;
  const groups = [...form.querySelectorAll("[data-filter-extra]")];
  const toggle = form.querySelector("[data-filter-toggle]");
  const mobile = window.matchMedia("(max-width: 991.98px)");
  let expanded = groups.some(group => group.querySelector('[role="alert"]'));

  const update = () => {
    toggle.hidden = !mobile.matches;
    form.dataset.mobileFilters = String(mobile.matches);
    const hide = mobile.matches && !expanded;
    groups.forEach(group => {
      if (hide && group.contains(document.activeElement)) toggle.focus();
      group.hidden = hide;
    });
    toggle.setAttribute("aria-expanded", String(!hide));
  };
  toggle.addEventListener("click", () => {
    expanded = !expanded;
    update();
  });
  mobile.addEventListener("change", update);
  update();

  const query=form.querySelector('[name=q]');
  let timer, generation=0, controller;
  const load=async(url)=>{
    const current=++generation;controller?.abort();controller=new AbortController();
    const records=document.getElementById('registros');records.setAttribute('aria-busy','true');
    try{
      const response=await fetch(url,{credentials:'same-origin',cache:'no-store',signal:controller.signal});
      const html=new DOMParser().parseFromString(await response.text(),'text/html');
      if(current!==generation)return;
      if(!response.ok||response.redirected||!html.getElementById('registros'))throw new Error();
      records.replaceWith(html.getElementById('registros'));
      document.querySelector('.enrollment-summary')?.replaceWith(html.querySelector('.enrollment-summary'));
      history.replaceState(null,'',url);
    }catch(error){
      if(error.name!=='AbortError'&&current===generation){
        let notice=document.getElementById('search-status');
        if(!notice){notice=document.createElement('p');notice.id='search-status';notice.setAttribute('role','status');records.prepend(notice);}
        notice.textContent='No se pudo actualizar. Puedes utilizar Buscar.';
      }
    }finally{if(current===generation)document.getElementById('registros').removeAttribute('aria-busy');}
  };
  const url=()=>form.action+'?'+new URLSearchParams(new FormData(form));
  const schedule=()=>{++generation;controller?.abort();clearTimeout(timer);timer=setTimeout(()=>load(url()),300);};
  query.addEventListener('input',schedule);
  form.addEventListener('change',schedule);
  form.addEventListener('submit',event=>{event.preventDefault();clearTimeout(timer);load(url());});
  document.addEventListener('click',event=>{
    const link=event.target.closest('#registros .enrollment-pagination a');
    if(link&&!event.ctrlKey&&!event.metaKey&&!event.shiftKey){event.preventDefault();clearTimeout(timer);load(link.href);}
  });
})();
