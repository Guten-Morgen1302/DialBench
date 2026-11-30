# Runbook

## Run modes

| Mode | Command | Needs | Cost |
|---|---|---|---|
| Smoke check | `generate --suite knobs --bases 5`, `verify`, `run --model mock`, `report` | nothing | none |
| Full offline suite | `generate --suite knobs` (30 bases, about 35 s), `verify`, `repro` | nothing | none |
| Judge run | `docker build -t dialbench . && docker run --rm dialbench` | Docker | none |
| Real sweep | `run --model gemini --workers 5 --budget 8 --yes` | `.env` with key and model | real money, capped |

## Decision tree: a command failed

```mermaid
flowchart TD
    S["command exited non-zero"] --> E{"exit code"}
    E -->|1| G{"which command?"}
    G -->|verify| V["DB-E101: a gate failed.<br/>Read rejections.jsonl and the per-level table"]
    G -->|repro| R["DB-E102: manifest mismatch.<br/>See reproducibility.md"]
    E -->|2| U["usage or missing file.<br/>Read the DB-E00x message and its fix line"]
    E -->|3| P["spend cap reached.<br/>Rerun with a higher --budget; cached calls cost nothing"]
    E -->|4| A["provider or auth error.<br/>Check .env, model id, quota"]
```

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `python -m dialbench --help` crashes with `make_metavar() missing ... 'ctx'` | Old Typer with a newer Click in the same environment | Use a clean virtual environment ([setup](../development/setup.md)) |
| `BrokenProcessPool` when calling generation from your own script on Windows or macOS | Process pool re-imports the script | Wrap the script's entry code in `if __name__ == "__main__":` |
| `DB-E002: ... not found` | You skipped a step | Run `generate`, then `verify`, then `run`, as the fix line says |
| `DB-E101` quality gate failed | Agreement under 99% or rejection over 15%, overall or at one knob level | Open `rejections.jsonl`; the `reason` field says why. `TASK-LIMITED` levels need a larger margin or less extreme parameters |
| `DB-E102` manifest mismatch | Generator or library behavior differs from when the manifest was recorded, or the recorded hash was edited | Rerun `generate` and `verify` in a clean environment; compare versions ([reproducibility](reproducibility.md)) |
| `DB-E003` provider not supported | Only `gemini` and `mock` exist | Use `--model gemini` or `--model mock` |
| `DB-E004` no Gemini model | `GEMINI_MODEL` is empty | Set it in `.env` or pass `--model gemini:<id>` |
| `DB-E005` refusing to spend | Non-interactive run without `--yes` | Add `--yes` after checking the budget |
| `DB-E201` (exit 4) | Missing or rejected key, unknown model (HTTP 404), rejected request | Check `GEMINI_API_KEY` and `GEMINI_MODEL`; the message names the variable and never prints the key |
| Many `failed_call` verdicts | Rate limiting (429) or server errors after two retries | Lower `--workers`; rerun the same command (completed calls are cached) |
| Many `truncated` verdicts | Replies cut off by the token limit (thinking tokens count) | Raise `--max-tokens`. This changes the cache key, so affected calls are re-asked and paid for |
| Exit 3 `PARTIAL` | Spend cap reached | Raise `--budget` and rerun; cached calls are not charged again |
| Report says "No real-model results found" | No `results_gemini.jsonl` in the directories you passed | Run a real model first, or accept the mock-only report |
| Docker run leaves no `report.html` on the host | The file is inside the container | Mount a folder: `-v "$PWD/out:/out" -e OUT=/out` |
| First run is slow | matplotlib builds its font cache once | Run once more; in Docker `MPLCONFIGDIR` is already set |

## Routine procedures

### Run a real sweep safely

1. `generate`, `verify` (confirm the gates pass) and `repro` first, offline.
2. Check [cost and limits](cost-and-limits.md): budget, price table validity date.
3. Do a small trial: `run --model gemini --limit 25 --budget 1`.
4. Run the full sweep with `--workers 5 --budget <cap>`. Progress prints every 25 tasks.
5. Read the summary: `failed_calls`, `verdicts` and the accuracy tables. Then `report`.

### Resume after an interruption

Run the **same command** again. Completed calls are served from `cache.sqlite` at zero cost; only missing calls are made.

### Reproduce a published suite

```bash
python -m dialbench generate --suite knobs --out out_knobs
python -m dialbench verify --out out_knobs
python -m dialbench repro --out out_knobs
# manifest sha256 14588f9a52955d30  (the documented value for 30 bases, seed 0)
```

### Clean up

Delete `demo_*`, `out_*`, `dialbench_out` and generated reports; they are git-ignored and safe to remove ([database lifecycle](../database/README.md#lifecycle-and-cleanup)).

Related: [CLI reference](../api/cli-reference.md), [cost and limits](cost-and-limits.md).
