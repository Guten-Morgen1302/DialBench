# ADR-0007: An offline, single-file HTML report

**Status:** Accepted

## Context

Judges and reviewers need to read the results without installing anything, without a network, and without trusting scripts embedded in a page. The report must also be a faithful artifact: what you see must be derivable from the run directories.

## Decision

Generate **one self-contained HTML file** from the run directories: no `<script>` tags, no external requests, charts as inline SVG, sample chart images embedded as base64, a single stylesheet, the colorblind-considerate viridis scale for the heatmap. A mock curve, when present, is labelled as a synthetic reference.

## Consequences

- The report works from a USB stick or an email attachment, opens instantly, and can be audited by reading the file.
- It can be committed (`examples/report.html`, about 52 KB) and regenerated deterministically from the logs.
- No JavaScript means **no client-side interactivity**: hover details are native tooltips (`title` attributes), and there is no filtering or zooming. We chose portability and auditability over interactivity.
- Accessibility is basic but present: `aria-label` on each SVG chart, `alt` text on images, text values inside every heatmap cell (color is not the only carrier of information). It has not been audited against WCAG.

## Evidence

- `dialbench/report.py` (module docstring: "no scripts, no external requests, images inlined").
- `tests/test_analyze.py`: `test_report_is_a_single_offline_file_with_both_suites`.
- `examples/report.html` contains no `<script>` and no `http` URLs (checked in the [documentation audit](../DOCUMENTATION_AUDIT.md)).
- Details: [frontend / report](../frontend/report.md).
