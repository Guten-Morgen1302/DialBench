import { Cell } from "../api";
import { Err, KNOB_NAMES, pct, useResults } from "../shared";

const ORDER = ["category_count", "value_gap", "color_similarity", "clutter", "axis_mode", "deception"];
const color = (a: number | null) => (a == null ? "#334" : a >= 0.95 ? "var(--green)" : a >= 0.8 ? "var(--amber)" : "var(--red)");

function statusBadge(c: Cell) {
  if (c.status === "reference") return <span className="badge">reference</span>;
  if (c.status === "significant drop") return <span className="badge red">significant drop</span>;
  if (c.status === "not testable at this n") return <span className="badge amber">not testable at this n</span>;
  return <span className="badge green">no significant change</span>;
}

export function Analytics() {
  const { data: r, error } = useResults();
  if (error) return <Err msg={error} />;
  if (!r) return <div className="skeleton" />;
  const cells = (k: string) => r.cells.filter((c) => c.knob === k);
  return (
    <>
      <h1 style={{ fontSize: 30 }}>Benchmark Analytics</h1>
      <p className="lead">Historical results: {r.tasks} tasks answered by <b>{r.model}</b> (real API calls, recorded once). {r.headline}</p>
      <div className="grid g4">
        <div className="card"><div className="stat">{pct(r.accuracy, 1)}</div><div className="sub">overall ({r.correct} of {r.scored} scored)</div></div>
        <div className="card"><div className="stat">{r.wrong}</div><div className="sub">wrong answers in total</div></div>
        <div className="card"><div className="stat">${r.estimated_cost_usd.toFixed(2)}</div><div className="sub">estimated cost. {r.cost_note}</div></div>
        <div className="card"><div className="stat">{(r.tokens.input + r.tokens.output).toLocaleString()}</div><div className="sub">tokens used</div></div>
      </div>

      <h2 style={{ marginTop: 24 }}>Accuracy by difficulty level</h2>
      <div className="grid g2">
        {ORDER.map((k) => (
          <div className="card" key={k}>
            <h3>{KNOB_NAMES[k]}</h3>
            {cells(k).map((c) => (
              <div className="bar-h" key={c.level}>
                <span style={{ width: 150 }}>L{c.level} · {c.level_label}</span>
                <div className="track"><div className="fill" style={{ width: `${(c.accuracy ?? 0) * 100}%`, background: color(c.accuracy) }} /></div>
                <span style={{ width: 90, textAlign: "right" }}>{pct(c.accuracy)} ({c.correct}/{c.n})</span>
              </div>
            ))}
          </div>
        ))}
      </div>

      <h2 style={{ marginTop: 24 }}>Statistical tests</h2>
      <div className="card" style={{ overflowX: "auto" }}>
        <p className="sub">{r.method}</p>
        <table>
          <thead><tr><th>Dimension</th><th>Level</th><th className="num">Accuracy</th><th className="num">Discordant b/c</th><th className="num">Holm p</th><th>Result</th></tr></thead>
          <tbody>
            {r.cells.map((c) => (
              <tr key={`${c.knob}${c.level}`}>
                <td>{KNOB_NAMES[c.knob]}</td><td>L{c.level} · {c.level_label}</td><td className="num">{pct(c.accuracy)}</td>
                <td className="num">{c.b == null ? "—" : `${c.b}/${c.c}`}</td><td className="num">{c.p_holm == null ? "—" : c.p_holm.toFixed(4)}</td><td>{statusBadge(c)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h2 style={{ marginTop: 24 }}>Where it failed ({r.failures.length} wrong answers)</h2>
      <div className="grid g2">
        {r.failures.map((f, i) => (
          <div className="card tight" key={i}>
            <div className="row"><span className="badge red">{KNOB_NAMES[f.knob]} · {f.level_label}</span><span className="badge">seed {f.seed}</span></div>
            <p className="q" style={{ fontSize: 15 }}>{f.question}</p>
            <div className="sub">Verified answer: <b className="ok">{String(f.truth)}</b></div>
            <pre>{f.reply}</pre>
            <a href={`#/playground`} className="sub">Regenerate with seed {f.seed} in the Playground</a>
          </div>
        ))}
      </div>
    </>
  );
}
