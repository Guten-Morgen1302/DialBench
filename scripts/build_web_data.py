"""Build dialbench_web/data/benchmark.json from the recorded benchmark run (out_knobs, out_d) and the validation logs.

Everything the website reports about the historical Gemini run is read from this file; nothing is typed in.
Full replies come from the response cache (the results files keep only 300 characters). Verdicts are re-scored with
the current scorer and compared with the verdicts stored at run time.

Usage: python scripts/build_web_data.py out_knobs out_d [--model gemini-3.8-flash] [--max-tokens 8192]
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dialbench.cache import Cache, cache_key, request_hash  # noqa: E402
from dialbench.normalize import score  # noqa: E402
from dialbench.providers import ADAPTER_VERSION, DEFAULT_PRICES  # noqa: E402
from dialbench.verify import axis_span  # noqa: E402


def rows(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def main(dirs: list[Path], model: str, max_tokens: int) -> None:
    tasks_out, manifests, changed = [], {}, 0
    for d in dirs:
        tasks = {t["task_id"]: t for t in rows(d / "tasks.jsonl")}
        stored = {r["task_id"]: r for r in rows(d / "results_gemini.jsonl")}
        cache = Cache(d / "cache.sqlite")
        for tid, r in stored.items():
            t = tasks[tid]
            q = t["question"]
            key = cache_key(request_hash(q["text"], (d / t["image"]).read_bytes(), model), ADAPTER_VERSION, 0.0, max_tokens, 0)
            row = cache.get(key)
            if row is None:
                raise SystemExit(f"{tid}: full reply not in the cache; refusing to build from truncated text")
            verdict = score(q, q["answer"], row["text"], t["spec"]["labels"], axis_span(t["sidecar"]))
            if verdict == "unparseable" and row["finish_reason"] == "MAX_TOKENS":
                verdict = "truncated"
            changed += verdict != r["verdict"]
            tasks_out.append({"task_id": tid, "knob": t["knob"]["name"], "level": t["knob"]["level"],
                              "base": t["knob"]["base"], "qtype": q["qtype"], "verdict": verdict, "reply": row["text"],
                              "input_tokens": row["input_tokens"], "output_tokens": row["output_tokens"],
                              "finish_reason": row["finish_reason"]})
        cache.close()
        m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        manifests[d.name] = {"tasks_sha256_16": m["tasks_sha256"][:16], "n_tasks": m["n_tasks"],
                             "agreement": m["metrics"]["agreement"], "rejection_rate": m["metrics"]["rejection_rate"],
                             "by_knob_level": m["metrics"]["by_knob_level"], "pairs": m["metrics"]["pairs"]}
    if changed:
        raise SystemExit(f"{changed} stored verdicts differ from the current scorer; investigate before publishing")
    log = (ROOT / "validation" / "pytest_log.txt").read_text(encoding="utf-8", errors="replace")
    passed = re.findall(r"(\d+) passed", log)
    mut = json.loads((ROOT / "validation" / "mutation_results.json").read_text(encoding="utf-8"))
    out = {
        "model": model, "max_tokens": max_tokens, "temperature": 0.0,
        "prices_per_mtok": {"input": DEFAULT_PRICES["input_per_mtok"], "output": DEFAULT_PRICES["output_per_mtok"]},
        "tasks": sorted(tasks_out, key=lambda t: (t["knob"], t["level"], t["base"])),
        "manifests": manifests,
        "evidence": {"tests_passed": int(passed[-1]) if passed else None, "tests_source": "validation/pytest_log.txt",
                     "mutants_killed": mut["killed"], "mutants_total": mut["total"],
                     "mutation_source": "validation/mutation_results.json"},
    }
    dest = ROOT / "dialbench_web" / "data" / "benchmark.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, separators=(",", ":"), sort_keys=True), encoding="utf-8", newline="\n")
    print(f"wrote {dest} ({dest.stat().st_size // 1024} KB): {len(tasks_out)} tasks, tests={out['evidence']['tests_passed']}, "
          f"mutants={mut['killed']}/{mut['total']}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    model = "gemini-3.8-flash"
    mt = 8192
    for i, a in enumerate(sys.argv):
        if a == "--model":
            model = sys.argv[i + 1]
            args.remove(model)
        if a == "--max-tokens":
            mt = int(sys.argv[i + 1])
            args.remove(sys.argv[i + 1])
    main([Path(a) for a in args], model, mt)
