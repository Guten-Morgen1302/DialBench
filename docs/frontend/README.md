# Frontend

DialBench has two user-facing surfaces: the offline report and CLI described here, and a live web console described in [WEB_DEPLOYMENT.md](../../WEB_DEPLOYMENT.md) (https://dialbench.vercel.app). The offline surfaces are:

| Surface | Document | What it is |
|---|---|---|
| The offline HTML report | [report.md](report.md) | A single file with the heatmap, curves, honest-vs-deceptive pair, findings and paired tests |
| The command-line output | [cli-ux.md](cli-ux.md) | Plain-text tables, stable error shape, confirmations and progress |

The hosted web demo (single execution console on Vercel: live trace, pixel overlay, runtime mathematics, Live/Recorded/Verify-only/Human modes, Full Benchmark and a PDF report export) was built after the original scope; its design and limits are in [WEB_DEPLOYMENT.md](../../WEB_DEPLOYMENT.md). The static report plus `examples/` still works fully offline.
