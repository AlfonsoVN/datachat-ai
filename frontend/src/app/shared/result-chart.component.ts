import { AfterViewInit, ChangeDetectionStrategy, Component, ElementRef, OnDestroy, effect, inject, input, viewChild } from '@angular/core';
import Chart from 'chart.js/auto';
import { ChartSpec, QueryResult } from '../core/models';
import { ThemeService } from '../core/theme.service';
import { formatNumber } from './format';

// Paleta categórica validada (CVD + contraste) en modo día y noche.
const SERIES = ['#9887ef', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#338ced'];
/** Colores del tema activo (variables CSS de styles.css). */
const css = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

@Component({
  selector: 'app-result-chart',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<div class="chart-box"><canvas #canvas [attr.aria-label]="'Gráfico de ' + spec().y + ' por ' + spec().x" role="img"></canvas></div>`,
  styles: `.chart-box { position: relative; height: 300px; padding: 12px; background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px; }`,
})
export class ResultChartComponent implements AfterViewInit, OnDestroy {
  result = input.required<QueryResult>();
  spec = input.required<ChartSpec>();
  private canvas = viewChild.required<ElementRef<HTMLCanvasElement>>('canvas');
  private chart?: Chart;
  private theme = inject(ThemeService);
  private ready = false;

  constructor() {
    // Al cambiar de modo día/noche se vuelve a dibujar con los colores nuevos.
    effect(() => {
      this.theme.theme();
      if (this.ready) this.draw();
    });
  }

  ngAfterViewInit(): void {
    this.ready = true;
    this.draw();
  }

  private draw(): void {
    this.chart?.destroy();
    const SURFACE = css('--surface-2');
    const TEXT = css('--chart-text');
    const GRID = css('--chart-grid');
    const { columns, rows } = this.result();
    const spec = this.spec();
    const xi = columns.indexOf(spec.x);
    const yi = columns.indexOf(spec.y);
    const labels = rows.map((r) => String(r[xi] ?? '—'));
    const values = rows.map((r) => (typeof r[yi] === 'number' ? (r[yi] as number) : 0));
    // Más de 6 sectores no se leen en un donut: se pasa a barras.
    const type = spec.type === 'pie' && rows.length > 6 ? 'bar' : spec.type;
    const fmt = (v: number) => formatNumber(v, 2);

    Chart.defaults.font.family = "'Roboto', sans-serif";
    Chart.defaults.color = TEXT;

    if (type === 'pie') {
      this.chart = new Chart(this.canvas().nativeElement, {
        type: 'doughnut',
        data: {
          labels,
          datasets: [{ data: values, backgroundColor: SERIES.slice(0, rows.length), borderColor: SURFACE, borderWidth: 2 }],
        },
        options: {
          maintainAspectRatio: false,
          cutout: '58%',
          plugins: {
            legend: { position: 'right', labels: { boxWidth: 12, boxHeight: 12, useBorderRadius: true, borderRadius: 3 } },
            tooltip: { callbacks: { label: (c) => ` ${c.label}: ${fmt(c.parsed)}` } },
          },
        },
      });
      return;
    }

    const color = SERIES[0];
    this.chart = new Chart(this.canvas().nativeElement, {
      type,
      data: {
        labels,
        datasets: [
          {
            label: spec.y,
            data: values,
            backgroundColor: type === 'line' ? 'rgba(152,135,239,0.15)' : color,
            borderColor: color,
            borderWidth: type === 'line' ? 2 : 0,
            borderRadius: type === 'bar' ? { topLeft: 4, topRight: 4 } : 0,
            borderSkipped: 'start',
            maxBarThickness: 44,
            pointRadius: type === 'line' && rows.length <= 40 ? 4 : 0,
            pointHoverRadius: 6,
            pointBackgroundColor: color,
            pointBorderColor: SURFACE,
            pointBorderWidth: 2,
            fill: type === 'line',
            tension: 0.25,
          },
        ],
      },
      options: {
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: (c) => ` ${spec.y}: ${fmt(c.parsed.y ?? 0)}` } },
        },
        scales: {
          x: {
            grid: { display: false },
            title: { display: true, text: spec.x },
            ticks: {
              maxRotation: 40,
              autoSkip: true,
              callback(value) {
                const label = String(this.getLabelForValue(+value));
                return label.length > 16 ? label.slice(0, 15) + '…' : label;
              },
            },
          },
          y: { beginAtZero: true, grid: { color: GRID }, border: { display: false }, ticks: { callback: (v) => fmt(+v) }, title: { display: true, text: spec.y } },
        },
      },
    });
  }

  ngOnDestroy(): void {
    this.chart?.destroy();
  }
}
