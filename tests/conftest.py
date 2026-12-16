"""Repository-wide isolation defaults for offline tests."""

import pytest


@pytest.fixture(autouse=True)
def disable_live_web_tools(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
