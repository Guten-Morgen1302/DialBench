import { useState } from "react";
import { api, Task, Verification } from "../api";
import { Err, KNOB_NAMES, randSeed, useCaps } from "../shared";

export function VerificationLab() {
  const { data: caps } = useCaps();
  const [seed, setSeed] = useState(randSeed());
  const [knob, setKnob] = useState("category_count");
  const [level, setLevel] = useState(1);
  const [task, setTask] = useState<Task | null>(null);
  const [ver, setVer] = useState<Verification | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dim = caps?.difficulty_dimensions.find((d) => d.id === knob);

  async function run() {
    setBusy(true); setError(null); setVer(null);
    try {
      const t = await api.generate({ seed, knob, level, qtype: "auto" });
      setTask(t);
      setVer(await api.verify(t.token));
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  const maxErr = ver ? Math.max(0, ...ver.evidence.bars.map((b) => Math.abs(b.error))) : 0;

  return (
    <>
      <h1 style={{ fontSize: 30 }}>Verification Lab</h1>
      <p className="lead">The ground truth is computed from the chart specification before pixels exist. A separate verifier then measures the finished image and must reach the same answer, or the task is rejected.</p>
      <div className="card">
        <div className="row">
          <div><label htmlFor="vseed">Seed</label><input id="vseed" type="number" min={0} max={9999999} value={seed} onChange={(e) => setSeed(Math.max(0, Math.min(9999999, Number(e.target.value) || 0)))} /></div>
          <div><label htmlFor="vknob">Dimension</label>
            <select id="vknob" value={knob} onChange={(e) => { setKnob(e.target.value); setLevel(0); }}>
              {(caps?.difficulty_dimensions ?? []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </select></div>
          <div><label htmlFor="vlevel">Level</label>
            <select id="vlevel" value={level} onChange={(e) => setLevel(Number(e.target.value))}>
              {(dim?.levels ?? []).map((l) => <option key={l.level} value={l.level}>L{l.level} · {l.label}</option>)}
            </select></div>
          <div style={{ alignSelf: "end" }}><button onClick={run} disabled={busy || !caps}>{busy ? "Verifying…" : "Generate and verify"}</button></div>
        </div>
        <Err msg={error} />
      </div>

      {ver && task && (
        <div className="grid g2" style={{ marginTop: 16 }}>
          <div className="card">
            <div className="row"><h3 style={{ margin: 0 }}>{KNOB_NAMES[task.knob]} · {task.level_label}</h3>
              <span className={`badge ${ver.status === "ok" && ver.agrees ? "green" : "amber"}`}>{ver.status === "ok" && ver.agrees ? "VERIFIED" : ver.status.toUpperCase()}</span></div>
            <p className="q">{task.question}</p>
            <img className="chart" src={task.image} alt="Generated chart" />
            <p className="sub">Green lines mark detected bar tops; blue marks are detected axis ticks. The overlay below is drawn by the verifier from the pixels.</p>
            {ver.evidence_image && <img className="chart" src={ver.evidence_image} alt="Verifier overlay" />}
          </div>
          <div className="card">
            <h3>Answer comparison</h3>
            <table>
              <tbody>
                <tr><th>Ground truth (from the spec)</th><td className="num ok"><b>{String(ver.truth)}</b></td></tr>
                <tr><th>Pixel-recovered answer</th><td className="num"><b>{String(ver.pixel_answer)}</b></td></tr>
                <tr><th>Agreement</th><td className={`num ${ver.agrees ? "ok" : "bad"}`}>{ver.agrees ? "agrees" : "disagrees"}</td></tr>
                {ver.tolerance != null && <tr><th>Tolerance</th><td className="num">±{ver.tolerance}</td></tr>}
                <tr><th>Ambiguity gate / margin</th><td className="num">{ver.evidence.ambiguity_gate_px}px / {ver.evidence.margin_px}px</td></tr>
                <tr><th>Verifier time</th><td className="num">{ver.verify_ms} ms</td></tr>
              </tbody>
            </table>
            {ver.reason && <div className="note amber"><b>Rejected:</b> {ver.reason}</div>}
            {ver.degraded && <div className="note">Degraded (as-shown) image check: <b>{ver.degraded.status}</b>{ver.degraded.reason ? ` · ${ver.degraded.reason}` : ""}. {ver.evidence.mode}.</div>}
            <h3 style={{ marginTop: 14 }}>Per-bar measurement (max error {maxErr.toFixed(2)})</h3>
            <table>
              <thead><tr><th>Bar</th><th className="num">True</th><th className="num">Recovered</th><th className="num">Error</th></tr></thead>
              <tbody>{ver.evidence.bars.map((b) => <tr key={b.label}><td>{b.label}</td><td className="num">{b.true_value}</td><td className="num">{b.recovered}</td><td className="num">{b.error}</td></tr>)}</tbody>
            </table>
            <h3 style={{ marginTop: 14 }}>Axis calibration</h3>
            <p className="sub">{ver.evidence.ticks.map((t) => `${t.value} → row ${t.y_px}`).join(" · ")}</p>
            <div className="note">{ver.evidence.method}</div>
          </div>
        </div>
      )}
    </>
  );
}
