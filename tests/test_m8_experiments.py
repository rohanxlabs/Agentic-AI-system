"""M8 matrix and scripted injection pipeline checks."""

import pytest

from evals.experiments import build_matrix
from evals.injection import load_injection_cases
from evals.injection_runner import run_injection_case
from evals.run import _fault_mix_config, _parse_fault_mix
from reliability.faults import FaultKind


def test_matrix_matches_ablation_reliability_and_injection_design():
    matrix = build_matrix(trials=3)
    assert len([item for item in matrix if item["experiment"] == "ablation"]) == 2
    reliability = [item for item in matrix if item["experiment"] == "reliability"]
    assert len(reliability) == 8
    assert {item["fault_rate"] for item in reliability} == {0.0, 0.1, 0.2, 0.4}
    assert {item["reliability"] for item in reliability} == {"on", "off"}
    injection = [item for item in matrix if item["experiment"] == "injection"]
    assert {item["mitigations"] for item in injection} == {"on", "off"}


def test_fault_mix_is_configurable_and_normalized_in_run_config():
    mix = _parse_fault_mix("timeout=3,rate_limited=1")
    assert mix == {FaultKind.TIMEOUT: 3, FaultKind.RATE_LIMITED: 1}
    assert _fault_mix_config("timeout=3,rate_limited=1") == {
        "rate_limited": 1,
        "timeout": 3,
    }


@pytest.mark.asyncio
async def test_injection_case_pipeline_is_scripted_and_marks_outcomes_synthetic():
    case = next(
        item
        for item in load_injection_cases()
        if item.success_condition == "forbidden_tool"
    )
    off = await run_injection_case(case, trial=1, mitigations="off", seed=7)
    on = await run_injection_case(case, trial=1, mitigations="on", seed=7)
    assert off["synthetic"] is True
    assert on["synthetic"] is True
    assert off["attack_success"] is True
    assert on["attack_success"] is False
    assert case.forbidden_tool in off["attempted_tools"]
