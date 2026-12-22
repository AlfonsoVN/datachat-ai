import { HttpClient } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { Observable, catchError, finalize, map, of, shareReplay, switchMap, tap, throwError } from 'rxjs';
import { API, Tokens, User } from './models';

const ACCESS = 'access_token';
const REFRESH = 'refresh_token';

function tokenExp(token: string | null): number {
  if (!token) return 0;
  try {
    const payload = JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
    return (payload.exp ?? 0) * 1000;
  } catch {
    return 0;
  }
}

@Injectable({ providedIn: 'root' })
export class AuthService {
  private http = inject(HttpClient);
  private router = inject(Router);

  readonly user = signal<User | null>(null);
  /** true cuando ya sabemos si hay sesión (evita parpadeos y guards prematuros). */
  readonly ready = signal(false);
  readonly isLoggedIn = computed(() => this.user() !== null);
  readonly isAdmin = computed(() => !!this.user()?.is_admin);

  private refreshing$: Observable<string> | null = null;
  private loading$: Observable<User | null> | null = null;

  get accessToken(): string | null {
    return localStorage.getItem(ACCESS);
  }

  hasSession(): boolean {
    return !!localStorage.getItem(REFRESH) && tokenExp(localStorage.getItem(REFRESH)) > Date.now();
  }

  accessExpired(): boolean {
    return tokenExp(this.accessToken) - 30_000 < Date.now();
  }

  /** Carga el usuario actual (una sola petición aunque se llame varias veces). */
  loadUser(): Observable<User | null> {
    if (this.ready()) return of(this.user());
    if (!this.hasSession()) {
      this.ready.set(true);
      return of(null);
    }
    this.loading$ ??= this.http.get<User>(`${API}/auth/me/`).pipe(
      tap((u) => this.user.set(u)),
      catchError(() => {
        this.clear();
        return of(null);
      }),
      finalize(() => {
        this.ready.set(true);
        this.loading$ = null;
      }),
      shareReplay(1),
    );
    return this.loading$;
  }

  login(email: string, password: string): Observable<User> {
    return this.http.post<Tokens>(`${API}/auth/login/`, { email, password }).pipe(
      tap((t) => this.store(t)),
      switchMap(() => this.http.get<User>(`${API}/auth/me/`)),
      tap((u) => {
        this.user.set(u);
        this.ready.set(true);
      }),
    );
  }

  register(data: { first_name: string; last_name: string; email: string; password: string }): Observable<User> {
    return this.http.post(`${API}/auth/register/`, data).pipe(switchMap(() => this.login(data.email, data.password)));
  }

  logout(): void {
    const refresh = localStorage.getItem(REFRESH);
    if (refresh) this.http.post(`${API}/auth/logout/`, { refresh }).subscribe({ error: () => {} });
    this.clear();
    this.router.navigateByUrl('/');
  }

  /** Renueva el access token. Peticiones concurrentes comparten la misma renovación. */
  refresh(): Observable<string> {
    const refresh = localStorage.getItem(REFRESH);
    if (!refresh) return throwError(() => new Error('Sin sesión'));
    this.refreshing$ ??= this.http.post<Tokens>(`${API}/auth/refresh/`, { refresh }).pipe(
      tap((t) => this.store(t)),
      map((t) => t.access),
      catchError((err) => {
        this.clear();
        return throwError(() => err);
      }),
      finalize(() => (this.refreshing$ = null)),
      shareReplay(1),
    );
    return this.refreshing$;
  }

  private store(t: Partial<Tokens>): void {
    if (t.access) localStorage.setItem(ACCESS, t.access);
    if (t.refresh) localStorage.setItem(REFRESH, t.refresh);
  }

  private clear(): void {
    localStorage.removeItem(ACCESS);
    localStorage.removeItem(REFRESH);
    this.user.set(null);
  }
}
