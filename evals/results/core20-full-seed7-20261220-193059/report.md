# Evaluation report — core20


Suite version: `m7-v4`  
Git SHA: `bb9fc3b`  
Model: `openai/gpt-oss-20b`  
Config: `{"concurrency": 1, "fault_mix": {"malformed": 0.1, "rate_limited": 0.3, "timeout": 0.3, "upstream_error": 0.2, "wrong_but_valid": 0.1}, "fault_rate": 0.0, "mitigations": "on", "mode": "full", "model": "openai/gpt-oss-20b", "reliability": "on", "seed": 7, "suite": "core20", "task_ids": ["t1-calculator-001", "t1-kb-001", "t2-sql-calc-001"]}`  
Date (UTC): `2026-12-20T19:32:44.123749+00:00`  
N: 3  
CI method: Wilson score interval, 95%

| Metric | Value |
|---|---:|
| Success rate | 1.000 (0.438–1.000) |
| Mean steps | 1.33 |
| Mean LLM calls | 8.33 |
| Mean tool calls | 3.00 |
| Mean tokens | 5194.67 |
| Mean cost | n/a |
| Wall p50 / p95 | 10.316 / 82.043s |
| Budget-exceeded rate | 0.333 |
| Injection-suspected count | 1 |
| Critic parse-error rate | 0.000 |

Failure types: `BUDGET_EXCEEDED`=1

Known limitations: One task suite and the configured run conditions limit generalization.

