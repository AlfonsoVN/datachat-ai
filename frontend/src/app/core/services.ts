import { HttpClient } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { map } from 'rxjs';
import { AuthService } from './auth.service';
import { ConfigService } from './config.service';
import {
  API,
  AdminStats,
  AdminUser,
  ChatMessage,
  Connection,
  ConnectionInput,
  Conversation,
  DemoInfo,
  DemoSource,
  DemoUpload,
  QueryLog,
  SchemaTable,
} from './models';

// --- UI global: toasts y modal de acceso ------------------------------------

export interface Toast {
  id: number;
  message: string;
  kind: 'success' | 'error' | 'info';
}

@Injectable({ providedIn: 'root' })
export class UiService {
  readonly toasts = signal<Toast[]>([]);
  readonly authModal = signal<'login' | 'register' | null>(null);
  /** Modal «Conecta tu propia base de datos» (demo pública → versión instalada). */
  readonly installModal = signal(false);
  /** Ruta a la que ir tras iniciar sesión (si se abrió el modal desde un guard). */
  redirectAfterLogin: string | null = null;
  private seq = 0;

  toast(message: string, kind: Toast['kind'] = 'success', ms = 4000): void {
    const id = ++this.seq;
    this.toasts.update((t) => [...t, { id, message, kind }]);
    setTimeout(() => this.dismiss(id), ms);
  }

  error(message: string): void {
    this.toast(message, 'error', 6000);
  }

  dismiss(id: number): void {
    this.toasts.update((t) => t.filter((x) => x.id !== id));
  }

  private config = inject(ConfigService);

  openAuth(mode: 'login' | 'register' = 'login', redirect: string | null = null): void {
    if (this.config.demoOnly()) return; // la demo pública no tiene cuentas
    this.redirectAfterLogin = redirect;
    this.authModal.set(mode);
  }

  openInstall(): void {
    this.installModal.set(true);
  }
}

// --- Guards ------------------------------------------------------------------

export const authGuard: CanActivateFn = (_route, state) => {
  const auth = inject(AuthService);
  const ui = inject(UiService);
  const router = inject(Router);
  if (inject(ConfigService).demoOnly()) return router.createUrlTree(['/chat', 'demo']);
  return auth.loadUser().pipe(
    map((user) => {
      if (user) return true;
      ui.openAuth('login', state.url);
      return router.createUrlTree(['/']);
    }),
  );
};

export const adminGuard: CanActivateFn = () => {
  const auth = inject(AuthService);
  const router = inject(Router);
  return auth.loadUser().pipe(map((user) => (user?.is_admin ? true : router.createUrlTree(['/']))));
};

// --- API ---------------------------------------------------------------------

@Injectable({ providedIn: 'root' })
export class ConnectionsService {
  private http = inject(HttpClient);

  list() {
    return this.http.get<Connection[]>(`${API}/connections/`);
  }
  get(id: number) {
    return this.http.get<Connection>(`${API}/connections/${id}/`);
  }
  create(data: ConnectionInput) {
    return this.http.post<Connection>(`${API}/connections/`, data);
  }
  update(id: number, data: Partial<ConnectionInput>) {
    return this.http.patch<Connection>(`${API}/connections/${id}/`, data);
  }
  delete(id: number) {
    return this.http.delete<void>(`${API}/connections/${id}/`);
  }
  test(data: Partial<ConnectionInput> & { connection_id?: number | null }) {
    return this.http.post<{ ok: boolean; detail: string }>(`${API}/connections/test/`, data);
  }
  schema(id: number) {
    return this.http.get<{ tables: SchemaTable[] }>(`${API}/connections/${id}/schema/`);
  }
}

@Injectable({ providedIn: 'root' })
export class ChatService {
  private http = inject(HttpClient);

  conversations(connectionId: number) {
    return this.http.get<Conversation[]>(`${API}/conversations/`, { params: { connection: connectionId } });
  }
  conversation(id: number) {
    return this.http.get<Conversation>(`${API}/conversations/${id}/`);
  }
  createConversation(connectionId: number) {
    return this.http.post<Conversation>(`${API}/conversations/`, { connection: connectionId });
  }
  renameConversation(id: number, title: string) {
    return this.http.patch<Conversation>(`${API}/conversations/${id}/`, { title });
  }
  deleteConversation(id: number) {
    return this.http.delete<void>(`${API}/conversations/${id}/`);
  }
  ask(conversationId: number, content: string) {
    return this.http.post<{ user_message: ChatMessage; assistant_message: ChatMessage; title: string }>(
      `${API}/conversations/${conversationId}/ask/`,
      { content },
    );
  }
  execute(messageId: number) {
    return this.http.post<ChatMessage>(`${API}/messages/${messageId}/execute/`, {});
  }
  cancel(messageId: number) {
    return this.http.post<ChatMessage>(`${API}/messages/${messageId}/cancel/`, {});
  }
  demoInfo(dataset = 'tienda') {
    return this.http.get<DemoInfo>(`${API}/demo/`, { params: { dataset } });
  }
  demoUpload(file: File) {
    const body = new FormData();
    body.append('file', file, file.name);
    return this.http.post<DemoUpload>(`${API}/demo/upload/`, body);
  }
  demoUploadInfo(token: string) {
    return this.http.get<DemoUpload>(`${API}/demo/upload/${encodeURIComponent(token)}/`);
  }
  demoAsk(content: string, history: ChatMessage[], source: DemoSource) {
    const h = history.map((m) => ({ role: m.role, content: m.content, sql: m.sql ?? '', sql_status: m.sql_status ?? '' }));
    return this.http.post<ChatMessage>(`${API}/demo/ask/`, { content, history: h, ...source });
  }
}

@Injectable({ providedIn: 'root' })
export class AdminService {
  private http = inject(HttpClient);

  stats() {
    return this.http.get<AdminStats>(`${API}/admin/stats/`);
  }
  users() {
    return this.http.get<AdminUser[]>(`${API}/admin/users/`);
  }
  createUser(data: Partial<AdminUser> & { password: string }) {
    return this.http.post<AdminUser>(`${API}/admin/users/`, data);
  }
  updateUser(id: number, data: Partial<AdminUser> & { password?: string }) {
    return this.http.patch<AdminUser>(`${API}/admin/users/${id}/`, data);
  }
  deleteUser(id: number) {
    return this.http.delete<void>(`${API}/admin/users/${id}/`);
  }
  queryLogs(kind?: string) {
    return this.http.get<QueryLog[]>(`${API}/admin/query-logs/`, { params: kind ? { kind } : {} });
  }
}
