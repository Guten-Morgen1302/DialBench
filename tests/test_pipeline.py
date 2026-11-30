import json
from pathlib import Path

import pytest

from dialbench import pipeline


@pytest.fixture(scope="module")
def out(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("slice")
    pipeline.generate(path, 40, seed0=0)
    return path


def test_generate_writes_tasks_and_images(out):
    rows = [json.loads(x) for x in (out / "tasks.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 40
    assert all((out / r["image"]).exists() for r in rows)


def test_verify_metrics_and_gates(out):
    m = pipeline.verify_all(out)["metrics"]
    assert m["generated"] == 40 and m["disagreements"] == 0
    assert m["agreement"] >= 0.99 and m["rejection_rate"] <= 0.15
    assert pipeline.gates_pass(m)
    assert m["itt_agreement"] <= m["agreement"]


def test_drops_never_change_the_spec_answer(out):
    tasks = {json.loads(x)["task_id"]: json.loads(x) for x in (out / "tasks.jsonl").read_text(encoding="utf-8").splitlines()}
    for line in (out / "rejections.jsonl").read_text(encoding="utf-8").splitlines():
        rej = json.loads(line)
        assert rej["spec_answer"] == tasks[rej["task_id"]]["question"]["answer"]


def test_mock_model_table_covers_only_verified_tasks(out):
    pipeline.verify_all(out)
    res = pipeline.run_model(out, "mock")
    m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))["metrics"]
    assert res["evaluated"] == m["answered"] - m["disagreements"]
    assert res["unparseable"] == 0


def test_repro_matches_and_detects_tampering(out):
    pipeline.verify_all(out)
    ok, recorded, fresh = pipeline.repro(out)
    assert ok and recorded == fresh
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    manifest["tasks_sha256"] = "0" * 64
    (out / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    ok2, _, _ = pipeline.repro(out)
    assert not ok2
