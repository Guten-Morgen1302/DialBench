import { useResults, pct } from "../shared";

export function Overview() {
  const { data: r } = useResults();
  return (
    <>
      <section className="hero">
        <span className="badge blue">Visual Intelligence Evaluation Lab</span>
        <h1>DialBench</h1>
        <p className="lead"><b>Don't just measure AI accuracy. Discover where it breaks.</b></p>
        <p className="lead">
          DialBench generates chart-reading questions whose answer is computed <i>before</i> the image exists, then
          independently re-derives that answer from the pixels. Six difficulty dials turn one chart into five harder
          versions, so you can see which kind of difficulty breaks a model, with statistics, not anecdotes.
        </p>
        <p>
          <a className="cta" href="#/playground">Try the playground</a>
          <a className="cta ghost" href="#/analytics">See real Gemini results</a>
        </p>
      </section>

      <section className="grid g4" style={{ marginTop: 24 }}>
        <div className="card"><div className="stat">{r ? r.tasks : "…"}</div><div className="sub">verified benchmark tasks run on a real model</div></div>
        <div className="card"><div className="stat">{r ? pct(r.accuracy, 1) : "…"}</div><div className="sub">overall accuracy of {r?.model ?? "the model"}</div></div>
        <div className="card"><div className="stat">{r ? `${r.evidence.mutants_killed}/${r.evidence.mutants_total}` : "…"}</div><div className="sub">deliberately broken verifiers caught by the tests</div></div>
        <div className="card"><div className="stat">{r ? r.evidence.tests_passed : "…"}</div><div className="sub">automated tests passing in the recorded run</div></div>
      </section>

      <section className="grid g3" style={{ marginTop: 24 }}>
        <div className="card"><h3>1 · Generate</h3><p className="sub">Pick a seed and a difficulty dial. The same seed always draws the same chart and asks the same question.</p></div>
        <div className="card"><h3>2 · Verify</h3><p className="sub">A separate pixel reader measures axis ticks and bar tops, calibrates them, and recomputes the answer. Disagreement means the task is rejected, never shipped.</p></div>
        <div className="card"><h3>3 · Break the model</h3><p className="sub">Compare one chart across five levels. Exact McNemar tests with Holm correction tell you where accuracy really drops.</p></div>
      </section>

      <section className="card" style={{ marginTop: 24 }}>
        <h3>Headline finding from the recorded run</h3>
        <p>{r ? r.headline : "Loading the recorded benchmark…"}</p>
        <p className="sub">Real Gemini answers were recorded once and are replayed here. Live model calls are disabled on this public site because no global spending cap is configured. The built-in mock model is always labelled <b>simulated</b>.</p>
      </section>
    </>
  );
}
