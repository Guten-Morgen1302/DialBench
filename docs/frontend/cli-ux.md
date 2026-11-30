# CLI output design

The CLI is the main interface, so its output is designed to be read by a person and pasted into a report.

## Principles

| Principle | In practice |
|---|---|
| **Summary first, detail after** | `verify` prints counts and the two gate numbers on the first lines, then the per-level table, then the pairs |
| **Targets next to the numbers** | `agreement 100.00% (target 99%)` and `rejection 0.00% (cap 15%)` so a pass or fail is visible without remembering the thresholds |
| **Plain, aligned text** | No ANSI colors in command output; fixed-width tables that survive copy and paste, logs and CI |
| **Say what you excluded** | `dropped`, `disagreements`, intention-to-treat agreement and per-level `degraded` agreement are always shown |
| **Tag, do not hide** | A level the verifier cannot read well is printed with `TASK-LIMITED` instead of being silently removed |
| **Errors that tell you what to do** | A stable code, what happened, and a `fix:` line |
| **Never spend by surprise** | Real-model runs print a worst-case estimate and ask for confirmation; a non-interactive run needs `--yes` |

## Output tour

<p align="center">
  <img src="../assets/terminal-verify-summary.png" alt="verify: summary lines" width="80%">
</p>
<p align="center">
  <img src="../assets/terminal-verify-table.png" alt="verify: per-level table and pairs" width="80%">
</p>

The columns of the per-level table:

| Column | Meaning |
|---|---|
| `gen`, `drop` | Tasks generated and dropped at this knob level |
| `reject` | Rejection rate (`drop / gen`) |
| `agree` | Verifier agreement over answered tasks (gate: clean twin or direct verification) |
| `degraded` | Agreement of the tolerant reader on the image the model actually sees |
| `margin px` | Median pixel gap behind top-two decisions (gate: 4.5 px of 600) |
| `tag` | `TASK-LIMITED` when degraded agreement is under 95% or the margin is under the gate |

## Errors

```text
DB-E002: demo_knobs\tasks.jsonl not found
  fix: generate and run a model first
```

Always on stderr, always with a code from [the CLI reference](../api/cli-reference.md#error-messages), always with a concrete next step.

## Progress and confirmation

- Real-model runs print a progress line every 25 tasks (`  25/750`).
- Before spending: `about to call <model> for up to N tasks; worst-case estimate $X (assumed prices), cap $Y`, followed by `continue? [y/N]` unless `--yes` is given. (The estimate assumes 200 tasks when `--limit` is omitted; see [cost and limits](../operations/cost-and-limits.md#known-caveats).)
- After a run: calls, cache hits, failed calls, verdict counts, average tokens, new spend and accuracy tables.

## Help

`python -m dialbench --help` lists the five commands; each command has `--help` with its options and defaults (Typer's rich help).

<p align="center">
  <img src="../assets/terminal-help.png" alt="dialbench --help" width="80%">
</p>

Related: [CLI reference](../api/cli-reference.md), [runbook](../operations/runbook.md).
