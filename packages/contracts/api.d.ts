export type Mode = 'demo' | 'live';
export interface Space {
  id: string; name: string; capacity: number; price: number;
  tags: string[]; available: boolean;
}
export interface Usage {
  inputTokens: number; outputTokens: number;
  /** null for live endpoints with unknown pricing; demo tokens and cost are zero. */
  costUsd: number | null;
}
export interface Tool {
  name: 'search_spaces' | 'check_availability';
  status: 'success' | 'error'; detail: string;
}
export interface ChatRequest {
  message: string; client?: 'web' | 'mobile'; sessionId?: string;
  /** Only accepted with DEMO_FAILURES=1 and demo mode. */
  demoFailure?: 'availability' | 'provider';
}
export interface ChatResponse {
  answer: string; tools: Tool[]; sources: { title: string; quote: string }[];
  pendingAction?: { id: string; label: string; spaceId: string };
  usage: Usage; mode: Mode; sessionId: string;
}
export interface Booking {
  id: string; spaceId: string; spaceName: string; date: string; time: string;
  duration: number; teamSize: number; price: number;
  status: 'confirmed'; createdAt: string;
}
export interface ConfirmRequest { actionId: string; sessionId?: string }
export interface ConfirmResponse { answer: string; booking: Booking }
export interface Trace {
  id: string; timestamp: string; client: 'web' | 'mobile'; sessionId: string;
  mode: Mode; tools: Tool[]; retries: number; cacheHit: boolean;
  usage: Usage; status: 'success' | 'error'; error?: string; durationMs: number;
}
export interface Metrics {
  /** Validated assistant requests, including budget/queue/provider/tool failures. */
  totalRequests: number; errors: number; toolCalls: number; retries: number;
  cacheHits: number; providerCalls: number; usage: Usage; traces: Trace[];
  mode: Mode; model: string; tokensEstimated: false; costKnown: boolean;
  avgLatencyMs: number; p95LatencyMs: number; successRate: number;
  cacheSize: number; queue: { active: number; waiting: number; concurrency: number; limit: number };
  dailyBudget: number; retainedTraces: number;
}
export interface LoadRun {
  requests: number; providerCalls: number; cacheHits: number; errors: number;
  retries: number; durationMs: number; usage: Usage;
}
export interface LoadtestResponse {
  mode: 'demo'; model: 'synthetic-demo'; synthetic: true; before: LoadRun; after: LoadRun;
  summary: string; limits: { count: number; cacheEntries: number; concurrency: number; queueLimit: number; dailyBudget: number };
}
export interface ReplayResponse {
  mode: 'demo'; readOnly: true; summary: string;
  comparisons: { teamSize: number; spaceId?: string; spaceName?: string; price?: number; capacity?: number; reason: string; space?: Space }[];
}
export interface ApiError { error: string; code: string }
