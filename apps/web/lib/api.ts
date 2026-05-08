/**
 * AlitaSense Agent HTTP API client.
 * 类型与 Python apps/agent/src/alita_sense/api/schemas.py 对齐。
 */

export interface ChatRequest {
  question: string;
  intent_hint?: string;
  few_shot_k?: number;
}

export interface ChainStep {
  step_no: number;
  kind: string; // GENERATE / VALIDATE / EXEC / BIND (M1) | OBAC / DERIVED (M2)
  title: string;
  summary: string;
  elapsed_ms: number;
  detail: Record<string, unknown>;
}

export interface LLMUsage {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  model: string;
  elapsed_ms: number;
}

export interface ChatResponse {
  question: string;
  sparql: string;
  answer: string;
  table: Record<string, string | null>[];
  columns: string[];
  row_count: number;
  chain: ChainStep[];
  total_ms: number;
  llm_usage: LLMUsage;
}

export interface ApiError {
  error: string;
  kind: string;
  detail?: Record<string, unknown> | null;
  http_status: number;
}

export interface HealthResponse {
  status: string;
  version: string;
  ontop: string;
  llm: string;
  tbox: string;
  fewshot_examples: number;
}

// === M2.12 user types ===

export interface User {
  username: string;
  display_name: string;
  initial: string;
  description: string;
  role: string;
  is_default: boolean;
}

export interface UsersResponse {
  users: User[];
  default_username: string;
  current_user: string | null;
}

const BASE = "/api"; // Next.js rewrites → backend (next.config.mjs)

// === Current user state (module-level, localStorage 持久化) ===

const USER_STORAGE_KEY = "alita-current-user";
const USER_CHANGE_EVENT = "alita-user-change";

export function getCurrentUser(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return localStorage.getItem(USER_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setCurrentUser(username: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (username) localStorage.setItem(USER_STORAGE_KEY, username);
    else localStorage.removeItem(USER_STORAGE_KEY);
    window.dispatchEvent(new CustomEvent(USER_CHANGE_EVENT, { detail: username }));
  } catch {
    /* */
  }
}

const SAMPLE_CLICK_EVENT = "alita-sample-click";
const NEW_CHAT_EVENT = "alita-new-chat";

export function emitSampleClick(text: string): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent(SAMPLE_CLICK_EVENT, { detail: text }));
}

export function onSampleClick(handler: (text: string) => void): () => void {
  if (typeof window === "undefined") return () => {};
  const listener = (e: Event) => handler((e as CustomEvent<string>).detail);
  window.addEventListener(SAMPLE_CLICK_EVENT, listener);
  return () => window.removeEventListener(SAMPLE_CLICK_EVENT, listener);
}

export function emitNewChat(): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent(NEW_CHAT_EVENT));
}

export function onNewChat(handler: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  window.addEventListener(NEW_CHAT_EVENT, handler);
  return () => window.removeEventListener(NEW_CHAT_EVENT, handler);
}

/** 订阅 user 切换事件（UserSwitcher 切换后通知其他组件刷新）。 */
export function onUserChange(handler: (username: string | null) => void): () => void {
  if (typeof window === "undefined") return () => {};
  const listener = (e: Event) => handler((e as CustomEvent<string | null>).detail);
  window.addEventListener(USER_CHANGE_EVENT, listener);
  return () => window.removeEventListener(USER_CHANGE_EVENT, listener);
}

function _userHeaders(): Record<string, string> {
  const cur = getCurrentUser();
  return cur ? { "X-AlitaSense-User": cur } : {};
}

// === API calls ===

export async function chat(req: ChatRequest): Promise<ChatResponse> {
  const resp = await fetch(`${BASE}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ..._userHeaders() },
    body: JSON.stringify(req),
  });
  if (!resp.ok) {
    let body: Partial<ApiError> = {};
    try {
      const text = await resp.text();
      try {
        body = text ? JSON.parse(text) : {};
      } catch {
        body = { error: text || `HTTP ${resp.status}` };
      }
    } catch {
      body = { error: `HTTP ${resp.status}` };
    }
    const err: ApiError = {
      error: body.error ?? `HTTP ${resp.status}`,
      kind: body.kind ?? "HttpError",
      detail: body.detail ?? null,
      http_status: resp.status,
    };
    throw err;
  }
  return (await resp.json()) as ChatResponse;
}

export async function health(): Promise<HealthResponse> {
  const resp = await fetch(`${BASE}/health`);
  if (!resp.ok) throw new Error(`health http ${resp.status}`);
  return (await resp.json()) as HealthResponse;
}

export async function listUsers(): Promise<UsersResponse> {
  const resp = await fetch(`${BASE}/users`, { headers: _userHeaders() });
  if (!resp.ok) throw new Error(`users http ${resp.status}`);
  return (await resp.json()) as UsersResponse;
}

// === Admin API (M3.05) ===

export interface AdminRole {
  id: string;
  role_name: string;
  scope_mode: string;
  description: string | null;
}

export interface AdminUser {
  username: string;
  display_name: string;
  initial_char: string;
  description: string | null;
  agent_iri: string | null;
  is_default: boolean;
  roles: string[];
  depts: string[];
}

export interface AdminDept {
  id: string;
  dept_name: string;
  parent_dept_id: string | null;
  enterprise_id: string | null;
  description: string | null;
}

export interface AdminRule {
  id: string;
  rule_name: string;
  head_predicate: string;
  body_json: BodyAtom[];
  enabled: boolean;
  description: string | null;
}

export interface ReloadResult {
  reloaded: boolean;
  users: number;
  roles: number;
  rules: number;
}

export type AtomType = "hasRole" | "inDept" | "hasAttribute" | "greaterThan" | "lessThan";

export interface BodyAtom {
  type: AtomType;
  value: string;
  [key: string]: unknown;
}

async function adminFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json", ..._userHeaders() },
    ...init,
  });
  if (!resp.ok) {
    const text = await resp.text().catch(() => "");
    throw new Error(`${resp.status} ${text}`);
  }
  if (resp.status === 204) return undefined as T;
  return resp.json() as Promise<T>;
}

// === Ontology API (M4.02) ===

export interface OntologyClass {
  iri: string;
  label: string | null;
  standard_name: string | null;
  comment: string | null;
  parents: string[];
}

export interface OntologyProperty {
  iri: string;
  label: string | null;
  standard_name: string | null;
  comment: string | null;
  kind: "object" | "data";
  domains: string[];
  ranges: string[];
}

export interface OntologyClassesResponse {
  classes: OntologyClass[];
  total: number;
}

export interface OntologyPropertiesResponse {
  properties: OntologyProperty[];
  total: number;
}

export async function listOntologyClasses(): Promise<OntologyClassesResponse> {
  const resp = await fetch(`${BASE}/ontology/classes`);
  if (!resp.ok) throw new Error(`ontology/classes http ${resp.status}`);
  return resp.json() as Promise<OntologyClassesResponse>;
}

export async function listOntologyProperties(): Promise<OntologyPropertiesResponse> {
  const resp = await fetch(`${BASE}/ontology/properties`);
  if (!resp.ok) throw new Error(`ontology/properties http ${resp.status}`);
  return resp.json() as Promise<OntologyPropertiesResponse>;
}

// === Pipeline API (M5 · 智能数据管道) ===

export interface CoverageStats {
  classes_mapped: number;
  classes_total: number;
  tables_used: number;
  tables_total: number;
  derived_views_total: number;
  object_props_mapped: number;
  object_props_total: number;
  unmapped_classes: { iri: string; label: string; standard_name: string }[];
  unused_tables: string[];
}

export interface TopologyStage {
  key: "mysql" | "r2rml" | "ontop" | "ontology";
  title: string;
  subtitle: string;
  primary_metric: string;
  primary_label: string;
  secondary_metric: string | null;
  secondary_label: string | null;
  status: "ok" | "warn" | "err" | "idle";
  status_label: string | null;
}

export interface TopologyResponse {
  stages: TopologyStage[];
  coverage: CoverageStats;
  derived_views: { name: string }[];
}

export interface TriplesMapSummary {
  id: string;
  source_table: string;
  source_group: string;
  primary_class_local: string | null;
  primary_class_iri: string | null;
  kind: "main" | "link" | "derived";
  po_count: number;
  column_count: number;
  status: "ok" | "warn";
}

export interface TriplesMapsGroup {
  key: string;
  title: string;
  count: number;
  mappings: TriplesMapSummary[];
}

export interface TriplesMapsListResponse {
  total: number;
  groups: TriplesMapsGroup[];
}

export interface POEntry {
  predicate_iri: string;
  predicate_local: string;
  kind: "data" | "object";
  column: string | null;
  column_type: string | null;
  column_comment: string | null;
  datatype: string | null;
  target_template: string | null;
  sample_value: string | null;
}

export interface TargetGroupDTO {
  subject_template: string;
  class_iri: string | null;
  class_local: string | null;
  po_pairs: POEntry[];
}

export interface TriplesMapDetail {
  id: string;
  kind: "main" | "link" | "derived";
  source_table: string;
  source_columns: string[];
  raw_source: string;
  raw_target: string;
  target_groups: TargetGroupDTO[];
  unmapped_columns: string[];
  table_meta: {
    name: string;
    rows: number | null;
    comment: string | null;
    column_count: number;
  } | null;
  sample_row: Record<string, string | null> | null;
}

export async function getPipelineTopology(): Promise<TopologyResponse> {
  const resp = await fetch(`${BASE}/pipeline/topology`);
  if (!resp.ok) throw new Error(`pipeline/topology http ${resp.status}`);
  return resp.json() as Promise<TopologyResponse>;
}

export async function listTriplesMaps(): Promise<TriplesMapsListResponse> {
  const resp = await fetch(`${BASE}/pipeline/triples-maps`);
  if (!resp.ok) throw new Error(`pipeline/triples-maps http ${resp.status}`);
  return resp.json() as Promise<TriplesMapsListResponse>;
}

export async function getTriplesMap(id: string): Promise<TriplesMapDetail> {
  const resp = await fetch(`${BASE}/pipeline/triples-maps/${encodeURIComponent(id)}`);
  if (!resp.ok) throw new Error(`pipeline/triples-maps/${id} http ${resp.status}`);
  return resp.json() as Promise<TriplesMapDetail>;
}

// === Data Sources API (M5b · 数据源管理) ===

export interface DataSource {
  id: string;
  name: string;
  kind: "mysql" | "postgresql";
  host: string;
  port: number;
  database: string;
  user: string;
  ssl: boolean;
  charset: string;
  timezone: string;
  is_default: boolean;
  description: string;
}

export interface DataSourceCreate {
  name: string;
  kind: "mysql" | "postgresql";
  host: string;
  port: number;
  database: string;
  user: string;
  password: string;
  ssl?: boolean;
  charset?: string;
  timezone?: string;
  is_default?: boolean;
  description?: string;
}

export interface DataSourceUpdate {
  name?: string;
  host?: string;
  port?: number;
  database?: string;
  user?: string;
  password?: string;  // empty string = keep existing
  ssl?: boolean;
  charset?: string;
  timezone?: string;
  is_default?: boolean;
  description?: string;
}

export interface SourceTestResult {
  ok: boolean;
  latency_ms: number | null;
  table_count: number | null;
  error: string | null;
}

export async function listSources(): Promise<DataSource[]> {
  const resp = await fetch(`${BASE}/sources`);
  if (!resp.ok) throw new Error(`sources http ${resp.status}`);
  return resp.json() as Promise<DataSource[]>;
}

export async function getSource(id: string): Promise<DataSource> {
  const resp = await fetch(`${BASE}/sources/${encodeURIComponent(id)}`);
  if (!resp.ok) throw new Error(`sources/${id} http ${resp.status}`);
  return resp.json() as Promise<DataSource>;
}

export async function createSource(body: DataSourceCreate): Promise<DataSource> {
  const resp = await fetch(`${BASE}/sources`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!resp.ok) throw new Error(`sources POST http ${resp.status}`);
  return resp.json() as Promise<DataSource>;
}

export async function updateSource(id: string, body: DataSourceUpdate): Promise<DataSource> {
  const resp = await fetch(`${BASE}/sources/${encodeURIComponent(id)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!resp.ok) throw new Error(`sources PUT http ${resp.status}`);
  return resp.json() as Promise<DataSource>;
}

export async function deleteSource(id: string): Promise<void> {
  const resp = await fetch(`${BASE}/sources/${encodeURIComponent(id)}`, { method: "DELETE" });
  if (!resp.ok) {
    const t = await resp.text();
    throw new Error(`sources DELETE http ${resp.status}: ${t}`);
  }
}

export async function testSourceById(id: string): Promise<SourceTestResult> {
  const resp = await fetch(`${BASE}/sources/${encodeURIComponent(id)}/test`, { method: "POST" });
  if (!resp.ok) throw new Error(`sources test http ${resp.status}`);
  return resp.json() as Promise<SourceTestResult>;
}

export async function testSourceConfig(body: {
  kind: "mysql" | "postgresql";
  host: string; port: number; database: string;
  user: string; password: string; charset?: string;
}): Promise<SourceTestResult> {
  const resp = await fetch(`${BASE}/sources/test`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!resp.ok) throw new Error(`sources test http ${resp.status}`);
  return resp.json() as Promise<SourceTestResult>;
}

// === Mapping Authoring API (M5b · Phase B) ===

export interface SchemaColumn {
  name: string;
  type: string;
  comment: string;
  nullable: boolean;
}

export interface SchemaTable {
  name: string;
  comment: string;
  rows: number;
  column_count: number;
  columns: SchemaColumn[];
  primary_key: string | null;
  is_mapped: boolean;
  mapping_count: number;
}

export interface SourceSchemaResponse {
  source_id: string;
  tables: SchemaTable[];
  total_tables: number;
  mapped_tables: number;
}

export interface ClassCandidate {
  iri: string;
  local: string;
  label: string;
  comment: string;
  confidence: number;
  reasoning: string;
}

export interface POSuggestion {
  column: string;
  column_type: string;
  column_comment: string;
  sample_value: string | null;
  predicate_iri: string;
  predicate_local: string;
  kind: "data" | "object";
  datatype: string | null;
  target_class: string | null;
  target_template: string | null;
  confidence: number;
  reasoning: string;
}

export interface ReverseLink {
  from_class_iri: string;
  from_class_local: string;
  predicate_local: string;
  to_class_iri: string;
  to_class_local: string;
  fk_column: string;
  confidence: number;
  reasoning: string;
}

export interface AlignResponse {
  source_id: string;
  table: string;
  table_comment: string;
  suggested_class: ClassCandidate | null;
  alternative_classes: ClassCandidate[];
  subject_template: string;
  subject_column: string | null;
  po_suggestions: POSuggestion[];
  rejected_columns: { column: string; reason: string }[];
  reverse_links: ReverseLink[];
  sample_row: Record<string, string | null>;
}

export interface POPairInput {
  predicate_iri: string;
  predicate_local: string;
  kind: "data" | "object";
  column?: string | null;
  datatype?: string | null;
  target_template?: string | null;
}

export interface TriplesMapInput {
  id: string;
  source_table: string;
  source_columns: string[];
  where_conditions?: string;
  subject_template: string;
  class_iri?: string | null;
  class_local?: string | null;
  po_pairs: POPairInput[];
}

export interface ValidateError {
  severity: "error" | "warning";
  message: string;
  line: number | null;
}

export interface ValidateResponse {
  ok: boolean;
  errors: ValidateError[];
  parsed_mappings: number;
}

export interface SaveResponse {
  ok: boolean;
  backup_path: string;
  message: string;
  triples_maps_after: number;
}

export async function getSourceSchema(sourceId: string): Promise<SourceSchemaResponse> {
  const resp = await fetch(`${BASE}/pipeline/sources/${encodeURIComponent(sourceId)}/schema`);
  if (!resp.ok) throw new Error(`pipeline schema http ${resp.status}`);
  return resp.json() as Promise<SourceSchemaResponse>;
}

export async function alignTable(body: {
  source_id: string;
  table: string;
  target_class_iri?: string | null;
}): Promise<AlignResponse> {
  const resp = await fetch(`${BASE}/pipeline/align`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!resp.ok) throw new Error(`pipeline align http ${resp.status}`);
  return resp.json() as Promise<AlignResponse>;
}

export async function serializeMappings(triples_maps: TriplesMapInput[]): Promise<{ obda_text: string }> {
  const resp = await fetch(`${BASE}/pipeline/mappings/serialize`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ triples_maps }),
  });
  if (!resp.ok) throw new Error(`pipeline serialize http ${resp.status}`);
  return resp.json() as Promise<{ obda_text: string }>;
}

export async function validateMappings(obda_text: string): Promise<ValidateResponse> {
  const resp = await fetch(`${BASE}/pipeline/mappings/validate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ obda_text, full_file: false }),
  });
  if (!resp.ok) throw new Error(`pipeline validate http ${resp.status}`);
  return resp.json() as Promise<ValidateResponse>;
}

export async function saveMappings(obda_text: string): Promise<SaveResponse> {
  const resp = await fetch(`${BASE}/pipeline/mappings/save`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ obda_text, mode: "append" }),
  });
  if (!resp.ok) {
    const t = await resp.text();
    throw new Error(`pipeline save http ${resp.status}: ${t}`);
  }
  return resp.json() as Promise<SaveResponse>;
}

export const adminApi = {
  // roles
  listRoles: () => adminFetch<AdminRole[]>("/admin/roles"),
  createRole: (body: Omit<AdminRole, "description"> & { description?: string }) =>
    adminFetch<AdminRole>("/admin/roles", { method: "POST", body: JSON.stringify(body) }),
  updateRole: (id: string, body: Partial<AdminRole>) =>
    adminFetch<AdminRole>(`/admin/roles/${id}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteRole: (id: string) =>
    adminFetch<void>(`/admin/roles/${id}`, { method: "DELETE" }),
  getDenyList: (roleId: string) =>
    adminFetch<string[]>(`/admin/roles/${roleId}/deny_list`),
  setDenyList: (roleId: string, iris: string[]) =>
    adminFetch<string[]>(`/admin/roles/${roleId}/deny_list`, {
      method: "PUT",
      body: JSON.stringify({ predicate_iris: iris }),
    }),

  // users
  listAdminUsers: () => adminFetch<AdminUser[]>("/admin/users"),
  createAdminUser: (body: Omit<AdminUser, "roles" | "depts">) =>
    adminFetch<AdminUser>("/admin/users", { method: "POST", body: JSON.stringify(body) }),
  updateAdminUser: (username: string, body: Partial<AdminUser>) =>
    adminFetch<AdminUser>(`/admin/users/${username}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteAdminUser: (username: string) =>
    adminFetch<void>(`/admin/users/${username}`, { method: "DELETE" }),
  assignRole: (username: string, roleId: string) =>
    adminFetch<unknown>(`/admin/users/${username}/roles`, {
      method: "POST",
      body: JSON.stringify({ role_id: roleId }),
    }),
  removeRole: (username: string, roleId: string) =>
    adminFetch<void>(`/admin/users/${username}/roles/${roleId}`, { method: "DELETE" }),
  assignDept: (username: string, deptId: string) =>
    adminFetch<unknown>(`/admin/users/${username}/depts`, {
      method: "POST",
      body: JSON.stringify({ dept_id: deptId }),
    }),
  removeDept: (username: string, deptId: string) =>
    adminFetch<void>(`/admin/users/${username}/depts/${deptId}`, { method: "DELETE" }),

  // departments
  listDepts: () => adminFetch<AdminDept[]>("/admin/departments"),
  createDept: (body: AdminDept) =>
    adminFetch<AdminDept>("/admin/departments", { method: "POST", body: JSON.stringify(body) }),
  updateDept: (id: string, body: Partial<AdminDept>) =>
    adminFetch<AdminDept>(`/admin/departments/${id}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteDept: (id: string) =>
    adminFetch<void>(`/admin/departments/${id}`, { method: "DELETE" }),

  // predicates
  listPredicates: () => adminFetch<{ iri: string; local_name: string }[]>("/admin/predicates"),

  // rules
  listRules: () => adminFetch<AdminRule[]>("/admin/rules"),
  createRule: (body: Omit<AdminRule, "id">) =>
    adminFetch<AdminRule>("/admin/rules", { method: "POST", body: JSON.stringify(body) }),
  updateRule: (id: string, body: Partial<AdminRule>) =>
    adminFetch<AdminRule>(`/admin/rules/${id}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteRule: (id: string) =>
    adminFetch<void>(`/admin/rules/${id}`, { method: "DELETE" }),

  // reload
  reload: () => adminFetch<ReloadResult>("/admin/reload", { method: "POST" }),
};
