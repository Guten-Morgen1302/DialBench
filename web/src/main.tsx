import { Fragment, StrictMode, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/jetbrains-mono/400.css";
import "@fontsource/jetbrains-mono/500.css";
import "@fontsource/jetbrains-mono/700.css";
import "@fontsource/inter/400.css";
import "@fontsource/inter/600.css";
import "./styles.css";
import {
  BookOpen, ChartNoAxesColumn, GitBranch, Info, Layers, Pause, Play, Repeat, RotateCcw, SkipBack, SkipForward, Square, X, Zap, Eye, Workflow, Shuffle,
} from "lucide-react";
import { Stage } from "./api";
import { ChartPanel, LogPanel, MathPanel, ModeBadge, Pipeline, ProgressStrip, ResultsTable, StatusPanel, SummaryPanel, Timeline, fmt } from "./components";
import { useWorkbench, randSeed } from "./useWorkbench";

const REPO = "https://github.com/Guten-Morgen1302/DialBench";

function Background() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const cv = ref.current!, ctx = cv.getContext("2d")!;
    let w = 0, h = 0, raf = 0;
    const P = Array.from({ length: 38 }, () => ({ x: Math.random(), y: Math.random(), v: 0.02 + Math.random() * 0.05, r: 0.6 + Math.random() * 1.4 }));
    const size = () => { w = cv.width = innerWidth; h = cv.height = innerHeight; };
    size(); addEventListener("resize", size);
    const tick = () => {
      ctx.clearRect(0, 0, w, h);
      for (const p of P) {
        p.x += p.v / 60; if (p.x > 1) { p.x = 0; p.y = Math.random(); }
        ctx.fillStyle = "rgba(255,214,0,0.45)";
        ctx.beginPath(); ctx.arc(p.x * w, Math.round(p.y * h / 40) * 40, p.r, 0, 6.3); ctx.fill();
      }
      raf = requestAnimationFrame(tick);
    };
    tick();
    return () => { cancelAnimationFrame(raf); removeEventListener("resize", size); };
  }, []);
  return <><div className="bg-grid" /><canvas ref={ref} className="bg-canvas" aria-hidden /></>;
}

function Logo() {
  return (
    <svg width="34" height="34" viewBox="0 0 34 34" aria-hidden>
      <rect x="2" y="20" width="7" height="12" fill="#FFD600" /><rect x="13" y="10" width="7" height="22" fill="#FFD600" />
      <rect x="24" y="2" width="7" height="30" fill="#FFE500" />
    </svg>
  );
}

type Drawer = null | "run" | "benchmark" | "docs" | "about";

function Drawers({ wb, drawer, close }: { wb: ReturnType<typeof useWorkbench>; drawer: Drawer; close: () => void }) {
  const { caps, cfg, setCfg, runMode, results } = wb;
  if (!drawer) return null;
  const dim = caps?.difficulty_dimensions.find((d) => d.id === cfg.knob);
  const qtypes = dim?.question_types ?? ["auto"];
  const live = caps?.models.find((m) => m.id === "gemini")?.available;
  const tab = runMode === "benchmark" ? "benchmark" : "quick";
  return (
    <aside className="drawer" role="dialog" aria-label={drawer}>
      <header><b>{drawer === "run" ? "Run configuration" : drawer === "benchmark" ? "Recorded benchmark results" : drawer === "docs" ? "Documentation" : "About DialBench"}</b>
        <button className="icon" onClick={close} aria-label="Close"><X size={16} /></button></header>
      <div className="drawer-b">
        {drawer === "run" && (
          <>
            <div className="seg" role="tablist">
              <button className={tab === "quick" ? "on" : ""} onClick={() => wb.setRunMode("quick")}><Zap size={13} />Quick Run</button>
              <button className={tab === "benchmark" ? "on" : ""} onClick={() => wb.setRunMode("benchmark")}><Layers size={13} />Full Benchmark</button>
              <button onClick={() => { wb.startInspect(); close(); }} disabled={!wb.events.some((e) => e.type === "done")}><Eye size={13} />Deep Inspection</button>
            </div>
            {tab === "quick" && (
              <>
                <label htmlFor="seed">Seed</label>
                <div className="row"><input id="seed" type="number" min={0} max={9999999} value={cfg.seed} onChange={(e) => setCfg({ ...cfg, seed: Math.max(0, Math.min(9999999, Number(e.target.value) || 0)) })} />
                  <button className="btn" onClick={() => setCfg({ ...cfg, seed: randSeed() })}><Shuffle size={13} />Randomize</button></div>
                <label htmlFor="knob">Difficulty dimension</label>
                <select id="knob" value={cfg.knob} onChange={(e) => setCfg({ ...cfg, knob: e.target.value, level: 0, qtype: "auto" })}>
                  {caps?.difficulty_dimensions.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>
                <label htmlFor="level">Difficulty level</label>
                <select id="level" value={cfg.level} onChange={(e) => setCfg({ ...cfg, level: Number(e.target.value) })}>
                  {dim?.levels.map((l) => <option key={l.level} value={l.level}>L{l.level} · {l.label}</option>)}</select>
                <label htmlFor="qt">Question type</label>
                <select id="qt" value={cfg.qtype} onChange={(e) => setCfg({ ...cfg, qtype: e.target.value })}>{qtypes.map((q) => <option key={q}>{q}</option>)}</select>
              </>
            )}
            {tab === "benchmark" && (
              <>
                <label htmlFor="n">Number of tasks</label>
                <select id="n" value={cfg.n} onChange={(e) => setCfg({ ...cfg, n: Number(e.target.value) })}>{[10, 25, 50, 100].map((n) => <option key={n}>{n}</option>)}</select>
                <label htmlFor="bk">Difficulty dimensions</label>
                <select id="bk" value={cfg.bKnob} onChange={(e) => setCfg({ ...cfg, bKnob: e.target.value })}>
                  <option value="all">All six dimensions, every level</option>
                  {caps?.difficulty_dimensions.map((d) => <option key={d.id} value={d.id}>{d.name} only</option>)}</select>
                {cfg.model !== "replay" && (
                  <>
                    <label htmlFor="src">Tasks</label>
                    <select id="src" value={cfg.source} onChange={(e) => setCfg({ ...cfg, source: e.target.value })}>
                      <option value="fresh">Fresh tasks generated now (seeds from the field below)</option>
                      <option value="recorded">Tasks from the recorded benchmark</option>
                    </select>
                    {cfg.source === "fresh" && (<><label htmlFor="s0">First seed</label>
                      <input id="s0" type="number" min={0} max={9000000} value={cfg.seed0} onChange={(e) => setCfg({ ...cfg, seed0: Math.max(0, Math.min(9000000, Number(e.target.value) || 0)) })} /></>)}
                  </>
                )}
                <p className="c-mute small">Each task is its own bounded request, so every one fits the serverless time limit. Rejected tasks, failed tasks and API errors are counted separately; accuracy uses only evaluated tasks.</p>
              </>
            )}
            <label htmlFor="model">Evaluation mode</label>
            <select id="model" value={cfg.model} onChange={(e) => setCfg({ ...cfg, model: e.target.value })}>
              {tab === "quick" && <option value="human">Human: you answer</option>}
              <option value="gemini" disabled={!live}>Live Gemini{live ? "" : ": blocked (not configured)"}</option>
              <option value="replay">Recorded (historical Gemini responses, not live)</option>
              <option value="none">Verify only (no model)</option>
            </select>
            {cfg.model === "gemini" && caps?.models.find((m) => m.id === "gemini")?.requires_access_code && (
              <>
                <label htmlFor="lc">Live access code</label>
                <input id="lc" type="password" autoComplete="off" value={wb.liveCode} onChange={(e) => wb.setLiveCode(e.target.value)} placeholder="value of DIALBENCH_LIVE_CODE (kept in memory only)" />
              </>
            )}
            {!live && (
              <p className="c-warn small">Live Gemini is blocked. To enable it the owner must set these server-side Vercel variables: {(caps?.models.find((m) => m.id === "gemini")?.missing ?? []).join(", ") || "n/a"}. No global spending cap can be enforced on Vercel without storage, so keep a budget cap on the Google API key.</p>
            )}
            <div className="row gap">
              <button className="btn primary" disabled={wb.running || (cfg.model === "gemini" && !live)} onClick={() => { close(); tab === "quick" ? wb.execute() : wb.runBenchmark(); }}>
                <Play size={14} />Execute Pipeline</button>
              <button className="btn" onClick={() => { wb.reset(); }}><RotateCcw size={13} />Reset</button>
            </div>
            <p className="c-mute small">Quick Run executes one task live. Full Benchmark runs 10 to 100 recorded tasks. Deep Inspection steps through a completed trace.</p>
          </>
        )}
        {drawer === "benchmark" && (
          !results ? <p className="c-mute">Loading recorded results…</p> : (
            <>
              <p>{results.headline}</p>
              <p className="small c-mute">{results.tasks} tasks, {results.model}, temperature 0. {results.method} Estimated cost ${results.estimated_cost_usd.toFixed(2)} ({results.cost_note})</p>
              <table className="rt"><thead><tr><th>Dimension · level</th><th>Acc.</th><th>b/c</th><th>Holm p</th><th>Result</th></tr></thead>
                <tbody>{results.cells.map((c) => (
                  <tr key={c.knob + c.level}><td>{c.knob} L{c.level} <span className="c-mute small">{c.level_label}</span></td><td className="num">{c.correct}/{c.n}</td>
                    <td className="num">{c.b == null ? "—" : `${c.b}/${c.c}`}</td><td className="num">{c.p_holm == null ? "—" : c.p_holm.toFixed(4)}</td>
                    <td className={c.status === "significant drop" ? "c-bad" : "c-mute"}>{c.status}</td></tr>))}</tbody></table>
              <h4>Wrong answers ({results.failures.length})</h4>
              {results.failures.map((f, i) => <details key={i}><summary>{f.knob} · {f.level_label} · seed {f.seed} · truth {String(f.truth)}</summary><pre>{f.reply}</pre></details>)}
              <button className="btn" onClick={() => { wb.setCfg({ ...cfg, n: 25, model: "replay" }); wb.setRunMode("benchmark"); }}>Configure a 25-task replay</button>
            </>
          )
        )}
        {drawer === "docs" && (
          <div className="doc">
            <h4>What you are looking at</h4>
            <p>Each execution generates a chart from a seed, fixes the ground truth before any pixel exists, renders it, then re-derives the answer from the pixels with an independent verifier (<b>metadata-assisted independent pixel verification</b>).</p>
            <h4>Evaluation modes</h4>
            <p><b>HUMAN</b> you answer; ground truth stays hidden until you reveal. <b>LIVE</b> a real Gemini call for each verified task, made with the project's server-side key (nothing to enter; limited to a fixed number of calls per hour). <b>RECORDED</b> historical Gemini responses from the stored 750-task benchmark; this is playback, never a substitute for live inference. <b>VERIFY-ONLY</b> runs the real engine and verifier without any model.</p>
            <h4>Streaming</h4>
            <p>Events come from <code>POST /api/execute/stream</code> (NDJSON) as the engine runs. Deep Inspection replays a completed trace at a readable pace; it is playback, not live execution.</p>
            <p><b>PDF report</b> The Summary panel's Download PDF Report button builds a research-style PDF from the data already collected in this session (charts, pixel overlays, equations, model response, analytics, execution trace). Nothing is re-run and no model is called. An interrupted benchmark exports a PDF labelled PARTIAL.</p>
            <h4>Run it yourself</h4>
            <pre>docker run --rm --network none ghcr.io/guten-morgen1302/dialbench:latest</pre>
            <p><a href={REPO} target="_blank" rel="noreferrer">{REPO}</a></p>
          </div>
        )}
        {drawer === "about" && (
          <div className="doc">
            <p><b>DialBench</b>: a visual task factory with a difficulty dial. Team ConsoleLog, Innodata AI Hackathon 2026, Challenge 02, Track 2.</p>
            <p>Six independent difficulty dimensions turn one chart into harder versions so you can see what kind of difficulty breaks a model, with exact McNemar tests and Holm correction.</p>
            <p>The website calls the same Python engine as the command line tool. It never computes an answer in the browser.</p>
            <p><a href="https://youtu.be/4M5qS-X4YeE" target="_blank" rel="noreferrer">Original terminal demo (YouTube)</a></p>
            <p className="c-mute small">Engine {wb.caps?.engine_version} · commit {wb.health?.commit?.slice(0, 12)} · runtime {wb.health?.runtime}</p>
          </div>
        )}
      </div>
    </aside>
  );
}

function InspectBar({ wb }: { wb: ReturnType<typeof useWorkbench> }) {
  const { insp, setInsp } = wb;
  return (
    <div className="inspect" role="group" aria-label="Deep inspection playback">
      <span className="tag warn">PLAYBACK of a completed trace, not live execution</span>
      <button className="btn" onClick={() => wb.jumpStage(-1)} aria-label="Previous stage"><SkipBack size={13} /></button>
      <button className="btn" onClick={() => setInsp((s) => ({ ...s, playing: !s.playing, cursor: s.cursor >= s.frozen.length ? 0 : s.cursor }))}>{insp.playing ? <Pause size={13} /> : <Play size={13} />}{insp.playing ? "Pause" : "Play"}</button>
      <button className="btn" onClick={() => wb.jumpStage(1)} aria-label="Next stage"><SkipForward size={13} /></button>
      <input type="range" min={0} max={insp.frozen.length} value={insp.cursor} onChange={(e) => setInsp((s) => ({ ...s, cursor: Number(e.target.value), playing: false }))} aria-label="Timeline scrubber" />
      <span className="small c-mute">{insp.cursor}/{insp.frozen.length} events</span>
      {[0.25, 0.5, 1, 2].map((x) => <button key={x} className={`btn ${insp.speed === x ? "primary" : ""}`} onClick={() => setInsp((s) => ({ ...s, speed: x }))}>{x}x</button>)}
      <button className="btn" onClick={() => wb.setRunMode("quick")}>Exit</button>
    </div>
  );
}

function App() {
  const wb = useWorkbench();
  const [drawer, setDrawer] = useState<Drawer>(null);
  const [selStage, setSelStage] = useState<Stage | null>(null);
  const [selBar, setSelBar] = useState<number | null>(null);
  const booted = useRef(false);
  const { view, cfg, runMode, running, bench, caps } = wb;

  useEffect(() => {  // first visit: really run the default recorded task so the console is alive
    if (caps && !booted.current) { booted.current = true; wb.execute(); }
  }, [caps]); // eslint-disable-line react-hooks/exhaustive-deps

  const dim = caps?.difficulty_dimensions.find((d) => d.id === cfg.knob);
  const modeLabel = runMode === "inspect" ? "PLAYBACK" : view.mode === "gemini" ? "LIVE" : view.mode === "replay" ? "RECORDED" : view.mode === "human" ? "HUMAN" : view.mode === "none" ? "VERIFY-ONLY" : "—";
  const stageDetail = selStage ? view.logs.filter((l) => l.stage === selStage) : [];
  const logs = runMode === "inspect" ? view.logs : wb.logBuf;

  return (
    <>
      <Background />
      <div className="app">
        <header className="top">
          <div className="brand"><Logo /><span className="word">DialBench</span><span className="sep" /><span className="tag-line">A Benchmark for Chart Understanding by LLMs</span></div>
          <nav className="topnav">
            <button className="btn primary big" onClick={() => setDrawer("run")}><Play size={15} />Run</button>
            <button className="btn big" onClick={() => setDrawer("benchmark")}><ChartNoAxesColumn size={15} />Benchmark</button>
            <button className="btn big" onClick={() => { wb.startInspect(); }} disabled={!wb.events.some((e) => e.type === "done")}><Repeat size={15} />Replay</button>
            <button className="btn big" onClick={() => setDrawer("docs")}><BookOpen size={15} />Docs</button>
            <button className="btn big" onClick={() => setDrawer("about")}><Info size={15} />About</button>
            <a className="btn big icon" href={REPO} target="_blank" rel="noreferrer" aria-label="GitHub repository"><GitBranch size={17} /></a>
          </nav>
        </header>

        <div className="statusbar">
          <span className="ttl"><Workflow size={15} />&gt; <b>DialBench v{wb.health?.version ?? caps?.engine_version ?? "…"}</b></span>
          <span className="sep">|</span><span className="live-eval">Live Evaluation</span>
          <span className="chips">
            <span className={`chip ${wb.health?.engine === "available" ? "ok" : ""}`}><i />Engine: {wb.health ? (wb.health.engine === "available" ? "Online" : "Down") : "…"}</span>
            <span className="chip">Mode: {modeLabel}</span>
            <span className="chip">Seed: {view.chart ? cfg.seed : cfg.seed}</span>
            <span className="chip">Difficulty: {dim?.name ?? cfg.knob} L{cfg.level}</span>
            <span className="chip dim">commit {wb.health?.commit?.slice(0, 7) ?? "…"}</span>
          </span>
          <span className="modes" role="group" aria-label="Execution mode">
            <button className={runMode === "quick" ? "on" : ""} onClick={() => { wb.setRunMode("quick"); setDrawer("run"); }}><Zap size={12} />Quick Run</button>
            <button className={runMode === "benchmark" ? "on" : ""} onClick={() => { wb.setRunMode("benchmark"); setDrawer("run"); }}><Layers size={12} />Full Benchmark</button>
            <button className={runMode === "inspect" ? "on" : ""} onClick={wb.startInspect} disabled={!wb.events.some((e) => e.type === "done")}><Eye size={12} />Deep Inspection</button>
          </span>
        </div>

        {runMode === "inspect" && <InspectBar wb={wb} />}
        {wb.error && <div className="errbar" role="alert">{wb.error}</div>}

        <Pipeline view={view} selected={selStage} onSelect={(s) => setSelStage(selStage === s ? null : s)} />
        <div className="ctrl">
          <ProgressStrip view={view} runMode={runMode} bench={bench} running={running} elapsed={runMode === "benchmark" ? bench.elapsedMs || wb.elapsed : wb.elapsed} />
          {running && <button className="btn" onClick={wb.stop}><Square size={12} />Stop</button>}
        </div>
        {selStage && (
          <div className="stagebox"><b>{selStage}</b> · {view.stages[selStage].status}{view.stages[selStage].note ? ` · ${view.stages[selStage].note}` : ""} · {stageDetail.length} events
            {stageDetail.slice(0, 6).map((l, i) => <div key={i} className="small"><span className="c-mute">{l.module}.{l.fn}</span> {l.msg}</div>)}</div>
        )}

        {view.awaiting && (
          <div className="humanbox">
            <b>Your turn.</b> {view.chart?.question}
            <input value={wb.humanAnswer} onChange={(e) => wb.setHumanAnswer(e.target.value)} placeholder="Your answer (a label or a number)" maxLength={80} aria-label="Your answer"
              onKeyDown={(e) => e.key === "Enter" && wb.reveal()} />
            <button className="btn primary" disabled={running} onClick={wb.reveal}>{wb.humanAnswer ? "Submit and verify" : "Reveal verified answer"}</button>
          </div>
        )}

        <div className="row2"><ChartPanel view={view} /><LogPanel logs={logs} live={running} events={wb.shown} /></div>
        <div className="row3">
          <MathPanel view={view} sel={selBar} bench={bench} runMode={runMode} results={wb.results} />
          <ResultsTable view={view} sel={selBar} onSel={setSelBar} />
          <StatusPanel view={view} elapsed={wb.elapsed} running={running} />
        </div>
        <div className="row4"><Timeline view={view} selected={selStage} onSelect={(s) => setSelStage(selStage === s ? null : s)} elapsed={wb.elapsed} /><SummaryPanel view={view} bench={bench} runMode={runMode} pdf={wb.pdf} canPdf={wb.canPdf} partial={wb.pdfPartial} onPdf={wb.downloadPdf} /></div>

        <footer className="foot">
          <span><Info size={14} /> {runMode !== "inspect" && view.mode === "gemini" && view.summary?.live
            ? "All visual tasks, pixel measurements, mathematical calculations and model evaluations are executed in real time. Processing duration varies with benchmark size, task complexity and AI model response time."
            : "Chart generation, pixel measurement and verification run in real time on the server. " + (runMode === "inspect" ? "You are viewing playback of a completed trace." : view.mode === "replay" ? "Model answers shown here are RECORDED historical responses, not live inference." : view.mode === "none" ? "No model was asked in this run." : "Execution time varies with visual complexity and the evaluation mode.")}</span>
          <span className="legend">
            <span><b className="mode live">LIVE</b> real model inference{wb.caps?.models.find((m) => m.id === "gemini")?.available ? "" : " (disabled)"}</span>
            <span><b className="mode recorded">RECORDED</b> historical model responses</span>
            <span><b className="mode human">VERIFY-ONLY</b> engine and verifier, no model</span>
          </span>
          <span className="c-mute small">Verification: metadata-assisted independent pixel verification. Docker: ghcr.io/guten-morgen1302/dialbench:latest</span>
        </footer>
      </div>
      <Drawers wb={wb} drawer={drawer} close={() => setDrawer(null)} />
    </>
  );
}

void ModeBadge; void fmt; void Fragment;
createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
