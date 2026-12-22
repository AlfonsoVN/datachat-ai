import { Component, effect, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink, RouterLinkActive } from '@angular/router';
import { AuthService } from '../core/auth.service';
import { ConfigService } from '../core/config.service';
import { apiError } from '../core/models';
import { UiService } from '../core/services';
import { ThemeService } from '../core/theme.service';
import { IconComponent } from './icon.component';

// --- Toasts --------------------------------------------------------------------

@Component({
  selector: 'app-toasts',
  standalone: true,
  imports: [IconComponent],
  template: `
    <div class="toasts" aria-live="polite">
      @for (t of ui.toasts(); track t.id) {
        <div class="toast" [class]="t.kind" (click)="ui.dismiss(t.id)">
          <app-icon [name]="t.kind === 'error' ? 'alert' : t.kind === 'info' ? 'info' : 'check'" />
          <span>{{ t.message }}</span>
        </div>
      }
    </div>
  `,
  styles: `
    .toasts { position: fixed; right: 20px; top: calc(var(--nav-h) + 14px); z-index: 3000; display: flex; flex-direction: column; gap: 10px; max-width: 420px; }
    .toast { display: flex; gap: 10px; align-items: flex-start; padding: 12px 16px; border-radius: 12px; color: #fff; cursor: pointer;
             box-shadow: 0 10px 30px rgba(0,0,0,.25); animation: in .25s ease-out; font-size: 14.5px; line-height: 1.4; }
    .success { background: #1f8a5b; } .error { background: #c2414b; } .info { background: #4b55c4; }
    @keyframes in { from { transform: translateY(-10px); opacity: 0; } }
  `,
})
export class ToastsComponent {
  ui = inject(UiService);
}

// --- Modal de login / registro ----------------------------------------------------

@Component({
  selector: 'app-auth-modal',
  standalone: true,
  imports: [FormsModule, IconComponent],
  template: `
    @if (ui.authModal(); as mode) {
      <div class="overlay" (click)="close()">
        <div class="modal" (click)="$event.stopPropagation()" role="dialog" aria-modal="true">
          <button class="icon-btn close" (click)="close()" aria-label="Cerrar"><app-icon name="x" /></button>
          <div class="tabs">
            <button [class.active]="mode === 'login'" (click)="switch('login')">Iniciar sesión</button>
            <button [class.active]="mode === 'register'" (click)="switch('register')">Crear cuenta</button>
          </div>

          <form (ngSubmit)="submit()" #f="ngForm">
            @if (mode === 'register') {
              <div class="row-2">
                <label>Nombre<input name="first_name" [(ngModel)]="form.first_name" required autocomplete="given-name" /></label>
                <label>Apellidos<input name="last_name" [(ngModel)]="form.last_name" autocomplete="family-name" /></label>
              </div>
            }
            <label>Correo electrónico<input type="email" name="email" [(ngModel)]="form.email" required email autocomplete="email" /></label>
            <label>Contraseña
              <input type="password" name="password" [(ngModel)]="form.password" required [minlength]="mode === 'register' ? 8 : 1"
                     [autocomplete]="mode === 'register' ? 'new-password' : 'current-password'" />
            </label>
            @if (mode === 'register') {
              <label>Repite la contraseña<input type="password" name="confirm" [(ngModel)]="form.confirm" required autocomplete="new-password" /></label>
              <p class="hint">Mínimo 8 caracteres, que no sea solo números ni demasiado común.</p>
            }
            @if (error()) { <p class="form-error">{{ error() }}</p> }
            <button class="btn btn-primary full" type="submit" [disabled]="f.invalid || busy()">
              {{ busy() ? 'Un momento…' : mode === 'login' ? 'Entrar' : 'Crear cuenta' }}
            </button>
          </form>
        </div>
      </div>
    }
  `,
  styles: `
    .modal { position: relative; width: min(440px, 92vw); }
    .close { position: absolute; top: 14px; right: 14px; }
    .tabs { display: flex; gap: 6px; margin-bottom: 22px; background: var(--light-2); padding: 5px; border-radius: 12px; }
    .tabs button { flex: 1; border: 0; background: transparent; padding: 10px; border-radius: 9px; font-weight: 600; color: var(--ink-soft); cursor: pointer; }
    .tabs button.active { background: var(--card); color: var(--ink); box-shadow: 0 2px 6px rgba(0,0,0,.08); }
    form { display: flex; flex-direction: column; gap: 14px; }
    .row-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
    .hint { margin: -6px 0 0; font-size: 12.5px; color: var(--ink-muted); }
    .full { width: 100%; justify-content: center; margin-top: 6px; }
  `,
})
export class AuthModalComponent {
  ui = inject(UiService);
  private auth = inject(AuthService);
  private router = inject(Router);
  busy = signal(false);
  error = signal('');
  form = { first_name: '', last_name: '', email: '', password: '', confirm: '' };

  switch(mode: 'login' | 'register') {
    this.error.set('');
    this.ui.authModal.set(mode);
  }

  close() {
    this.ui.authModal.set(null);
    this.error.set('');
  }

  submit() {
    const mode = this.ui.authModal();
    const { first_name, last_name, email, password, confirm } = this.form;
    if (mode === 'register' && password !== confirm) {
      this.error.set('Las contraseñas no coinciden.');
      return;
    }
    this.busy.set(true);
    this.error.set('');
    const req = mode === 'login' ? this.auth.login(email, password) : this.auth.register({ first_name, last_name, email, password });
    req.subscribe({
      next: (user) => {
        this.busy.set(false);
        this.ui.toast(mode === 'login' ? `¡Hola de nuevo, ${user.first_name || user.email}!` : '¡Cuenta creada! Ya puedes añadir tus conexiones.');
        this.form = { first_name: '', last_name: '', email: '', password: '', confirm: '' };
        this.close();
        const target = this.ui.redirectAfterLogin;
        this.ui.redirectAfterLogin = null;
        if (target) this.router.navigateByUrl(target);
      },
      error: (err) => {
        this.busy.set(false);
        this.error.set(apiError(err, mode === 'login' ? 'Correo o contraseña incorrectos.' : 'No se pudo crear la cuenta.'));
      },
    });
  }
}

// --- Modal «Conecta tu propia base de datos» (demo pública) -----------------------

@Component({
  selector: 'app-install-modal',
  standalone: true,
  imports: [IconComponent],
  template: `
    @if (ui.installModal()) {
      <div class="overlay" (click)="close()">
        <div class="modal" (click)="$event.stopPropagation()" role="dialog" aria-modal="true" aria-labelledby="install-title">
          <button class="icon-btn close" (click)="close()" aria-label="Cerrar"><app-icon name="x" /></button>

          <div class="head">
            <span class="logo"><app-icon name="database" [size]="26" /></span>
            <div>
              <h2 id="install-title">Conecta tu propia base de datos</h2>
              <p>Instalado en tu equipo, DataChat AI se conecta directamente a tus bases de datos reales, sin límite de preguntas.</p>
            </div>
          </div>

          <div class="engines">
            <span class="badge mysql">MySQL / MariaDB</span>
            <span class="badge postgresql">PostgreSQL</span>
            <span class="badge sqlite">SQLite</span>
          </div>

          <div class="why">
            <app-icon name="shield" [size]="20" />
            <div>
              <strong>¿Por qué no desde esta web?</strong>
              <span>Por seguridad, la demo pública nunca pide credenciales de bases de datos reales. Al instalarla, todo se queda en tu equipo y las contraseñas se guardan cifradas.</span>
            </div>
          </div>

          <ol class="steps">
            <li>
              <span class="num">1</span>
              <div>
                <strong>Descarga el código</strong>
                <div class="cmd"><code>{{ cloneCmd() }}</code>
                  <button class="icon-btn mini" (click)="copy(cloneCmd())" title="Copiar"><app-icon name="copy" [size]="14" /></button>
                </div>
              </div>
            </li>
            <li>
              <span class="num">2</span>
              <div>
                <strong>Arráncalo con un comando</strong>
                <div class="cmd"><code>{{ startCmd }}</code>
                  <button class="icon-btn mini" (click)="copy(startCmd)" title="Copiar"><app-icon name="copy" [size]="14" /></button>
                </div>
                <small>En Windows. Solo te pide tu clave gratuita de Groq. En Mac o Linux, sigue la guía del README.</small>
              </div>
            </li>
            <li>
              <span class="num">3</span>
              <div>
                <strong>Añade tu conexión y pregunta</strong>
                <small>Crea tu cuenta, ve a <em>Mis conexiones</em> y empieza a hablar con tus datos.</small>
              </div>
            </li>
          </ol>

          <div class="actions">
            <button class="btn btn-secondary" (click)="close()">Seguir con la demo</button>
            <a class="btn btn-primary" [href]="config.repoUrl() + '#puesta-en-marcha'" target="_blank" rel="noopener"><app-icon name="code" [size]="16" /> Ver guía en GitHub</a>
          </div>
        </div>
      </div>
    }
  `,
  styles: `
    .modal { position: relative; width: min(560px, 94vw); }
    .close { position: absolute; top: 14px; right: 14px; }
    .head { display: flex; gap: 16px; align-items: flex-start; padding-right: 28px; }
    .head h2 { margin: 2px 0 6px; }
    .head p { margin: 0; color: var(--ink-soft); line-height: 1.55; }
    .logo { display: inline-grid; place-items: center; flex-shrink: 0; width: 52px; height: 52px; border-radius: 15px; background: var(--gradient); color: #fff;
            box-shadow: 0 10px 24px rgba(110, 142, 251, .35); }
    .engines { display: flex; flex-wrap: wrap; gap: 6px; margin: 16px 0 0 68px; }
    .why { display: flex; gap: 12px; margin: 20px 0; padding: 14px 16px; border-radius: 12px; background: var(--ok-bg); color: var(--ok-ink); }
    .why div { display: flex; flex-direction: column; gap: 3px; font-size: 14px; line-height: 1.5; }
    .why span { color: var(--ink-soft); }
    .steps { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 14px; }
    .steps li { display: flex; gap: 12px; }
    .steps li > div { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 6px; }
    .steps strong { font-size: 15px; }
    .steps small { color: var(--ink-muted); font-size: 13px; line-height: 1.5; }
    .num { display: inline-grid; place-items: center; flex-shrink: 0; width: 26px; height: 26px; border-radius: 8px; background: var(--accent-soft);
           color: var(--accent-strong); font-weight: 700; font-size: 13px; }
    .cmd { display: flex; align-items: center; gap: 6px; padding: 6px 6px 6px 12px; border-radius: 9px; background: var(--light-2); }
    .cmd code { flex: 1; min-width: 0; overflow-x: auto; white-space: nowrap; font-size: 12.5px; color: var(--ink); }
    .icon-btn.mini { width: 28px; height: 28px; color: var(--ink-muted); }
    .actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 24px; flex-wrap: wrap; }
    @media (max-width: 520px) {
      .head { flex-direction: column; gap: 12px; }
      .engines { margin-left: 0; }
      .actions .btn { flex: 1; justify-content: center; }
    }
  `,
})
export class InstallModalComponent {
  ui = inject(UiService);
  config = inject(ConfigService);
  cloneCmd = () => `git clone ${this.config.repoUrl()}.git`;
  readonly startCmd = 'cd datachat-ai; .\\iniciar.ps1';

  close() {
    this.ui.installModal.set(false);
  }

  copy(text: string) {
    navigator.clipboard.writeText(text).then(() => this.ui.toast('Copiado.', 'info', 2000));
  }
}

// --- Navbar --------------------------------------------------------------------

@Component({
  selector: 'app-navbar',
  standalone: true,
  imports: [RouterLink, RouterLinkActive, IconComponent],
  template: `
    <nav class="navbar">
      <a routerLink="/" class="brand"><img src="fav.png" alt="" /><span>DataChat <b>AI</b></span></a>
      <div class="links" [class.open]="open()" (click)="open.set(false)">
        <a routerLink="/" routerLinkActive="active" [routerLinkActiveOptions]="{ exact: true }">Inicio</a>
        <a routerLink="/chat" routerLinkActive="active">Chat</a>
        @if (auth.isLoggedIn()) {
          <a routerLink="/connections" routerLinkActive="active">Mis conexiones</a>
        }
        @if (auth.isAdmin()) {
          <a routerLink="/admin" routerLinkActive="active">Admin</a>
        }
        <div class="right">
          @if (config.demoOnly()) {
            <span class="demo-pill">Demo pública</span>
            <a class="btn btn-ghost-light" [href]="config.repoUrl()" target="_blank" rel="noopener"><app-icon name="code" [size]="16" /> Ver en GitHub</a>
          } @else if (auth.user()) {
            <span class="user"><app-icon name="user" [size]="16" /> {{ auth.user()?.first_name || auth.user()?.email }}</span>
            <button class="btn btn-ghost-light" (click)="auth.logout()"><app-icon name="logout" [size]="16" /> Salir</button>
          } @else if (auth.ready()) {
            <button class="btn btn-ghost-light" (click)="ui.openAuth('login')">Iniciar sesión</button>
            <button class="btn btn-primary" (click)="ui.openAuth('register')">Regístrate</button>
          }
        </div>
      </div>
      <button class="icon-btn theme" (click)="theme.toggle()" [class.dark]="theme.theme() === 'dark'"
              [attr.aria-label]="theme.theme() === 'dark' ? 'Cambiar a modo día' : 'Cambiar a modo noche'"
              [title]="theme.theme() === 'dark' ? 'Modo día' : 'Modo noche'">
        <span class="sun"><app-icon name="sun" [size]="18" /></span>
        <span class="moon"><app-icon name="moon" [size]="17" /></span>
      </button>
      <button class="icon-btn burger" (click)="open.set(!open())" aria-label="Menú"><app-icon name="menu" /></button>
    </nav>
  `,
  styles: `
    .navbar { position: fixed; inset: 0 0 auto 0; height: var(--nav-h); z-index: 1000; display: flex; align-items: center; gap: 28px;
              padding: 0 24px; background: rgba(24, 24, 38, 0.92); backdrop-filter: blur(10px); border-bottom: 1px solid rgba(255,255,255,.06); }
    .brand { display: flex; align-items: center; gap: 10px; color: #fff; text-decoration: none; font-family: 'Poppins', sans-serif; font-size: 19px; font-weight: 600; }
    .brand img { height: 34px; width: auto; }
    .brand b { background: var(--gradient); -webkit-background-clip: text; background-clip: text; color: transparent; }
    .links { display: flex; align-items: center; gap: 6px; flex: 1; }
    .links > a { color: #c5c5d8; text-decoration: none; padding: 8px 14px; border-radius: 9px; font-weight: 500; transition: .2s; }
    .links > a:hover { color: #fff; background: rgba(255,255,255,.06); }
    .links > a.active { color: #fff; background: rgba(138, 131, 244, .22); }
    .right { margin-left: auto; display: flex; align-items: center; gap: 10px; }
    .user { display: flex; align-items: center; gap: 6px; color: #c5c5d8; font-size: 14px; margin-right: 4px; }
    .burger { display: none; color: #fff; }
    .theme { position: relative; flex-shrink: 0; width: 38px; height: 38px; color: #f6c445; border: 1px solid rgba(255,255,255,.14); border-radius: 11px; overflow: hidden; }
    .theme:hover { background: rgba(255,255,255,.08); }
    .theme:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
    .theme span { position: absolute; inset: 0; display: grid; place-items: center; transition: transform .35s ease, opacity .25s; }
    .theme .moon { color: #c9c4ff; transform: translateY(120%) rotate(-40deg); opacity: 0; }
    .theme.dark .sun { transform: translateY(-120%) rotate(40deg); opacity: 0; }
    .theme.dark .moon { transform: none; opacity: 1; }
    @media (prefers-reduced-motion: reduce) { .theme span { transition: none; } }
    .demo-pill { font-size: 12.5px; padding: 4px 10px; border-radius: 999px; background: rgba(240, 164, 58, .15); color: var(--warning); }
    @media (max-width: 860px) {
      .burger { display: inline-flex; }
      .theme { margin-left: auto; }
      .navbar { gap: 10px; }
      .links { display: none; position: absolute; top: var(--nav-h); left: 0; right: 0; flex-direction: column; align-items: stretch;
               background: #1b1b2c; padding: 12px; border-bottom: 1px solid rgba(255,255,255,.08); }
      .links.open { display: flex; }
      .right { margin: 8px 0 0; flex-wrap: wrap; }
    }
  `,
})
export class NavbarComponent {
  auth = inject(AuthService);
  config = inject(ConfigService);
  ui = inject(UiService);
  theme = inject(ThemeService);
  open = signal(false);

  constructor() {
    // Si la sesión caduca y no se puede renovar, avisar.
    let wasLogged = false;
    effect(() => {
      const logged = this.auth.isLoggedIn();
      if (wasLogged && !logged && this.auth.ready()) this.ui.toast('Sesión cerrada.', 'info');
      wasLogged = logged;
    });
  }
}
