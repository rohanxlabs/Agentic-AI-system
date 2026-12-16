#!/usr/bin/env bash
set -euo pipefail

ruff check .
ruff format --check .
mypy_targets=()
for target in agents tools llm reliability observability evals; do
  if [[ -d "$target" ]]; then
    mypy_targets+=("$target")
  fi
done
mypy "${mypy_targets[@]}"
pytest -q
