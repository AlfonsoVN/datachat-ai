import { Pipe, PipeTransform } from '@angular/core';

function escape(s: string): string {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function inline(s: string): string {
  return s
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
}

const ROW = /^\s*\|(.*)\|\s*$/;
const SEPARATOR = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
const NUMERIC = /^[-+]?[\d.,\s]+%?(\s?€)?$/;

function cells(line: string): string[] {
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());
}

function table(lines: string[]): string {
  const align = cells(lines[1]).map((c) => (c.endsWith(':') ? (c.startsWith(':') ? 'c' : 'r') : ''));
  const titles = cells(lines[0]);
  const head = titles.map((c, i) => `<th${align[i] ? ` class="${align[i]}"` : ''}>${inline(c)}</th>`).join('');
  const body = lines
    .slice(2)
    .map((l) => {
      const row = cells(l)
        .map((c, i) => {
          const a = align[i] || (NUMERIC.test(c) ? 'r' : '');
          // Etiqueta con el título de la columna: solo se ve en móvil, donde cada fila es una ficha.
          const label = titles[i] ? `<span class="md-l">${inline(titles[i])}</span>` : '';
          return `<td${a ? ` class="${a}"` : ''}>${label}${inline(c)}</td>`;
        })
        .join('');
      return `<tr>${row}</tr>`;
    })
    .join('');
  return `<div class="md-table"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}

/**
 * Markdown mínimo y seguro: se escapa TODO el HTML antes de dar formato, y el resultado
 * pasa además por el sanitizador de Angular al usarse con [innerHTML].
 * Soporta párrafos, listas, títulos, citas, separadores, código y tablas.
 */
@Pipe({ name: 'markdown', standalone: true })
export class MarkdownPipe implements PipeTransform {
  transform(value: string | null | undefined): string {
    if (!value) return '';
    const blocks: string[] = [];
    // Bloques de código ``` ... ```
    const text = escape(value.replace(/[  ]/g, ' ')).replace(/```(\w*)\n?([\s\S]*?)```/g, (_m, _lang, code) => {
      blocks.push(`<pre><code>${code.trim()}</code></pre>`);
      return `\n\u0000${blocks.length - 1}\u0000\n`;
    });

    const out: string[] = [];
    let list: 'ul' | 'ol' | null = null;
    const closeList = () => {
      if (list) out.push(`</${list}>`);
      list = null;
    };

    const lines = text.split('\n');
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i].trimEnd();

      if (ROW.test(line) && i + 1 < lines.length && SEPARATOR.test(lines[i + 1])) {
        closeList();
        const rows = [line, lines[i + 1]];
        i += 2;
        while (i < lines.length && ROW.test(lines[i])) rows.push(lines[i++]);
        i--;
        out.push(table(rows));
        continue;
      }

      const ul = /^\s*[-*•]\s+(.*)$/.exec(line);
      const ol = /^\s*\d+[.)]\s+(.*)$/.exec(line);
      if (ul || ol) {
        const kind = ul ? 'ul' : 'ol';
        if (list !== kind) {
          closeList();
          out.push(`<${kind}>`);
          list = kind;
        }
        out.push(`<li>${inline((ul ?? ol)![1])}</li>`);
        continue;
      }
      closeList();

      const h = /^(#{1,4})\s+(.*)$/.exec(line);
      const quote = /^&gt;\s?(.*)$/.exec(line);
      if (h) out.push(h[1].length <= 2 ? `<h3>${inline(h[2])}</h3>` : `<h4>${inline(h[2])}</h4>`);
      else if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) out.push('<hr>');
      else if (quote) out.push(`<blockquote>${inline(quote[1])}</blockquote>`);
      else if (/^\u0000\d+\u0000$/.test(line)) out.push(line);
      else if (line.trim()) out.push(`<p>${inline(line)}</p>`);
    }
    closeList();

    return out.join('').replace(/\u0000(\d+)\u0000/g, (_m, i) => blocks[+i]);
  }
}
