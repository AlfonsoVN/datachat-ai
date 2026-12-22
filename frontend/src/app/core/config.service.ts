import { HttpClient } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { catchError, firstValueFrom, of } from 'rxjs';
import { API } from './models';

export interface AppConfig {
  demo_only: boolean;
  repo_url: string;
}

/** Configuración pública del servidor (p. ej. si es la demo pública, sin registro). */
@Injectable({ providedIn: 'root' })
export class ConfigService {
  private http = inject(HttpClient);
  readonly demoOnly = signal(false);
  readonly repoUrl = signal('https://github.com/AlfonsoVN/datachat-ai');

  load(): Promise<void> {
    return firstValueFrom(this.http.get<AppConfig>(`${API}/config/`).pipe(catchError(() => of(null)))).then((c) => {
      if (!c) return;
      this.demoOnly.set(c.demo_only);
      if (c.repo_url) this.repoUrl.set(c.repo_url);
    });
  }
}
