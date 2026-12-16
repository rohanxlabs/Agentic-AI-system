"""Session registry with validated IDs and bounded long-term-memory files."""

import asyncio
import logging
import re
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from config.settings import load_settings
from memory.long_term import LongTermMemory
from memory.short_term import ShortTermMemory

logger = logging.getLogger(__name__)
SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_SESSION_LTM_DIR = Path("logs/sessions")


def validate_session_id(session_id: str) -> str:
    """Validate a session capability before using it in a path or lookup."""
    if not isinstance(session_id, str) or not SESSION_ID_PATTERN.fullmatch(session_id):
        raise ValueError("invalid session id")
    return session_id


def session_file_path(session_id: str, base_dir: Path | None = None) -> Path:
    """Build a contained LTM path after validating the external identifier."""
    validate_session_id(session_id)
    base = (base_dir or _SESSION_LTM_DIR).resolve()
    candidate = (base / f"{session_id}.json").resolve()
    if not candidate.is_relative_to(base):
        raise ValueError("session path escapes the session directory")
    return candidate


class SessionStore:
    """In-memory session data plus one optional, isolated LTM file per session."""

    def __init__(
        self,
        *,
        enable_ltm: bool | None = None,
        session_dir: Path | None = None,
        ltm_entry_cap: int | None = None,
        ltm_similarity_threshold: float | None = None,
    ) -> None:
        settings = load_settings()
        self.enable_ltm = settings.enable_ltm if enable_ltm is None else enable_ltm
        self.session_dir = (session_dir or _SESSION_LTM_DIR).resolve()
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.ltm_entry_cap = ltm_entry_cap or settings.ltm_entry_cap
        self.ltm_similarity_threshold = (
            settings.ltm_similarity_threshold
            if ltm_similarity_threshold is None
            else ltm_similarity_threshold
        )
        self._sessions: dict[str, dict[str, Any]] = {}

    def get_or_create(
        self, session_id: str | None = None, goal: str | None = None
    ) -> tuple[str, dict[str, Any]]:
        if session_id is None:
            session_id = str(uuid.uuid4())
        validate_session_id(session_id)
        if session_id in self._sessions:
            session = self._sessions[session_id]
            session["last_used"] = time.time()
            return session_id, session

        ltm_path = session_file_path(session_id, self.session_dir)
        now = time.time()
        session = {
            "stm": ShortTermMemory(),
            "ltm": LongTermMemory(
                storage_file=str(ltm_path),
                enabled=self.enable_ltm,
                entry_cap=self.ltm_entry_cap,
                similarity_threshold=self.ltm_similarity_threshold,
            ),
            "lock": asyncio.Lock(),
            "created_at": now,
            "last_used": now,
            "goal": goal,
            "status": "idle",
        }
        self._sessions[session_id] = session
        logger.info("Created session: %s", session_id)
        return session_id, session

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        validate_session_id(session_id)
        return self._sessions.get(session_id)

    def list_sessions(self) -> list[dict[str, Any]]:
        summaries = [
            {
                "id": session_id,
                "created_at": datetime.fromtimestamp(data["created_at"]).isoformat(),
                "last_used": datetime.fromtimestamp(data["last_used"]).isoformat(),
                "goal": data.get("goal"),
                "status": data.get("status", "idle"),
            }
            for session_id, data in self._sessions.items()
        ]
        summaries.sort(key=lambda item: item["last_used"], reverse=True)
        return summaries

    def delete_session(self, session_id: str) -> bool:
        validate_session_id(session_id)
        session = self._sessions.get(session_id)
        if session is None:
            return False
        if session["lock"].locked():
            raise RuntimeError("session is busy")
        del self._sessions[session_id]
        path = session_file_path(session_id, self.session_dir)
        path.unlink(missing_ok=True)
        logger.info("Deleted session and its LTM file: %s", session_id)
        return True

    def cleanup_stale(self, max_age_seconds: int = 3600) -> int:
        cutoff = time.time() - max_age_seconds
        stale = [
            session_id
            for session_id, data in self._sessions.items()
            if data["last_used"] < cutoff and not data["lock"].locked()
        ]
        for session_id in stale:
            del self._sessions[session_id]
        return len(stale)

    def cleanup_expired_files(
        self, *, ttl_seconds: int = 7 * 24 * 60 * 60, now: float | None = None
    ) -> int:
        """Delete LTM files older than the configured retention period."""
        cutoff = (time.time() if now is None else now) - ttl_seconds
        removed = 0
        for path in self.session_dir.glob("*.json"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
                    removed += 1
            except FileNotFoundError:
                continue
            except OSError:
                logger.warning(
                    "Could not clean expired session memory file", exc_info=True
                )
        return removed

    def get_session_count(self) -> int:
        return len(self._sessions)


session_store = SessionStore()
