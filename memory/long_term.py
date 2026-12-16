"""Optional long-term memory with bounded retrieval and atomic persistence."""

import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from config.settings import load_settings

logger = logging.getLogger(__name__)


class Embedder(Protocol):
    """Small interface for embedding text used by semantic retrieval."""

    def encode(self, text: str) -> Any: ...


class SentenceTransformerEmbedder:
    """Lazy adapter for the configured sentence-transformers model."""

    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)

    def encode(self, text: str) -> Any:
        return self.model.encode(text)


class LongTermMemory:
    """Persist a capped FIFO memory and recall only sufficiently similar entries."""

    def __init__(
        self,
        storage_file: str = "logs/memory.json",
        *,
        enabled: bool = True,
        entry_cap: int = 500,
        similarity_threshold: float = 0.35,
        embedder: Embedder | None = None,
    ) -> None:
        if entry_cap < 1:
            raise ValueError("entry_cap must be at least 1")
        if not 0 <= similarity_threshold <= 1:
            raise ValueError("similarity_threshold must be between 0 and 1")
        self.store: list[dict[str, Any]] = []
        self.storage_file = Path(storage_file)
        self.enabled = enabled
        self.entry_cap = entry_cap
        self.similarity_threshold = similarity_threshold
        self._embedder: Embedder | None = embedder
        self._model_name = load_settings().embedding_model
        if self.enabled:
            self.storage_file.parent.mkdir(parents=True, exist_ok=True)
            self._load()

    def _load_embedder(self) -> None:
        if self._embedder is None and self.enabled:
            logger.info("Loading configured LTM embedder")
            self._embedder = SentenceTransformerEmbedder(self._model_name)

    def save(self, text: str) -> None:
        if not self.enabled:
            return
        self._load_embedder()
        if self._embedder is None:
            return
        encoded = self._embedder.encode(text)
        embedding = encoded.tolist() if hasattr(encoded, "tolist") else list(encoded)
        self.store.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "content": text,
                "embedding": embedding,
            }
        )
        if len(self.store) > self.entry_cap:
            del self.store[: len(self.store) - self.entry_cap]
        self._persist()

    def recall(self) -> str:
        if not self.enabled:
            return ""
        return "\n".join(str(entry.get("content", "")) for entry in self.store)

    def recall_recent(self, n: int = 5) -> str:
        if not self.enabled or n <= 0:
            return ""
        return "\n".join(str(entry.get("content", "")) for entry in self.store[-n:])

    def recall_relevant(self, query: str, k: int | None = None) -> list[str]:
        if not self.enabled or not query.strip() or not self.store:
            return []
        self._load_embedder()
        if self._embedder is None:
            return []
        limit = load_settings().memory_top_k if k is None else k
        if limit <= 0:
            return []
        query_embedding = np.asarray(self._embedder.encode(query), dtype=float).reshape(
            -1
        )
        query_norm = float(np.linalg.norm(query_embedding))
        if not query_norm:
            return []
        scored: list[tuple[float, int, str]] = []
        for index, entry in enumerate(self.store):
            raw_embedding = entry.get("embedding")
            if not raw_embedding:
                continue
            vector = np.asarray(raw_embedding, dtype=float).reshape(-1)
            if vector.shape != query_embedding.shape:
                continue
            norm = float(np.linalg.norm(vector))
            if not norm:
                continue
            similarity = float(np.dot(vector, query_embedding) / (norm * query_norm))
            if similarity >= self.similarity_threshold:
                scored.append((similarity, index, str(entry.get("content", ""))))
        scored.sort(key=lambda row: (-row[0], -row[1]))
        return [content for _score, _index, content in scored[:limit]]

    def _persist(self) -> None:
        if not self.enabled:
            return
        self.storage_file.parent.mkdir(parents=True, exist_ok=True)
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.storage_file.parent,
                prefix=f".{self.storage_file.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temporary_path = Path(handle.name)
                json.dump(self.store, handle, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, self.storage_file)
            temporary_path = None
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    def _load(self) -> None:
        if not self.storage_file.exists():
            return
        try:
            loaded = json.loads(self.storage_file.read_text(encoding="utf-8"))
            if not isinstance(loaded, list):
                raise ValueError("long-term memory file must contain a list")
            normalized = []
            for entry in loaded:
                if isinstance(entry, str):
                    normalized.append(
                        {
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                            "content": entry,
                            "embedding": [],
                        }
                    )
                elif isinstance(entry, dict):
                    normalized.append(entry)
            self.store = normalized[-self.entry_cap :]
        except (OSError, json.JSONDecodeError, ValueError):
            logger.warning(
                "Could not load long-term memory; starting empty", exc_info=True
            )
            self.store = []
