"""B5 repro: an untrusted session ID must not write outside the session store."""

import pytest
from fastapi.testclient import TestClient


@pytest.mark.xfail(strict=True, reason="B5: fixed in M5")
def test_path_traversal_session_id_is_rejected_without_external_file(
    monkeypatch, tmp_path
):
    import api
    import session.session_manager as session_module
    from memory.long_term import LongTermMemory

    session_dir = tmp_path / "logs" / "sessions"
    monkeypatch.setattr(session_module, "_SESSION_LTM_DIR", session_dir)
    monkeypatch.setattr(api, "session_store", session_module.SessionStore())

    class FakeVector:
        def tolist(self):
            return [1.0]

    class FakeEmbedder:
        def encode(self, _text):
            return FakeVector()

    monkeypatch.setattr(
        LongTermMemory,
        "_load_embedder",
        lambda memory: setattr(memory, "_embedder", FakeEmbedder()),
    )

    class SavingManager:
        def __init__(self, ltm):
            self.ltm = ltm

        def run(self, _goal):
            self.ltm.save("test result")
            return ["done"]

    monkeypatch.setattr(
        api,
        "_build_manager",
        lambda _stm, ltm, _enable_tools: SavingManager(ltm),
    )
    escaped_file = (session_dir / "../../escaped_dir/evil.json").resolve()

    response = TestClient(api.app, raise_server_exceptions=False).post(
        "/run",
        json={"goal": "test path validation", "session_id": "../../escaped_dir/evil"},
    )

    assert response.status_code == 422
    assert not escaped_file.exists()
