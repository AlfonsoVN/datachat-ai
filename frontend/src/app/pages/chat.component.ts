import { Component, DestroyRef, ElementRef, OnInit, computed, inject, signal, viewChild } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Observable, catchError, map, of, switchMap } from 'rxjs';
import { AuthService } from '../core/auth.service';
import { ConfigService } from '../core/config.service';
import { ChatMessage, Connection, Conversation, SchemaTable, apiError } from '../core/models';
import { ChatService, ConnectionsService, UiService } from '../core/services';
import { IconComponent } from '../shared/icon.component';
import { MarkdownPipe } from '../shared/markdown.pipe';
import { ResultChartComponent } from '../shared/result-chart.component';
import { ResultTableComponent } from '../shared/result-table.component';

const DEMO_KEY = 'demo_chat_messages';
const DEMO_SUGGESTIONS = [
  '¿Cuáles son las 5 categorías que más facturan?',
  '¿Cuántos clientes hay por ciudad?',
  'Evolución de las ventas por mes en 2026',
  '¿Qué productos tienen menos de 10 unidades en stock?',
];

type View = 'table' | 'chart';

@Component({
  selector: 'app-chat',
  standalone: true,
  imports: [FormsModule, RouterLink, IconComponent, MarkdownPipe, ResultTableComponent, ResultChartComponent],
  templateUrl: './chat.component.html',
  styleUrl: './chat.component.css',
})
export class ChatComponent implements OnInit {
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private chat = inject(ChatService);
  private connectionsApi = inject(ConnectionsService);
  private destroyRef = inject(DestroyRef);
  auth = inject(AuthService);
  ui = inject(UiService);
  config = inject(ConfigService);

  private scroller = viewChild<ElementRef<HTMLElement>>('scroller');
  private inputEl = viewChild<ElementRef<HTMLTextAreaElement>>('input');

  connections = signal<Connection[]>([]);
  private connectionsLoaded = false;
  /** 'demo' o el id de la conexión. */
  current = signal<'demo' | number | null>(null);
  isDemo = computed(() => this.current() === 'demo');
  currentName = computed(() => {
    const c = this.current();
    return c === 'demo' ? 'Tienda demo' : (this.connections().find((x) => x.id === c)?.name ?? '');
  });

  conversations = signal<Conversation[]>([]);
  activeId = signal<number | null>(null);
  messages = signal<ChatMessage[]>([]);
  schema = signal<SchemaTable[]>([]);
  schemaOpen = signal(false);
  sidebarOpen = signal(false);
  loadingMessages = signal(false);
  sending = signal(false);
  copied = signal<number | null>(null);
  private copiedTimer?: ReturnType<typeof setTimeout>;
  busyMessage = signal<number | null>(null);
  draft = '';

  /** Estado de UI por mensaje (índice): SQL desplegado y vista tabla/gráfico. */
  sqlOpen = signal<Record<number, boolean>>({});
  views = signal<Record<number, View>>({});

  suggestions = computed(() => {
    if (this.isDemo()) return DEMO_SUGGESTIONS;
    const t = this.schema().filter((x) => x.kind === 'table');
    const s = ['¿Qué tablas hay y qué información guarda cada una?'];
    if (t[0]) s.push(`Muéstrame 10 registros de ${t[0].name}`);
    if (t[1]) s.push(`¿Cuántos registros tiene ${t[1].name}?`);
    s.push('¿Cuántas filas tiene cada tabla?');
    return s;
  });

  ngOnInit() {
    this.route.paramMap.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((p) => this.onRoute(p.get('id')));
  }

  // --- Navegación ----------------------------------------------------------

  private onRoute(id: string | null) {
    const user$ = this.auth.loadUser().pipe(
      switchMap((user) => {
        if (!user || this.connectionsLoaded) return of(user);
        return this.connectionsApi.list().pipe(
          catchError(() => of([] as Connection[])),
          map((list) => {
            this.connections.set(list);
            this.connectionsLoaded = true;
            return user;
          }),
        );
      }),
    );
    user$.subscribe((user) => {
      if (!id) {
        this.router.navigate(['/chat', (user && this.connections()[0]?.id) || 'demo'], { replaceUrl: true });
        return;
      }
      if (id === 'demo' || this.config.demoOnly()) {
        if (id !== 'demo') this.router.navigate(['/chat', 'demo'], { replaceUrl: true });
        return this.openDemo();
      }
      if (!user) {
        this.ui.openAuth('login', `/chat/${id}`);
        this.router.navigate(['/chat', 'demo'], { replaceUrl: true });
        return;
      }
      this.openConnection(+id);
    });
  }

  selectConnection(value: string) {
    this.router.navigate(['/chat', value]);
  }

  private resetView() {
    this.messages.set([]);
    this.sqlOpen.set({});
    this.views.set({});
    this.sidebarOpen.set(false);
  }

  private openDemo() {
    this.current.set('demo');
    this.conversations.set([]);
    this.activeId.set(null);
    this.resetView();
    this.messages.set(JSON.parse(sessionStorage.getItem(DEMO_KEY) ?? '[]'));
    this.chat.demoInfo().subscribe({ next: (d) => this.schema.set(d.tables), error: () => this.schema.set([]) });
    this.scrollDown();
  }

  private openConnection(id: number) {
    this.current.set(id);
    this.resetView();
    this.schema.set([]);
    this.connectionsApi.schema(id).subscribe({ next: (s) => this.schema.set(s.tables), error: (e) => this.ui.error(apiError(e)) });
    this.chat.conversations(id).subscribe({
      next: (list) => {
        this.conversations.set(list);
        const wanted = Number(this.route.snapshot.queryParamMap.get('c'));
        const pick = list.find((c) => c.id === wanted) ?? list[0];
        if (pick) this.openConversation(pick.id);
        else this.activeId.set(null);
      },
      error: (e) => {
        this.ui.error(apiError(e, 'No se encontró la conexión.'));
        this.router.navigate(['/chat', 'demo']);
      },
    });
  }

  openConversation(id: number) {
    this.activeId.set(id);
    this.resetView();
    this.loadingMessages.set(true);
    this.router.navigate([], { queryParams: { c: id }, replaceUrl: true });
    this.chat.conversation(id).subscribe({
      next: (c) => {
        this.loadingMessages.set(false);
        this.messages.set(c.messages ?? []);
        this.scrollDown();
      },
      error: (e) => {
        this.loadingMessages.set(false);
        this.ui.error(apiError(e));
      },
    });
  }

  newChat() {
    if (this.isDemo()) {
      sessionStorage.removeItem(DEMO_KEY);
      this.resetView();
      return;
    }
    this.activeId.set(null);
    this.resetView();
    this.router.navigate([], { queryParams: {}, replaceUrl: true });
    this.inputEl()?.nativeElement.focus();
  }

  renameConversation(c: Conversation, ev: Event) {
    ev.stopPropagation();
    const title = prompt('Nuevo nombre del chat:', c.title)?.trim();
    if (!title) return;
    this.chat.renameConversation(c.id, title).subscribe({
      next: (u) => this.conversations.update((l) => l.map((x) => (x.id === u.id ? { ...x, title: u.title } : x))),
      error: (e) => this.ui.error(apiError(e)),
    });
  }

  deleteConversation(c: Conversation, ev: Event) {
    ev.stopPropagation();
    if (!confirm(`¿Eliminar el chat «${c.title}»?`)) return;
    this.chat.deleteConversation(c.id).subscribe({
      next: () => {
        this.conversations.update((l) => l.filter((x) => x.id !== c.id));
        if (this.activeId() === c.id) this.newChat();
      },
      error: (e) => this.ui.error(apiError(e)),
    });
  }

  // --- Envío de mensajes ---------------------------------------------------

  onKeydown(ev: KeyboardEvent) {
    if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) {
      ev.preventDefault();
      this.send();
    }
  }

  autosize(el: HTMLTextAreaElement) {
    const MAX = 200;
    el.style.height = 'auto';
    // scrollHeight no incluye el borde; con box-sizing: border-box hay que sumarlo o sale la barra.
    const full = el.scrollHeight + el.offsetHeight - el.clientHeight;
    el.style.height = Math.min(full, MAX) + 'px';
    el.style.overflowY = full > MAX ? 'auto' : 'hidden';
  }

  useSuggestion(text: string) {
    this.draft = text;
    this.send();
  }

  askAboutTable(t: SchemaTable) {
    this.draft = `Muéstrame 10 registros de ${t.name} y explícame qué contiene`;
    this.send();
  }

  send() {
    const content = this.draft.trim();
    if (!content || this.sending() || this.current() === null) return;
    this.draft = '';
    const el = this.inputEl()?.nativeElement;
    if (el) {
      el.value = '';
      this.autosize(el);
    }

    const history = this.messages();
    this.messages.update((m) => [...m, { role: 'user', content }]);
    this.sending.set(true);
    this.scrollDown();

    if (this.isDemo()) {
      this.chat.demoAsk(content, history).subscribe({
        next: (reply) => this.receive([reply]),
        error: (e) => this.failed(e),
      });
      return;
    }

    const connectionId = this.current() as number;
    const ensure$: Observable<number> = this.activeId()
      ? of(this.activeId()!)
      : this.chat.createConversation(connectionId).pipe(
          switchMap((conv) => {
            this.conversations.update((l) => [conv, ...l]);
            this.activeId.set(conv.id);
            this.router.navigate([], { queryParams: { c: conv.id }, replaceUrl: true });
            return of(conv.id);
          }),
        );

    ensure$.pipe(switchMap((convId) => this.chat.ask(convId, content))).subscribe({
      next: (r) => {
        this.messages.update((m) => [...m.slice(0, -1), r.user_message]);
        const convId = this.activeId();
        this.conversations.update((l) => {
          const conv = l.find((c) => c.id === convId);
          return conv ? [{ ...conv, title: r.title }, ...l.filter((c) => c.id !== convId)] : l;
        });
        this.receive([r.assistant_message]);
      },
      error: (e) => this.failed(e),
    });
  }

  private receive(replies: ChatMessage[]) {
    this.sending.set(false);
    this.messages.update((m) => [...m, ...replies]);
    const idx = this.messages().length - 1;
    const last = this.messages()[idx];
    // Gráfico por defecto solo si el resultado es «categoría + valor»; si hay más columnas, la tabla.
    if (last.chart && last.result?.columns.length === 2) this.views.update((v) => ({ ...v, [idx]: 'chart' }));
    if (last.sql && last.sql_status !== 'executed') this.sqlOpen.update((s) => ({ ...s, [idx]: true }));
    if (this.isDemo()) sessionStorage.setItem(DEMO_KEY, JSON.stringify(this.messages().slice(-40)));
    this.scrollDown();
  }

  private failed(err: unknown) {
    this.sending.set(false);
    this.messages.update((m) => [...m, { role: 'assistant', content: '', sql_status: 'error', error: apiError(err, 'No he podido responder. Inténtalo de nuevo.') }]);
    this.scrollDown();
  }

  // --- Sentencias que modifican datos --------------------------------------

  execute(msg: ChatMessage, idx: number) {
    if (!msg.id) return;
    this.busyMessage.set(msg.id);
    this.chat.execute(msg.id).subscribe({
      next: (u) => {
        this.busyMessage.set(null);
        this.messages.update((m) => m.map((x, i) => (i === idx ? u : x)));
        if (u.sql_status === 'executed') {
          this.ui.toast('Sentencia ejecutada.');
          const id = this.current();
          if (typeof id === 'number') this.connectionsApi.schema(id).subscribe((s) => this.schema.set(s.tables));
        }
      },
      error: (e) => {
        this.busyMessage.set(null);
        this.ui.error(apiError(e));
      },
    });
  }

  cancel(msg: ChatMessage, idx: number) {
    if (!msg.id) return;
    this.chat.cancel(msg.id).subscribe({
      next: (u) => this.messages.update((m) => m.map((x, i) => (i === idx ? u : x))),
      error: (e) => this.ui.error(apiError(e)),
    });
  }

  // --- Utilidades de UI ----------------------------------------------------

  toggleSql(i: number) {
    this.sqlOpen.update((s) => ({ ...s, [i]: !s[i] }));
  }

  setView(i: number, v: View) {
    this.views.update((s) => ({ ...s, [i]: v }));
  }

  copy(text: string) {
    navigator.clipboard.writeText(text).then(() => this.ui.toast('SQL copiado.', 'info', 2000));
  }

  /** Copia la respuesta con formato (HTML, para Word o Docs) y como texto plano. */
  copyAnswer(el: HTMLElement, i: number) {
    const plain = el.innerText.trim();
    const done = () => {
      this.copied.set(i);
      clearTimeout(this.copiedTimer);
      this.copiedTimer = setTimeout(() => this.copied.set(null), 1800);
    };
    const fallback = () => navigator.clipboard.writeText(plain).then(done, () => this.ui.toast('No se pudo copiar.', 'error'));
    if (typeof ClipboardItem === 'undefined') {
      fallback();
      return;
    }
    const item = new ClipboardItem({
      'text/html': new Blob([el.innerHTML], { type: 'text/html' }),
      'text/plain': new Blob([plain], { type: 'text/plain' }),
    });
    navigator.clipboard.write([item]).then(done, fallback);
  }

  private scrollDown() {
    setTimeout(() => {
      const el = this.scroller()?.nativeElement;
      if (el) el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
    }, 30);
  }
}
