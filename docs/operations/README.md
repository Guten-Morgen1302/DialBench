# Operations

Running DialBench safely: what to do when something goes wrong, what it costs, whether results can be reproduced, and how secrets are handled.

| Document | Covers |
|---|---|
| [runbook.md](runbook.md) | Run modes, exit codes, troubleshooting table, routine procedures |
| [cost-and-limits.md](cost-and-limits.md) | Price table, spend cap, reservations, estimate caveats, rate limits |
| [reproducibility.md](reproducibility.md) | What is reproducible, what is not, how to check |
| [security.md](security.md) | Secrets handling, controls, residual risks |

There are no daemons, queues or dashboards: DialBench is a batch command-line tool, so "monitoring" means reading the command output, `rejections.jsonl` and the report.
