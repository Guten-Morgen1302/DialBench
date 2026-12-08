# The judge run

[`scripts/judge_run.sh`](../../scripts/judge_run.sh) is the single entry point of the container. It runs the whole offline evidence chain and exits non-zero on any failure (`set -eu`). Output goes to `$OUT` (default `/tmp/dialbench_judge`).

```mermaid
flowchart TD
    S([docker run]) --> A["1/5 pytest -q<br/>135 tests"]
    A --> B["2/5 slice: generate 200, verify, repro"]
    B --> C["3/5 knobs: generate 660, verify, repro<br/>deceptive: generate 90, verify, repro"]
    C --> D["4/5 mock model on knobs and deceptive"]
    D --> E["5/5 report.html"]
    E --> F(["done: /tmp/dialbench_judge/report.html"])
    A -.->|any failure| X(["non-zero exit"])
    B -.-> X
    C -.-> X
    D -.-> X
    E -.-> X
```

## What each stage proves

| Stage | Commands | What a pass means |
|---|---|---|
| 1/5 | `python -m pytest -q` | All 135 unit, integration, fault-injection, web API and PDF report tests pass |
| 2/5 | `generate --scale slice`, `verify`, `repro` | The Step 1 slice meets the gates (agreement at least 99%, rejection at most 15%) and reproduces |
| 3/5 | `generate --suite knobs` and `deceptive`, `verify`, `repro` | The 660 knob tasks and 90 deceptive tasks meet every per-level gate and reproduce from seeds |
| 4/5 | `run --model mock` | The offline model path works end to end on both suites |
| 5/5 | `report` | The single-file report builds from the run directories |

## Expected key lines

These are the real values printed by the run (the same hashes appear in `VALIDATION_EVIDENCE.md`):

```text
95 passed in 31.32s     # original 95-test run; the suite now has 135 tests, so the count differs
agreement 100.00% (target 99%)   intention-to-treat 95.50%   rejection 4.50% (cap 15%)    # slice
manifest sha256 6eb3940ee1eff4d1
repro OK: manifest 6eb3940ee1eff4d1 reproduced
manifest sha256 14588f9a52955d30                                                            # knobs
repro OK: manifest 14588f9a52955d30 reproduced
manifest sha256 75e0b4289e77b5f0                                                            # deceptive
repro OK: manifest 75e0b4289e77b5f0 reproduced
report written to /tmp/dialbench_judge/report.html (models: mock; real calls 0; est. spend $0.00)
done: /tmp/dialbench_judge/report.html
```

The slice suite reports 4.5% rejection by design: 9 of 200 tasks are dropped as ambiguous near-ties by the 0.75% margin gate, and agreement is 100% of the 191 answered tasks. The knob and deceptive suites drop none.

## If something fails

| Symptom | Likely cause | Action |
|---|---|---|
| Build fails while installing | no network at **build** time | Rebuild with network access |
| `pytest` reports a failure | environment drift (library versions) | Compare with `validation/pytest_log.txt`; open an issue with the log |
| `repro` says `DB-E102` | generator or library version differs from the one that recorded the manifest | See [reproducibility](../operations/reproducibility.md) |
| No `report.html` on the host | no volume mounted | Use `-v "$PWD/out:/out" -e OUT=/out` |

Related: [Docker](docker.md), [runbook](../operations/runbook.md).
