/**
 * Formatea un número en español agrupando siempre los miles (8.147,8 y no 8147,8:
 * en es-ES, por defecto, los números de 4 cifras no se agrupan).
 * `useGrouping: 'always'` aún no está en los tipos de TypeScript; los navegadores
 * que no lo entienden lo tratan como `true`.
 */
export function formatNumber(v: number, maxDecimals: number): string {
  return v.toLocaleString('es-ES', { maximumFractionDigits: maxDecimals, useGrouping: 'always' } as unknown as Intl.NumberFormatOptions);
}
