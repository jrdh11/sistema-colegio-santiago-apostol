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
  const url=()=>{
    const target=new URL(form.action,location.href);
    target.search=new URLSearchParams(new FormData(form)).toString();
    if(!query.value.trim())target.searchParams.delete('q');
    return target;
  };
  const notice=(message,role)=>{
    const records=document.getElementById('registros');
    const title=document.createElement('h3');
    title.id='records-title';title.className='section-title';title.textContent='Estudiantes registrados';
    const detail=document.createElement('p');
    detail.id='search-status';detail.className='enrollment-empty';
    detail.setAttribute('role',role);detail.textContent=message;
    records.replaceChildren(title,detail);
    const summary=document.querySelector('.enrollment-summary');
    if(summary)summary.textContent=message;
  };
  const load=async(target,current)=>{
    controller=new AbortController();
    try{
      const response=await fetch(target,{credentials:'same-origin',cache:'no-store',signal:controller.signal});
      if(!response.ok||response.redirected)throw new Error('search_failed');
      const html=new DOMParser().parseFromString(await response.text(),'text/html');
      const updated=html.getElementById('registros');
      const summary=html.querySelector('.enrollment-summary');
      if(!updated||!summary)throw new Error('missing_results');
      if(current!==generation)return;
      document.getElementById('registros').replaceWith(updated);
      document.querySelector('.enrollment-summary').replaceWith(summary);
    }catch(error){
      if(current===generation&&error.name!=='AbortError'){
        notice('No se pudo actualizar. Utiliza Buscar para cargar esta consulta.','alert');
      }
    }finally{
      if(current===generation)document.getElementById('registros')?.removeAttribute('aria-busy');
    }
  };
  const schedule=(target,delay)=>{
    const current=++generation;
    clearTimeout(timer);controller?.abort();
    history.replaceState(null,'',target);
    notice('Buscando estudiantes…','status');
    document.getElementById('registros').setAttribute('aria-busy','true');
    timer=setTimeout(()=>load(target,current),delay);
  };
  query.addEventListener('input',()=>schedule(url(),300));
  form.addEventListener('change',()=>schedule(url(),300));
  form.addEventListener('submit',()=>{clearTimeout(timer);controller?.abort();});
  document.addEventListener('click',event=>{
    const link=event.target.closest('#registros .enrollment-pagination a');
    if(link&&!event.ctrlKey&&!event.metaKey&&!event.shiftKey){
      event.preventDefault();schedule(new URL(link.href,location.href),0);
    }
  });
})();
