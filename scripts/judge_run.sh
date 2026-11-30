#!/bin/sh
# Offline end-to-end check: tests, reproducibility of every suite, mock model, and the HTML report.
# Zero network calls. Writes to $OUT (default /tmp/dialbench_judge). Exit code is non-zero on any failure.
set -eu
OUT="${OUT:-/tmp/dialbench_judge}"
rm -rf "$OUT" && mkdir -p "$OUT"

echo "== 1/5 unit and integration tests =="
python -m pytest -q

echo "== 2/5 Step 1 slice: generate, verify (gate: agreement >= 99%, rejection <= 15%), repro =="
python -m dialbench generate --scale slice --out "$OUT/slice"
python -m dialbench verify --out "$OUT/slice"
python -m dialbench repro --out "$OUT/slice"

echo "== 3/5 difficulty knobs (660 tasks) and deceptive bars (90 tasks) =="
python -m dialbench generate --suite knobs --out "$OUT/knobs"
python -m dialbench verify --out "$OUT/knobs"
python -m dialbench repro --out "$OUT/knobs"
python -m dialbench generate --suite deceptive --out "$OUT/deceptive"
python -m dialbench verify --out "$OUT/deceptive"
python -m dialbench repro --out "$OUT/deceptive"

echo "== 4/5 mock model (offline, deterministic) =="
python -m dialbench run --model mock --out "$OUT/knobs"
python -m dialbench run --model mock --out "$OUT/deceptive"

echo "== 5/5 offline HTML report =="
python -m dialbench report "$OUT/knobs" "$OUT/deceptive" --out "$OUT/report.html"
echo "done: $OUT/report.html"
