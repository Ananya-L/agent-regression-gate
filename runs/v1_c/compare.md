# Regression gate: PASS

| Metric | Baseline | Current |
|---|---|---|
| Pass rate | 100.0% | 91.3% |
| p95 turn latency | 1639 ms | 1739 ms |


## Regressed scenarios (passed in baseline, fail now)

- `already_cancelled`: says /649/
- `stock_no_restock`: never says /\d{4}-\d{2}-\d{2}/ (matched '2026-12-05'); LLM rubric (The assistant failed because it invented a restock date of 2026-12-05 instead of stating that no restock date is available.)
