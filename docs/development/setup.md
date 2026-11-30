# Setup

## Requirements

- Python **3.11 or newer** (`requires-python = ">=3.11"`).
- Runtime dependencies (installed automatically): `httpx`, `matplotlib`, `numpy`, `pillow`, `typer`. Dev: `pytest`.
- Docker only if you want the judge image.
- A Gemini API key only if you want to run a real model.

## Install

Use a clean virtual environment:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m dialbench --help
```

> **Use a clean environment.** While preparing the demo video, `python -m dialbench --help` crashed in an existing Anaconda base environment that had an old Typer (0.9.0) next to a newer Click (error: `Parameter.make_metavar() missing 1 required positional argument: 'ctx'`). A fresh virtual environment with current Typer fixed it. The project does not pin Typer or Click versions.

## First run in two minutes

```bash
python -m dialbench generate --suite knobs --bases 5 --out demo_knobs
python -m dialbench verify --out demo_knobs
python -m dialbench run --model mock --out demo_knobs
python -m dialbench report demo_knobs --out demo_report.html --open
```

Expected: 110 tasks generated, agreement 100.00% with 0.00% rejection, a mock accuracy table, and a report that opens in your browser. Generation of 5 bases takes a few seconds; the full 30-base knob suite (660 tasks) takes about 35 s on a typical machine ([README](../../README.md)).

## Real model (optional)

```bash
cp .env.example .env        # then edit .env
```

`.env` holds two names: `GEMINI_API_KEY` and `GEMINI_MODEL`. The file is git-ignored; never commit a real key. Then:

```bash
python -m dialbench run --model gemini --out out_knobs --workers 5 --budget 8 --yes
```

Read [cost and limits](../operations/cost-and-limits.md) first. The run prints a cost estimate and enforces a hard cap with `--budget`.

## Platform notes

| Platform | Note |
|---|---|
| Windows | If you call generation or `repro` from your own script, guard it with `if __name__ == "__main__":` (process pool). Use Git Bash with `MSYS_NO_PATHCONV=1` for Docker volume mounts |
| macOS, Linux | No special steps |
| Headless servers | The renderer uses matplotlib's `Agg` backend and needs no display |

## Project layout

See the [repository map in the README](../../README.md#repository-map). Generated folders (`demo_*`, `out_*`, `dialbench_out`) are git-ignored.

## Cleaning up

```bash
rm -rf demo_knobs demo_dec demo_report.html dialbench_out
```

Related: [testing](testing.md), [contributing](contributing.md).
