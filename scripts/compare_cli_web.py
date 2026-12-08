"""Compare the website backend with the original DialBench CLI artifacts for the same seeds.

The CLI run directories (tasks.jsonl, verification.jsonl, results_gemini.jsonl) were produced by `dialbench generate`,
`dialbench verify` and `dialbench run`. This script replays a sample of the same (knob, level, seed) configurations through the
website's streaming endpoint and compares task identity, specification, question, ground truth, recovered pixel values,
verification decisions and answer scoring. PNG bytes are compared too; they may legitimately differ across platforms
(Matplotlib/FreeType builds), so that is reported separately and is not a failure.

Usage: python scripts/compare_cli_web.py out_knobs out_d [--url https://dialbench.vercel.app] [--per-cell 3]
Without --url the in-process app is used.
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def rows(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def make_runner(url: str | None):
    if url:
        def run(body: dict) -> list[dict]:
            req = urllib.request.Request(url + "/api/execute/stream", data=json.dumps(body).encode(),
                                         headers={"content-type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return [json.loads(x) for x in r.read().decode().splitlines() if x.strip()]
        return run
    from fastapi.testclient import TestClient

    from app import app
    client = TestClient(app)
    return lambda body: [json.loads(x) for x in client.post("/api/execute/stream", json=body).text.splitlines() if x.strip()]


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    url = per_cell = None
    per_cell = 3
    for i, a in enumerate(sys.argv):
        if a == "--url":
            url = sys.argv[i + 1]
            args.remove(url)
        if a == "--per-cell":
            per_cell = int(sys.argv[i + 1])
            args.remove(sys.argv[i + 1])
    run = make_runner(url)
    seen: dict = {}
    checked = mism = png_equal = 0
    problems: list[str] = []
    for d in map(Path, args):
        tasks = {t["task_id"]: t for t in rows(d / "tasks.jsonl")}
        ver = {v["task_id"]: v for v in rows(d / "verification.jsonl")}
        res = {r["task_id"]: r for r in rows(d / "results_gemini.jsonl")} if (d / "results_gemini.jsonl").exists() else {}
        for tid, t in tasks.items():
            key = (t["knob"]["name"], t["knob"]["level"])
            if seen.get(key, 0) >= per_cell:
                continue
            seen[key] = seen.get(key, 0) + 1
            ev = run({"seed": t["knob"]["base"], "knob": key[0], "level": key[1], "mode": "replay"})
            done = ev[-1]
            s = done.get("summary")
            v = next((e["payload"] for e in ev if e.get("kind") == "verification"), None)
            spec_log = next(e for e in ev if e.get("type") == "log" and e.get("fn") == "make_task" and e["stage"] == "SPEC")["data"]
            cv, cr = ver[tid], res.get(tid)
            checked += 1
            bad = []
            if not s:
                bad.append(f"no summary: {done}")
            else:
                if s["task_id"] != tid:
                    bad.append(f"task_id {s['task_id']} != {tid}")
                if spec_log["labels"] != t["spec"]["labels"] or spec_log["values"] != t["spec"]["values"]:
                    bad.append("specification differs")
                if s["qtype"] != t["question"]["qtype"] or s["ground_truth"] != t["question"]["answer"]:
                    bad.append("question/ground truth differs")
                if v["status"] != cv["status"] or v["agrees"] != cv["agree"]:
                    bad.append(f"verification decision web={v['status']}/{v['agrees']} cli={cv['status']}/{cv['agree']}")
                if [round(b["recovered"], 2) if b["recovered"] is not None else None for b in v["bars"]] != cv["recovered"]:
                    bad.append("recovered values differ")
                if cr is not None and s["verdict"] != cr["verdict"]:
                    bad.append(f"verdict web={s['verdict']} cli={cr['verdict']}")
                web_png = next(e["payload"]["image"] for e in ev if e.get("kind") == "chart")
                import base64
                web_hash = hashlib.sha256(base64.b64decode(web_png.split(",", 1)[1])).hexdigest()
                cli_hash = hashlib.sha256((d / t["image"]).read_bytes()).hexdigest()
                png_equal += web_hash == cli_hash
            if bad:
                mism += 1
                problems.append(f"{key} seed {t['knob']['base']}: " + "; ".join(bad))
    print(f"compared {checked} configurations across {len(seen)} (dimension, level) cells; mismatches: {mism}")
    print(f"PNG bytes identical to the CLI-generated image: {png_equal}/{checked} (platform-dependent rendering is not a failure)")
    for p in problems[:20]:
        print("  MISMATCH", p)
    return 1 if mism else 0


if __name__ == "__main__":
    raise SystemExit(main())
