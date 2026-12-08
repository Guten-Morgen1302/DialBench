import { Ev, STAGES, Stage, Summary } from "./api";

export type StageState = {
  status: "pending" | "running" | "done" | "failed" | "skipped";
  duration_ms: number | null; start_ms: number | null; end_ms: number | null; note?: string | null;
};
export type BarM = {
  index: number; label: string; x0: number; x1: number; top: number | null; bottom: number | null; height_px: number | null;
  recovered: number | null; true_value: number;
};
export type View = {
  started: boolean; mode: string | null; hiddenTruth: boolean;
  stages: Record<Stage, StageState>; logs: Ev[];
  chart: any | null; axis: any | null; bars: BarM[]; verification: any | null; summary: Summary | null;
  done: Ev | null; failed: boolean; current: Stage | null; completed: number; lastT: number;
  awaiting: boolean; token: string | null; runId: string | null;
};

const blank = (): Record<Stage, StageState> =>
  Object.fromEntries(STAGES.map((s) => [s, { status: "pending", duration_ms: null, start_ms: null, end_ms: null }])) as Record<Stage, StageState>;

/** Pure fold of the events received so far. Nothing here is invented: every field comes from an event. */
export function derive(events: Ev[]): View {
  const v: View = {
    started: false, mode: null, hiddenTruth: false, stages: blank(), logs: [], chart: null, axis: null, bars: [],
    verification: null, summary: null, done: null, failed: false, current: null, completed: 0, lastT: 0,
    awaiting: false, token: null, runId: null,
  };
  for (const e of events) {
    v.lastT = e.t_ms ?? v.lastT;
    if (e.run_id) v.runId = e.run_id;
    if (e.type === "start") { v.started = true; v.mode = e.mode ?? null; v.hiddenTruth = !!e.hidden_truth; }
    else if (e.type === "log") v.logs.push(e);
    else if (e.type === "stage" && e.stage) {
      const s = v.stages[e.stage];
      if (e.status === "running") { s.status = "running"; s.start_ms = e.t_ms ?? null; }
      else { s.status = e.status as StageState["status"]; s.duration_ms = e.duration_ms ?? null; s.end_ms = e.t_ms ?? null; s.note = e.note; }
    } else if (e.type === "artifact") {
      if (e.kind === "chart") v.chart = e.payload;
      else if (e.kind === "overlay_axis") v.axis = e.payload;
      else if (e.kind === "overlay_bar") v.bars.push(e.payload);
      else if (e.kind === "verification") v.verification = e.payload;
      else if (e.kind === "summary") v.summary = e.payload;
    } else if (e.type === "done") {
      v.done = e; v.failed = e.status === "failed"; v.awaiting = e.status === "awaiting_answer"; v.token = e.token ?? null;
      if (e.summary) v.summary = e.summary;
    }
  }
  let cur: Stage | null = null;
  for (const s of STAGES) {
    if (v.stages[s].status === "running") cur = s;
    if (["done", "skipped", "failed"].includes(v.stages[s].status)) v.completed++;
  }
  v.current = cur;
  return v;
}
