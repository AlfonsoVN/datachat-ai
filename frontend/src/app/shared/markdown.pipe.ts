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

/**
 * Markdown mínimo y seguro: se escapa TODO el HTML antes de dar formato, y el resultado
 * pasa además por el sanitizador de Angular al usarse con [innerHTML].
 */
@Pipe({ name: 'markdown', standalone: true })
export class MarkdownPipe implements PipeTransform {
  transform(value: string | null | undefined): string {
    if (!value) return '';
    const blocks: string[] = [];
    // Bloques de código ``` ... ```
    let text = escape(value.replace(/[\u202f\u2009]/g, ' ')).replace(/```(\w*)\n?([\s\S]*?)```/g, (_m, _lang, code) => {
      blocks.push(`<pre><code>${code.trim()}</code></pre>`);
      return `\u0000${blocks.length - 1}\u0000`;
    });

    const out: string[] = [];
    let list: 'ul' | 'ol' | null = null;
    const closeList = () => {
      if (list) out.push(`</${list}>`);
      list = null;
    };

    for (const raw of text.split('\n')) {
      const line = raw.trimEnd();
      const ul = /^\s*[-*•]\s+(.*)$/.exec(line);
      const ol = /^\s*\d+[.)]\s+(.*)$/.exec(line);
      const h = /^(#{1,4})\s+(.*)$/.exec(line);
      const quote = /^&gt;\s?(.*)$/.exec(line);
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
      if (h) out.push(`<h4>${inline(h[2])}</h4>`);
      else if (quote) out.push(`<blockquote>${inline(quote[1])}</blockquote>`);
      else if (/^\u0000\d+\u0000$/.test(line)) out.push(line);
      else if (line.trim()) out.push(`<p>${inline(line)}</p>`);
    }
    closeList();

    return out.join('').replace(/\u0000(\d+)\u0000/g, (_m, i) => blocks[+i]);
  }
}
