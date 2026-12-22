import { Component, DestroyRef, ElementRef, OnInit, computed, inject, signal, viewChild } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Observable, catchError, map, of, switchMap } from 'rxjs';
import { AuthService } from '../core/auth.service';
import { ConfigService } from '../core/config.service';
import { ChatMessage, Connection, Conversation, DemoDataset, DemoSource, DemoUpload, SchemaTable, apiError } from '../core/models';
import { ChatService, ConnectionsService, UiService } from '../core/services';
import { IconComponent } from '../shared/icon.component';
import { MarkdownPipe } from '../shared/markdown.pipe';
import { ResultChartComponent } from '../shared/result-chart.component';
import { ResultTableComponent } from '../shared/result-table.component';

const DEMO_KEY = 'demo_chat_messages';
const DEMO_SOURCE_KEY = 'demo_source';
const DEMO_UPLOAD_KEY = 'demo_upload';
const UPLOAD = 'upload';
const DEFAULT_DATASETS: DemoDataset[] = [{ key: 'tienda', name: 'Tienda demo', icon: '🛒', description: '' }];
const DEMO_SUGGESTIONS = [
  '¿Cuáles son las 5 categorías que más facturan?',
  '¿Cuántos clientes hay por ciudad?',
  'Evolución de las ventas por mes en 2026',
  '¿Qué productos tienen menos de 10 unidades en stock?',
];
export const UPLOAD_ACCEPT = '.csv,.tsv,.txt,.xlsx,.xlsm,.sqlite,.sqlite3,.db';

function readStoredUpload(): DemoUpload | null {
  try {
    const u = JSON.parse(sessionStorage.getItem(DEMO_UPLOAD_KEY) ?? 'null');
    return u?.token ? { ...u, tables: [] } : null;
  } catch {
    return null;
  }
}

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

  /** Demo: clave de la base de ejemplo elegida, o 'upload' para el fichero del usuario. */
  demoSource = signal<string>(sessionStorage.getItem(DEMO_SOURCE_KEY) || 'tienda');
  datasets = signal<DemoDataset[]>(DEFAULT_DATASETS);
  demoSuggestions = signal<string[]>(DEMO_SUGGESTIONS);
  upload = signal<DemoUpload | null>(readStoredUpload());
  uploadLimits = signal({ max_mb: 5, questions: 3, questions_left: 3, ttl_minutes: 60 });
  uploading = signal(false);
  dragOver = signal(false);
  readonly uploadAccept = UPLOAD_ACCEPT;
  /** Pantalla táctil: sin teclado físico, el atajo Mayús+Intro no aplica. */
  readonly touch = typeof matchMedia !== 'undefined' && matchMedia('(pointer: coarse)').matches;
  isUploadSource = computed(() => this.isDemo() && this.demoSource() === UPLOAD);
  needsUpload = computed(() => this.isUploadSource() && !this.upload());
  outOfQuestions = computed(() => this.isUploadSource() && (this.upload()?.questions_left ?? 1) <= 0);
  selectorValue = computed(() => (this.isDemo() ? `demo:${this.demoSource()}` : String(this.current() ?? '')));

  currentName = computed(() => {
    const c = this.current();
    if (c !== 'demo') return this.connections().find((x) => x.id === c)?.name ?? '';
    if (this.demoSource() === UPLOAD) return this.upload()?.name ?? 'Tus datos';
    return this.datasets().find((d) => d.key === this.demoSource())?.name ?? 'Tienda demo';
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
    if (this.isDemo() && !this.isUploadSource()) return this.demoSuggestions();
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
    if (value.startsWith('demo:')) {
      this.setDemoSource(value.slice(5));
      if (this.isDemo()) this.openDemo();
      else this.router.navigate(['/chat', 'demo']);
      return;
    }
    this.router.navigate(['/chat', value]);
  }

  private setDemoSource(key: string) {
    this.demoSource.set(key);
    sessionStorage.setItem(DEMO_SOURCE_KEY, key);
  }

  /** Historial de la demo en sessionStorage, uno por base de ejemplo o fichero subido. */
  private demoKey(): string {
    const src = this.demoSource();
    if (src === UPLOAD) return `${DEMO_KEY}:upload:${this.upload()?.token ?? ''}`;
    return src === 'tienda' ? DEMO_KEY : `${DEMO_KEY}:${src}`;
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
    this.schema.set([]);
    const src = this.demoSource();
    this.messages.set(JSON.parse(sessionStorage.getItem(this.demoKey()) ?? '[]'));

    this.chat.demoInfo(src === UPLOAD ? 'tienda' : src).subscribe({
      next: (d) => {
        this.datasets.set(d.datasets);
        this.uploadLimits.set(d.upload);
        if (this.demoSource() !== src || src === UPLOAD) return;
        this.schema.set(d.tables);
        this.demoSuggestions.set(d.suggestions);
      },
      error: (e) => {
        if (e?.status === 400 && src !== 'tienda') {
          this.setDemoSource('tienda'); // base de ejemplo que ya no existe
          this.openDemo();
        }
      },
    });

    const up = this.upload();
    if (src === UPLOAD && up) {
      this.chat.demoUploadInfo(up.token).subscribe({
        next: (u) => {
          this.setUpload(u);
          this.schema.set(u.tables);
        },
        error: (e) => this.uploadGone(e?.status === 404 ? apiError(e) : null),
      });
    }
    if (this.messages().length) this.scrollDown();
  }

  // --- Demo: fichero del usuario -------------------------------------------

  onFile(input: HTMLInputElement) {
    const file = input.files?.[0];
    input.value = '';
    if (file) this.uploadFile(file);
  }

  onDrop(ev: DragEvent) {
    ev.preventDefault();
    this.dragOver.set(false);
    const file = ev.dataTransfer?.files?.[0];
    if (file) this.uploadFile(file);
  }

  uploadFile(file: File) {
    const max = this.uploadLimits().max_mb;
    if (file.size > max * 1024 * 1024) {
      this.ui.error(`El fichero supera el máximo de ${max} MB.`);
      return;
    }
    this.uploading.set(true);
    this.chat.demoUpload(file).subscribe({
      next: (u) => {
        this.uploading.set(false);
        this.setDemoSource(UPLOAD);
        this.setUpload(u);
        this.resetView();
        this.schema.set(u.tables);
        this.schemaOpen.set(true);
        const n = u.tables.length;
        this.uploadLimits.update((l) => ({ ...l, questions_left: u.questions_left }));
        this.ui.toast(u.reused ? `Ya habías subido «${u.name}»: seguimos con él.` : `«${u.name}» importado: ${n} ${n === 1 ? 'tabla' : 'tablas'}.`);
        this.inputEl()?.nativeElement.focus();
      },
      error: (e) => {
        this.uploading.set(false);
        this.ui.error(apiError(e, 'No se pudo importar el fichero.'));
      },
    });
  }

  private setUpload(u: DemoUpload) {
    this.upload.set(u);
    const { tables, ...meta } = u;
    sessionStorage.setItem(DEMO_UPLOAD_KEY, JSON.stringify(meta));
  }

  /** Olvida el fichero actual (caducado o para subir otro). */
  changeFile(message: string | null = null) {
    sessionStorage.removeItem(this.demoKey());
    sessionStorage.removeItem(DEMO_UPLOAD_KEY);
    this.upload.set(null);
    this.schema.set([]);
    this.resetView();
    if (message) this.ui.error(message);
  }

  tryExamples() {
    this.selectConnection('demo:tienda');
  }

  private uploadGone(message: string | null) {
    this.changeFile(message ?? 'Tu fichero ha caducado. Súbelo de nuevo.');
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
      sessionStorage.removeItem(this.demoKey());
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
    if (!content || this.sending() || this.current() === null || this.needsUpload() || this.outOfQuestions()) return;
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
      const up = this.upload();
      const source: DemoSource = this.isUploadSource() && up ? { upload: up.token } : { dataset: this.demoSource() };
      this.chat.demoAsk(content, history, source).subscribe({
        next: (reply) => {
          const current = this.upload();
          if (typeof reply.questions_left === 'number' && current) {
            this.setUpload({ ...current, questions_left: reply.questions_left });
            this.uploadLimits.update((l) => ({ ...l, questions_left: reply.questions_left as number }));
          }
          this.receive([reply]);
        },
        error: (e) => {
          const code = e?.error?.code;
          const current = this.upload();
          if (code === 'upload_exhausted' && current) {
            this.setUpload({ ...current, questions_left: 0 });
            this.uploadLimits.update((l) => ({ ...l, questions_left: 0 }));
          }
          if (code === 'upload_gone') {
            this.sending.set(false);
            this.uploadGone(apiError(e));
            return;
          }
          this.failed(e);
        },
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
    if (this.isDemo()) sessionStorage.setItem(this.demoKey(), JSON.stringify(this.messages().slice(-40)));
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
    const clean = el.cloneNode(true) as HTMLElement;
    clean.querySelectorAll('.md-l').forEach((n) => n.remove()); // etiquetas de las fichas en móvil
    const item = new ClipboardItem({
      'text/html': new Blob([clean.innerHTML], { type: 'text/html' }),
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
