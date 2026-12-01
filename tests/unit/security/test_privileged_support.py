from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

import main


def request(path, method="GET", session=None):
    headers = {main.SUPPORT_SESSION_HEADER: session} if session else {}
    return SimpleNamespace(url=SimpleNamespace(path=path), method=method, headers=headers)


def test_financial_paths_are_protected_but_platform_health_is_not():
    assert main.is_protected_financial_request(request("/api/documents"))
    assert main.is_protected_financial_request(request("/api/bank/transactions/1"))
    assert main.is_protected_financial_request(request("/api/reports/accounting"))
    assert main.is_protected_financial_request(request("/api/trace/record/1"))
    assert main.is_protected_financial_request(request("/api/records/1/support-view", "POST"))
    assert not main.is_protected_financial_request(request("/api/health"))


def test_support_session_requires_header():
    db = MagicMock()
    with pytest.raises(main.HTTPException) as error:
        main._support_session_for_request(db, request("/api/records"), str(uuid4()))
    assert error.value.status_code == 403
    assert error.value.detail["code"] == "SUPPORT_SESSION_REQUIRED"
    db.execute.assert_not_called()


def test_support_session_query_binds_admin_and_tenant():
    session_id, tenant_id, admin_id = uuid4(), uuid4(), uuid4()
    db = MagicMock()
    db.execute.return_value.fetchone.return_value = {
        "id": session_id, "tenant_id": tenant_id, "permission": "READ_ONLY",
    }
    result = main._support_session_for_request(db, request("/api/records", session=str(session_id)), admin_id, tenant_id)
    assert result["tenant_id"] == tenant_id
    query, params = db.execute.call_args.args
    assert "status='active'" in query
    assert params == (session_id, admin_id, tenant_id, tenant_id)


def test_support_scope_changes_super_admin_tenant_scope_only_in_session():
    tenant_id = str(uuid4())
    user = {"role": "super_admin", "tenant_id": tenant_id, "support_session_id": str(uuid4())}
    assert main.tenant_scope(user) == tenant_id
    assert main.tenant_scope({"role": "super_admin", "tenant_id": tenant_id}) is None
