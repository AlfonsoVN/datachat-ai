export const API = '/api';

export interface User {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  is_admin: boolean;
  date_joined: string;
}

export interface Tokens {
  access: string;
  refresh: string;
}

export type DbType = 'mysql' | 'postgresql' | 'sqlite';

export const DB_TYPES: { value: DbType; label: string; port: number | null }[] = [
  { value: 'mysql', label: 'MySQL / MariaDB', port: 3306 },
  { value: 'postgresql', label: 'PostgreSQL', port: 5432 },
  { value: 'sqlite', label: 'SQLite', port: null },
];

export interface Connection {
  id: number;
  name: string;
  db_type: DbType;
  host: string;
  port: number | null;
  database: string;
  username: string;
  has_password: boolean;
  extra_info: string;
  conversation_count: number;
  created_at: string;
  updated_at: string;
}

export interface ConnectionInput {
  name: string;
  db_type: DbType;
  host: string;
  port: number | null;
  database: string;
  username: string;
  password: string;
  extra_info: string;
}

export interface SchemaTable {
  name: string;
  kind: 'table' | 'view';
  columns: { name: string; type: string; pk: boolean; nullable: boolean }[];
  foreign_keys: { columns: string[]; ref_table: string; ref_columns: string[] }[];
}

export interface QueryResult {
  columns: string[];
  rows: unknown[][];
  row_count: number;
  truncated: boolean;
  affected_rows: number | null;
  duration_ms?: number;
}

export interface ChartSpec {
  type: 'bar' | 'line' | 'pie';
  x: string;
  y: string;
}

export type SqlStatus = 'none' | 'executed' | 'pending' | 'cancelled' | 'error' | 'blocked';

export interface ChatMessage {
  id?: number;
  role: 'user' | 'assistant';
  content: string;
  sql?: string;
  sql_kind?: string;
  sql_status?: SqlStatus;
  result?: QueryResult | null;
  chart?: ChartSpec | null;
  error?: string;
  created_at?: string;
  /** Solo en la demo con fichero subido: preguntas que le quedan. */
  questions_left?: number | null;
}

export interface DemoDataset {
  key: string;
  name: string;
  icon: string;
  description: string;
}

export interface DemoInfo {
  key: string;
  name: string;
  description: string;
  suggestions: string[];
  tables: SchemaTable[];
  datasets: DemoDataset[];
  upload: { max_mb: number; questions: number; questions_left: number; ttl_minutes: number };
}

export interface DemoUpload {
  token: string;
  name: string;
  questions_left: number;
  max_questions: number;
  expires_in: number;
  tables: SchemaTable[];
  /** true si ya habías subido este mismo fichero. */
  reused?: boolean;
}

/** Origen de los datos en la demo: una base de ejemplo o el fichero subido. */
export type DemoSource = { dataset: string } | { upload: string };

export interface Conversation {
  id: number;
  connection: number;
  title: string;
  created_at: string;
  updated_at: string;
  messages?: ChatMessage[];
}

export interface AdminUser {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  is_admin: boolean;
  is_active: boolean;
  date_joined: string;
  last_login: string | null;
  connection_count: number;
}

export interface QueryLog {
  id: number;
  user_email: string | null;
  connection_name: string;
  sql: string;
  kind: 'read' | 'write';
  success: boolean;
  error: string;
  row_count: number | null;
  duration_ms: number | null;
  executed_at: string;
}

export interface AdminStats {
  users: number;
  connections: number;
  conversations: number;
  queries_7d: number;
  writes_7d: number;
  errors_7d: number;
}

/** Extrae un mensaje legible de un error HTTP de la API. */
export function apiError(err: any, fallback = 'Ha ocurrido un error inesperado.'): string {
  if (err?.status === 0) return 'No se puede contactar con el servidor. ¿Está arrancado el backend?';
  if (err?.status === 429) return 'Has hecho demasiadas peticiones. Espera un poco y vuelve a intentarlo.';
  const detail = err?.error?.detail;
  return typeof detail === 'string' && detail ? detail : fallback;
}
