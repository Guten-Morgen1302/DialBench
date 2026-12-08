import { useState } from "react";
import { api, Compare } from "../api";
import { Err, randSeed, useCaps, Verdict } from "../shared";

export function DifficultyLab() {
  const { data: caps, error: capsErr } = useCaps();
  const [knob, setKnob] = useState("clutter");
  const [seed, setSeed] = useState(4003);
  const [evalMode, setEvalMode] = useState<string>("");
  const [res, setRes] = useState<Compare | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dim = caps?.difficulty_dimensions.find((d) => d.id === knob);

  async function run() {
    setBusy(true); setError(null); setRes(null);
    try { setRes(await api.compare(seed, knob, evalMode || null)); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  function pick(id: string) {
    setKnob(id);
    const d = caps?.difficulty_dimensions.find((x) => x.id === id);
    if (d) setSeed(d.benchmark_seeds[0] + 3);
    setRes(null);
  }

  return (
    <>
      <h1 style={{ fontSize: 30 }}>Difficulty Lab</h1>
      <p className="lead">Six independent dials. Pick one, and see the same chart rendered at every level. The underlying question and answer do not change, only the difficulty does.</p>
      <Err msg={capsErr} />
      <div className="grid g3">
        {(caps?.difficulty_dimensions ?? []).map((d) => (
          <button key={d.id} className={`card dimcard ${d.id === knob ? "sel" : ""}`} onClick={() => pick(d.id)} aria-pressed={d.id === knob}>
            <h3>{d.name}</h3>
            <div className="sub">{d.description}</div>
            <div className="row" style={{ marginTop: 8 }}>
              {d.appearance_only && <span className="badge amber">appearance only (clean-twin verified)</span>}
              <span className="badge">{d.levels.length} levels</span>
            </div>
          </button>
        ))}
      </div>

      <div className="card" style={{ marginTop: 16 }}>
        <div className="row">
          <div><label htmlFor="cseed">Seed</label><input id="cseed" type="number" min={0} max={9999999} value={seed} onChange={(e) => setSeed(Math.max(0, Math.min(9999999, Number(e.target.value) || 0)))} /></div>
          <div><label htmlFor="ceval">Evaluate</label>
            <select id="ceval" value={evalMode} onChange={(e) => setEvalMode(e.target.value)}>
              <option value="">No model, charts only</option>
              <option value="mock">Mock (simulated)</option>
              <option value="replay">Recorded Gemini (benchmark seeds)</option>
            </select></div>
          <div style={{ alignSelf: "end" }} className="row">
            <button className="ghost" onClick={() => setSeed(randSeed())} type="button">Random seed</button>
            <button onClick={run} disabled={busy}>{busy ? "Rendering 5 levels…" : `Compare ${dim?.levels.length ?? 5} levels`}</button>
          </div>
        </div>
        {dim && <p className="sub">Benchmark seeds for this dimension: {dim.benchmark_seeds[0]}–{dim.benchmark_seeds[1]} (recorded Gemini answers exist for these).</p>}
        <Err msg={error} />
      </div>

      {busy && <div className="skeleton" style={{ marginTop: 16 }} />}
      {res && (
        <>
          <div className="note">{res.note} Rendered and verified in {res.total_ms} ms.</div>
          <div className="grid g3">
            {res.levels.map((l) => (
              <div className="card tight" key={l.level}>
                <div className="row"><b>L{l.level} · {l.level_label}</b>
                  <span className={`badge ${l.verification.status === "ok" ? "green" : "amber"}`}>{l.verification.status === "ok" ? "verified" : l.verification.status}</span></div>
                <img className="chart" style={{ marginTop: 8 }} src={l.image} alt={`${l.level_label}. ${l.question}`} />
                <div className="sub" style={{ marginTop: 6 }}>{l.question}</div>
                <div className="sub">Verified answer: <b>{String(l.truth)}</b> · margin {l.verification.margin_px}px</div>
                {l.evaluation?.verdict && (
                  <div>
                    <Verdict v={l.evaluation.verdict} />
                    <span className={`badge ${l.evaluation.mode === "simulated" ? "amber" : "green"}`}>{l.evaluation.mode === "simulated" ? "SIMULATED" : "recorded real Gemini"}</span>
                  </div>
                )}
                {l.evaluation?.error && <div className="note amber">{l.evaluation.error}</div>}
              </div>
            ))}
          </div>
        </>
      )}
    </>
  );
}
