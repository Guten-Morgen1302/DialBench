# API

DialBench has no network API of its own. Its programmatic surfaces are:

| Surface | Document | Use it for |
|---|---|---|
| Command line | [cli-reference.md](cli-reference.md) | Running the pipeline: `generate`, `verify`, `run`, `repro`, `report` |
| Python modules | [python-api.md](python-api.md) | Generating tasks, verifying a chart or running the pipeline from your own code |
| Files on disk | [file-formats.md](file-formats.md) | Reading or producing the JSONL, sidecar, manifest and result files |
| Model adapter | [provider-adapter.md](provider-adapter.md) | The Gemini REST contract and how to add another provider |
