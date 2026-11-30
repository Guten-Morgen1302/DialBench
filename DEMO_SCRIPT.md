# Demo script (2 to 3 minutes, terminal only, no API key needed)

Record one terminal window with a large font. Everything below runs offline. Run each command once beforehand so imports are warm.

| Time | Say | Run |
|---|---|---|
| 0:00 | "DialBench turns one chart into a difficulty dial and measures where a vision model breaks. Every answer is checked from the pixels." | `python -m dialbench --help` |
| 0:15 | "Generate paired charts: same data and question, one knob changed. Here, 5 bases per knob." | `python -m dialbench generate --suite knobs --bases 5 --out demo_knobs` |
| 0:35 | "A verifier that never sees the answer re-derives it from the image. Gate: 99% agreement, at most 15% rejected." | `python -m dialbench verify --out demo_knobs` |
| 1:00 | "The verifier can fail on purpose. Shift the axis ticks and it must catch it." | `python -m pytest tests/test_verify.py -q -k fault` |
| 1:15 | "Deceptive family: same data, truncated axis. The picture lies, the answer does not." | `python -m dialbench generate --suite deceptive --bases 5 --out demo_dec` then `python -m dialbench verify --out demo_dec` |
| 1:40 | "The suite reproduces from seeds." | `python -m dialbench repro --out demo_dec` |
| 1:55 | "Run the offline mock model." | `python -m dialbench run --model mock --out demo_knobs` then the same for `demo_dec` |
| 2:15 | "One self-contained HTML file: heatmap, curves, the honest versus deceptive pair, paired McNemar with Holm." | `python -m dialbench report demo_knobs demo_dec --out demo_report.html --open` |
| 2:40 | "The real gemini-3.8-flash sweep is committed in examples/. Judges can rerun everything in Docker with no network." | `docker build -t dialbench .` then `docker run --rm dialbench` |

Notes for the recording:
- The offline demo report only has the synthetic mock curve (no paired tests, because the mock is not a real model). Open `examples/report.html` to show the real 30-base results, where most cells read "not testable at this n"; that is the intended honest behaviour, say so.
- The Docker run takes several minutes; show the start, cut to the final "done" line.
- Clean up afterwards: delete the `demo_*` folders and `demo_report.html`.
