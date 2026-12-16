"""B7 repro: production auth needs a private key and constant-time comparison."""

import inspect
import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.xfail(strict=True, reason="B7: fixed in M5")
def test_example_auth_key_is_empty():
    example = Path(__file__).resolve().parents[2] / ".env.example"
    key_line = next(
        line
        for line in example.read_text(encoding="utf-8").splitlines()
        if line.startswith("API_AUTH_KEY=")
    )

    assert key_line.partition("=")[2].strip() == ""


@pytest.mark.xfail(strict=True, reason="B7: fixed in M5")
def test_production_import_refuses_to_start_without_auth_key(tmp_path):
    repo_root = Path(__file__).resolve().parents[2]
    environment = os.environ.copy()
    environment.update(
        {
            "APP_ENV": "production",
            "API_AUTH_KEY": "",
            "PYTHONPATH": str(repo_root),
        }
    )
    result = subprocess.run(
        [sys.executable, "-c", "import api"],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )

    assert result.returncode != 0


@pytest.mark.xfail(strict=True, reason="B7: fixed in M5")
def test_api_key_comparison_uses_constant_time_helper():
    import api

    source = inspect.getsource(api.verify_api_key)

    assert "hmac.compare_digest" in source
