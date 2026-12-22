import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Connection, ConnectionInput, DB_TYPES, DbType, apiError } from '../core/models';
import { ConnectionsService, UiService } from '../core/services';
import { IconComponent } from '../shared/icon.component';

// --- Lista -----------------------------------------------------------------

@Component({
  selector: 'app-connections',
  standalone: true,
  imports: [RouterLink, DatePipe, IconComponent],
  template: `
    <div class="page">
      <div class="page-header">
        <div>
          <h1>Mis conexiones</h1>
          <p>Las bases de datos a las que puede consultar tu asistente.</p>
        </div>
        <a class="btn btn-primary" routerLink="/connections/new"><app-icon name="plus" [size]="16" /> Nueva conexión</a>
      </div>

      @if (loading()) {
        <div class="empty-state"><div class="spinner" style="margin: 0 auto"></div></div>
      } @else if (!connections().length) {
        <div class="card empty-state">
          <app-icon name="database" [size]="40" />
          <h3>Aún no tienes conexiones</h3>
          <p>Añade tu primera base de datos o prueba antes con la demo.</p>
          <div style="display: flex; gap: 10px; justify-content: center; margin-top: 18px">
            <a class="btn btn-primary" routerLink="/connections/new">Añadir conexión</a>
            <a class="btn btn-secondary" routerLink="/chat/demo">Probar la demo</a>
          </div>
        </div>
      } @else {
        <div class="grid">
          @for (c of connections(); track c.id) {
            <div class="card conn">
              <div class="top">
                <span class="badge" [class]="c.db_type">{{ label(c.db_type) }}</span>
                <div class="actions">
                  <a class="icon-btn" [routerLink]="['/connections', c.id, 'edit']" title="Editar"><app-icon name="edit" [size]="16" /></a>
                  <button class="icon-btn danger" (click)="remove(c)" title="Eliminar"><app-icon name="trash" [size]="16" /></button>
                </div>
              </div>
              <h3>{{ c.name }}</h3>
              <p class="meta">
                @if (c.db_type === 'sqlite') { {{ c.database }} }
                @else { {{ c.username ? c.username + '@' : '' }}{{ c.host }}:{{ c.port }}/{{ c.database }} }
              </p>
              <p class="meta small">{{ c.conversation_count }} chat{{ c.conversation_count === 1 ? '' : 's' }} · actualizada {{ c.updated_at | date: 'd MMM y' }}</p>
              <div class="bottom">
                <a class="btn btn-primary btn-sm" [routerLink]="['/chat', c.id]"><app-icon name="chat" [size]="15" /> Abrir chat</a>
                <button class="btn btn-secondary btn-sm" (click)="test(c)" [disabled]="testing() === c.id">
                  {{ testing() === c.id ? 'Probando…' : 'Probar' }}
                </button>
              </div>
            </div>
          }
        </div>
      }
    </div>
  `,
  styles: `
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(320px, 100%), 1fr)); gap: 18px; }
    .grid > * { min-width: 0; }
    .conn { padding: 20px; display: flex; flex-direction: column; }
    .top { display: flex; justify-content: space-between; align-items: center; }
    .actions { display: flex; gap: 2px; color: var(--ink-muted); }
    h3 { margin: 12px 0 4px; font-size: 18px; word-break: break-word; }
    .meta { margin: 2px 0; color: var(--ink-soft); font-size: 14px; word-break: break-all; font-family: 'JetBrains Mono', monospace; }
    .meta.small { font-family: inherit; color: var(--ink-muted); font-size: 13px; margin-top: 6px; }
    .bottom { display: flex; gap: 8px; margin-top: 16px; flex-wrap: wrap; }
  `,
})
export class ConnectionsComponent implements OnInit {
  private api = inject(ConnectionsService);
  private ui = inject(UiService);
  connections = signal<Connection[]>([]);
  loading = signal(true);
  testing = signal<number | null>(null);

  ngOnInit() {
    this.api.list().subscribe({
      next: (c) => {
        this.connections.set(c);
        this.loading.set(false);
      },
      error: (e) => {
        this.loading.set(false);
        this.ui.error(apiError(e));
      },
    });
  }

  label(t: DbType) {
    return DB_TYPES.find((d) => d.value === t)?.label ?? t;
  }

  test(c: Connection) {
    this.testing.set(c.id);
    this.api.test({ db_type: c.db_type, host: c.host, port: c.port, database: c.database, username: c.username, connection_id: c.id }).subscribe({
      next: () => {
        this.testing.set(null);
        this.ui.toast(`«${c.name}»: conexión correcta.`);
      },
      error: (e) => {
        this.testing.set(null);
        this.ui.error(apiError(e));
      },
    });
  }

  remove(c: Connection) {
    if (!confirm(`¿Eliminar la conexión «${c.name}»? También se borrarán sus ${c.conversation_count} chats. Tu base de datos no se modifica.`)) return;
    this.api.delete(c.id).subscribe({
      next: () => {
        this.connections.update((list) => list.filter((x) => x.id !== c.id));
        this.ui.toast('Conexión eliminada.');
      },
      error: (e) => this.ui.error(apiError(e)),
    });
  }
}

// --- Formulario (crear / editar) -------------------------------------------

@Component({
  selector: 'app-connection-form',
  standalone: true,
  imports: [FormsModule, RouterLink, IconComponent],
  template: `
    <div class="page narrow">
      <div class="page-header">
        <div>
          <h1>{{ editing() ? 'Editar conexión' : 'Nueva conexión' }}</h1>
          <p>Comprueba la conexión antes de guardarla.</p>
        </div>
      </div>

      <form class="card form" (ngSubmit)="save()" #f="ngForm">
        <label>Nombre de la conexión
          <input name="name" [(ngModel)]="model.name" required maxlength="100" placeholder="Ej.: Tienda producción" />
        </label>

        <div class="types">
          @for (t of types; track t.value) {
            <button type="button" class="type" [class.active]="model.db_type === t.value" (click)="setType(t.value)">
              <app-icon name="database" [size]="18" /> {{ t.label }}
            </button>
          }
        </div>

        @if (model.db_type === 'sqlite') {
          <label>Fichero SQLite
            <input name="database" [(ngModel)]="model.database" required placeholder="mi_base.sqlite3" />
            <span class="field-hint">Por seguridad, el fichero debe estar en la carpeta <code>backend/sqlite_databases/</code> (configurable con SQLITE_ALLOWED_DIRS).</span>
          </label>
        } @else {
          <div class="row">
            <label class="grow">Host<input name="host" [(ngModel)]="model.host" required placeholder="localhost" /></label>
            <label class="port">Puerto<input name="port" type="number" [(ngModel)]="model.port" min="1" max="65535" /></label>
          </div>
          <label>Base de datos<input name="database" [(ngModel)]="model.database" required placeholder="nombre_de_la_bd" /></label>
          <div class="row">
            <label class="grow">Usuario<input name="username" [(ngModel)]="model.username" autocomplete="off" placeholder="usuario" /></label>
            <label class="grow">Contraseña
              <input name="password" type="password" [(ngModel)]="model.password" autocomplete="new-password"
                     [placeholder]="editing() && hasPassword() ? '•••••• (sin cambios)' : ''" />
            </label>
          </div>
          <p class="tip"><app-icon name="key" [size]="15" /> Consejo: usa un usuario de la BD con permisos solo de lectura si no necesitas modificar datos desde el chat.</p>
        }

        <label>Contexto para la IA <span class="field-hint">(opcional)</span>
          <textarea name="extra_info" [(ngModel)]="model.extra_info" rows="3" maxlength="3000"
            placeholder="Ej.: 'estado = 3' significa pedido entregado; los importes están en euros; la tabla usr son los clientes…"></textarea>
        </label>

        @if (testResult(); as r) {
          <p [class]="r.ok ? 'ok-msg' : 'form-error'"><app-icon [name]="r.ok ? 'check' : 'alert'" [size]="16" /> {{ r.message }}</p>
        }

        <div class="footer">
          <a class="btn btn-secondary" routerLink="/connections">Cancelar</a>
          <span class="spacer"></span>
          <button type="button" class="btn btn-secondary" (click)="test()" [disabled]="f.invalid || busy()"><app-icon name="plug" [size]="16" /> Probar conexión</button>
          <button type="submit" class="btn btn-primary" [disabled]="f.invalid || busy()">{{ busy() ? 'Guardando…' : 'Guardar' }}</button>
        </div>
      </form>
    </div>
  `,
  styles: `
    .narrow { max-width: 760px; }
    .form { padding: 28px; display: flex; flex-direction: column; gap: 18px; }
    .types { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }
    .type { display: flex; align-items: center; justify-content: center; gap: 8px; padding: 12px; border-radius: 12px; border: 1.5px solid var(--line);
            background: var(--card); cursor: pointer; font: 500 14px 'Roboto', sans-serif; color: var(--ink-soft); }
    .type.active { border-color: var(--accent); background: var(--accent-soft); color: var(--accent-strong); }
    .row { display: flex; gap: 14px; }
    .grow { flex: 1; }
    .port { width: 130px; }
    .tip { display: flex; gap: 8px; align-items: center; margin: -4px 0 0; color: var(--ink-muted); font-size: 13px; }
    .ok-msg { display: flex; gap: 8px; align-items: center; margin: 0; padding: 10px 12px; border-radius: 10px; background: var(--ok-bg); color: var(--ok-ink); }
    .form-error { display: flex; gap: 8px; align-items: flex-start; }
    .footer { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
    .spacer { flex: 1; }
    @media (max-width: 600px) {
      .form { padding: 20px 16px; }
      .row { flex-direction: column; } .port { width: auto; } .types { grid-template-columns: 1fr; }
      .footer .btn { flex: 1; justify-content: center; } .spacer { display: none; }
    }
  `,
})
export class ConnectionFormComponent implements OnInit {
  /** Parámetro de ruta (con withComponentInputBinding). */
  id = input<string>();
  private api = inject(ConnectionsService);
  private ui = inject(UiService);
  private router = inject(Router);

  types = DB_TYPES;
  editing = computed(() => !!this.id());
  hasPassword = signal(false);
  busy = signal(false);
  testResult = signal<{ ok: boolean; message: string } | null>(null);
  model: ConnectionInput = { name: '', db_type: 'mysql', host: 'localhost', port: 3306, database: '', username: '', password: '', extra_info: '' };

  ngOnInit() {
    const id = this.id();
    if (!id) return;
    this.api.get(+id).subscribe({
      next: (c) => {
        this.model = { name: c.name, db_type: c.db_type, host: c.host, port: c.port, database: c.database, username: c.username, password: '', extra_info: c.extra_info };
        this.hasPassword.set(c.has_password);
      },
      error: (e) => {
        this.ui.error(apiError(e, 'Conexión no encontrada.'));
        this.router.navigateByUrl('/connections');
      },
    });
  }

  setType(t: DbType) {
    const prevDefault = DB_TYPES.find((d) => d.value === this.model.db_type)?.port;
    this.model.db_type = t;
    if (!this.model.port || this.model.port === prevDefault) this.model.port = DB_TYPES.find((d) => d.value === t)?.port ?? null;
    this.testResult.set(null);
  }

  test() {
    this.busy.set(true);
    this.testResult.set(null);
    const id = this.id();
    this.api.test({ ...this.model, connection_id: id ? +id : null }).subscribe({
      next: (r) => {
        this.busy.set(false);
        this.testResult.set({ ok: true, message: r.detail });
      },
      error: (e) => {
        this.busy.set(false);
        this.testResult.set({ ok: false, message: apiError(e) });
      },
    });
  }

  save() {
    this.busy.set(true);
    const id = this.id();
    const req = id ? this.api.update(+id, this.model) : this.api.create(this.model);
    req.subscribe({
      next: (c) => {
        this.busy.set(false);
        this.ui.toast(id ? 'Conexión actualizada.' : 'Conexión guardada. ¡Ya puedes chatear con ella!');
        this.router.navigateByUrl(id ? '/connections' : `/chat/${c.id}`);
      },
      error: (e) => {
        this.busy.set(false);
        this.testResult.set({ ok: false, message: apiError(e, 'No se pudo guardar la conexión.') });
      },
    });
  }
}
