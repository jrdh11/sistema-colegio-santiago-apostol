(() => {
  'use strict';
  const form = document.querySelector('[data-preenrollment-form]');
  if (!form) return;
  const months = [...form.querySelectorAll('[name=meses_pago]')];
  const all = document.getElementById('all-months');
  const offer = form.querySelector('[name=oferta]');
  const offers = JSON.parse(document.getElementById('academic-offers-data')?.textContent || '[]');
  const cents = text => { const [whole, fraction=''] = String(text).split('.'); return Number(whole)*100+Number((fraction+'00').slice(0,2)); };
  const money = value => (value/100).toFixed(2);
  const update = () => {
    if (all) all.checked = months.length===10 && months.every(input=>input.checked);
    const selected = offers.find(row=>String(row.id)===offer.value);
    if (!selected) return;
    const fee=cents(selected.tarifa.inscripcion), month=cents(selected.tarifa.mensualidad);
    months.forEach(input=>{
      [...input.parentElement.childNodes].filter(node=>node.nodeType===Node.TEXT_NODE).forEach(node=>{
        node.textContent=node.textContent.replace(/\s*·\s*Q\d+(?:[.,]\d{2})?/g,'');
      });
      let amount=input.parentElement.querySelector('[data-month-price]');
      if (!amount) { amount=document.createElement('span'); amount.dataset.monthPrice=''; input.parentElement.append(amount); }
      amount.textContent=' · Q'+money(month);
    });
    form.querySelector('[data-integrated-estimate]').textContent='Total estimado: Q'+money(fee+month*months.filter(i=>i.checked).length)+'. Revisa el resumen del servidor antes de confirmar.';
  };
  if (all) {
    form.querySelector('[data-all-months-label]').hidden=false;
    all.addEventListener('change',()=>{months.forEach(input=>input.checked=all.checked); update(); invalidate();});
  }
  const invalidate=()=>{
    const confirmation=form.querySelector('[data-confirm-integrated]');
    if (confirmation) confirmation.disabled=true;
    const check=form.querySelector('[name=confirmar_cobro]'); if(check)check.checked=false;
  };
  form.addEventListener('change',event=>{
    update();
    if (!['confirmar_cobro','fotografia'].includes(event.target.name)) invalidate();
  });
  form.addEventListener('input',event=>{if(event.target.name!=='confirmar_cobro')invalidate();});
  form.addEventListener('csa:review',()=>{
    const button=form.querySelector('[data-confirm-integrated]');
    if(button)button.disabled=!form.querySelector('[name=revision_cobro]');
    form.querySelector('#integrated-review')?.focus();
  });
  update();
  form.querySelectorAll('[data-registration-submit]').forEach(button=>button.addEventListener('click',()=>{
    const check=form.querySelector('[name=confirmar_cobro]');
    if(check)check.required=button.value==='PAGO';
  }));
})();
