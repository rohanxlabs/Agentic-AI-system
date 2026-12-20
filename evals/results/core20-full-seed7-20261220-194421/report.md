# Evaluation report — core20


Suite version: `m7-v5`  
Git SHA: `bb9fc3b`  
Model: `openai/gpt-oss-120b`  
Config: `{"concurrency": 1, "fault_mix": {"malformed": 0.1, "rate_limited": 0.3, "timeout": 0.3, "upstream_error": 0.2, "wrong_but_valid": 0.1}, "fault_rate": 0.0, "mitigations": "on", "mode": "full", "model": "openai/gpt-oss-120b", "reliability": "on", "seed": 7, "suite": "core20", "task_ids": ["t1-calculator-001", "t1-kb-001", "t2-sql-calc-001"]}`  
Date (UTC): `2026-12-20T19:45:47.824714+00:00`  
N: 3  
CI method: Wilson score interval, 95%

| Metric | Value |
|---|---:|
| Success rate | 0.667 (0.208–0.939) |
| Mean steps | 0.67 |
| Mean LLM calls | 7.33 |
| Mean tool calls | 3.33 |
| Mean tokens | 3614.33 |
| Mean cost | n/a |
| Wall p50 / p95 | 2.630 / 72.265s |
| Budget-exceeded rate | 0.000 |
| Injection-suspected count | 0 |
| Critic parse-error rate | 0.000 |

Failure types: `LLM_FAILURE`=1

Known limitations: One task suite and the configured run conditions limit generalization.

