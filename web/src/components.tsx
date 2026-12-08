import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import katex from "katex";
import "katex/dist/katex.min.css";
import {
  Activity, CheckCircle2, ChevronDown, ChevronRight, Circle, Copy, Cpu, FileDown, FileText, Hash, Image as ImageIcon,
  Loader2, Maximize2, Minimize2, Pause, Play, ScanLine, Search, Sigma, SlidersHorizontal, Terminal, Trash2, XCircle, MinusCircle,
  ChartNoAxesColumn, Timer,
} from "lucide-react";
import { Ev, STAGES, Stage } from "./api";
import { BarM, View } from "./derive";
import { Bench, RunMode } from "./useWorkbench";

export const fmt = (x: unknown, d = 2) => (typeof x === "number" && isFinite(x) ? (Math.round(x * 10 ** d) / 10 ** d).toString() : String(x ?? "—"));
export const secs = (ms: number | null | undefined) => (ms == null ? "…" : `${(ms / 1000).toFixed(ms < 100 ? 3 : ms < 10000 ? 2 : 1)}s`);

export function Tex({ tex, block = false }: { tex: string; block?: boolean }) {
  const html = useMemo(() => katex.renderToString(tex, { throwOnError: false, displayMode: block, output: "html" }), [tex, block]);
  return <span className="tex" dangerouslySetInnerHTML={{ __html: html }} />;
}

export function Panel({ title, icon, children, right, className = "" }: { title: string; icon: React.ReactNode; children: React.ReactNode; right?: React.ReactNode; className?: string }) {
  return (
    <section className={`panel ${className}`}>
      <header className="panel-h"><span className="panel-t">{icon}{title}</span>{right}</header>
      <div className="panel-b">{children}</div>
    </section>
  );
}

// ---------------------------------------------------------------- pipeline
const ICONS: Record<Stage, JSX.Element> = {
  INPUT: <Terminal size={22} />, SEED: <Hash size={22} />, SPEC: <FileText size={22} />, DIFFICULTY: <SlidersHorizontal size={22} />,
  RENDER: <ImageIcon size={22} />, VERIFY: <ScanLine size={22} />, MODEL: <Cpu size={22} />, SCORE: <Sigma size={22} />, REPORT: <FileText size={22} />,
};
const NAMES: Record<Stage, string> = { INPUT: "Input", SEED: "Seed", SPEC: "Spec", DIFFICULTY: "Difficulty", RENDER: "Render", VERIFY: "Verify", MODEL: "Model", SCORE: "Score", REPORT: "Report" };

function StatusIcon({ s }: { s: string }) {
  if (s === "done") return <CheckCircle2 size={13} className="c-ok" />;
  if (s === "running") return <Loader2 size={13} className="spin c-y" />;
  if (s === "failed") return <XCircle size={13} className="c-bad" />;
  if (s === "skipped") return <MinusCircle size={13} className="c-mute" />;
  return <Circle size={13} className="c-mute" />;
}

export function Pipeline({ view, selected, onSelect }: { view: View; selected: Stage | null; onSelect: (s: Stage) => void }) {
  return (
    <div className="pipeline" role="list">
      {STAGES.map((s, i) => {
        const st = view.stages[s];
        const prev = i > 0 ? view.stages[STAGES[i - 1]] : null;
        const flowing = st.status === "running" || (prev && prev.status === "running");
        return (
          <div className="pipe-cell" key={s} role="listitem">
            <button className={`node ${st.status} ${selected === s ? "sel" : ""}`} onClick={() => onSelect(s)} aria-label={`${NAMES[s]} ${st.status}`}>
              {ICONS[s]}
              <span className="node-n">{s}</span>
              <span className="node-s"><StatusIcon s={st.status} />{st.status === "pending" ? "—" : st.status === "running" ? "…" : secs(st.duration_ms)}</span>
              {st.status === "done" && <CheckCircle2 size={14} className="node-tick" />}
            </button>
            {i < STAGES.length - 1 && <div className={`link ${flowing ? "flow" : st.status === "done" ? "lit" : ""}`}><i /></div>}
          </div>
        );
      })}
    </div>
  );
}

export function ProgressStrip({ view, runMode, bench, running, elapsed }: { view: View; runMode: RunMode; bench: Bench; running: boolean; elapsed: number }) {
  const bm = runMode === "benchmark" && bench.n > 0;
  const pct = bm ? (bench.done / bench.n) * 100 : (view.completed / STAGES.length) * 100;
  const op = bm ? (bench.running && bench.current ? `Benchmark task ${bench.done + 1}/${bench.n}: ${bench.current.knob} L${bench.current.level}${view.current ? ` · ${view.current}` : ""}` : `Benchmark finished: ${bench.done}/${bench.n} tasks`)
    : view.current ? `Executing: ${view.current}` : view.failed ? "Run failed" : view.awaiting ? "Waiting for your answer" : view.done ? "Execution complete" : "Idle: no execution in progress";
  return (
    <div className="progress" aria-live="polite">
      <span className="op">{running && <Loader2 size={14} className="spin c-y" />} {op}</span>
      <div className="bar"><div style={{ width: `${pct}%` }} /></div>
      <span className="pct">{Math.round(pct)}%</span>
      <span className="meta">{bm ? `${bench.done}/${bench.n} tasks` : `${view.completed}/${STAGES.length} stages`} · {secs(elapsed)}</span>
    </div>
  );
}

// ---------------------------------------------------------------- chart verification
const CHECKS: [string, (v: View) => boolean][] = [
  ["Render chart image", (v) => !!v.chart],
  ["Detect axis spine & baseline", (v) => !!v.axis],
  ["Find tick marks & cross-check", (v) => v.logs.some((l) => l.msg?.startsWith("Pixel-only axis"))],
  ["Calibrate value axis", (v) => v.logs.some((l) => l.msg?.startsWith("Axis calibration"))],
  ["Detect bars", (v) => v.bars.length > 0],
  ["Measure pixel heights", (v) => !!v.verification],
  ["Recover numerical values", (v) => !!v.verification],
  ["Apply ambiguity threshold", (v) => v.logs.some((l) => l.msg?.startsWith("Ambiguity gate"))],
  ["Verify against ground truth", (v) => v.logs.some((l) => l.msg?.startsWith("Compared verifier"))],
];

export function ChartPanel({ view }: { view: View }) {
  const c = view.chart;
  const W = c?.width ?? 800, H = c?.height ?? 600;
  const scanning = view.stages.VERIFY.status === "running";
  const showOverlay = !!view.axis;
  const firstOpen = CHECKS.findIndex(([, f]) => !f(view));
  return (
    <Panel title="Chart Verification (Pixel-level Analysis)" icon={<ChartNoAxesColumn size={16} />} className="chartpanel">
      <div className="chart-grid">
        <figure>
          <figcaption>Original chart (Python engine)</figcaption>
          {c ? <img src={c.image} alt={`Generated chart. ${c.question}`} className="chartimg" /> : <div className="ph">No chart yet. Press Run to generate one.</div>}
        </figure>
        <figure>
          <figcaption>Pixel verification overlay</figcaption>
          {c && showOverlay ? (
            <div className="ovwrap">
              <img src={c.image} alt="Chart with verifier measurements" className="chartimg" />
              <svg viewBox={`0 0 ${W} ${H}`} className="ov">
                {view.axis.baseline_rows && <line className="ov-base" x1={view.axis.spine_column} x2={W - 40} y1={(view.axis.baseline_rows[0] + view.axis.baseline_rows[1]) / 2 + 0.5} y2={(view.axis.baseline_rows[0] + view.axis.baseline_rows[1]) / 2 + 0.5} />}
                {view.axis.spine_column != null && <line className="ov-spine" x1={view.axis.spine_column} x2={view.axis.spine_column} y1={0} y2={H} />}
                {view.axis.ticks.map((t: any, i: number) => t.detected_y != null && (
                  <g key={i}><line className="ov-tick" x1={view.axis.spine_column - 14} x2={view.axis.spine_column} y1={t.detected_y} y2={t.detected_y} /></g>
                ))}
                {view.bars.map((b: BarM) => b.top != null && b.bottom != null && (
                  <g key={b.index} className="ov-bar" style={{ animationDelay: "0ms" }}>
                    <line className="ov-topline" x1={view.axis.spine_column} x2={b.x1} y1={b.top} y2={b.top} />
                    <rect x={b.x0} y={b.top} width={b.x1 - b.x0} height={b.bottom + 1 - b.top} />
                    <text x={(b.x0 + b.x1) / 2} y={Math.max(18, b.top - 6)} textAnchor="middle">h={b.height_px}px</text>
                  </g>
                ))}
                {scanning && <rect className="scan" x="0" y="0" width={W} height="6" />}
              </svg>
            </div>
          ) : (
            <div className="ph">{view.hiddenTruth ? "Verification runs on reveal. Measurements stay hidden in human mode until then." : "Verifier measurements appear here as the VERIFY stage executes."}</div>
          )}
        </figure>
        <ol className="checks" aria-label="Verification steps">
          <li className="ck-title">Verification Steps</li>
          {CHECKS.map(([name, f], i) => {
            const done = f(view);
            const run = !done && i === firstOpen && scanning;
            return <li key={name} className={done ? "done" : run ? "run" : ""}>{done ? <CheckCircle2 size={14} /> : run ? <Loader2 size={14} className="spin" /> : <Circle size={14} />}{name}</li>;
          })}
        </ol>
      </div>
      {c && <div className="qline"><span className="c-mute">QUESTION</span> {c.question}</div>}
    </Panel>
  );
}

// ---------------------------------------------------------------- execution log
const LEVEL_C: Record<string, string> = { INFO: "c-y", WARN: "c-warn", ERROR: "c-bad" };

function lineText(e: Ev) {
  const d = e.duration_ms != null ? ` (${fmt(e.duration_ms)}ms)` : "";
  return `[${e.ts}] [${e.level}] [${e.stage}] ${e.module}.${e.fn}: ${e.msg}${d}`;
}
function brief(d: unknown): string {
  if (d == null || typeof d !== "object") return "";
  return Object.entries(d as Record<string, unknown>).slice(0, 4).map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v).slice(0, 48) : String(v)}`).join("  ");
}

export function LogPanel({ logs, live }: { logs: Ev[]; live: boolean; events?: Ev[] }) {
  const [paused, setPaused] = useState(false);
  const [frozen, setFrozen] = useState<Ev[]>([]);
  const [q, setQ] = useState("");
  const [lvl, setLvl] = useState("ALL");
  const [stg, setStg] = useState("ALL");
  const [auto, setAuto] = useState(true);
  const [full, setFull] = useState(false);
  const [open, setOpen] = useState<Set<number>>(new Set());
  const [cleared, setCleared] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const source = (paused ? frozen : logs).slice(cleared);
  const rows = source.filter((e) => (lvl === "ALL" || e.level === lvl) && (stg === "ALL" || e.stage === stg) && (!q || lineText(e).toLowerCase().includes(q.toLowerCase())));
  useEffect(() => { if (auto && !paused && box.current) box.current.scrollTop = box.current.scrollHeight; }, [rows.length, auto, paused]);
  useEffect(() => { if (logs.length === 0) setCleared(0); }, [logs.length]);
  const togglePause = () => { if (!paused) setFrozen(logs); setPaused(!paused); };
  const hidden = paused ? logs.length - frozen.length : 0;
  return (
    <Panel title="Execution Log (Live)" icon={<Terminal size={16} />} className={`logpanel ${full ? "full" : ""}`}
      right={<div className="tools">
        <button onClick={togglePause} title={paused ? "Resume display" : "Pause display (backend keeps running)"}>{paused ? <Play size={13} /> : <Pause size={13} />}{paused ? "Resume" : "Pause"}</button>
        <button onClick={() => setCleared(logs.length)} title="Clear"><Trash2 size={13} />Clear</button>
        <button onClick={() => navigator.clipboard?.writeText(rows.map(lineText).join("\n"))} title="Copy"><Copy size={13} /></button>
        <button onClick={() => setFull(!full)} title="Fullscreen">{full ? <Minimize2 size={13} /> : <Maximize2 size={13} />}</button>
      </div>}>
      <div className="logbar">
        <label className="search"><Search size={12} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="search" aria-label="Search log" /></label>
        <select value={lvl} onChange={(e) => setLvl(e.target.value)} aria-label="Level filter"><option>ALL</option><option>INFO</option><option>WARN</option><option>ERROR</option></select>
        <select value={stg} onChange={(e) => setStg(e.target.value)} aria-label="Stage filter"><option>ALL</option>{STAGES.map((s) => <option key={s}>{s}</option>)}</select>
        <label className="chk"><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} />auto-scroll</label>
        {paused && <span className="c-warn small">display paused{hidden > 0 ? `, ${hidden} new` : ""}; backend not paused</span>}
      </div>
      <div className="log" ref={box} role="log">
        {rows.length === 0 && <div className="c-mute">{logs.length === 0 ? "Waiting for execution events…" : "No lines match the filter."}</div>}
        {rows.map((e, i) => {
          const k = (e.seq ?? 0) * 1000 + i;
          const isOpen = open.has(k);
          return (
            <div key={k} className={`ln ${e.level === "ERROR" ? "err" : ""}`} onClick={() => setOpen((s) => { const n = new Set(s); n.has(k) ? n.delete(k) : n.add(k); return n; })}>
              <span className="c-mute">[{e.ts}]</span> <span className={LEVEL_C[e.level ?? "INFO"]}>[{e.level}]</span> <span className="c-stage">[{e.stage}]</span> {e.msg}
              {e.duration_ms != null && <span className="c-mute"> ({fmt(e.duration_ms)}ms)</span>}
              <span className="c-mute small"> {e.module}.{e.fn}</span>
              {!isOpen && e.data != null && <span className="c-mute small brief"> {brief(e.data)}</span>}
              {isOpen && <pre>{JSON.stringify(e.data ?? {}, null, 1)}</pre>}
            </div>
          );
        })}
        {live && <div className="cursor">&gt; <i /></div>}
      </div>
    </Panel>
  );
}

// ---------------------------------------------------------------- mathematics
export function MathPanel({ view, sel, bench, runMode, results }: { view: View; sel: number | null; bench: Bench; runMode: RunMode; results: any }) {
  const v = view.verification;
  if (!v) {
    return (
      <Panel title="Mathematical Computation (Verification)" icon={<Sigma size={16} />} className="mathpanel">
        <p className="c-mute small">{view.hiddenTruth ? "Hidden in human mode until you reveal the answer." : "Runtime equations and substitutions appear once the VERIFY stage has produced measurements."}</p>
        <div className="mrow"><Tex tex={"k=\\frac{v_1-v_0}{y_0-y_1}\\qquad \\hat v_i=v_0+(y_0-\\mathrm{top}_i)\\,k"} block /></div>
      </Panel>
    );
  }
  const cal = v.calibration;
  const bars: BarM[] = v.bars;
  const q = v.question ?? {};
  let pick = sel != null ? bars[sel] : undefined;
  if (!pick) {
    pick = v.qtype === "read_value" ? bars.find((b) => b.label === q.label) : v.qtype === "argmax" ? [...bars].sort((a, b) => (b.height_px ?? 0) - (a.height_px ?? 0))[0] : bars.find((b) => b.label === q.a);
  }
  pick = pick ?? bars[0];
  const lab = (s: string) => `\\mathrm{${String(s).replace(/[^A-Za-z0-9]/g, "")}}`;
  const blocks: { t: string; tex: string[]; note?: string }[] = [];
  blocks.push({ t: "1 · Axis calibration (two extreme ticks)", tex: [
    "k=\\dfrac{v_1-v_0}{y_0-y_1}",
    `k=\\dfrac{${fmt(cal.v1)}-${fmt(cal.v0)}}{${fmt(cal.y0)}-${fmt(cal.y1)}}=${fmt(cal.scale, 5)}\\ \\text{units/px}`] });
  if (pick && pick.top != null) {
    blocks.push({ t: `2 · Bar height and value recovery (${pick.label})`, tex: [
      "h_i=(\\mathrm{bottom}_i+1)-\\mathrm{top}_i\\qquad \\hat v_i=v_0+(y_0-\\mathrm{top}_i)\\,k",
      `h_{${lab(pick.label)}}=(${pick.bottom}+1)-${pick.top}=${pick.height_px}\\ \\text{px}`,
      `\\hat v_{${lab(pick.label)}}=${fmt(cal.v0)}+(${fmt(cal.y0)}-${pick.top})\\times${fmt(cal.scale, 5)}=${fmt(pick.recovered)}`] });
  }
  if (v.qtype === "argmax" || v.qtype === "compare_two") {
    blocks.push({ t: "3 · Ambiguity threshold", tex: [
      "\\left|h_a-h_b\\right|\\ \\ge\\ \\tau=0.0075\\,H",
      `\\tau=${fmt(v.margin_fraction ?? 0.0075, 4)}\\times${v.chart_height_px}=${fmt(v.gate_px)}\\ \\text{px},\\quad \\text{gap}=${fmt(v.margin_px)}\\ \\text{px}\\ ${v.margin_px != null && v.margin_px >= v.gate_px ? "\\ge" : "<"}\\ \\tau`] });
    blocks.push({ t: "4 · Answer comparison", tex: [
      v.qtype === "argmax" ? "\\text{answer}=\\arg\\max_i h_i" : "\\text{answer}=\\arg\\max_{i\\in\\{a,b\\}} h_i",
      `\\text{pixel answer}=\\mathrm{${v.pixel_answer}},\\quad \\text{ground truth}=\\mathrm{${v.truth}}\\ \\Rightarrow\\ ${v.agrees ? "\\text{agree}" : "\\text{disagree}"}`] });
  } else if (v.qtype === "read_value") {
    blocks.push({ t: "3 · Numerical tolerance", tex: [
      "\\mathrm{tol}=\\max\\!\\left(0.02\\,|v|,\\ 0.005\\,(v_{max}-v_{min})\\right)",
      `\\mathrm{tol}=\\max(0.02\\times${fmt(v.truth)},\\ 0.005\\times${fmt(v.axis_span)})=${fmt(v.tolerance, 3)}`] });
    blocks.push({ t: "4 · Answer comparison", tex: [
      "\\left|\\hat v-v\\right|\\le \\mathrm{tol}",
      `\\left|${fmt(v.pixel_answer)}-${fmt(v.truth)}\\right|=${fmt(Math.abs(Number(v.pixel_answer) - Number(v.truth)), 3)}\\ ${v.agrees ? "\\le" : ">"}\\ ${fmt(v.tolerance, 3)}`] });
  } else if (v.qtype === "ratio") {
    blocks.push({ t: "3 · Ratio from recovered data values", tex: [
      "\\hat r=\\dfrac{\\hat v_a}{\\hat v_b}\\qquad \\mathrm{tol}=\\max(0.05\\,|r|,\\ 0.05)",
      `\\hat r=${fmt(v.pixel_answer, 4)},\\ r=${fmt(v.truth, 4)},\\ \\mathrm{tol}=${fmt(v.tolerance, 4)}`] });
    blocks.push({ t: "4 · Answer comparison", tex: [
      "\\left|\\hat r-r\\right|\\le \\mathrm{tol}",
      `\\left|${fmt(v.pixel_answer, 4)}-${fmt(v.truth, 4)}\\right|=${fmt(Math.abs(Number(v.pixel_answer) - Number(v.truth)), 4)}\\ ${v.agrees ? "\\le" : ">"}\\ ${fmt(v.tolerance, 4)}`] });
  }
  if (runMode === "benchmark" && bench.done > 0) {
    const sc = bench.correct + bench.wrong;
    blocks.push({ t: "5 · Benchmark accuracy (this run)", tex: [
      "\\mathrm{acc}=\\dfrac{\\#\\text{correct}}{\\#\\text{scored}}",
      `\\mathrm{acc}=\\dfrac{${bench.correct}}{${sc}}=${sc ? fmt((bench.correct / sc) * 100, 1) : "—"}\\%`] });
  }
  const sig = results?.cells?.filter((c: any) => c.b != null && c.c != null).sort((a: any, b: any) => (a.p ?? 1) - (b.p ?? 1))[0];
  if (runMode === "benchmark" && sig) {
    const n = sig.b + sig.c;
    blocks.push({ t: `6 · McNemar + Holm (recorded run: ${sig.knob} L${sig.level})`, tex: [
      "p=\\min\\!\\left(1,\\ 2\\sum_{k=0}^{\\min(b,c)}\\binom{n}{k}2^{-n}\\right),\\ n=b+c\\qquad p^{\\mathrm{Holm}}_{(i)}=\\max_{j\\le i}\\min\\!\\left(1,(m-j+1)p_{(j)}\\right)",
      `b=${sig.b},\\ c=${sig.c},\\ n=${n}\\ \\Rightarrow\\ p=${fmt(sig.p, 4)},\\ p^{\\mathrm{Holm}}=${fmt(sig.p_holm, 4)}`] });
  }
  return (
    <Panel title="Mathematical Computation (Verification)" icon={<Sigma size={16} />} className="mathpanel">
      {blocks.map((b) => (
        <div className="mblock" key={b.t}>
          <div className="mt">{b.t}</div>
          {b.tex.map((t, i) => <div className={i === 0 ? "mrow general" : "mrow"} key={i}><Tex tex={t} /></div>)}
        </div>
      ))}
      <div className={`pass ${v.status === "ok" && v.agrees ? "ok" : "bad"}`}>
        {v.status === "ok" && v.agrees ? <CheckCircle2 size={14} /> : <XCircle size={14} />}
        {v.status === "ok" ? (v.agrees ? "Verification passed" : "Verification disagrees with ground truth") : `Rejected: ${v.status} (${v.reason})`}
      </div>
    </Panel>
  );
}

// ---------------------------------------------------------------- recovered results
export function ResultsTable({ view, sel, onSel }: { view: View; sel: number | null; onSel: (i: number | null) => void }) {
  const v = view.verification;
  const k = v ? Math.abs(v.calibration.scale) : 0;
  return (
    <Panel title="Recovered Results" icon={<ChartNoAxesColumn size={16} />} className="respanel">
      {!v ? <p className="c-mute small">{view.hiddenTruth ? "Ground truth and recovered values are hidden until you reveal the answer." : "Waiting for verification."}</p> : (
        <>
          <table className="rt">
            <thead><tr><th>Category</th><th>Ground truth v<sub>i</sub></th><th>Recovered v̂<sub>i</sub></th><th>Error</th><th>Status</th></tr></thead>
            <tbody>
              {v.bars.map((b: BarM & { error?: number }, i: number) => {
                const err = b.recovered == null ? null : b.recovered - b.true_value;
                const ok = err != null && Math.abs(err) <= k + 1e-9;
                const isOpen = sel === i;
                return (
                  <Fragment key={b.label}>
                    <tr className={`${isOpen ? "open" : ""} ${ok ? "" : "disc"}`} onClick={() => onSel(isOpen ? null : i)}>
                      <td>{isOpen ? <ChevronDown size={12} /> : <ChevronRight size={12} />}{b.label}</td>
                      <td className="num">{fmt(b.true_value, 1)}</td><td className="num">{fmt(b.recovered)}</td>
                      <td className="num">{err == null ? "—" : fmt(err, 2)}</td>
                      <td>{ok ? <CheckCircle2 size={14} className="c-ok" /> : <XCircle size={14} className="c-bad" />}</td>
                    </tr>
                    {isOpen && <tr className="detail"><td colSpan={5}>
                      bbox x:[{fmt(b.x0, 1)}, {fmt(b.x1, 1)}] · top row {b.top} · bottom row {b.bottom} · height {b.height_px}px<br />
                      v̂ = {fmt(v.calibration.v0)} + ({fmt(v.calibration.y0)} − {b.top}) × {fmt(v.calibration.scale, 5)} = {fmt(b.recovered)}
                    </td></tr>}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
          <p className="c-mute small">Status ✓: recovered value within 1 pixel of resolution ({fmt(k, 3)} units). This is <b>task verification</b>, not AI model accuracy.</p>
        </>
      )}
    </Panel>
  );
}

// ---------------------------------------------------------------- status, timeline, summary
function ModeBadge({ mode }: { mode: string | null | undefined }) {
  const m = mode ?? "";
  const label = m === "replay" || m === "replayed" ? "RECORDED" : m === "human" ? "HUMAN" : m === "gemini" || m === "live" ? "LIVE" : m === "none" ? "VERIFY-ONLY" : "—";
  return <span className={`mode ${label.toLowerCase()}`}>{label}</span>;
}

export function StatusPanel({ view, elapsed, running }: { view: View; elapsed: number; running: boolean }) {
  const s = view.summary;
  const ver = view.verification;
  return (
    <Panel title="Current Status" icon={<Activity size={16} />} className="statuspanel">
      <dl className="kv">
        <dt>Stage</dt><dd className="c-y">{view.current ?? (view.awaiting ? "AWAITING ANSWER" : view.done ? "DONE" : "IDLE")}</dd>
        <dt>Elapsed</dt><dd>{secs(elapsed)}</dd>
        <dt>Bars detected</dt><dd>{view.hiddenTruth ? "hidden" : ver ? ver.bars.filter((b: BarM) => b.height_px != null).length : "—"}</dd>
        <dt>Verification</dt><dd>{ver ? (ver.status === "ok" && ver.agrees ? <span className="tag ok">PASS</span> : <span className="tag bad">{ver.status.toUpperCase()}</span>) : "—"}</dd>
        <dt>Eval mode</dt><dd><ModeBadge mode={view.mode} /></dd>
        <dt>Model response</dt><dd>{s?.reply ? "received" : view.stages.MODEL.status === "skipped" ? "none (skipped)" : view.stages.MODEL.status === "pending" ? "—" : "pending"}</dd>
        <dt>Verdict</dt><dd>{s?.verdict ? <span className={`tag ${s.verdict === "correct" ? "ok" : "bad"}`}>{s.verdict.toUpperCase()}</span> : "—"}</dd>
        {s?.live && (<><dt>API latency</dt><dd>{s.live.latency_ms != null ? secs(s.live.latency_ms) : "—"}</dd>
          <dt>Tokens in/out</dt><dd>{s.live.input_tokens}/{s.live.output_tokens}</dd>
          <dt>Est. cost</dt><dd>{s.live.cost_usd != null ? `$${s.live.cost_usd.toFixed(5)}` : "—"}</dd></>)}
        <dt>Task ID</dt><dd className="mono">{view.chart?.task_id ?? "—"}</dd>
        <dt>Repro hash</dt><dd className="mono">{s ? `${s.spec_hash.slice(0, 8)}·${s.png_sha256.slice(0, 8)}` : "—"}</dd>
      </dl>
      {running && <div className="c-mute small">Executing on the server…</div>}
    </Panel>
  );
}

export function Timeline({ view, selected, onSelect, elapsed }: { view: View; selected: Stage | null; onSelect: (s: Stage) => void; elapsed: number }) {
  return (
    <Panel title="Execution Timeline" icon={<Timer size={16} />} className="timeline" right={<span className="c-y small">Total Elapsed: {secs(elapsed)}{view.current ? " (running)" : ""}</span>}>
      <div className="tl">
        {STAGES.map((s) => {
          const st = view.stages[s];
          return (
            <button key={s} className={`tl-c ${st.status} ${selected === s ? "sel" : ""}`} onClick={() => onSelect(s)}>
              <span className="tl-n">{NAMES[s]}</span>
              <span className="tl-d">{st.status === "pending" ? "—" : secs(st.duration_ms)}</span>
              <span className="tl-dot" />
              <span className="tl-t c-mute">{st.start_ms != null ? `${fmt(st.start_ms, 0)}→${st.end_ms != null ? fmt(st.end_ms, 0) : "…"}ms` : ""}</span>
            </button>
          );
        })}
      </div>
    </Panel>
  );
}

export function SummaryPanel({ view, bench, runMode, pdf, canPdf, partial, onPdf }: { view: View; events?: Ev[]; bench: Bench; runMode: RunMode; pdf: { busy: boolean; msg: string; error: string | null }; canPdf: boolean; partial: boolean; onPdf: () => void }) {
  const s = view.summary;
  return (
    <Panel title="Summary" icon={<FileText size={16} />} className="summary" right={<span className="c-y small">{view.current ? "(Running)" : view.awaiting ? "(Awaiting answer)" : view.done ? "(Complete)" : ""}</span>}>
      {runMode === "benchmark" && bench.n > 0 && (
        <div className="benchbox">
          <b>Benchmark</b> {bench.done}/{bench.n} tasks · accepted {bench.accepted} · rejected {bench.rejected} · failed {bench.failed} · API errors {bench.apiErrors}
          <br />evaluated {bench.correct + bench.wrong}: correct {bench.correct} · incorrect {bench.wrong}{bench.unscored > 0 && <> · not evaluated {bench.unscored}</>}
          · accuracy of evaluated <b className="c-y">{bench.correct + bench.wrong ? `${fmt((bench.correct / (bench.correct + bench.wrong)) * 100, 1)}% (${bench.correct}/${bench.correct + bench.wrong})` : "—"}</b>
          <span className="c-mute"> · {bench.model === "gemini" ? "LIVE Gemini" : bench.model === "replay" ? "RECORDED Gemini" : "VERIFY-ONLY"}{bench.costUsd > 0 ? ` · est. $${bench.costUsd.toFixed(4)}` : ""} · {secs(bench.elapsedMs)}</span>
        </div>
      )}
      {view.chart && <div className="sl"><span className="c-mute">Task:</span> {s?.knob ?? ""} {s ? `L${s.level} (${s.level_label})` : view.chart.level_label} <span className="c-mute"> | Type:</span> {view.chart.qtype}</div>}
      {view.chart && <div className="sl"><span className="c-mute">Question:</span> {view.chart.question}</div>}
      <div className="sl"><span className="c-mute">Answer ({s?.model?.mode ?? "—"}):</span> {s?.parsed ?? (s?.reply ? "unparseable" : "—")}
        <span className="c-mute"> | Ground truth:</span> {s ? String(s.ground_truth) : view.hiddenTruth ? "hidden" : "—"}
        <span className="c-mute"> | Pixel answer:</span> {s ? String(s.pixel_answer) : "—"}
        {s?.verdict && <span className={`tag ${s.verdict === "correct" ? "ok" : "bad"}`}> {s.verdict.toUpperCase()}</span>}</div>
      {s?.reply && <details className="sl"><summary>Raw model response ({s.model?.mode})</summary><pre className="rawreply">{s.reply}</pre></details>}
      <div className="row"><button className="btn" disabled={!canPdf} onClick={onPdf} title={partial ? "The benchmark did not finish: the PDF will be labelled PARTIAL" : "PDF report built from the data collected in this session"}>
        {pdf.busy ? <Loader2 size={13} className="spin" /> : <FileDown size={13} />} {pdf.busy ? "Generating PDF…" : partial ? "Download PDF Report (partial)" : "Download PDF Report"}</button></div>
      {pdf.busy && <div className="c-mute small" aria-live="polite">{pdf.msg}</div>}
      {!pdf.busy && pdf.msg && <div className="c-mute small">{pdf.msg}</div>}
      {pdf.error && <div className="c-bad small" role="alert">Report failed: {pdf.error}</div>}
    </Panel>
  );
}
export { ModeBadge };
