export type Level = { level: number; value: number | string; label: string };
export type Dimension = {
  id: string; name: string; description: string; levels: Level[]; question_types: string[];
  appearance_only: boolean; benchmark_seeds: number[];
};
export type Model = { id: string; mode: string; available: boolean; note?: string };
export type Capabilities = { difficulty_dimensions: Dimension[]; models: Model[]; limits: { seed: number[] } };
export type Task = {
  token: string; task_id: string; seed: number; knob: string; level: number; level_label: string; qtype: string;
  question: string; image: string; width: number; height: number; bars: number; labels: string[];
  generate_ms: number; total_ms: number; in_benchmark: boolean;
};
export type Bar = { label: string; true_value: number; recovered: number; error: number };
export type Verification = {
  truth: string | number; pixel_answer: string | number; status: string; reason: string | null; agrees: boolean;
  tolerance: number | null; verify_ms: number; evidence_image: string | null;
  degraded: { status: string; reason: string | null; agrees: boolean; answer: string | number | null } | null;
  evidence: {
    mode: string; method: string; ambiguity_gate_px: number; margin_px: number; axis_truncated: boolean;
    ticks: { value: number; y_px: number }[]; bars: Bar[];
  };
};
export type Answer = { submitted: string; parsed: string | number | null; verdict: string; truth: string | number; explanation: string };
export type Evaluation = {
  model: string; mode: string; reply: string; parsed: string | number | null; verdict: string; truth: string | number;
  latency_ms: number | null; input_tokens: number | null; output_tokens: number | null; note?: string;
};
export type CompareRow = {
  level: number; level_label: string; image: string; question: string; truth: string | number;
  verification: { status: string; agrees: boolean; pixel_answer: string | number; margin_px: number; reason: string | null };
  evaluation: { mode?: string; reply?: string; verdict?: string; error?: string } | null;
};
export type Compare = { seed: number; knob: string; levels: CompareRow[]; total_ms: number; note: string };
export type Cell = {
  knob: string; level: number; level_label: string; n: number; correct: number; accuracy: number | null;
  excluded: number; p_holm: number | null; status: string; diff: number | null; b: number | null; c: number | null;
};
export type Results = {
  model: string; tasks: number; scored: number; correct: number; wrong: number; accuracy: number; headline: string;
  cells: Cell[]; method: string; cost_note: string; estimated_cost_usd: number; tokens: { input: number; output: number };
  per_knob: Record<string, { scored: number; correct: number; first_significant_drop: unknown }>;
  failures: { knob: string; level: number; level_label: string; seed: number; question: string; truth: string | number; reply: string }[];
  manifests: Record<string, { tasks_sha256_16: string; n_tasks: number; agreement: number; rejection_rate: number; pairs: unknown }>;
  evidence: { tests_passed: number; mutants_killed: number; mutants_total: number };
};
export type Health = { status: string; version: string; commit: string; runtime: string; models: string[] };

export class ApiError extends Error {}

async function call<T>(path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, body === undefined ? undefined : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) {
    const d = (j as { detail?: unknown }).detail;
    throw new ApiError(typeof d === "string" ? d : `Request failed (${r.status})`);
  }
  return j as T;
}

export const api = {
  health: () => call<Health>("/health"),
  capabilities: () => call<Capabilities>("/api/capabilities"),
  generate: (b: { seed: number; knob: string; level: number; qtype: string }) => call<Task>("/api/tasks/generate", b),
  verify: (token: string) => call<Verification>("/api/tasks/verify", { token }),
  answer: (token: string, answer: string) => call<Answer>("/api/tasks/answer", { token, answer }),
  evaluate: (token: string, model: string) => call<Evaluation>("/api/tasks/evaluate", { token, model }),
  compare: (seed: number, knob: string, evaluate: string | null) => call<Compare>("/api/tasks/compare", { seed, knob, evaluate }),
  results: () => call<Results>("/api/benchmark/results"),
};
