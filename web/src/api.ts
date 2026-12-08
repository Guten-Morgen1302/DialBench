export type Level = { level: number; value: number | string; label: string };
export type Dimension = {
  id: string; name: string; description: string; levels: Level[]; question_types: string[];
  appearance_only: boolean; benchmark_seeds: number[];
};
export type Model = { id: string; mode: string; available: boolean; note?: string; missing?: string[]; requires_access_code?: boolean };
export type Capabilities = { difficulty_dimensions: Dimension[]; models: Model[]; limits: { seed: number[] }; engine_version: string };
export type Health = { status: string; version: string; commit: string; runtime: string; engine: string; models: string[] };

export type Stage = "INPUT" | "SEED" | "SPEC" | "DIFFICULTY" | "RENDER" | "VERIFY" | "MODEL" | "SCORE" | "REPORT";
export const STAGES: Stage[] = ["INPUT", "SEED", "SPEC", "DIFFICULTY", "RENDER", "VERIFY", "MODEL", "SCORE", "REPORT"];

export type Ev = {
  type: "start" | "log" | "stage" | "artifact" | "done";
  run_id?: string; seq?: number; ts?: string; epoch_ms?: number; t_ms?: number;
  stage?: Stage; level?: string; module?: string; fn?: string; msg?: string; data?: unknown;
  duration_ms?: number | null; status?: string; note?: string | null;
  kind?: string; payload?: any; error?: string; summary?: Summary; mode?: string; phase?: string; token?: string;
  total_ms?: number; hidden_truth?: boolean;
};
export type Summary = {
  seed: number; knob: string; level: number; level_label: string; qtype: string; question: string; task_id: string;
  spec_hash: string; png_sha256: string; ground_truth: string | number; pixel_answer: string | number;
  verification_status: string; verification_agrees: boolean | null; model: { model: string; mode: string } | null;
  reply: string | null; parsed: string | number | null; verdict: string | null; bars_detected: number; total_ms: number;
  live: { latency_ms: number | null; input_tokens: number | null; output_tokens: number | null; cost_usd: number | null; finish_reason: string | null } | null;
};
export type RunParams = { seed: number; knob: string; level: number; qtype: string; mode: string; phase?: string; answer?: string };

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

/** Streams NDJSON events as the server produces them. Resolves when the stream ends. */
export async function streamRun(p: RunParams, onEvent: (e: Ev) => void, signal: AbortSignal, liveCode?: string): Promise<void> {
  const r = await fetch("/api/execute/stream", {
    method: "POST", headers: { "Content-Type": "application/json", ...(liveCode ? { "X-DialBench-Live-Code": liveCode } : {}) }, body: JSON.stringify(p), signal,
  });
  if (!r.ok || !r.body) {
    const j = await r.json().catch(() => ({}));
    throw new ApiError(typeof (j as any).detail === "string" ? (j as any).detail : `Request failed (${r.status})`);
  }
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, i).trim();
      buf = buf.slice(i + 1);
      if (line) onEvent(JSON.parse(line) as Ev);
    }
  }
  if (buf.trim()) onEvent(JSON.parse(buf) as Ev);
}

export type Cell = {
  knob: string; level: number; level_label: string; n: number; correct: number; accuracy: number | null;
  p_holm: number | null; status: string; b: number | null; c: number | null; pairs: number | null; p: number | null; diff: number | null;
};
export type Results = {
  model: string; tasks: number; scored: number; correct: number; wrong: number; accuracy: number; headline: string;
  cells: Cell[]; method: string; estimated_cost_usd: number; cost_note: string;
  failures: { knob: string; level_label: string; seed: number; question: string; truth: string | number; reply: string }[];
  manifests: Record<string, { tasks_sha256_16: string; n_tasks: number; agreement: number; rejection_rate: number }>;
  evidence: { tests_passed: number; mutants_killed: number; mutants_total: number };
};
export type PlanTask = { knob: string; level: number; seed: number; qtype: string };

export const api = {
  health: () => call<Health>("/health"),
  capabilities: () => call<Capabilities>("/api/capabilities"),
  results: () => call<Results>("/api/benchmark/results"),
  plan: (n: number, source: string, knobs: string, seed: number) =>
    call<{ tasks: PlanTask[] }>(`/api/benchmark/plan?n=${n}&source=${source}&knobs=${encodeURIComponent(knobs)}&seed=${seed}`),
};

// ---------------------------------------------------------------- PDF report (the only public report format)
export type ReportPayload = { kind: "quick" | "benchmark"; mode: string | null; partial: boolean; tasks: { events: Ev[] }[]; benchmark?: Record<string, unknown> };

function saveBlob(name: string, blob: Blob) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}

async function pack(json: string): Promise<{ body: Blob; gz: boolean }> {
  if (typeof CompressionStream === "undefined") return { body: new Blob([json]), gz: false };
  return { body: await new Response(new Blob([json]).stream().pipeThrough(new CompressionStream("gzip"))).blob(), gz: true };
}

/** Sends the data the browser already collected to the server, which assembles the PDF. Nothing is re-run and no model is called. */
export async function downloadReport(payload: ReportPayload, phase: (m: string) => void): Promise<string> {
  phase("Packaging the collected execution data…");
  let json = JSON.stringify(payload);
  let { body, gz } = await pack(json);
  if (body.size > 4_300_000) {  // keep within the serverless request limit: drop images and logs beyond the first tasks
    const slim = { ...payload, tasks: payload.tasks.map((t, i) => i < 3 ? t : { events: t.events.filter((e) => e.type !== "log" && e.kind !== "overlay_bar" && e.kind !== "overlay_axis").map((e) => e.kind === "chart" ? { ...e, payload: { ...e.payload, image: undefined } } : e) }) };
    json = JSON.stringify(slim);
    ({ body, gz } = await pack(json));
  }
  phase(`Building the PDF on the server (${Math.round(body.size / 1024)} KB sent)…`);
  const send = (b: Blob, zipped: boolean) => fetch("/api/report/pdf", { method: "POST", headers: { "Content-Type": "application/json", ...(zipped ? { "Content-Encoding": "gzip" } : {}) }, body: b });
  let r = await send(body, gz);
  if (!r.ok && gz && [400, 415, 500].includes(r.status) && json.length < 4_300_000) r = await send(new Blob([json]), false);
  if (!r.ok) {
    const j = await r.json().catch(() => ({}));
    throw new ApiError(typeof (j as any).detail === "string" ? (j as any).detail : `Report generation failed (${r.status})`);
  }
  phase("Downloading the PDF…");
  const blob = await r.blob();
  const name = /filename="([^"]+)"/.exec(r.headers.get("Content-Disposition") ?? "")?.[1] ?? "DialBench_Report.pdf";
  saveBlob(name, blob);
  return name;
}
