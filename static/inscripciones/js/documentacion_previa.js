(() => {
  const form=document.querySelector('[data-documentation-url]');
  if(!form)return;
  let timer, request=0, controller;
  const update=async()=>{
    const generation=++request; controller?.abort(); controller=new AbortController();
    const fields=form.elements, offer=fields.oferta.value;
    const target=document.getElementById('documentation-preview');
    if(!offer){target.textContent='Selecciona el grado para consultar los requisitos.';return;}
    const selected=new Set([...target.querySelectorAll('input[name="documentos_confirmados"]:checked')].map(input=>input.value));
    const params=new URLSearchParams({oferta:offer});
    if(fields.estudia_en_colegio.checked)params.set('estudia_en_colegio','on');
    if(fields.establecimiento_origen.value)params.set('establecimiento_origen',fields.establecimiento_origen.value);
    if(fields.codigo_personal?.value||form.dataset.codeKnown==='true')params.set('codigo_disponible','on');
    if(fields.es_traslado?.checked||fields.verificacion_traslado?.value)params.set('traslado','on');
    if(fields.primer_ingreso_escolar?.checked)params.set('primer_ingreso_escolar','on');
    try{
      const response=await fetch(form.dataset.documentationUrl+'?'+params,{credentials:'same-origin',cache:'no-store',signal:controller.signal});
      if(generation!==request)return;
      const html=new DOMParser().parseFromString(await response.text(),'text/html');
      if(generation!==request)return;
      const replacement=html.getElementById('documentation-preview');
      if(!replacement)throw new Error();
      replacement.querySelectorAll('input[name="documentos_confirmados"]').forEach(input=>{if(!input.disabled&&selected.has(input.value))input.checked=true;});
      target.replaceWith(replacement);
    }catch(error){if(error.name!=='AbortError'&&generation===request)target.textContent='No se pudo consultar la documentación. Revisa la conexión.';}
  };
  const schedule=event=>{
    if(['oferta','nivel','grado','carrera','jornada','estudia_en_colegio','es_traslado','primer_ingreso_escolar','establecimiento_origen','codigo_personal','verificacion_traslado'].includes(event.target.name)){
      ++request;controller?.abort();clearTimeout(timer);timer=setTimeout(update,250);
    }
  };
  form.addEventListener('change',schedule);form.addEventListener('input',schedule);update();
})();
