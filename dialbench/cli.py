"""Command line: generate | verify | run | repro."""

from __future__ import annotations

import json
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
def generate(scale: str = typer.Option("smoke", help="smoke (50), slice (200) or full (1710)."),
             seed: int = typer.Option(0, help="Base seed."), out: Path = OUT) -> None:
    """Build the task set from seeds."""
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
    if not pipeline.gates_pass(m):
        typer.echo("DB-E101: quality gate failed (see rejections.jsonl for every dropped or disagreeing task)", err=True)
        raise typer.Exit(1)


@app.command()
def run(model: str = typer.Option("mock", help="Only `mock` exists in Step 1."), out: Path = OUT) -> None:
    """Ask a model the questions and print an accuracy table."""
    _need(out, "verification.jsonl", "run `python -m dialbench verify` first")
    try:
        res = pipeline.run_model(out, model)
    except ValueError as e:
        _fail("DB-E003", str(e), "use `--model mock`")
        return
    typer.echo(f"model {model}: evaluated {res['evaluated']} verified tasks (unparseable replies: {res['unparseable']})")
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


def main() -> None:  # pragma: no cover
    sys.exit(app())
