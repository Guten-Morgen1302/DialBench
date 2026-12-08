"""FastAPI application. Stateless: every task is rebuilt from a signed (knob, level, seed, qtype) token."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from dialbench_web import benchmark, service, trace

NL = chr(10)


def _plain(o):
    """numpy scalars from the engine -> plain python"""
    if hasattr(o, "item"):
        return o.item()
    raise TypeError(type(o).__name__)


ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="DialBench API", version=service.ENGINE_VERSION, docs_url="/api/docs", openapi_url="/api/openapi.json")


def _build_info() -> dict:
    p = Path(__file__).parent / "build_info.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"commit": os.environ.get("VERCEL_GIT_COMMIT_SHA", "unknown"), "branch": "unknown"}


class GenerateIn(BaseModel):
    seed: int = Field(ge=0, le=service.SEED_MAX)
    knob: str = Field(max_length=32)
    level: int = Field(ge=0, le=4)
    qtype: str = Field("auto", max_length=16)


class TokenIn(BaseModel):
    token: str = Field(max_length=600)


class AnswerIn(TokenIn):
    answer: str = Field(max_length=80)


class EvaluateIn(TokenIn):
    model: str = Field("mock", max_length=16)


class ExecuteIn(BaseModel):
    seed: int = Field(ge=0, le=service.SEED_MAX)
    knob: str = Field(max_length=32)
    level: int = Field(ge=0, le=4)
    qtype: str = Field("auto", max_length=16)
    mode: str = Field("mock", max_length=16)
    phase: str = Field("full", max_length=16)
    answer: str | None = Field(None, max_length=80)


class CompareIn(BaseModel):
    seed: int = Field(ge=0, le=service.SEED_MAX)
    knob: str = Field(max_length=32)
    evaluate: str | None = Field(None, max_length=16)


@app.exception_handler(service.TaskError)
async def _task_error(_: Request, e: service.TaskError):
    return JSONResponse({"error": "invalid_task", "detail": str(e)}, status_code=422)


def _bundle_from_token(token: str) -> dict:
    knob, level, seed, qtype = service.read_token(token)
    return service.build_bundle(knob, level, seed, qtype)


@app.get("/health")
@app.get("/api/health")
def health():
    info = _build_info()
    return {"status": "ok", "app": "DialBench", "version": service.ENGINE_VERSION, "commit": info.get("commit"),
            "engine": "available", "models": [m["id"] for m in service.capabilities()["models"] if m["available"]],
            "token_secret_configured": service.secret_configured(), "runtime": "vercel" if os.environ.get("VERCEL") else "local"}


@app.get("/api/capabilities")
def capabilities():
    return service.capabilities()


@app.post("/api/tasks/generate")
def generate(body: GenerateIn):
    t0 = time.perf_counter()
    service.check_config(body.knob, body.level, body.seed, body.qtype)
    bundle = service.build_bundle(body.knob, body.level, body.seed, body.qtype)
    token = service.sign_token(body.knob, body.level, body.seed, body.qtype)
    out = service.public_task(bundle, token, benchmark.benchmark_ids())
    out["total_ms"] = round((time.perf_counter() - t0) * 1000)
    return out


@app.post("/api/tasks/verify")
def verify(body: TokenIn):
    return service.verify_bundle(_bundle_from_token(body.token))


@app.post("/api/tasks/answer")
def answer(body: AnswerIn):
    return service.answer_task(_bundle_from_token(body.token), body.answer)


@app.post("/api/tasks/evaluate")
def evaluate(body: EvaluateIn):
    bundle = _bundle_from_token(body.token)
    try:
        return service.evaluate_task(bundle, body.model, benchmark.replay_index())
    except PermissionError as e:
        return JSONResponse({"error": "model_unavailable", "detail": str(e)}, status_code=403)
    except Exception as e:  # noqa: BLE001  (a provider failure must not crash the app or leak details)
        if isinstance(e, service.TaskError):
            raise
        return JSONResponse({"error": "model_error", "detail": f"The model call failed ({type(e).__name__})."}, status_code=502)


@app.post("/api/execute/stream")
def execute_stream(body: ExecuteIn):
    if body.mode not in ("human", "mock", "replay", "gemini"):
        raise service.TaskError("mode must be human, mock, replay or gemini")
    if body.phase not in ("full", "challenge", "reveal"):
        raise service.TaskError("phase must be full, challenge or reveal")
    p = body.model_dump()
    if p["mode"] != "human":
        p["phase"] = "full"
    elif p["phase"] == "full":
        p["phase"] = "reveal"

    def gen():
        try:
            for ev in trace.execute(p, benchmark.benchmark_ids(), benchmark.replay_index()):
                yield json.dumps(ev, separators=(",", ":"), default=_plain) + NL
        except service.TaskError as e:
            yield json.dumps({"type": "done", "status": "failed", "error": str(e)}) + NL
        except Exception as e:  # noqa: BLE001  (never leak traces to the client)
            yield json.dumps({"type": "done", "status": "failed", "error": f"internal error ({type(e).__name__})"}) + NL

    return StreamingResponse(gen(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


@app.get("/api/benchmark/plan")
def benchmark_plan(n: int = 10):
    if n not in (10, 25, 50, 100):
        raise service.TaskError("n must be 10, 25, 50 or 100")
    return {"n": n, "tasks": benchmark.plan(n)}


@app.post("/api/tasks/compare")
def compare(body: CompareIn):
    from dialbench.knobs import LEVELS

    if body.knob not in service.ALL_KNOBS:
        raise service.TaskError(f"unknown difficulty dimension '{body.knob}'")
    t0 = time.perf_counter()
    rows = []
    for level in range(len(LEVELS[body.knob])):
        service.check_config(body.knob, level, body.seed, "auto")
        bundle = service.build_bundle(body.knob, level, body.seed, "auto")
        ver = service.verify_bundle(bundle, evidence_image=False)
        task = bundle["task"]
        row = {"level": level, "level_label": service.level_label(body.knob, level), "value": LEVELS[body.knob][level],
               "task_id": task["task_id"], "question": service.display_question(task["question"]),
               "qtype": task["question"]["qtype"], "truth": task["question"]["answer"],
               "image": service.data_url(bundle["png"]), "verification": {
                   "status": ver["status"], "reason": ver["reason"], "agrees": ver["agrees"],
                   "pixel_answer": ver["pixel_answer"], "margin_px": ver["evidence"]["margin_px"],
                   "degraded": ver["degraded"]},
               "visual_ratio": task["knob"].get("visual_ratio"), "evaluation": None}
        if body.evaluate in ("mock", "replay"):
            try:
                ev = service.evaluate_task(bundle, body.evaluate, benchmark.replay_index())
                row["evaluation"] = {k: ev[k] for k in ("model", "mode", "reply", "parsed", "verdict")}
            except service.TaskError as e:
                row["evaluation"] = {"error": str(e)}
        rows.append(row)
    return {"seed": body.seed, "knob": body.knob, "levels": rows, "total_ms": round((time.perf_counter() - t0) * 1000),
            "note": "Every level shares the base question and answer; only the difficulty setting changes."}


@app.get("/api/benchmark/results")
def benchmark_results():
    return benchmark.summary()


@app.exception_handler(Exception)
async def _unhandled(_: Request, e: Exception):
    return JSONResponse({"error": "internal_error", "detail": "Unexpected server error."}, status_code=500)
