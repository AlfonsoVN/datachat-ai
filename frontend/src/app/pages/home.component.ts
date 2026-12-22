import { Component, inject } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { AuthService } from '../core/auth.service';
import { ConfigService } from '../core/config.service';
import { UiService } from '../core/services';
import { IconComponent } from '../shared/icon.component';

@Component({
  selector: 'app-home',
  standalone: true,
  imports: [RouterLink, IconComponent],
  template: `
    <div class="page home">
      <header class="hero">
        <div class="hero-text">
          <span class="pill"><app-icon name="sparkles" [size]="14" /> IA gratuita · Groq</span>
          <h1>Habla con tus bases de datos</h1>
          <p>Pregunta en español y DataChat AI escribe el SQL, lo ejecuta de forma segura y te responde con datos, tablas y gráficos.</p>
          <div class="hero-actions">
            <a class="btn btn-light" routerLink="/chat/demo"><app-icon name="play" [size]="16" /> Probar la demo</a>
            @if (config.demoOnly()) {
              <a class="btn btn-outline" [href]="config.repoUrl()" target="_blank" rel="noopener"><app-icon name="code" [size]="16" /> Código en GitHub</a>
            } @else if (auth.isLoggedIn()) {
              <a class="btn btn-outline" routerLink="/connections/new"><app-icon name="plus" [size]="16" /> Añadir mi base de datos</a>
            } @else {
              <button class="btn btn-outline" (click)="ui.openAuth('register')">Crear cuenta gratis</button>
            }
          </div>
        </div>
        <img class="preview" src="chat-preview.png" width="1380" height="844" alt="Vista del chat de DataChat AI con un gráfico de clientes por ciudad" />
      </header>

      <section class="steps">
        <h2>Así funciona</h2>
        <div class="grid">
          @for (s of steps; track s.title; let i = $index) {
            <div class="card step">
              <span class="num">{{ i + 1 }}</span>
              <h3>{{ s.title }}</h3>
              <p>{{ s.text }}</p>
            </div>
          }
        </div>
      </section>

      <section class="features">
        <h2>Funcionalidades principales</h2>
        <div class="grid">
          <button class="card feature" (click)="go('/connections/new')">
            <span class="ic"><app-icon name="database" [size]="26" /></span>
            <h3>Conexiones flexibles</h3>
            <p>MySQL, MariaDB, PostgreSQL y SQLite. Las contraseñas se guardan cifradas y nunca vuelven al navegador.</p>
          </button>
          <button class="card feature" (click)="router.navigateByUrl('/chat')">
            <span class="ic"><app-icon name="chat" [size]="26" /></span>
            <h3>Chat inteligente</h3>
            <p>Entiende el esquema completo y el contexto de la conversación. Si una consulta falla, la corrige sola.</p>
          </button>
          <button class="card feature" (click)="go('/connections')">
            <span class="ic"><app-icon name="shield" [size]="26" /></span>
            <h3>Seguro por defecto</h3>
            <p>Las consultas de lectura van en modo solo lectura. Cualquier cambio en tus datos necesita tu confirmación.</p>
          </button>
        </div>
      </section>

      @if (config.demoOnly()) {
        <section class="cta card">
          <h2>¿Quieres usarlo con tus bases de datos?</h2>
          <p>Esta es una demo pública de solo lectura. El proyecto es open source: instálalo en tu equipo y conecta MySQL, PostgreSQL o SQLite.</p>
          <div class="hero-actions center">
            <a class="btn btn-primary" [href]="config.repoUrl()" target="_blank" rel="noopener">Ver el código e instrucciones</a>
            <a class="btn btn-secondary" routerLink="/chat/demo">Probar la demo</a>
          </div>
        </section>
      } @else if (!auth.isLoggedIn() && auth.ready()) {
        <section class="cta card">
          <h2>¿Listo para transformar tus datos?</h2>
          <p>Crea una cuenta, conecta tu base de datos y empieza a preguntar.</p>
          <div class="hero-actions center">
            <button class="btn btn-primary" (click)="ui.openAuth('register')">Crear cuenta</button>
            <button class="btn btn-secondary" (click)="ui.openAuth('login')">Iniciar sesión</button>
          </div>
        </section>
      }
    </div>
  `,
  styles: `
    .hero { display: grid; grid-template-columns: 1fr 1.1fr; align-items: center; gap: 32px; padding: 48px 56px; border-radius: 24px;
            background: linear-gradient(135deg, #6e8efb, #a777e3, #7f59ae); color: #fff; box-shadow: 0 20px 50px rgba(110, 90, 200, .3); }
    .hero h1 { font-size: clamp(34px, 5vw, 54px); line-height: 1.08; margin: 14px 0; }
    .hero p { font-size: 19px; line-height: 1.6; opacity: .95; max-width: 560px; margin: 0; }
    .hero .preview { width: 100%; height: auto; border-radius: 14px; box-shadow: 0 24px 50px rgba(20, 10, 60, .35); border: 1px solid rgba(255,255,255,.25); }
    .pill { display: inline-flex; align-items: center; gap: 6px; padding: 6px 12px; border-radius: 999px; background: rgba(255,255,255,.18); font-size: 13px; font-weight: 500; }
    .hero-actions { display: flex; gap: 12px; margin-top: 28px; flex-wrap: wrap; }
    .hero-actions.center { justify-content: center; }
    .btn-light { background: #fff; color: #5a4fcf; font-weight: 600; }
    .btn-outline { background: transparent; color: #fff; border-color: rgba(255,255,255,.6); }
    .btn-outline:hover { background: rgba(255,255,255,.12); }
    section { margin-top: 64px; }
    h2 { text-align: center; font-size: 30px; margin: 0 0 32px; position: relative; padding-bottom: 14px; }
    h2::after { content: ''; position: absolute; bottom: 0; left: 50%; transform: translateX(-50%); width: 60px; height: 4px; border-radius: 2px; background: var(--gradient); }
    .grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 22px; }
    .step, .feature { padding: 28px; text-align: left; }
    .step h3, .feature h3 { margin: 14px 0 8px; font-size: 19px; }
    .step p, .feature p { margin: 0; color: var(--ink-soft); line-height: 1.6; }
    .num { display: inline-grid; place-items: center; width: 36px; height: 36px; border-radius: 10px; background: var(--gradient); color: #fff; font-weight: 700; }
    .feature { font: inherit; color: inherit; cursor: pointer; transition: transform .2s, box-shadow .2s; }
    .feature:hover { transform: translateY(-6px); box-shadow: 0 18px 40px rgba(110, 90, 200, .18); }
    .ic { display: inline-grid; place-items: center; width: 52px; height: 52px; border-radius: 14px; background: var(--accent-soft); color: var(--accent-strong); }
    .cta { text-align: center; padding: 44px 24px; }
    .cta p { color: var(--ink-soft); font-size: 17px; }
    @media (max-width: 860px) {
      .hero { grid-template-columns: 1fr; padding: 32px 24px; }
      .grid { grid-template-columns: 1fr; }
    }
  `,
})
export class HomeComponent {
  auth = inject(AuthService);
  ui = inject(UiService);
  router = inject(Router);
  config = inject(ConfigService);

  steps = [
    { title: 'Conecta tu base de datos', text: 'Añade los datos de conexión y compruébala con un clic. También puedes probar con nuestra tienda de demostración.' },
    { title: 'Pregunta en lenguaje natural', text: '"¿Qué productos se vendieron más el último mes?" La IA genera el SQL a partir de tu esquema real.' },
    { title: 'Obtén la respuesta', text: 'Ves el resultado en una tabla o un gráfico, una explicación en español y el SQL usado.' },
  ];

  go(path: string) {
    if (this.config.demoOnly()) window.open(this.config.repoUrl(), '_blank', 'noopener');
    else if (this.auth.isLoggedIn()) this.router.navigateByUrl(path);
    else this.ui.openAuth('login', path);
  }
}
