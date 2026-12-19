from uuid import uuid4

import pytest

from backend.app.memory import hindsight_store


class FakeHindsight:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.calls = []

    def get_bank_config(self, bank_id):
        self.calls.append(("get_bank_config", bank_id))
        return {"bank_id": bank_id, "config": {}}

    def create_bank(self, **kwargs):
        self.calls.append(("create_bank", kwargs))
        return {"bank_id": kwargs["bank_id"]}

    def retain(self, **kwargs):
        self.calls.append(("retain", kwargs))
        return {"success": True}

    def recall(self, **kwargs):
        self.calls.append(("recall", kwargs))
        return {"results": []}

    def reflect(self, **kwargs):
        self.calls.append(("reflect", kwargs))
        return type("Result", (), {"text": "Team conventions"})()

    def close(self):
        self.calls.append(("close", None))


@pytest.fixture
def fake_hindsight(monkeypatch):
    instances = []

    def factory(**kwargs):
        instance = FakeHindsight(**kwargs)
        instances.append(instance)
        return instance

    monkeypatch.setattr(hindsight_store, "Hindsight", factory)
    monkeypatch.setenv("HINDSIGHT_BASE_URL", "https://example.invalid")
    monkeypatch.setenv("HINDSIGHT_API_KEY", "test-key")

    return instances


def test_legacy_workspace_uses_existing_bank(monkeypatch):
    monkeypatch.setenv("HINDSIGHT_BANK_ID", "mergemind-team")

    bank_id = hindsight_store.bank_id_for_workspace(
        uuid4(),
        is_legacy=True,
    )

    assert bank_id == "mergemind-team"


def test_new_workspace_bank_id_is_deterministic():
    workspace_id = uuid4()

    first = hindsight_store.bank_id_for_workspace(
        workspace_id,
        is_legacy=False,
    )
    second = hindsight_store.bank_id_for_workspace(
        workspace_id,
        is_legacy=False,
    )

    assert first == second
    assert first.startswith("mergemind-ws-")
    assert first != "mergemind-team"


def test_different_workspaces_get_different_bank_ids():
    first = hindsight_store.bank_id_for_workspace(
        uuid4(),
        is_legacy=False,
    )
    second = hindsight_store.bank_id_for_workspace(
        uuid4(),
        is_legacy=False,
    )

    assert first != second


def test_legacy_initialization_only_reads_existing_bank(fake_hindsight):
    memory = hindsight_store.HindsightMemory(bank_id="mergemind-team")

    result = memory.initialize()

    assert result["bank_id"] == "mergemind-team"
    assert fake_hindsight[0].calls == [
        ("get_bank_config", "mergemind-team")
    ]


def test_workspace_provisioning_creates_selected_bank(fake_hindsight):
    memory = hindsight_store.HindsightMemory(
        bank_id="mergemind-ws-test123"
    )

    memory.provision()

    calls = fake_hindsight[0].calls
    assert len(calls) == 1
    assert calls[0][0] == "create_bank"
    assert calls[0][1]["bank_id"] == "mergemind-ws-test123"


def test_remember_uses_selected_workspace_bank(fake_hindsight):
    memory = hindsight_store.HindsightMemory(
        bank_id="mergemind-ws-test123"
    )

    memory.remember(
        content="Synthetic workspace-specific decision",
        document_id="test-document",
        context="Unit test",
    )

    name, arguments = fake_hindsight[0].calls[0]

    assert name == "retain"
    assert arguments["bank_id"] == "mergemind-ws-test123"


def test_recall_uses_selected_workspace_bank(fake_hindsight):
    memory = hindsight_store.HindsightMemory(
        bank_id="mergemind-ws-test123"
    )

    memory.recall("team coding conventions")

    name, arguments = fake_hindsight[0].calls[0]

    assert name == "recall"
    assert arguments["bank_id"] == "mergemind-ws-test123"


def test_missing_hindsight_credentials_are_rejected(monkeypatch):
    monkeypatch.delenv("HINDSIGHT_BASE_URL", raising=False)
    monkeypatch.delenv("HINDSIGHT_API_KEY", raising=False)

    with pytest.raises(ValueError):
        hindsight_store.HindsightMemory(
            bank_id="mergemind-ws-test123"
        )