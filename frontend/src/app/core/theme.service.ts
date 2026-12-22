import { Injectable, signal } from '@angular/core';

export type Theme = 'light' | 'dark';
const KEY = 'theme';

/**
 * Modo día / noche. Por defecto sigue al sistema operativo; si la persona lo cambia,
 * se recuerda en este navegador. index.html aplica el tema antes de arrancar Angular
 * para que no haya un parpadeo al cargar.
 */
@Injectable({ providedIn: 'root' })
export class ThemeService {
  readonly theme = signal<Theme>(this.initial());

  constructor() {
    this.apply(this.theme());
    // Si no ha elegido, seguir los cambios del sistema (p. ej. modo noche automático).
    matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (e) => {
      if (!this.stored()) this.set(e.matches ? 'dark' : 'light', false);
    });
  }

  toggle() {
    this.set(this.theme() === 'dark' ? 'light' : 'dark');
  }

  private set(theme: Theme, remember = true) {
    this.theme.set(theme);
    this.apply(theme);
    if (remember) {
      try {
        localStorage.setItem(KEY, theme);
      } catch {
        /* almacenamiento no disponible: el cambio dura hasta recargar */
      }
    }
  }

  private apply(theme: Theme) {
    document.documentElement.dataset['theme'] = theme;
  }

  private stored(): Theme | null {
    try {
      const v = localStorage.getItem(KEY);
      return v === 'light' || v === 'dark' ? v : null;
    } catch {
      return null;
    }
  }

  private initial(): Theme {
    return this.stored() ?? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  }
}
