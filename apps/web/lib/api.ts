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

const BASE = "/api"; // Next.js rewrites → backend (next.config.mjs)

export async function chat(req: ChatRequest): Promise<ChatResponse> {
  const resp = await fetch(`${BASE}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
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
