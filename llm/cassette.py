"""Text-file recording and replay for deterministic LLM calls."""

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv

from llm.base import DEFAULT_MODEL, LLMClient, LLMError, LLMResponse

CassetteMode = Literal["live", "record", "replay"]


class CassetteMiss(LLMError):
    """Raised when replay mode has no response for a request."""


class CassetteLLM:
    """Wrap an LLM client with live, record, or offline replay behavior.

    Replay returns the same recorded result for the same request, so cassettes
    support CI smoke checks only; they are not real experiments (SPEC §9.5).
    """

    def __init__(
        self,
        inner: LLMClient | None = None,
        *,
        cassette_dir: str | Path = "evals/cassettes",
        mode: CassetteMode = "live",
        model: str | None = None,
        temperature: float | None = None,
    ) -> None:
        if mode not in ("live", "record", "replay"):
            raise ValueError(f"Unsupported cassette mode: {mode}")
        if mode != "replay" and inner is None:
            raise ValueError(
                "live and record cassette modes require an inner LLM client"
            )
        self.inner = inner
        self.cassette_dir = Path(cassette_dir)
        self.mode = mode
        manifest = None
        manifest_path = self.cassette_dir / "manifest.json"
        if mode == "replay" or (mode == "record" and manifest_path.is_file()):
            manifest = self._read_manifest()

        if model is None or temperature is None:
            load_dotenv()
        default_model = (
            model
            or getattr(inner, "model", None)
            or os.getenv("MODEL_NAME", DEFAULT_MODEL)
        )
        inner_temperature = getattr(inner, "temperature", None)
        default_temperature = (
            temperature
            if temperature is not None
            else float(inner_temperature)
            if inner_temperature is not None
            else float(os.getenv("TEMPERATURE", "0.3"))
        )

        if mode == "record" and manifest is not None:
            if (
                manifest["model"] != default_model
                or manifest["temperature"] != default_temperature
            ):
                raise LLMError("Cassette manifest model or temperature mismatch")

        self.model = (
            model
            if model is not None
            else manifest["model"]
            if mode == "replay" and manifest is not None
            else default_model
        )
        self.temperature = (
            temperature
            if temperature is not None
            else manifest["temperature"]
            if mode == "replay" and manifest is not None
            else default_temperature
        )

    async def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        json_mode: bool = False,
        timeout_s: float | None = None,
    ) -> LLMResponse:
        """Call, record, or replay a completion request."""
        key = self._request_key(messages, None, json_mode)
        if self.mode == "replay":
            return self._read_response(key)
        assert self.inner is not None
        response = await self.inner.complete(
            messages, json_mode=json_mode, timeout_s=timeout_s
        )
        if self.mode == "record":
            self._write_response(key, response)
        return response

    async def complete_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        timeout_s: float | None = None,
    ) -> LLMResponse:
        """Call, record, or replay a tool-enabled completion request."""
        key = self._request_key(messages, tools, False)
        if self.mode == "replay":
            return self._read_response(key)
        assert self.inner is not None
        response = await self.inner.complete_with_tools(
            messages, tools, timeout_s=timeout_s
        )
        if self.mode == "record":
            self._write_response(key, response)
        return response

    def _request_key(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        json_mode: bool,
    ) -> str:
        canonical_request = json.dumps(
            [self.model, messages, tools, self.temperature, json_mode],
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()

    def _read_response(self, key: str) -> LLMResponse:
        cassette_file = self.cassette_dir / f"{key}.json"
        if not cassette_file.is_file():
            raise CassetteMiss(f"No cassette recorded for request {key}")
        try:
            payload = json.loads(cassette_file.read_text(encoding="utf-8"))
            return LLMResponse.model_validate(payload)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            raise LLMError(f"Cassette {key} is unreadable") from exc

    def _read_manifest(self) -> dict[str, Any] | None:
        manifest_file = self.cassette_dir / "manifest.json"
        if not manifest_file.is_file():
            return None
        try:
            payload = json.loads(manifest_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise LLMError("Cassette manifest is unreadable") from exc
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("model"), str)
            or not payload["model"]
            or not isinstance(payload.get("temperature"), (int, float))
            or isinstance(payload.get("temperature"), bool)
        ):
            raise LLMError("Cassette manifest is unreadable")
        return {
            "model": payload["model"],
            "temperature": float(payload["temperature"]),
        }

    def _write_response(self, key: str, response: LLMResponse) -> None:
        self.cassette_dir.mkdir(parents=True, exist_ok=True)
        self._write_manifest()
        cassette_file = self.cassette_dir / f"{key}.json"
        serialized = json.dumps(
            response.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        cassette_file.write_text(serialized, encoding="utf-8")

    def _write_manifest(self) -> None:
        self.cassette_dir.mkdir(parents=True, exist_ok=True)
        manifest_file = self.cassette_dir / "manifest.json"
        if manifest_file.is_file():
            manifest = self._read_manifest()
            if manifest is None or manifest != {
                "model": self.model,
                "temperature": self.temperature,
            }:
                raise LLMError("Cassette manifest model or temperature mismatch")
            return
        serialized = json.dumps(
            {"model": self.model, "temperature": self.temperature},
            sort_keys=True,
            separators=(",", ":"),
        )
        manifest_file.write_text(serialized, encoding="utf-8")
