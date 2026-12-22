import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { AuthService } from '../core/auth.service';
import { AdminStats, AdminUser, QueryLog, apiError } from '../core/models';
import { AdminService, UiService } from '../core/services';
import { IconComponent } from '../shared/icon.component';

const PAGE = 10;

interface UserForm {
  id?: number;
  email: string;
  first_name: string;
  last_name: string;
  is_admin: boolean;
  is_active: boolean;
  password: string;
}

@Component({
  selector: 'app-admin',
  standalone: true,
  imports: [DatePipe, FormsModule, IconComponent],
  template: `
    <div class="page">
      <div class="page-header">
        <div><h1>Panel de administración</h1><p>Usuarios y auditoría del SQL ejecutado.</p></div>
        <button class="btn btn-secondary" (click)="load()"><app-icon name="refresh" [size]="16" /> Actualizar</button>
      </div>

      @if (stats(); as s) {
        <div class="stats">
          <div class="card stat"><span>Usuarios</span><strong>{{ s.users }}</strong></div>
          <div class="card stat"><span>Conexiones</span><strong>{{ s.connections }}</strong></div>
          <div class="card stat"><span>Chats</span><strong>{{ s.conversations }}</strong></div>
          <div class="card stat"><span>Consultas (7 días)</span><strong>{{ s.queries_7d }}</strong></div>
          <div class="card stat"><span>Escrituras (7 días)</span><strong>{{ s.writes_7d }}</strong></div>
          <div class="card stat"><span>Errores (7 días)</span><strong>{{ s.errors_7d }}</strong></div>
        </div>
      }

      <div class="tabs">
        <button [class.active]="tab() === 'logs'" (click)="tab.set('logs')">Auditoría de consultas</button>
        <button [class.active]="tab() === 'users'" (click)="tab.set('users')">Usuarios</button>
      </div>

      @if (tab() === 'logs') {
        <div class="card panel">
          <div class="toolbar">
            <div class="filters">
              @for (f of logFilters; track f.value) {
                <button class="chip" [class.active]="logFilter() === f.value" (click)="logFilter.set(f.value); logPage.set(1)">{{ f.label }}</button>
              }
            </div>
            <input class="search" placeholder="Buscar en SQL, usuario o conexión…" [ngModel]="logSearch()" (ngModelChange)="logSearch.set($event); logPage.set(1)" />
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Fecha</th><th>Usuario</th><th>Conexión</th><th>Tipo</th><th>SQL</th><th class="r">Filas</th><th class="r">ms</th></tr></thead>
              <tbody>
                @for (l of pagedLogs(); track l.id) {
                  <tr>
                    <td class="nowrap">{{ l.executed_at | date: 'dd/MM/yy HH:mm' }}</td>
                    <td>{{ l.user_email ?? '—' }}</td>
                    <td>{{ l.connection_name }}</td>
                    <td>
                      <span class="badge" [class.warn]="l.kind === 'write'" [class.err]="!l.success">{{ !l.success ? 'error' : l.kind === 'write' ? 'escritura' : 'lectura' }}</span>
                    </td>
                    <td class="sql" [title]="l.error || l.sql">{{ l.sql }}</td>
                    <td class="r">{{ l.row_count ?? '—' }}</td>
                    <td class="r">{{ l.duration_ms ?? '—' }}</td>
                  </tr>
                } @empty {
                  <tr><td colspan="7" class="empty">No hay consultas registradas.</td></tr>
                }
              </tbody>
            </table>
          </div>
          <div class="pager">
            <span>{{ filteredLogs().length }} resultados</span>
            <button class="icon-btn" [disabled]="logPage() === 1" (click)="logPage.set(logPage() - 1)">‹</button>
            <span>{{ logPage() }} / {{ logPages() }}</span>
            <button class="icon-btn" [disabled]="logPage() >= logPages()" (click)="logPage.set(logPage() + 1)">›</button>
          </div>
        </div>
      } @else {
        <div class="card panel">
          <div class="toolbar">
            <input class="search" placeholder="Buscar usuario…" [ngModel]="userSearch()" (ngModelChange)="userSearch.set($event); userPage.set(1)" />
            <button class="btn btn-primary btn-sm" (click)="openUser()"><app-icon name="plus" [size]="15" /> Añadir usuario</button>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Email</th><th>Nombre</th><th>Alta</th><th>Último acceso</th><th class="r">Conexiones</th><th>Rol</th><th></th></tr></thead>
              <tbody>
                @for (u of pagedUsers(); track u.id) {
                  <tr [class.inactive]="!u.is_active">
                    <td>{{ u.email }}</td>
                    <td>{{ u.first_name }} {{ u.last_name }}</td>
                    <td class="nowrap">{{ u.date_joined | date: 'dd/MM/yy' }}</td>
                    <td class="nowrap">{{ u.last_login ? (u.last_login | date: 'dd/MM/yy HH:mm') : '—' }}</td>
                    <td class="r">{{ u.connection_count }}</td>
                    <td>
                      @if (u.is_admin) { <span class="badge warn">admin</span> } @else { <span class="badge">usuario</span> }
                      @if (!u.is_active) { <span class="badge err">inactivo</span> }
                    </td>
                    <td class="r nowrap">
                      <button class="icon-btn" (click)="openUser(u)" title="Editar"><app-icon name="edit" [size]="16" /></button>
                      <button class="icon-btn danger" (click)="deleteUser(u)" [disabled]="u.id === auth.user()?.id" title="Eliminar"><app-icon name="trash" [size]="16" /></button>
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
          <div class="pager">
            <span>{{ filteredUsers().length }} usuarios</span>
            <button class="icon-btn" [disabled]="userPage() === 1" (click)="userPage.set(userPage() - 1)">‹</button>
            <span>{{ userPage() }} / {{ userPages() }}</span>
            <button class="icon-btn" [disabled]="userPage() >= userPages()" (click)="userPage.set(userPage() + 1)">›</button>
          </div>
        </div>
      }
    </div>

    @if (editing(); as u) {
      <div class="overlay" (click)="editing.set(null)">
        <form class="modal user-modal" (click)="$event.stopPropagation()" (ngSubmit)="saveUser(u)" #f="ngForm">
          <h2>{{ u.id ? 'Editar usuario' : 'Añadir usuario' }}</h2>
          <label>Email<input type="email" name="email" [(ngModel)]="u.email" required email /></label>
          <div class="row">
            <label>Nombre<input name="first_name" [(ngModel)]="u.first_name" /></label>
            <label>Apellidos<input name="last_name" [(ngModel)]="u.last_name" /></label>
          </div>
          <label>{{ u.id ? 'Nueva contraseña (opcional)' : 'Contraseña' }}
            <input type="password" name="password" [(ngModel)]="u.password" [required]="!u.id" autocomplete="new-password" />
          </label>
          <label class="check"><input type="checkbox" name="is_admin" [(ngModel)]="u.is_admin" /> Administrador</label>
          <label class="check"><input type="checkbox" name="is_active" [(ngModel)]="u.is_active" /> Cuenta activa</label>
          @if (formError()) { <p class="form-error">{{ formError() }}</p> }
          <div class="footer">
            <button type="button" class="btn btn-secondary" (click)="editing.set(null)">Cancelar</button>
            <button type="submit" class="btn btn-primary" [disabled]="f.invalid">Guardar</button>
          </div>
        </form>
      </div>
    }
  `,
  styles: `
    .stats { display: grid; grid-template-columns: repeat(6, 1fr); gap: 14px; margin-bottom: 28px; }
    .stat { padding: 16px 18px; display: flex; flex-direction: column; gap: 6px; }
    .stat span { color: var(--ink-muted); font-size: 13px; }
    .stat strong { font: 600 26px 'Poppins', sans-serif; }
    .tabs { display: flex; gap: 6px; margin-bottom: 14px; }
    .tabs button { border: 0; background: transparent; padding: 10px 16px; border-radius: 10px; font: 600 14.5px 'Roboto'; color: var(--ink-muted); cursor: pointer; }
    .tabs button.active { background: var(--card); color: var(--ink); box-shadow: 0 2px 10px rgba(0,0,0,.06); }
    .panel { padding: 18px; }
    .toolbar { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 14px; flex-wrap: wrap; }
    .filters { display: flex; gap: 6px; }
    .chip { border: 1px solid var(--line); background: var(--card); padding: 6px 12px; border-radius: 999px; cursor: pointer; font: 13px 'Roboto'; color: var(--ink-soft); }
    .chip.active { background: var(--accent-soft); border-color: var(--accent); color: var(--accent-strong); }
    .search { max-width: 320px; padding: 8px 12px; }
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 14px; }
    th { text-align: left; padding: 10px; color: var(--ink-muted); font-weight: 500; font-size: 13px; border-bottom: 1px solid var(--line); }
    td { padding: 10px; border-bottom: 1px solid var(--line); vertical-align: middle; }
    .r { text-align: right; }
    .nowrap { white-space: nowrap; }
    td.sql { font: 12.5px 'JetBrains Mono', monospace; max-width: 420px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--ink-soft); }
    td.empty { text-align: center; color: var(--ink-muted); padding: 30px; }
    tr.inactive td { opacity: .55; }
    .pager { display: flex; justify-content: flex-end; align-items: center; gap: 8px; margin-top: 12px; color: var(--ink-muted); font-size: 13.5px; }
    .pager span:first-child { margin-right: auto; }
    .user-modal { width: min(480px, 94vw); display: flex; flex-direction: column; gap: 14px; }
    .row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
    .check { flex-direction: row; align-items: center; gap: 8px; }
    .check input { width: auto; }
    .footer { display: flex; justify-content: flex-end; gap: 10px; margin-top: 6px; }
    @media (max-width: 1000px) { .stats { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
    @media (max-width: 600px) {
      .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-bottom: 20px; }
      .stat { padding: 14px; }
      .stat strong { font-size: 22px; }
      .tabs button { flex: 1; padding: 10px 8px; font-size: 14px; }
      .panel { padding: 14px 12px; }
      .filters { flex-wrap: wrap; }
      .search { max-width: none; }
      .row { grid-template-columns: 1fr; }
    }
  `,
})
export class AdminComponent implements OnInit {
  private api = inject(AdminService);
  private ui = inject(UiService);
  auth = inject(AuthService);

  tab = signal<'logs' | 'users'>('logs');
  stats = signal<AdminStats | null>(null);
  users = signal<AdminUser[]>([]);
  logs = signal<QueryLog[]>([]);
  editing = signal<UserForm | null>(null);
  formError = signal('');

  logFilters = [
    { value: 'all', label: 'Todas' },
    { value: 'write', label: 'Escrituras' },
    { value: 'error', label: 'Errores' },
  ];
  logFilter = signal('all');
  logSearch = signal('');
  logPage = signal(1);
  userSearch = signal('');
  userPage = signal(1);

  filteredLogs = computed(() => {
    const q = this.logSearch().toLowerCase();
    return this.logs().filter(
      (l) =>
        (this.logFilter() === 'all' || (this.logFilter() === 'write' ? l.kind === 'write' : !l.success)) &&
        (!q || `${l.sql} ${l.user_email} ${l.connection_name}`.toLowerCase().includes(q)),
    );
  });
  logPages = computed(() => Math.max(1, Math.ceil(this.filteredLogs().length / PAGE)));
  pagedLogs = computed(() => this.filteredLogs().slice((this.logPage() - 1) * PAGE, this.logPage() * PAGE));

  filteredUsers = computed(() => {
    const q = this.userSearch().toLowerCase();
    return this.users().filter((u) => !q || `${u.email} ${u.first_name} ${u.last_name}`.toLowerCase().includes(q));
  });
  userPages = computed(() => Math.max(1, Math.ceil(this.filteredUsers().length / PAGE)));
  pagedUsers = computed(() => this.filteredUsers().slice((this.userPage() - 1) * PAGE, this.userPage() * PAGE));

  ngOnInit() {
    this.load();
  }

  load() {
    this.api.stats().subscribe({ next: (s) => this.stats.set(s), error: (e) => this.ui.error(apiError(e)) });
    this.api.users().subscribe({ next: (u) => this.users.set(u), error: (e) => this.ui.error(apiError(e)) });
    this.api.queryLogs().subscribe({ next: (l) => this.logs.set(l), error: (e) => this.ui.error(apiError(e)) });
  }

  openUser(u?: AdminUser) {
    this.formError.set('');
    this.editing.set(
      u
        ? { id: u.id, email: u.email, first_name: u.first_name, last_name: u.last_name, is_admin: u.is_admin, is_active: u.is_active, password: '' }
        : { email: '', first_name: '', last_name: '', is_admin: false, is_active: true, password: '' },
    );
  }

  saveUser(u: UserForm) {
    const { id, password, ...data } = u;
    const req = id ? this.api.updateUser(id, password ? { ...data, password } : data) : this.api.createUser({ ...data, password });
    req.subscribe({
      next: () => {
        this.editing.set(null);
        this.ui.toast(id ? 'Usuario actualizado.' : 'Usuario creado.');
        this.load();
      },
      error: (e) => this.formError.set(apiError(e)),
    });
  }

  deleteUser(u: AdminUser) {
    if (!confirm(`¿Eliminar al usuario ${u.email}? Se borrarán también sus conexiones y chats.`)) return;
    this.api.deleteUser(u.id).subscribe({
      next: () => {
        this.ui.toast('Usuario eliminado.');
        this.load();
      },
      error: (e) => this.ui.error(apiError(e)),
    });
  }
}
