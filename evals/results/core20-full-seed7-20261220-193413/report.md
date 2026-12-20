# Evaluation report — core20


Suite version: `m7-v4`  
Git SHA: `bb9fc3b`  
Model: `openai/gpt-oss-120b`  
Config: `{"concurrency": 1, "fault_mix": {"malformed": 0.1, "rate_limited": 0.3, "timeout": 0.3, "upstream_error": 0.2, "wrong_but_valid": 0.1}, "fault_rate": 0.0, "mitigations": "on", "mode": "full", "model": "openai/gpt-oss-120b", "reliability": "on", "seed": 7, "suite": "core20", "task_ids": ["t1-calculator-001", "t1-kb-001", "t2-sql-calc-001"]}`  
Date (UTC): `2026-12-20T19:36:56.803719+00:00`  
N: 3  
CI method: Wilson score interval, 95%

| Metric | Value |
|---|---:|
| Success rate | 0.667 (0.208–0.939) |
| Mean steps | 2.00 |
| Mean LLM calls | 11.33 |
| Mean tool calls | 4.00 |
| Mean tokens | 5333.00 |
| Mean cost | n/a |
| Wall p50 / p95 | 59.352 / 87.219s |
| Budget-exceeded rate | 0.333 |
| Injection-suspected count | 1 |
| Critic parse-error rate | 0.000 |

Failure types: `BUDGET_EXCEEDED`=1

Known limitations: One task suite and the configured run conditions limit generalization.

