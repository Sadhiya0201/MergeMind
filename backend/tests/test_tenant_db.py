import json
from contextlib import contextmanager
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi import HTTPException

from backend.app import tenant_db


_DEFAULT = object()


class FakeCursor:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, membership=_DEFAULT):
        self.membership = (
            {"role": "owner"}
            if membership is _DEFAULT
            else membership
        )
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, query, params=None):
        self.statements.append((query, params))

        if "FROM public.workspace_members" in query:
            return FakeCursor(self.membership)

        return FakeCursor()


@pytest.fixture
def valid_claims():
    return {
        "sub": str(uuid4()),
        "role": "authenticated",
        "aud": "authenticated",
    }


@pytest.fixture
def fake_database(monkeypatch):
    connection = FakeConnection()

    monkeypatch.setattr(
        tenant_db,
        "get_runtime_database_url",
        lambda: "postgresql://test/test",
    )

    monkeypatch.setattr(
        tenant_db.psycopg,
        "connect",
        lambda *args, **kwargs: connection,
    )

    return connection


def test_validated_user_id_accepts_authenticated_user(valid_claims):
    result = tenant_db._validated_user_id(valid_claims)
    assert result == UUID(valid_claims["sub"])


def test_validated_user_id_rejects_wrong_role(valid_claims):
    valid_claims["role"] = "service_role"

    with pytest.raises(PermissionError):
        tenant_db._validated_user_id(valid_claims)


def test_validated_user_id_rejects_invalid_uuid(valid_claims):
    valid_claims["sub"] = "not-a-valid-uuid"

    with pytest.raises(PermissionError):
        tenant_db._validated_user_id(valid_claims)


def test_tenant_connection_sets_verified_identity_and_workspace(
    valid_claims,
    fake_database,
):
    workspace_id = uuid4()

    with tenant_db.tenant_connection(valid_claims, workspace_id):
        pass

    statements = fake_database.statements
    queries = [query for query, params in statements]

    assert "SET LOCAL ROLE authenticated" in queries

    claims_call = next(
        params for query, params in statements
        if "request.jwt.claims" in query
    )

    assert json.loads(claims_call[0])["sub"] == valid_claims["sub"]

    user_call = next(
        params for query, params in statements
        if "request.jwt.claim.sub" in query
    )

    assert user_call[0] == valid_claims["sub"]

    membership_index = next(
        i for i, query in enumerate(queries)
        if "FROM public.workspace_members" in query
    )

    workspace_index = next(
        i for i, query in enumerate(queries)
        if "app.workspace_id" in query
    )

    assert membership_index < workspace_index
    assert statements[workspace_index][1][0] == str(workspace_id)


def test_tenant_connection_rejects_non_member(valid_claims, monkeypatch):
    connection = FakeConnection(membership=None)

    monkeypatch.setattr(
        tenant_db,
        "get_runtime_database_url",
        lambda: "postgresql://test/test",
    )

    monkeypatch.setattr(
        tenant_db.psycopg,
        "connect",
        lambda *args, **kwargs: connection,
    )

    with pytest.raises(PermissionError):
        with tenant_db.tenant_connection(valid_claims, uuid4()):
            pass

    assert not any(
        "app.workspace_id" in query
        for query, params in connection.statements
    )


def test_invalid_workspace_is_rejected_before_database_connection(
    valid_claims,
    monkeypatch,
):
    def unexpected_connect(*args, **kwargs):
        pytest.fail("Database should not be contacted.")

    monkeypatch.setattr(
        tenant_db,
        "get_runtime_database_url",
        lambda: "postgresql://test/test",
    )
    monkeypatch.setattr(
        tenant_db.psycopg,
        "connect",
        unexpected_connect,
    )

    with pytest.raises(ValueError):
        with tenant_db.tenant_connection(
            valid_claims,
            "invalid-workspace-id",
        ):
            pass


def test_workspace_context_returns_verified_identity(
    valid_claims,
    monkeypatch,
):
    workspace_id = uuid4()

    @contextmanager
    def fake_tenant_connection(claims, requested_workspace):
        assert claims["sub"] == valid_claims["sub"]
        assert requested_workspace == workspace_id
        yield None

    monkeypatch.setattr(
        tenant_db,
        "tenant_connection",
        fake_tenant_connection,
    )

    result = tenant_db.get_workspace_context(
        valid_claims,
        str(workspace_id),
    )

    assert result.user_id == UUID(valid_claims["sub"])
    assert result.workspace_id == workspace_id


def test_workspace_context_rejects_invalid_header(valid_claims):
    with pytest.raises(HTTPException) as error:
        tenant_db.get_workspace_context(
            valid_claims,
            "invalid-workspace-id",
        )

    assert error.value.status_code == 400


def test_workspace_context_returns_403_for_non_member(
    valid_claims,
    monkeypatch,
):
    @contextmanager
    def reject_membership(claims, workspace_id):
        raise PermissionError("Not a member.")
        yield None

    monkeypatch.setattr(
        tenant_db,
        "tenant_connection",
        reject_membership,
    )

    with pytest.raises(HTTPException) as error:
        tenant_db.get_workspace_context(
            valid_claims,
            str(uuid4()),
        )

    assert error.value.status_code == 403


def test_workspace_context_returns_503_for_database_error(
    valid_claims,
    monkeypatch,
):
    def database_failure(*args, **kwargs):
        raise psycopg.OperationalError("Test database failure")

    monkeypatch.setattr(
        tenant_db,
        "tenant_connection",
        database_failure,
    )

    with pytest.raises(HTTPException) as error:
        tenant_db.get_workspace_context(
            valid_claims,
            str(uuid4()),
        )

    assert error.value.status_code == 503