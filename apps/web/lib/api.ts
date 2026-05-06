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
      body = await resp.json();
    } catch {
      body = { error: await resp.text() };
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
