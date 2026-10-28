(() => {
  const familia = document.querySelector('[name=aporte_familia]');
  const tercero = document.querySelector('[name=aporte_tercero]');
  const salida = document.querySelector('[data-suma-aportes]');
  if (!familia || !tercero || !salida) return;
  const centavos = texto => {
    if (!/^\d+(\.\d{1,2})?$/.test(texto)) return null;
    const [entero, fraccion = ''] = texto.split('.');
    return Number(entero) * 100 + Number(fraccion.padEnd(2, '0'));
  };
  const actualizar = () => {
    const f = centavos(familia.value), t = centavos(tercero.value);
    salida.textContent = f === null || t === null ? 'Indica ambos aportes para mostrar su suma.' :
      'Suma introducida: Q' + ((f + t) / 100).toFixed(2);
  };
  familia.addEventListener('input', actualizar);
  tercero.addEventListener('input', actualizar);
  actualizar();
})();
