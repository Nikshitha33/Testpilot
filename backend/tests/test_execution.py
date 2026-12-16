from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx

from app.execution import execute_case, redact


def make_records(expected_status=200):
    endpoint = SimpleNamespace(method="GET", path="/api/users", id=1)
    case = SimpleNamespace(
        endpoint=endpoint,
        request_data={"path_params": {}, "query": {}, "headers": {"X-Api-Key": "private"}, "body": None},
        expected_status=expected_status,
        expected_schema=None,
        fingerprint="fingerprint",
        id=1,
    )
    environment = SimpleNamespace(id=42, base_url="http://127.0.0.1:8000/demo", allowed_hosts=["127.0.0.1"], project_id=1)
    execution = SimpleNamespace(id=99, performance_threshold_ms=None)
    db = SimpleNamespace(add=lambda record: None, flush=lambda: None)
    return db, execution, case, environment


def test_redacts_sensitive_headers_and_nested_fields():
    value = redact({"Authorization": "Bearer hidden", "body": {"password": "hidden", "name": "visible"}})
    assert value == {"Authorization": "[REDACTED]", "body": {"password": "[REDACTED]", "name": "visible"}}


def test_http_response_is_an_actual_execution_result():
    db, execution, case, environment = make_records()
    response = httpx.Response(200, json={"users": []})
    client = MagicMock()
    client.__enter__.return_value = client
    client.request.return_value = response
    with patch("app.execution.validate_environment"), patch("app.execution.httpx.Client", return_value=client):
        result = execute_case(db, execution, case, environment)
    assert result.status == "PASSED"
    assert result.actual_status == 200
    assert result.request_evidence["headers"]["X-Api-Key"] == "[REDACTED]"


def test_timeout_is_recorded_as_error():
    db, execution, case, environment = make_records()
    client = MagicMock()
    client.__enter__.return_value = client
    client.request.side_effect = httpx.ReadTimeout("timed out")
    with patch("app.execution.validate_environment"), patch("app.execution.httpx.Client", return_value=client):
        result = execute_case(db, execution, case, environment)
    assert result.status == "ERROR"
    assert "ReadTimeout" in result.errors[0]