"""Mutation check: break the verifier and scorer on purpose, one change at a time, in a scratch copy of the repo,
and confirm the test suite notices. A mutant that survives means a gap in the tests. Offline; writes
validation/mutation_results.json. Usage: python scripts/mutation_check.py"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ["tests/test_verify.py", "tests/test_normalize.py", "tests/test_deceptive.py", "tests/test_knobs.py",
         "tests/test_pipeline.py", "tests/test_verifier_gaps.py"]

MUTANTS = [
    ("verify.py", 'if not any(abs(r - t["y_px"]) <= TICK_MATCH_PX for r in rows):\n            return VerifyResult("axis_mismatch", "tick_mismatch")',
     "if False:\n            return VerifyResult(\"axis_mismatch\", \"tick_mismatch\")", "tick positions no longer cross-checked against pixels"),
    ("verify.py", "if not (base[0] - BASELINE_TOL_PX <= zero_row <= base[1] + BASELINE_TOL_PX):", "if False:",
     "lowest tick no longer required to sit on the detected baseline"),
    ("verify.py", "if not (base[0] - BASELINE_TOL_PX <= bottom <= base[1]):", "if False:",
     "bars no longer required to end on the baseline"),
    ("verify.py", "MARGIN_FRACTION = 0.0075", "MARGIN_FRACTION = 0.0", "ambiguity gate switched off"),
    ("verify.py", 'return t0["value"] + (t0["y_px"] - top_row)', 'return 0.0 + (t0["y_px"] - top_row)',
     "calibration assumes the axis starts at zero (breaks truncated axes)"),
    ("verify.py", "round(recovered[a] / recovered[b], 4)", "round(heights[a] / heights[b], 4)",
     "ratio taken from bar heights instead of axis-calibrated values (the deceptive-chart trap)"),
    ("verify.py", "return max(0.02 * abs(truth), 0.005 * span)", "return 1e9", "numeric tolerance made infinite"),
    ("verify.py", "return abs(float(verifier_answer) - float(truth)) <= ratio_tolerance(float(truth))\n    if question[\"qtype\"] == \"read_value\":",
     "return True\n    if question[\"qtype\"] == \"read_value\":", "ratio agreement always true"),
    ("verify.py", "(0.5 if tolerant else 0.99)", "(0.5 if tolerant else 0.5)", "strict mode accepts bars crossed by clutter"),
    ("normalize.py", 'return "correct" if lab == truth else "wrong"', 'return "correct"', "scorer marks every label answer correct"),
    ("normalize.py", 'return "correct" if abs(num - float(truth)) <= numeric_tolerance(float(truth), span) else "wrong"',
     'return "correct"', "scorer marks every numeric answer correct"),
    ("questions.py", "q[\"answer\"] = labels[max(range(len(values)), key=lambda i: values[i])]",
     "q[\"answer\"] = labels[min(range(len(values)), key=lambda i: values[i])]", "ground truth for 'highest' computed as 'lowest'"),
]


def run_mutant(i: int, fname: str, old: str, new: str, desc: str) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copytree(ROOT / "dialbench", work / "dialbench")
        shutil.copytree(ROOT / "tests", work / "tests")
        shutil.copy(ROOT / "pyproject.toml", work / "pyproject.toml")
        target = work / "dialbench" / fname
        text = target.read_text(encoding="utf-8")
        if text.count(old) != 1:
            return {"id": i, "file": fname, "description": desc, "result": "NOT APPLIED (pattern not found once)"}
        target.write_text(text.replace(old, new), encoding="utf-8", newline="\n")
        t0 = time.time()
        r = subprocess.run([sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *TESTS],
                           cwd=work, capture_output=True, text=True, env={**__import__("os").environ, "PYTHONPATH": str(work)})
        failing = [ln for ln in r.stdout.splitlines() if ln.startswith("FAILED")][:1]
        return {"id": i, "file": fname, "description": desc, "result": "killed" if r.returncode != 0 else "SURVIVED",
                "caught_by": failing[0].split(" - ")[0].replace("FAILED ", "") if failing else None,
                "seconds": round(time.time() - t0, 1)}


def main() -> None:
    results = []
    for i, m in enumerate(MUTANTS, 1):
        res = run_mutant(i, *m)
        results.append(res)
        print(f"M{i:02d} {res['result']:<9} {res['description']}  [{res.get('caught_by')}]", flush=True)
    killed = sum(r["result"] == "killed" for r in results)
    print(f"\n{killed}/{len(results)} mutants killed")
    out = ROOT / "validation"
    out.mkdir(exist_ok=True)
    (out / "mutation_results.json").write_text(json.dumps({"killed": killed, "total": len(results), "mutants": results}, indent=2),
                                               encoding="utf-8", newline="\n")
    sys.exit(0 if killed == len(results) else 1)


if __name__ == "__main__":
    main()
