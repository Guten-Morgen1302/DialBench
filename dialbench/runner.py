"""Real-model runner: cached, spend-capped, and honest about failures."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from dialbench.cache import Cache, cache_key, request_hash
from dialbench.normalize import score
from dialbench.pipeline import _read_jsonl, _write_jsonl
from dialbench.providers import ADAPTER_VERSION, DEFAULT_PRICES, AuthConfigError, ProviderError, TransientError, call_cost
from dialbench.verify import axis_span


def run_real(out: Path, adapter, limit: int | None, budget: float, repeat_index: int = 0,
             temperature: float = 0.0, max_tokens: int = 2048, prices: dict = DEFAULT_PRICES,
             on_progress=None) -> dict:
    tasks = {t["task_id"]: t for t in _read_jsonl(out / "tasks.jsonl")}
    verified = [v for v in _read_jsonl(out / "verification.jsonl") if v["status"] == "ok" and v["agree"] is True]
    if limit is not None:
        verified = verified[:limit]
    cache = Cache(out / "cache.sqlite")
    results, calls, hits, failures = [], 0, 0, 0
    in_tok = out_tok = 0
    spent_new = 0.0
    partial = False
    abort: str | None = None
    try:
        for v in verified:
            t = tasks[v["task_id"]]
            q = t["question"]
            image = (out / t["image"]).read_bytes()
            prompt = q["text"]
            key = cache_key(request_hash(prompt, image, adapter.model), ADAPTER_VERSION, temperature, max_tokens, repeat_index)
            row = cache.get(key)
            cached = row is not None
            if cached:
                hits += 1
                text, i_t, o_t, finish = row["text"], row["input_tokens"], row["output_tokens"], row["finish_reason"]
            else:
                # reserve the estimated cost of this call before dispatch (average so far, else a high default)
                est = (spent_new / calls) if calls else (3000 * prices["input_per_mtok"] + 2000 * prices["output_per_mtok"]) / 1e6
                if cache.total_spend() + est > budget:
                    partial = True
                    break
                try:
                    resp = adapter.call(prompt, image, temperature, max_tokens)
                except AuthConfigError as e:
                    abort = f"{e.code}: {e}"
                    break
                except TransientError:
                    failures += 1
                    results.append({"task_id": t["task_id"], "qtype": q["qtype"], "n": len(t["spec"]["labels"]),
                                    "verdict": "failed_call", "cached": False})
                    continue
                except ProviderError as e:
                    abort = f"{e.code}: {e}"
                    break
                calls += 1
                cost = call_cost(resp, prices)
                spent_new += cost
                cache.put(key, adapter.model, repeat_index, resp.text, resp.input_tokens, resp.output_tokens, cost, resp.finish_reason)
                text, i_t, o_t, finish = resp.text, resp.input_tokens, resp.output_tokens, resp.finish_reason
            in_tok += i_t
            out_tok += o_t
            verdict = score(q, q["answer"], text, t["spec"]["labels"], axis_span(t["sidecar"]))
            if verdict == "unparseable" and finish == "MAX_TOKENS":
                verdict = "truncated"  # the reply was cut off by the token limit, not a visual mistake
            if not text.strip():
                verdict = "empty_reply"
            results.append({"task_id": t["task_id"], "qtype": q["qtype"], "n": len(t["spec"]["labels"]),
                            "verdict": verdict, "cached": cached, "input_tokens": i_t, "output_tokens": o_t,
                            "reply": text[:300]})
            if on_progress:
                on_progress(len(results), len(verified))
        total = cache.total_spend()
    finally:
        cache.close()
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
            "by_question_type": table("qtype"), "by_n_categories": table("n"), "partial": partial, "abort": abort}
