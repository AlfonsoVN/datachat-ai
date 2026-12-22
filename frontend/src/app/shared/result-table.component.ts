import { ChangeDetectionStrategy, Component, computed, input, signal } from '@angular/core';
import { QueryResult } from '../core/models';
import { formatNumber } from './format';
import { IconComponent } from './icon.component';

const PAGE = 50;

const RAW_NUMBER_COLUMN = /(^|_)(id|year|anio|ano|año|codigo|cod|code|cp|telefono|tel|phone|zip)(_|$)/i;

@Component({
  selector: 'app-result-table',
  standalone: true,
  imports: [IconComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (result().columns.length) {
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              @for (c of result().columns; track $index) {
                <th>{{ c }}</th>
              }
            </tr>
          </thead>
          <tbody>
            @for (row of visibleRows(); track $index) {
              <tr>
                @for (cell of row; track $index) {
                  <td [class.null]="cell === null" [class.num]="isNum(cell)">{{ format(cell, result().columns[$index]) }}</td>
                }
              </tr>
            } @empty {
              <tr><td class="empty" [attr.colspan]="result().columns.length">Sin resultados</td></tr>
            }
          </tbody>
        </table>
      </div>
      <div class="table-footer">
        <span>
          {{ result().row_count }} fila{{ result().row_count === 1 ? '' : 's' }}
          @if (result().truncated) { <span class="warn">(se muestran las primeras {{ result().row_count }})</span> }
          @if (result().duration_ms !== undefined) { · {{ result().duration_ms }} ms }
        </span>
        <span class="actions">
          @if (result().rows.length > shown()) {
            <button class="btn-link" (click)="shown.set(shown() + PAGE)">Ver más</button>
          }
          <button class="btn-link" (click)="downloadCsv()" title="Descargar CSV"><app-icon name="download" [size]="14" /> CSV</button>
        </span>
      </div>
    } @else if (result().affected_rows !== null) {
      <div class="affected">
        <app-icon name="check" /> Sentencia ejecutada: {{ result().affected_rows }} fila{{ result().affected_rows === 1 ? '' : 's' }}
        afectada{{ result().affected_rows === 1 ? '' : 's' }}.
      </div>
    } @else {
      <div class="affected"><app-icon name="check" /> Sentencia ejecutada correctamente.</div>
    }
  `,
  styles: `
    .table-wrap { max-height: 360px; overflow: auto; border: 1px solid var(--border); border-radius: 10px; background: var(--surface-2); }
    table { width: 100%; border-collapse: collapse; font-size: 13.5px; }
    th { position: sticky; top: 0; background: var(--surface-3); color: var(--text); text-align: left; padding: 9px 12px; font-weight: 600; white-space: nowrap; }
    td { padding: 8px 12px; border-top: 1px solid var(--border); color: var(--text-soft); max-width: 340px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    tbody tr:hover td { background: rgba(138, 131, 244, 0.08); }
    td.num { text-align: right; font-variant-numeric: tabular-nums; }
    td.null { color: var(--text-muted); font-style: italic; }
    td.empty { text-align: center; color: var(--text-muted); padding: 18px; }
    .table-footer { display: flex; justify-content: space-between; align-items: center; margin-top: 6px; font-size: 12.5px; color: var(--text-muted); }
    .actions { display: flex; gap: 12px; }
    .warn { color: var(--warning); }
    .affected { display: flex; gap: 8px; align-items: center; color: var(--success); font-weight: 500; }
  `,
})
export class ResultTableComponent {
  readonly PAGE = PAGE;
  result = input.required<QueryResult>();
  shown = signal(PAGE);
  visibleRows = computed(() => this.result().rows.slice(0, this.shown()));

  isNum(v: unknown): boolean {
    return typeof v === 'number';
  }

  format(v: unknown, column = ''): string {
    if (v === null || v === undefined) return 'NULL';
    if (typeof v === 'number') {
      // Años, ids, códigos o teléfonos se muestran tal cual (2026, no 2.026).
      if (Number.isInteger(v) && RAW_NUMBER_COLUMN.test(column)) return String(v);
      return formatNumber(v, Number.isInteger(v) ? 0 : 4);
    }
    if (typeof v === 'boolean') return v ? 'true' : 'false';
    return String(v);
  }

  downloadCsv(): void {
    const { columns, rows } = this.result();
    const esc = (v: unknown) => {
      const s = v === null || v === undefined ? '' : String(v);
      return /[",;\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const csv = [columns, ...rows].map((r) => r.map(esc).join(',')).join('\n');
    const url = URL.createObjectURL(new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8' }));
    const a = Object.assign(document.createElement('a'), { href: url, download: 'resultado.csv' });
    a.click();
    URL.revokeObjectURL(url);
  }
}
