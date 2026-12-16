"""Shared test doubles for the baseline defect regressions."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agents.critic_agent import CriticAgent
from agents.executor_agent import ExecutorAgent
from agents.manager_agent import ManagerAgent
from agents.planner_agent import PlannerAgent


class RecordingLLM:
    """Small deterministic replacement for the provider-facing LLM client."""

    def __init__(self, *, plan="1. Step one\n2. Step two", critique="No issues"):
        self.plan = plan
        self.critique = critique
        self.prompts = []

    def call(self, prompt):
        self.prompts.append(prompt)
        if "Return ONLY a numbered list" in prompt:
            return self.plan
        if "You are a critical reviewer." in prompt:
            return self.critique
        if "Improve the result using this critique." in prompt:
            return "REVISED RESULT"
        if "Execute the task below with maximum quality." in prompt:
            if "Step one" in prompt:
                return "RESULT-OF[step 1]"
            if "Step two" in prompt:
                return "RESULT-OF[step 2]"
            return "RESULT-OF[task]"
        return "stub response"


class EmptySTM:
    def get(self):
        return ""

    def add(self, _text):
        pass


class EmptyLTM:
    def recall_relevant(self, _query):
        return []

    def save(self, _text):
        pass


@pytest.fixture
def manager_factory(monkeypatch):
    """Build the real manager and agent classes around a stub LLM."""

    def build(*, llm=None, plan="1. Step one\n2. Step two", critique="No issues"):
        monkeypatch.setattr("agents.manager_agent.MAX_ITERATIONS", 3)
        llm = llm or RecordingLLM(plan=plan, critique=critique)
        stm = EmptySTM()
        ltm = EmptyLTM()
        manager = ManagerAgent(
            PlannerAgent("Planner", llm, stm, ltm),
            ExecutorAgent("Executor", llm, stm, ltm),
            CriticAgent("Critic", llm, stm, ltm),
            ltm,
            enable_tools=False,
        )
        return manager, llm

    return build
