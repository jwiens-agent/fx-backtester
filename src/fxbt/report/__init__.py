"""Per-run and batch report writers (docs/PLAN.md §3.13).

This package currently provides:

- `fxbt.report.fmt`: rounding, null and display formatting shared by
  the per-run and (later, T15) batch-summary writers.
- `fxbt.report.svg`: the inline SVG equity step chart, with decimation.
- `fxbt.report.run_report`: `write_run_report(run_dir, result, stats,
  meta, params) -> Path` (T9), which writes `run.json`, `trades.csv`,
  `equity.csv` and `report.html` for one run.

`fxbt.report.summary` (the batch `summary.csv`/`summary.json`/
`summary.html` writer) is added by T15.
"""

from __future__ import annotations

from fxbt.report.run_report import write_run_report

__all__ = ["write_run_report"]
