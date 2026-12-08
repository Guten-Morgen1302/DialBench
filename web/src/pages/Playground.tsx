import { useState } from "react";
import { api, Answer, Evaluation, Task, Verification } from "../api";
import { Err, KNOB_NAMES, randSeed, useCaps, Verdict } from "../shared";

export function Playground() {
  const { data: caps, error: capsErr } = useCaps();
  const [seed, setSeed] = useState(randSeed());
  const [knob, setKnob] = useState("clutter");
  const [level, setLevel] = useState(2);
  const [qtype, setQtype] = useState("auto");
  const [task, setTask] = useState<Task | null>(null);
  const [mine, setMine] = useState("");
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [evals, setEvals] = useState<Evaluation[]>([]);
  const [ver, setVer] = useState<Verification | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const dim = caps?.difficulty_dimensions.find((d) => d.id === knob);
  const qtypes = dim ? dim.question_types : ["auto"];
  const gemini = caps?.models.find((m) => m.id === "gemini");

  async function run<T>(name: string, f: () => Promise<T>, ok: (v: T) => void) {
    setBusy(name); setError(null);
    try { ok(await f()); } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  }
  const generate = () => run("generate", () => api.generate({ seed, knob, level, qtype: qtypes.includes(qtype) ? qtype : "auto" }), (t) => {
    setTask(t); setAnswer(null); setEvals([]); setVer(null); setMine("");
  });
  const t0 = task;
  const truth = ver?.truth;

  return (
    <div className="play">
      <section className="card" aria-label="Configuration">
        <h2>1 · Configure</h2>
        <Err msg={capsErr} />
        <label htmlFor="seed">Seed</label>
        <div className="row">
          <input id="seed" className="grow" type="number" min={0} max={9999999} value={seed} onChange={(e) => setSeed(Math.max(0, Math.min(9999999, Number(e.target.value) || 0)))} />
          <button className="ghost" onClick={() => setSeed(randSeed())} type="button">Random</button>
        </div>
        <label htmlFor="knob">Difficulty dimension</label>
        <select id="knob" value={knob} onChange={(e) => { setKnob(e.target.value); setLevel(Math.min(level, (caps?.difficulty_dimensions.find((d) => d.id === e.target.value)?.levels.length ?? 5) - 1)); setQtype("auto"); }}>
          {(caps?.difficulty_dimensions ?? []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
        <label htmlFor="level">Level</label>
        <select id="level" value={level} onChange={(e) => setLevel(Number(e.target.value))}>
          {(dim?.levels ?? []).map((l) => <option key={l.level} value={l.level}>L{l.level} · {l.label}</option>)}
        </select>
        <label htmlFor="qtype">Question type</label>
        <select id="qtype" value={qtype} onChange={(e) => setQtype(e.target.value)}>
          {qtypes.map((q) => <option key={q} value={q}>{q}</option>)}
        </select>
        {dim && <p className="sub" style={{ marginTop: 10 }}>{dim.description}</p>}
        <button style={{ width: "100%", marginTop: 12 }} onClick={generate} disabled={busy !== null || !caps}>{busy === "generate" ? "Generating…" : "Generate chart & question"}</button>
        <Err msg={error} />
      </section>

      <section className="card" aria-label="Challenge">
        <h2>2 · Challenge</h2>
        {busy === "generate" && <div className="skeleton" />}
        {!task && busy !== "generate" && <p className="sub">Choose a seed and difficulty, then generate a real chart. The answer is not in the page until you reveal it.</p>}
        {task && busy !== "generate" && (
          <>
            <div className="row">
              <span className="badge blue">{KNOB_NAMES[task.knob]} · {task.level_label}</span>
              <span className="badge">seed {task.seed}</span>
              <span className="badge">task {task.task_id}</span>
              {task.in_benchmark && <span className="badge green">in the recorded benchmark</span>}
            </div>
            <img className="chart" style={{ marginTop: 12 }} src={task.image} width={task.width} height={task.height} alt={`Bar chart. ${task.question}`} />
            <div className="q">{task.question}</div>
            <div className="row">
              <input className="grow" aria-label="Your answer" placeholder="Your answer (a label or a number)" value={mine} maxLength={80}
                onChange={(e) => setMine(e.target.value)} onKeyDown={(e) => e.key === "Enter" && mine && run("answer", () => api.answer(task.token, mine), setAnswer)} />
              <button onClick={() => run("answer", () => api.answer(task.token, mine), setAnswer)} disabled={!mine || busy !== null}>Submit answer</button>
            </div>
            <label>Evaluate a model on this exact image</label>
            <div className="row">
              <button className="ghost" disabled={busy !== null} onClick={() => run("mock", () => api.evaluate(task.token, "mock"), (e) => setEvals((x) => [...x, e]))}>Mock (simulated)</button>
              <button className="ghost" disabled={busy !== null || !task.in_benchmark} title={task.in_benchmark ? "Replay the real recorded Gemini answer" : "Only benchmark tasks have a recorded Gemini answer"}
                onClick={() => run("replay", () => api.evaluate(task.token, "replay"), (e) => setEvals((x) => [...x, e]))}>Recorded Gemini</button>
              <button className="ghost" disabled title="Disabled: no global spending limit is configured on this public deployment">Live Gemini (off)</button>
            </div>
            {!task.in_benchmark && <p className="sub">Recorded Gemini answers exist only for the 750 benchmark tasks. Seeds {caps?.difficulty_dimensions.find((d) => d.id === task.knob)?.benchmark_seeds.join("–")} for this dimension are in the benchmark.</p>}
            {gemini && !gemini.available && <p className="sub">Live Gemini is disabled on this deployment to avoid uncontrolled API spend.</p>}
            <div className="row" style={{ marginTop: 12 }}>
              <button onClick={() => run("verify", () => api.verify(task.token), setVer)} disabled={busy !== null}>{busy === "verify" ? "Verifying…" : "Reveal verified answer"}</button>
              <span className="sub">generated in {task.generate_ms} ms</span>
            </div>
          </>
        )}
      </section>

      <section className="card" aria-label="Results">
        <h2>3 · Results</h2>
        {!t0 && <p className="sub">Your verdict, model replies and the independent verification show up here.</p>}
        {answer && (
          <div>
            <h3>Your answer</h3>
            <Verdict v={answer.verdict} />
            <p className="sub">{answer.explanation}</p>
          </div>
        )}
        {evals.map((e, i) => (
          <div key={i} style={{ marginTop: 12 }}>
            <div className="row"><h3 style={{ margin: 0 }}>{e.model === "mock" ? "Mock model" : "Recorded Gemini"}</h3>
              <span className={`badge ${e.mode === "simulated" ? "amber" : "green"}`}>{e.mode === "simulated" ? "SIMULATED" : "real answer, replayed"}</span></div>
            <Verdict v={e.verdict} />
            <pre>{e.reply}</pre>
            {e.note && <p className="sub">{e.note}</p>}
          </div>
        ))}
        {ver && (
          <div style={{ marginTop: 12 }}>
            <h3>Verified answer</h3>
            <div className="stat ok">{String(ver.truth)}</div>
            <div className="row">
              <span className={`badge ${ver.status === "ok" && ver.agrees ? "green" : "amber"}`}>
                {ver.status === "ok" && ver.agrees ? "pixel verifier agrees" : `verifier: ${ver.status}`}
              </span>
              <span className="badge">margin {ver.evidence.margin_px}px</span>
              <span className="badge">{ver.verify_ms} ms</span>
            </div>
            {ver.reason && <div className="note amber">{ver.reason}</div>}
            <p className="sub">Pixel-recovered answer: <b>{String(ver.pixel_answer)}</b>. The ground truth was fixed before rendering; the verifier re-derived it from the image alone. <a href="#/verification">See the evidence →</a></p>
            {ver.evidence_image && <img className="chart" src={ver.evidence_image} alt="Verifier evidence overlay" />}
          </div>
        )}
        {ver && (answer || evals.length > 0) && (
          <div className="note" style={{ marginTop: 12 }}>
            <b>Verdict vs verified answer {String(truth)}:</b>{" "}
            {answer && <>you were <b className={answer.verdict === "correct" ? "ok" : "bad"}>{answer.verdict}</b>. </>}
            {evals.map((e, i) => <span key={i}>{e.model} was <b className={e.verdict === "correct" ? "ok" : "bad"}>{e.verdict}</b>. </span>)}
          </div>
        )}
      </section>
    </div>
  );
}
