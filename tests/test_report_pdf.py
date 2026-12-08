"""PDF report: built only from the trace the browser collected; real PDF, real numbers, no secrets, honest partial/empty handling."""

import gzip
import io
import json
import os

os.environ["DIALBENCH_ENABLE_MOCK"] = "1"
os.environ.setdefault("DIALBENCH_SECRET", "test-secret-for-report")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

pypdf = pytest.importorskip("pypdf")

from app import app  # noqa: E402
from dialbench_web import report  # noqa: E402

c = TestClient(app)


def run(seed=4003, knob="clutter", level=2, mode="replay", **extra):
    r = c.post("/api/execute/stream", json={"seed": seed, "knob": knob, "level": level, "mode": mode, **extra})
    return [json.loads(x) for x in r.text.splitlines() if x.strip()]


def pdf_text(data: bytes) -> tuple[int, str]:
    rd = pypdf.PdfReader(io.BytesIO(data))
    return len(rd.pages), "\n".join(p.extract_text() for p in rd.pages)


@pytest.fixture(scope="module")
def quick():
    ev = run()
    pdf, name = report.build({"kind": "quick", "tasks": [{"events": ev}]}, {"commit": "abc123def456"})
    return ev, pdf, name


def test_quick_report_is_a_real_pdf_with_the_actual_data(quick):
    ev, pdf, name = quick
    assert pdf[:5] == b"%PDF-" and name.startswith("DialBench_QuickRun_Seed4003_") and name.endswith(".pdf")
    pages, text = pdf_text(pdf)
    s = ev[-1]["summary"]
    assert pages >= 8
    for needle in (s["task_id"], s["spec_hash"], s["png_sha256"], "abc123def456", "Executive Summary", "Mathematical Computation",
                   "Detailed Execution Trace", "Reproducibility", "Conclusion and Limitations", f"Page {pages} of {pages}"):
        assert needle in text.replace("\n", ""), needle
    assert "RECORDED" in text and "NOT a fresh inference" in text.replace("\n", " ")
    assert "None x None" not in text and "(equation not renderable)" not in text


def test_math_uses_the_verifier_numbers_not_constants(quick):
    ev, pdf, _ = quick
    v = next(e["payload"] for e in ev if e.get("kind") == "verification")
    out = {b["label"]: b for b in v["bars"]}
    _, text = pdf_text(pdf)
    flat = text.replace("\n", " ")
    for b in v["bars"]:  # the recovered-results table carries each measured value
        assert b["label"] in flat and f"{b['height_px']} px" in flat
    assert str(v["calibration"]["y0"]).rstrip("0").rstrip(".") in flat or "528" in flat
    assert len(out) == len(v["bars"])


def test_chart_image_embedded_matches_engine_hash(quick):
    ev, pdf, _ = quick
    assert "matches the hash reported by the engine" in pdf_text(pdf)[1].replace("\n", " ")
    rd = pypdf.PdfReader(io.BytesIO(pdf))
    assert sum(len(p.images) for p in rd.pages) >= 1


def test_secrets_never_reach_the_pdf(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyFAKEKEYFAKEKEYFAKEKEYFAKEKEY12345")
    ev = run()
    for e in ev:
        if e.get("type") == "log" and e.get("stage") == "MODEL":
            e["msg"] = "leak test AIzaSyFAKEKEYFAKEKEYFAKEKEYFAKEKEY12345 and AQ.FAKEFAKEFAKEFAKEFAKEFAKEFAKEFAKEFAKE1234"
    pdf, _ = report.build({"kind": "quick", "tasks": [{"events": ev}]})
    text = pdf_text(pdf)[1].replace("\n", "")
    assert "AIzaSy" not in text and "AQ.FAKEFAKE" not in text and "[redacted]" in text


def test_benchmark_report_counts_and_partial_label():
    plan = c.get("/api/benchmark/plan?n=10&source=recorded").json()["tasks"]
    tasks = [{"events": run(t["seed"], t["knob"], t["level"], qtype=t["qtype"])} for t in plan[:6]]
    pdf, name = report.build({"kind": "benchmark", "mode": "replay", "tasks": tasks, "benchmark": {"n": 10, "source": "recorded", "dimension": "all", "elapsed_ms": 4200}})
    assert name.endswith("_PARTIAL.pdf") and "Benchmark_6Tasks" in name
    pages, text = pdf_text(pdf)
    flat = text.replace("\n", " ")
    assert "PARTIAL REPORT" in flat and "6 completed of 10 requested" in flat and "Task ledger" in flat and "Benchmark Analytics" in flat
    correct = sum(1 for t in tasks if t["events"][-1]["summary"]["verdict"] == "correct")
    assert f"{correct} of 6 evaluated tasks" in flat
    assert "No McNemar or Holm" not in flat  # recorded mode quotes the stored 750-task test, labelled as such
    assert "stored 750-task recorded benchmark" in flat


def test_verify_only_run_does_not_invent_model_results():
    ev = run(mode="none")
    pdf, name = report.build({"kind": "quick", "mode": "none", "tasks": [{"events": ev}]})
    flat = pdf_text(pdf)[1].replace("\n", " ")
    assert "No model was asked" in flat and "Complete raw model response" not in flat and "Estimated cost" not in flat


def test_rejected_and_live_blocked_tasks_are_reported_as_such(monkeypatch):
    for k in ("DIALBENCH_LIVE_GEMINI", "GEMINI_API_KEY", "GEMINI_MODEL"):
        monkeypatch.delenv(k, raising=False)
    ev = run(mode="gemini")  # blocked: no credentials; the trace says so and nothing is substituted
    pdf, _ = report.build({"kind": "quick", "mode": "gemini", "tasks": [{"events": ev}]})
    flat = pdf_text(pdf)[1].replace("\n", " ")
    assert "Live inference blocked" in flat and "LIVE (real Gemini inference)" in flat
    assert "CORRECT" not in flat.split("Live AI Model Evaluation")[1].split("Mathematical")[0]


def test_live_stub_shows_latency_tokens_cost_and_raw_reply(monkeypatch):
    from dialbench import providers
    from dialbench_web import service

    class Stub:
        model = "stub-model"

        def __init__(self, *a, **k):
            pass

        def call(self, text, png, temperature, max_tokens):
            return providers.ModelResponse("Reading the chart." + chr(10) + "ANSWER: Berry", 1234, 21, "stub-model", "STOP")

    for k, v in (("DIALBENCH_LIVE_GEMINI", "1"), ("GEMINI_API_KEY", "k-test"), ("GEMINI_MODEL", "stub-model")):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("DIALBENCH_LIVE_CODE", raising=False)
    monkeypatch.setattr(providers, "GeminiAdapter", Stub)
    service._GEMINI_CALLS.clear()
    ev = run(mode="gemini")
    s = ev[-1]["summary"]
    pdf, _ = report.build({"kind": "quick", "mode": "gemini", "tasks": [{"events": ev}]})
    flat = pdf_text(pdf)[1].replace("\n", " ")
    assert "Real Gemini API call" in flat and "1234 in / 21 out" in flat and "Reading the chart." in flat
    assert f"${s['live']['cost_usd']:.5f}" in flat and "chart image" in flat and "ground truth; verifier measurements" in flat


def test_endpoint_returns_pdf_gzip_and_rejects_bad_input(quick):
    ev, _, _ = quick
    body = json.dumps({"kind": "quick", "tasks": [{"events": ev}]}).encode()
    r = c.post("/api/report/pdf", content=body, headers={"content-type": "application/json"})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content[:5] == b"%PDF-"
    assert 'filename="DialBench_QuickRun_Seed4003_' in r.headers["content-disposition"] and r.headers["cache-control"] == "no-store"
    rz = c.post("/api/report/pdf", content=gzip.compress(body), headers={"content-type": "application/json", "content-encoding": "gzip"})
    assert rz.status_code == 200 and rz.content[:5] == b"%PDF-"
    for bad in (b"{}", b'{"tasks": []}', b'{"tasks": [{"events": []}]}', b"not json", b'{"tasks": [{"events": [1, 2]}]}'):
        assert c.post("/api/report/pdf", content=bad, headers={"content-type": "application/json"}).status_code == 422
    assert c.post("/api/report/pdf", content=b"junk", headers={"content-type": "application/json", "content-encoding": "gzip"}).status_code == 422
    assert c.post("/api/report/pdf", content=b"x" * 4_500_000, headers={"content-type": "application/json"}).status_code == 413
    bomb = gzip.compress(b" " * 30_000_000)
    assert c.post("/api/report/pdf", content=bomb, headers={"content-type": "application/json", "content-encoding": "gzip"}).status_code == 422


def test_human_flow_report_only_after_reveal_has_truth():
    ch = run(mode="human", phase="challenge")
    assert not any(e.get("kind") == "summary" for e in ch)
    with pytest.raises(report.ReportError):  # nothing measured yet: refuse rather than produce an empty report
        report.build({"kind": "quick", "tasks": [{"events": [e for e in ch if e["type"] != "artifact" or e["kind"] != "chart"]}]})
    rv = run(mode="human", phase="reveal", answer="Berry")
    pdf, _ = report.build({"kind": "quick", "mode": "human", "tasks": [{"events": ch[:-1] + [e for e in rv if e["type"] != "start"]}]})
    flat = pdf_text(pdf)[1].replace("\n", " ")
    assert "HUMAN" in flat and "A human typed the answer" in flat
