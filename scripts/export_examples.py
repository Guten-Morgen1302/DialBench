"""Export inspectable sample task packages and the raw result logs into examples/.
Usage: python scripts/export_examples.py out_knobs out_d   (run directories that have verification and results)"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EX = ROOT / "examples"
BASE_INDEX = 0  # first base of every knob; levels: easiest and hardest (all three for the deceptive family)


def rows(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def main(dirs: list[Path]) -> None:
    shutil.rmtree(EX / "tasks", ignore_errors=True)
    (EX / "results").mkdir(parents=True, exist_ok=True)
    count = 0
    for d in dirs:
        tasks = rows(d / "tasks.jsonl")
        ver = {v["task_id"]: v for v in rows(d / "verification.jsonl")}
        res = {}
        for name in ("results.jsonl", "results_gemini.jsonl"):
            if (d / name).exists():
                res[name.split(".")[0].replace("results_", "").replace("results", "mock")] = {r["task_id"]: r for r in rows(d / name)}
        by_knob: dict = {}
        for t in tasks:
            by_knob.setdefault(t["knob"]["name"], {}).setdefault(t["knob"]["base"], {})[t["knob"]["level"]] = t
        for knob, bases in by_knob.items():
            levels = bases[sorted(bases)[BASE_INDEX]]
            pick = sorted(levels) if knob == "deception" or len(levels) <= 2 else [0, max(levels)]
            for lv in pick:
                t = levels[lv]
                pkg = EX / "tasks" / f"{knob}_base{t['knob']['base']}_L{lv}"
                pkg.mkdir(parents=True, exist_ok=True)
                shutil.copy(d / t["image"], pkg / "image.png")
                if t.get("twin"):
                    shutil.copy(d / t["twin"]["image"], pkg / "clean_twin.png")
                (pkg / "task.json").write_text(json.dumps(
                    {k: t[k] for k in ("task_id", "seed", "spec", "question", "knob", "sidecar")}, indent=2, sort_keys=True), encoding="utf-8", newline="\n")
                (pkg / "verification.json").write_text(json.dumps(ver[t["task_id"]], indent=2, sort_keys=True), encoding="utf-8", newline="\n")
                (pkg / "model_results.json").write_text(json.dumps(
                    {m: r.get(t["task_id"]) for m, r in res.items()}, indent=2, sort_keys=True), encoding="utf-8", newline="\n")
                count += 1
        for name in ("manifest.json", "results_gemini.jsonl", "verification.jsonl", "rejections.jsonl"):
            if (d / name).exists():
                shutil.copy(d / name, EX / "results" / f"{d.name}_{name}")
    print(f"exported {count} sample task packages and the result logs to {EX}")


if __name__ == "__main__":
    main([Path(a) for a in sys.argv[1:]])
