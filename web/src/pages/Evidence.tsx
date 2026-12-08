import { api, Health } from "../api";
import { useAsync, useResults, pct } from "../shared";

export function Evidence() {
  const { data: r } = useResults();
  const { data: h } = useAsync<Health>(() => api.health());
  return (
    <>
      <h1 style={{ fontSize: 30 }}>Technical Evidence</h1>
      <p className="lead">What backs the claims on this site, read from the engine and the recorded validation run.</p>
      <div className="grid g3">
        <div className="card"><h3>Test suite</h3><div className="stat">{r?.evidence.tests_passed ?? "…"}</div><div className="sub">tests passing in the recorded run (validation/pytest_log.txt)</div></div>
        <div className="card"><h3>Mutation check</h3><div className="stat">{r ? `${r.evidence.mutants_killed}/${r.evidence.mutants_total}` : "…"}</div><div className="sub">deliberately broken verifiers caught</div></div>
        <div className="card"><h3>Running build</h3>
          <div className="sub">status: <b className="ok">{h?.status ?? "…"}</b> · version {h?.version ?? "…"}</div>
          <div className="sub">commit: <code>{h?.commit?.slice(0, 12) ?? "…"}</code> · runtime: {h?.runtime ?? "…"}</div>
          <div className="sub">models: {h?.models.join(", ") ?? "…"}</div></div>
      </div>

      <h2 style={{ marginTop: 24 }}>Dataset manifests</h2>
      <div className="card" style={{ overflowX: "auto" }}>
        <table>
          <thead><tr><th>Run</th><th>Tasks</th><th>Tasks hash</th><th className="num">Verifier agreement</th><th className="num">Rejection rate</th></tr></thead>
          <tbody>{r && Object.entries(r.manifests).map(([k, m]) => <tr key={k}><td>{k}</td><td>{m.n_tasks}</td><td><code>{m.tasks_sha256_16}</code></td><td className="num">{pct(m.agreement, 1)}</td><td className="num">{pct(m.rejection_rate, 1)}</td></tr>)}</tbody>
        </table>
        <p className="sub">The same seed reproduces the same tasks byte for byte; the hash changes if any task changes.</p>
      </div>

      <h2 style={{ marginTop: 24 }}>How this site is built</h2>
      <div className="grid g2">
        <div className="card"><h3>One engine, no reimplementation</h3>
          <p className="sub">The API is a thin FastAPI layer that imports the same Python package as the command line tool: the generator, the pixel verifier, the scorer and the statistics. The browser never computes an answer.</p></div>
        <div className="card"><h3>Stateless and tamper-proof</h3>
          <p className="sub">A task is rebuilt from a signed token holding only (dimension, level, seed, question type). The token never contains the answer. Replies from a model are never given the ground truth or verifier data.</p></div>
        <div className="card"><h3>Honest model modes</h3>
          <p className="sub"><b>Mock</b> is a built-in simulation and is always labelled. <b>Recorded Gemini</b> replays real answers captured during the benchmark run. <b>Live Gemini</b> is switched off on this public site because no global spending limit exists.</p></div>
        <div className="card"><h3>Verification is not weakened</h3>
          <p className="sub">Appearance-only difficulty (color similarity, clutter) is verified on a clean twin and a tolerant check of the degraded image. Tasks the verifier cannot confirm are rejected, never shown as verified.</p></div>
      </div>
      <div className="note amber" style={{ marginTop: 16 }}>Known limits: bar charts only; labels in custom specs are not checked for overlap; recorded results cover a single model (Gemini) at temperature 0.</div>
    </>
  );
}
