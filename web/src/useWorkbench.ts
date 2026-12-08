import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, Capabilities, Ev, Health, PlanTask, Results, RunParams, downloadReport, streamRun } from "./api";
import { derive } from "./derive";

export type RunMode = "quick" | "benchmark" | "inspect";
export type Config = { seed: number; knob: string; level: number; qtype: string; model: string; n: number; bKnob: string; source: string; seed0: number };
export type Bench = {
  running: boolean; n: number; done: number; accepted: number; rejected: number; correct: number; wrong: number; unscored: number;
  apiErrors: number; failed: number; costUsd: number;
  current: { knob: string; level: number; seed: number } | null; startedAt: number | null; elapsedMs: number; model: string;
};
const LOG_CAP = 4000;
const FULL_KEEP = 12;  // benchmark tasks kept with chart image and complete trace for the PDF (first three, then problem tasks)
/** Compact a finished benchmark task for the PDF: keep verdict data, drop the image and routine log lines. */
function trimTask(evs: Ev[]): Ev[] {
  return evs
    .filter((e) => !(e.type === "log" && e.level !== "WARN" && e.level !== "ERROR") && !(e.type === "artifact" && (e.kind === "overlay_bar" || e.kind === "overlay_axis")))
    .map((e) => (e.type === "artifact" && e.kind === "chart" ? { ...e, payload: { ...e.payload, image: undefined } } : e));
}
export const randSeed = () => Math.floor(Math.random() * 1_000_000);
const emptyBench = (n = 10, model = "replay"): Bench => ({ running: false, n, done: 0, accepted: 0, rejected: 0, correct: 0, wrong: 0, unscored: 0, apiErrors: 0, failed: 0, costUsd: 0, current: null, startedAt: null, elapsedMs: 0, model });

export function useWorkbench() {
  const [caps, setCaps] = useState<Capabilities | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [results, setResults] = useState<Results | null>(null);
  const [cfg, setCfg] = useState<Config>({ seed: 4003, knob: "clutter", level: 2, qtype: "auto", model: "replay", n: 10, bKnob: "all", source: "recorded", seed0: 100000 });
  const [runMode, setRunMode] = useState<RunMode>("quick");
  const [events, setEvents] = useState<Ev[]>([]);
  const [logBuf, setLogBuf] = useState<Ev[]>([]);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [bench, setBench] = useState<Bench>(emptyBench());
  const [humanAnswer, setHumanAnswer] = useState("");
  const [liveCode, setLiveCode] = useState("");
  const [insp, setInsp] = useState<{ frozen: Ev[]; cursor: number; playing: boolean; speed: number }>({ frozen: [], cursor: 0, playing: false, speed: 1 });
  const abort = useRef<AbortController | null>(null);
  const runStart = useRef<number>(0);
  const [now, setNow] = useState(0);
  const recs = useRef<Ev[][]>([]);          // per-task event records of the current benchmark (for the PDF report)
  const fullKept = useRef(0);
  const lastKind = useRef<"quick" | "benchmark">("quick");
  const benchMeta = useRef<{ source: string; dimension: string; seed0: number }>({ source: "recorded", dimension: "all", seed0: 0 });
  const [recCount, setRecCount] = useState(0);
  const [pdf, setPdf] = useState<{ busy: boolean; msg: string; error: string | null }>({ busy: false, msg: "", error: null });

  useEffect(() => {
    api.capabilities().then(setCaps).catch((e) => setError(e.message));
    api.health().then(setHealth).catch(() => undefined);
    api.results().then(setResults).catch(() => undefined);
  }, []);
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => setNow(performance.now()), 100);
    return () => clearInterval(t);
  }, [running]);

  const pushLogs = (evs: Ev[]) => setLogBuf((b) => [...b, ...evs.filter((e) => e.type === "log")].slice(-LOG_CAP));

  const runOne = useCallback(async (p: RunParams, ctl: AbortController, acc?: Ev[]): Promise<{ done: Ev | null; modelFailed: boolean }> => {
    let last: Ev | null = null;
    let modelFailed = false;
    setEvents([]);
    await streamRun(p, (e) => {
      setEvents((x) => [...x, e]);
      acc?.push(e);
      if (e.type === "log") setLogBuf((b) => [...b, e].slice(-LOG_CAP));
      if (e.type === "stage" && e.stage === "MODEL" && e.status === "failed") modelFailed = true;
      if (e.type === "done") last = e;
    }, ctl.signal, liveCode);
    return { done: last, modelFailed };
  }, [liveCode]);

  const execute = useCallback(async (override?: Partial<RunParams>) => {
    if (running) return;
    setError(null); setRunMode("quick"); setLogBuf([]); lastKind.current = "quick";
    const ctl = new AbortController(); abort.current = ctl; runStart.current = performance.now(); setNow(performance.now());
    setRunning(true);
    try {
      const p: RunParams = { seed: cfg.seed, knob: cfg.knob, level: cfg.level, qtype: cfg.qtype,
        mode: cfg.model === "human" ? "human" : cfg.model, phase: cfg.model === "human" ? "challenge" : "full", ...override };
      await runOne(p, ctl);
    } catch (e) {
      if ((e as Error).name !== "AbortError") setError((e as Error).message);
    } finally { setRunning(false); }
  }, [cfg, running, runOne]);

  const reveal = useCallback(async () => {
    if (running) return;
    setError(null); lastKind.current = "quick";
    const ctl = new AbortController(); abort.current = ctl; runStart.current = performance.now(); setRunning(true);
    try {
      const prev = events;
      let last: Ev | null = null;
      const sofar = [...prev.filter((e) => e.type !== "done")];
      await streamRun({ seed: cfg.seed, knob: cfg.knob, level: cfg.level, qtype: cfg.qtype, mode: "human", phase: "reveal",
        answer: humanAnswer || undefined }, (e) => {
        if (e.type === "start") return;
        sofar.push(e); setEvents([...sofar]);
        if (e.type === "log") setLogBuf((b) => [...b, e].slice(-LOG_CAP));
        if (e.type === "done") last = e;
      }, ctl.signal, liveCode);
      void last;
    } catch (e) {
      if ((e as Error).name !== "AbortError") setError((e as Error).message);
    } finally { setRunning(false); }
  }, [cfg, events, humanAnswer, running, liveCode]);

  const runBenchmark = useCallback(async () => {
    if (running) return;
    setError(null); setRunMode("benchmark");
    const model = cfg.model === "human" ? "replay" : cfg.model;
    const source = model === "replay" ? "recorded" : cfg.source;
    if (model === "gemini" && results) {
      const est = (results.estimated_cost_usd / results.tasks) * cfg.n;
      if (!window.confirm(`Live Gemini benchmark: ${cfg.n} real model calls, estimated about $${est.toFixed(2)} at the recorded per-task cost. Continue?`)) return;
    }
    const ctl = new AbortController(); abort.current = ctl;
    setRunning(true); setLogBuf([]);
    recs.current = []; fullKept.current = 0; setRecCount(0); lastKind.current = "benchmark";
    benchMeta.current = { source, dimension: cfg.bKnob, seed0: cfg.seed0 };
    const t0 = performance.now(); runStart.current = t0; setNow(t0);
    let b: Bench = { ...emptyBench(cfg.n, model), running: true, startedAt: t0 };
    setBench(b);
    try {
      const { tasks } = await api.plan(cfg.n, source, cfg.bKnob === "all" ? "" : cfg.bKnob, cfg.seed0);
      for (let i = 0; i < tasks.length; i++) {
        if (ctl.signal.aborted) break;
        const t: PlanTask = tasks[i];
        b = { ...b, current: { knob: t.knob, level: t.level, seed: t.seed } }; setBench(b);
        pushLogs([{ type: "log", ts: new Date().toISOString().slice(11, 23), stage: "INPUT", level: "INFO", module: "client",
          fn: "benchmark", msg: `Benchmark task ${i + 1}/${tasks.length}: ${t.knob} L${t.level} seed ${t.seed} (${model === "gemini" ? "LIVE" : model === "replay" ? "RECORDED" : "VERIFY-ONLY"})` }]);
        let r: { done: Ev | null; modelFailed: boolean };
        const acc: Ev[] = [];
        try { r = await runOne({ seed: t.seed, knob: t.knob, level: t.level, qtype: t.qtype, mode: model, phase: "full" }, ctl, acc); }
        catch (e) {
          if ((e as Error).name === "AbortError") throw e;
          if (acc.length) { recs.current.push(trimTask(acc)); setRecCount(recs.current.length); }
          b = { ...b, done: b.done + 1, failed: b.failed + 1, elapsedMs: performance.now() - t0 }; setBench(b); continue;
        }
        const s = r.done?.summary;
        const failed = !r.done || r.done.status === "failed";
        const ok = !!s && s.verification_status === "ok" && s.verification_agrees !== false;
        b = { ...b, done: b.done + 1, failed: b.failed + (failed ? 1 : 0), accepted: b.accepted + (ok ? 1 : 0), rejected: b.rejected + (!failed && !ok ? 1 : 0),
          apiErrors: b.apiErrors + (r.modelFailed ? 1 : 0), costUsd: b.costUsd + (s?.live?.cost_usd ?? 0),
          correct: b.correct + (s?.verdict === "correct" ? 1 : 0), wrong: b.wrong + (s?.verdict === "wrong" || s?.verdict === "unparseable" || s?.verdict === "truncated" ? 1 : 0),
          unscored: b.unscored + (ok && !s?.verdict ? 1 : 0), elapsedMs: performance.now() - t0 };
        setBench(b);
        const problem = failed || !ok || r.modelFailed || (!!s?.verdict && s.verdict !== "correct");
        const keep = (recs.current.length < 3 || problem) && fullKept.current < FULL_KEEP;
        fullKept.current += keep ? 1 : 0;
        recs.current.push(keep ? acc : trimTask(acc)); setRecCount(recs.current.length);
        if (r.modelFailed && model === "gemini") break;  // a blocked or failing live provider stops the run instead of burning attempts
      }
    } catch (e) {
      if ((e as Error).name !== "AbortError") setError((e as Error).message);
    } finally { setBench((x) => ({ ...x, running: false, current: null })); setRunning(false); }
  }, [cfg, running, runOne, results]);

  const stop = () => abort.current?.abort();
  const reset = () => { stop(); recs.current = []; setRecCount(0); setPdf({ busy: false, msg: "", error: null }); setEvents([]); setLogBuf([]); setBench(emptyBench(cfg.n)); setHumanAnswer(""); setError(null); setRunMode("quick"); setInsp({ frozen: [], cursor: 0, playing: false, speed: 1 }); };

  // ---- deep inspection: step through a completed trace (playback, not live execution)
  const startInspect = useCallback(() => {
    if (!events.some((e) => e.type === "done")) return;
    setRunMode("inspect");
    setInsp({ frozen: events, cursor: 0, playing: true, speed: 1 });
  }, [events]);
  useEffect(() => {
    if (runMode !== "inspect" || !insp.playing) return;
    if (insp.cursor >= insp.frozen.length) { setInsp((s) => ({ ...s, playing: false })); return; }
    const t = setTimeout(() => setInsp((s) => ({ ...s, cursor: Math.min(s.frozen.length, s.cursor + 1) })), 380 / insp.speed);
    return () => clearTimeout(t);
  }, [runMode, insp.playing, insp.cursor, insp.speed, insp.frozen.length]);
  const jumpStage = (dir: 1 | -1) => setInsp((s) => {
    const starts = s.frozen.map((e, i) => (e.type === "stage" && e.status === "running" ? i + 1 : -1)).filter((i) => i >= 0);
    const next = dir > 0 ? starts.find((i) => i > s.cursor) ?? s.frozen.length : [...starts].reverse().find((i) => i < s.cursor) ?? 0;
    return { ...s, cursor: next, playing: false };
  });

  // ---- PDF report: assembled on the server from the data already collected here (no task is re-run, no model is called)
  const reportKind = lastKind.current;
  const canPdf = !running && !pdf.busy && (reportKind === "benchmark" ? recCount > 0 : events.some((e) => e.type === "artifact" && e.kind === "summary"));
  const pdfPartial = reportKind === "benchmark" && (bench.running || bench.done < bench.n || recCount < bench.n);
  const downloadPdf = useCallback(async () => {
    if (!canPdf) return;
    setPdf({ busy: true, msg: "Starting…", error: null });
    try {
      const bm = lastKind.current === "benchmark";
      const mode = bm ? bench.model : (events.find((e) => e.type === "start")?.mode ?? null);
      const payload = bm
        ? { kind: "benchmark" as const, mode, partial: pdfPartial, tasks: recs.current.map((e) => ({ events: e })),
            benchmark: { n: bench.n, elapsed_ms: bench.elapsedMs, ...benchMeta.current } }
        : { kind: "quick" as const, mode, partial: false, tasks: [{ events }] };
      const name = await downloadReport(payload, (msg) => setPdf((p) => ({ ...p, msg })));
      setPdf({ busy: false, msg: `Saved ${name}`, error: null });
    } catch (e) { setPdf({ busy: false, msg: "", error: (e as Error).message }); }
  }, [canPdf, bench, events, pdfPartial]);

  const shown = runMode === "inspect" ? insp.frozen.slice(0, insp.cursor) : events;
  const view = useMemo(() => derive(shown), [shown]);
  const elapsed = running ? Math.max(0, now - runStart.current) : view.done?.total_ms ?? view.lastT;
  return { caps, health, results, cfg, setCfg, runMode, setRunMode, events, logBuf, setLogBuf, running, error, bench, humanAnswer,
    setHumanAnswer, liveCode, setLiveCode, insp, setInsp, view, elapsed, execute, reveal, runBenchmark, stop, reset, startInspect, jumpStage, shown, pdf, canPdf, pdfPartial, downloadPdf };
}
