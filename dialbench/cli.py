"""Command line: generate | verify | run | repro."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import typer

from dialbench import pipeline

app = typer.Typer(add_completion=False, no_args_is_help=True,
                  help="DialBench: a Visual Task Factory with a difficulty dial.")
OUT = typer.Option(Path("dialbench_out"), "--out", help="Output directory.")


def _fail(code: str, what: str, fix: str, exit_code: int = 2) -> None:
    typer.echo(f"{code}: {what}\n  fix: {fix}", err=True)
    raise typer.Exit(exit_code)


def _need(out: Path, name: str, hint: str) -> None:
    if not (out / name).exists():
        _fail("DB-E002", f"{out / name} not found", hint)


@app.command()
def generate(scale: str = typer.Option("smoke", help="smoke (50), slice (200) or full (1710); slice suite only."),
             suite: str = typer.Option("slice", help="slice (Step 1 bar charts) or knobs (every difficulty knob, paired)."),
             bases: int = typer.Option(pipeline.KNOB_BASES, help="Paired bases per knob; knobs suite only."),
             seed: int = typer.Option(0, help="Base seed."), out: Path = OUT) -> None:
    """Build the task set from seeds."""
    if suite in ("knobs", "deceptive"):
        rows = pipeline.generate_knobs(out, bases, seed, suite=suite)
        typer.echo(f"generated {len(rows)} {suite} tasks ({bases} paired bases per knob) in {out}")
        return
    if suite != "slice":
        _fail("DB-E001", f"unknown suite '{suite}'", "use `slice`, `knobs` or `deceptive`")
    if scale not in pipeline.SCALES:
        _fail("DB-E001", f"unknown scale '{scale}'", f"use one of {', '.join(pipeline.SCALES)}")
    count = pipeline.SCALES[scale]
    pipeline.generate(out, count, seed)
    typer.echo(f"generated {count} tasks in {out}")


@app.command()
def verify(out: Path = OUT) -> None:
    """Re-derive every answer from the pixels and report agreement."""
    _need(out, "tasks.jsonl", "run `python -m dialbench generate` first")
    manifest = pipeline.verify_all(out)
    m = manifest["metrics"]
    typer.echo(f"generated {m['generated']}  dropped {m['dropped']}  answered {m['answered']}  "
               f"disagreements {m['disagreements']}")
    typer.echo(f"agreement {m['agreement']:.2%} (target 99%)   intention-to-treat {m['itt_agreement']:.2%}   "
               f"rejection {m['rejection_rate']:.2%} (cap 15%)")
    typer.echo(f"manifest sha256 {manifest['tasks_sha256'][:16]}")
    if m["by_knob_level"]:
        typer.echo("\nper knob level (gate = clean-twin or direct verification; degraded = verifier on the image the model sees):")
        typer.echo(f"  {'knob':<17}{'lvl':<4}{'gen':>4}{'drop':>5}{'reject':>8}{'agree':>8}{'degraded':>10}{'margin px':>11}  tag")
        for knob, levels in m["by_knob_level"].items():
            for lvl, c in levels.items():
                med = "-" if c["median_margin_px"] is None else f"{c['median_margin_px']:.1f}"
                tag = "TASK-LIMITED" if c["task_limited"] else ""
                typer.echo(f"  {knob:<17}{lvl:<4}{c['generated']:>4}{c['dropped']:>5}{c['rejection_rate']:>8.1%}"
                           f"{c['agreement']:>8.1%}{c['degraded_agreement']:>10.1%}{med:>11}  {tag}")
        typer.echo("\npairs (each level vs its level-0 task on the same base):")
        for knob, levels in m["pairs"].items():
            cells = "  ".join(f"L{lvl}: {c['usable']}/{c['pairs']} usable" for lvl, c in levels.items())
            typer.echo(f"  {knob:<17}{cells}")
    if not pipeline.gates_pass(m):
        typer.echo("DB-E101: quality gate failed (see rejections.jsonl for every dropped or disagreeing task)", err=True)
        raise typer.Exit(1)


def _knob_table(res: dict, out: Path) -> None:
    meta = {t["task_id"]: t["knob"] for t in pipeline._read_jsonl(out / "tasks.jsonl") if t.get("knob")}
    agg: dict = {}
    for r in res["results"]:
        k = meta.get(r["task_id"])
        if k and r["verdict"] in ("correct", "wrong"):
            c = agg.setdefault((k["name"], k["level"]), [0, 0, 0])
            c[0] += r["verdict"] == "correct"
            c[1] += 1
            c[2] += bool(r.get("fooled"))
    if agg:
        typer.echo("accuracy by knob level (level 0 = easiest; unparseable/truncated/failed excluded, see verdicts):")
        for (name, lvl), (c, n, fooled) in sorted(agg.items()):
            extra = f"  (wrong answers that match the misleading picture: {fooled})" if name == "deception" else ""
            typer.echo(f"  {name:<17} L{lvl}  {c:>3}/{n:<3} {c / n:.1%}{extra}")


def _table(res: dict) -> None:
    typer.echo("accuracy by question type:")
    for k, (c, n) in res["by_question_type"].items():
        typer.echo(f"  {k:<12} {c:>4}/{n:<4} {c / n:.1%}")
    typer.echo("accuracy by number of categories:")
    for k, (c, n) in res["by_n_categories"].items():
        typer.echo(f"  {k:<12} {c:>4}/{n:<4} {c / n:.1%}")


def _run_real(model: str, out: Path, limit: int | None, budget: float, repeat: int, yes: bool, max_tokens: int,
              workers: int = 1) -> None:
    from dialbench import env, providers, runner
    env.load_dotenv()
    provider, _, model_id = model.partition(":")
    if provider != "gemini":
        _fail("DB-E003", f"provider '{provider}' is not supported yet", "use `--model gemini` or `--model mock`")
    model_id = model_id or os.environ.get("GEMINI_MODEL", "")
    if not model_id:
        _fail("DB-E004", "no Gemini model chosen", "set GEMINI_MODEL in .env or pass `--model gemini:<id>`")
    try:
        adapter = providers.GeminiAdapter(model_id, os.environ.get("GEMINI_API_KEY", ""))
    except providers.AuthConfigError as e:
        typer.echo(f"{e.code}: {e}\n  fix: set GEMINI_API_KEY in .env or the environment", err=True)
        raise typer.Exit(4)
    n_tasks = limit if limit is not None else 200
    est = n_tasks * (3000 * providers.DEFAULT_PRICES["input_per_mtok"] + 2000 * providers.DEFAULT_PRICES["output_per_mtok"]) / 1e6
    typer.echo(f"about to call {model_id} for up to {n_tasks} tasks; worst-case estimate ${est:.2f} (assumed prices), cap ${budget:.2f}")
    if not yes:
        if not sys.stdin.isatty():
            _fail("DB-E005", "refusing to spend without confirmation in a non-interactive run", "pass --yes")
        if not typer.confirm("continue?"):
            raise typer.Exit(2)
    res = runner.run_real(out, adapter, limit, budget, repeat, max_tokens=max_tokens, workers=workers, on_progress=lambda i, n: typer.echo(f"  {i}/{n}") if i % 25 == 0 else None)
    typer.echo(f"model {model_id}: evaluated {res['evaluated']}/{res['tasks']}  new calls {res['new_calls']}  cache hits {res['cache_hits']}  "
               f"failed calls {res['failed_calls']}  verdicts {res['verdicts']}")
    typer.echo(f"tokens per call (avg): input {res['avg_input_tokens']:.0f}, output {res['avg_output_tokens']:.0f}; "
               f"new spend ${res['spend_new']:.4f} (assumed prices); cache total ${res['spend_total_in_cache']:.4f}")
    _table(res)
    _knob_table(res, out)
    if res["abort"]:
        typer.echo(f"{res['abort']}\n  fix: check GEMINI_API_KEY and GEMINI_MODEL; rerun the same command (cached calls are not charged again)", err=True)
        raise typer.Exit(4)
    if res["partial"]:
        typer.echo("PARTIAL: spend cap reached; rerun with a higher --budget (cached calls are not charged again)", err=True)
        raise typer.Exit(3)


@app.command()
def run(model: str = typer.Option("mock", help="`mock` or `gemini[:model-id]` (key and model from .env)."),
        limit: int = typer.Option(None, help="Only the first N verified tasks."),
        budget: float = typer.Option(50.0, help="Hard spend cap in USD."),
        repeat: int = typer.Option(0, help="Repeat index (part of the cache key)."),
        max_tokens: int = typer.Option(8192, help="Output token limit (thinking tokens count)."),
        workers: int = typer.Option(1, help="Concurrent real-model calls (spend cap still enforced)."),
        yes: bool = typer.Option(False, "--yes", help="Skip the spend confirmation."), out: Path = OUT) -> None:
    """Ask a model the questions and print an accuracy table."""
    _need(out, "verification.jsonl", "run `python -m dialbench verify` first")
    if model != "mock":
        _run_real(model, out, limit, budget, repeat, yes, max_tokens, workers)
        return
    try:
        res = pipeline.run_model(out, model)
    except ValueError as e:
        _fail("DB-E003", str(e), "use `--model mock`")
        return
    typer.echo(f"model {model}: evaluated {res['evaluated']} verified tasks (unparseable replies: {res['unparseable']})")
    if res["by_knob_level"]:
        typer.echo("accuracy by knob level (level 0 = easiest / reference):")
        for k, (c, n) in res["by_knob_level"].items():
            typer.echo(f"  {k:<22} {c:>4}/{n:<4} {c / n:.1%}")
    typer.echo("accuracy by question type:")
    for k, (c, n) in res["by_question_type"].items():
        typer.echo(f"  {k:<12} {c:>4}/{n:<4} {c / n:.1%}")
    typer.echo("accuracy by number of categories:")
    for k, (c, n) in res["by_n_categories"].items():
        typer.echo(f"  {k:<12} {c:>4}/{n:<4} {c / n:.1%}")


@app.command()
def repro(out: Path = OUT) -> None:
    """Regenerate from seeds and compare the manifest."""
    _need(out, "manifest.json", "run generate and verify first")
    ok, recorded, fresh = pipeline.repro(out)
    if ok:
        typer.echo(f"repro OK: manifest {fresh[:16]} reproduced")
        return
    typer.echo(f"DB-E102: manifest mismatch\n  recorded {recorded[:16]}\n  fresh    {fresh[:16]}", err=True)
    raise typer.Exit(1)


@app.command()
def report(dirs: list[Path] = typer.Argument(..., help="Run directories (knobs and/or deceptive suites)."),
           out: Path = typer.Option(Path("report.html"), help="Where to write the single-file offline report."),
           open_: bool = typer.Option(False, "--open", help="Open the report in the default browser.")) -> None:
    """Paired McNemar + Holm analysis and a single-file offline HTML report."""
    from dialbench import report as rep
    from dialbench.analyze import headline

    for d in dirs:
        _need(d, "tasks.jsonl", "generate and run a model first")
    res = rep.build_report(dirs, out)
    typer.echo(f"report written to {out} (models: {', '.join(res['models'])}; real calls {res['calls']}; est. spend ${res['cost']:.2f})")
    for m, cells in res["analyses"].items():
        if m == "mock":
            continue
        typer.echo(headline(m, cells))
    if open_:
        import webbrowser
        webbrowser.open(out.resolve().as_uri())


def main() -> None:  # pragma: no cover
    sys.exit(app())
