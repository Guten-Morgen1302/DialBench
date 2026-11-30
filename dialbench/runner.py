"""Real-model runner: cached, spend-capped, and honest about failures."""

from __future__ import annotations

import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from dialbench.cache import Cache, cache_key, request_hash
from dialbench.normalize import parse_answer, parse_number, score
from dialbench.pipeline import _read_jsonl, _write_jsonl
from dialbench.providers import ADAPTER_VERSION, DEFAULT_PRICES, AuthConfigError, ProviderError, TransientError, call_cost
from dialbench.verify import axis_span, ratio_tolerance


def run_real(out: Path, adapter, limit: int | None, budget: float, repeat_index: int = 0,
             temperature: float = 0.0, max_tokens: int = 2048, prices: dict = DEFAULT_PRICES,
             on_progress=None, workers: int = 1) -> dict:
    """Cache and spend accounting stay on this thread; only adapter.call runs in the pool.
    Each in-flight call holds a reserved cost, so concurrency cannot overshoot the budget."""
    tasks = {t["task_id"]: t for t in _read_jsonl(out / "tasks.jsonl")}
    verified = [v for v in _read_jsonl(out / "verification.jsonl") if v["status"] == "ok" and v["agree"] is True]
    if limit is not None:
        verified = verified[:limit]
    cache = Cache(out / "cache.sqlite")
    slots: list = [None] * len(verified)
    calls, hits, failures = 0, 0, 0
    in_tok = out_tok = 0
    spent_new = 0.0
    partial = False
    abort: str | None = None
    pending: dict = {}  # future -> (index, task, key, reserved)
    reserved = 0.0
    done_count = 0

    def finish(idx: int, t: dict, text: str, i_t: int, o_t: int, fin, cached: bool) -> None:
        nonlocal in_tok, out_tok, done_count
        q = t["question"]
        in_tok += i_t
        out_tok += o_t
        verdict = score(q, q["answer"], text, t["spec"]["labels"], axis_span(t["sidecar"]))
        if verdict == "unparseable" and fin == "MAX_TOKENS":
            verdict = "truncated"  # the reply was cut off by the token limit, not a visual mistake
        if not text.strip():
            verdict = "empty_reply"
        slots[idx] = {"task_id": t["task_id"], "qtype": q["qtype"], "n": len(t["spec"]["labels"]),
                      "verdict": verdict, "cached": cached, "input_tokens": i_t, "output_tokens": o_t,
                      "reply": text[:300]}
        visual = (t.get("knob") or {}).get("visual_ratio")
        if verdict == "wrong" and visual is not None and q["qtype"] == "ratio":
            num = parse_number(parse_answer(text) or "")
            slots[idx]["fooled"] = bool(num is not None and abs(num - visual) <= ratio_tolerance(visual))
        done_count += 1
        if on_progress:
            on_progress(done_count, len(verified))

    def settle(fut) -> None:
        nonlocal calls, failures, spent_new, reserved, abort
        idx, t, key, res_cost = pending.pop(fut)
        reserved -= res_cost
        try:
            resp = fut.result()
        except AuthConfigError as e:
            abort = abort or f"{e.code}: {e}"
            return
        except TransientError:
            failures += 1
            slots[idx] = {"task_id": t["task_id"], "qtype": t["question"]["qtype"], "n": len(t["spec"]["labels"]),
                          "verdict": "failed_call", "cached": False}
            return
        except ProviderError as e:
            abort = abort or f"{e.code}: {e}"
            return
        calls += 1
        cost = call_cost(resp, prices)
        spent_new += cost
        cache.put(key, adapter.model, repeat_index, resp.text, resp.input_tokens, resp.output_tokens, cost, resp.finish_reason)
        finish(idx, t, resp.text, resp.input_tokens, resp.output_tokens, resp.finish_reason, False)

    pool = ThreadPoolExecutor(max_workers=max(1, workers))
    try:
        for idx, v in enumerate(verified):
            if abort:
                break
            t = tasks[v["task_id"]]
            q = t["question"]
            image = (out / t["image"]).read_bytes()
            prompt = q["text"]
            key = cache_key(request_hash(prompt, image, adapter.model), ADAPTER_VERSION, temperature, max_tokens, repeat_index)
            row = cache.get(key)
            if row is not None:
                hits += 1
                finish(idx, t, row["text"], row["input_tokens"], row["output_tokens"], row["finish_reason"], True)
                continue
            while len(pending) >= max(1, workers) or (pending and not calls):  # first call runs alone: learn the real cost
                settle(next(as_completed(list(pending))))
            if abort:
                break
            # reserve the estimated cost before dispatch (average so far, else a high default)
            est = (spent_new / calls) if calls else (3000 * prices["input_per_mtok"] + 2000 * prices["output_per_mtok"]) / 1e6
            if cache.total_spend() + reserved + est > budget:
                partial = True
                break
            reserved += est
            pending[pool.submit(adapter.call, prompt, image, temperature, max_tokens)] = (idx, t, key, est)
        for fut in list(pending):
            settle(fut)
        total = cache.total_spend()
    finally:
        pool.shutdown(wait=True)
        cache.close()
    results = [s for s in slots if s is not None]
    _write_jsonl(out / f"results_{adapter.name}.jsonl", results)

    def table(key: str) -> dict:
        agg: dict = defaultdict(lambda: [0, 0])
        for r in results:
            if r["verdict"] in ("correct", "wrong"):
                agg[str(r[key])][0] += r["verdict"] == "correct"
                agg[str(r[key])][1] += 1
        return {k: tuple(v) for k, v in sorted(agg.items())}

    n_new = calls
    return {"tasks": len(verified), "evaluated": len(results), "new_calls": n_new, "cache_hits": hits,
            "failed_calls": failures, "spend_new": spent_new, "spend_total_in_cache": total,
            "avg_input_tokens": in_tok / max(1, len(results) - failures), "avg_output_tokens": out_tok / max(1, len(results) - failures),
            "avg_cost_per_new_call": (spent_new / n_new) if n_new else None,
            "verdicts": {k: sum(r["verdict"] == k for r in results) for k in sorted({r["verdict"] for r in results})},
            "by_question_type": table("qtype"), "results": results, "by_n_categories": table("n"), "partial": partial, "abort": abort}
