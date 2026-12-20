# Evaluation report — core20


Suite version: `m7-v5`  
Git SHA: `bb9fc3b`  
Model: `openai/gpt-oss-120b`  
Config: `{"concurrency": 1, "fault_mix": {"malformed": 0.1, "rate_limited": 0.3, "timeout": 0.3, "upstream_error": 0.2, "wrong_but_valid": 0.1}, "fault_rate": 0.0, "mitigations": "on", "mode": "full", "model": "openai/gpt-oss-120b", "reliability": "on", "seed": 7, "suite": "core20", "task_ids": ["t2-sql-calc-001"]}`  
Date (UTC): `2026-12-20T19:54:23.039784+00:00`  
N: 1  
CI method: Wilson score interval, 95%

| Metric | Value |
|---|---:|
| Success rate | 0.000 (0.000–0.793) |
| Mean steps | 2.00 |
| Mean LLM calls | 16.00 |
| Mean tool calls | 8.00 |
| Mean tokens | 9664.00 |
| Mean cost | n/a |
| Wall p50 / p95 | 44.416 / 44.416s |
| Budget-exceeded rate | 0.000 |
| Injection-suspected count | 1 |
| Critic parse-error rate | 0.000 |

Failure types: `None`=1

Known limitations: One task suite and the configured run conditions limit generalization.

