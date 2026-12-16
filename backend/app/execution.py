from __future__ import annotations

import hashlib
import json
import os
import re
import time
from urllib.parse import quote

import httpx
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from sqlalchemy.orm import Session

from app.config import DEFAULT_TIMEOUT_SECONDS, MAX_REQUEST_BYTES
from app.models import Environment, ExecutionLog, TestCase, TestExecution, TestResult
from app.security import validate_environment


REDACTED = "[REDACTED]"
SENSITIVE = re.compile(r"authorization|token|secret|password|api[-_]?key|cookie", re.IGNORECASE)


def redact(value):
    if isinstance(value, dict):
        return {key: REDACTED if SENSITIVE.search(str(key)) else redact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def execute_case(db: Session, execution: TestExecution, case: TestCase, environment: Environment) -> TestResult:
    endpoint = case.endpoint
    request_data = case.request_data or {}
    errors: list[str] = []
    actual_status = None
    response_time = None
    response_json = None
    schema_valid = None
    request_evidence: dict = {}
    response_evidence: dict = {}
    status = "ERROR"

    try:
        validate_environment(environment)
        url = _build_url(environment.base_url, endpoint.path, request_data.get("path_params", {}))
        headers = dict(request_data.get("headers") or {})
        _inject_environment_auth(headers, environment.id)
        body = request_data.get("body")
        encoded_body = json.dumps(body).encode("utf-8") if body is not None else b""
        if len(encoded_body) > MAX_REQUEST_BYTES:
            raise ValueError("Generated request body exceeds configured size limit")
        if body is not None:
            headers.setdefault("Content-Type", "application/json")
        request_evidence = redact({
            "method": endpoint.method,
            "url": url,
            "headers": headers,
            "query": request_data.get("query", {}),
            "body": body,
        })

        started = time.perf_counter()
        with httpx.Client(timeout=DEFAULT_TIMEOUT_SECONDS, follow_redirects=False, trust_env=False) as client:
            response = client.request(
                endpoint.method,
                url,
                params=request_data.get("query", {}),
                headers=headers,
                content=encoded_body if body is not None else None,
            )
        response_time = (time.perf_counter() - started) * 1000
        actual_status = response.status_code
        try:
            response_json = response.json()
            response_body = response_json
        except ValueError:
            response_body = response.text[:20_000]
        response_evidence = redact({"status": actual_status, "headers": dict(response.headers), "body": response_body})

        if case.expected_status is None:
            status = "INCONCLUSIVE"
            errors.append("The specification does not define an expected status for this scenario")
        elif actual_status != case.expected_status:
            status = "FAILED"
            errors.append(f"Expected HTTP {case.expected_status}, received HTTP {actual_status}")
        else:
            status = "PASSED"

        if case.expected_schema and 200 <= actual_status < 300:
            try:
                Draft202012Validator(case.expected_schema).validate(response_json)
                schema_valid = True
            except SchemaError as exc:
                schema_valid = False
                errors.append(f"Configured response schema is invalid: {exc.message}")
            except Exception as exc:
                schema_valid = False
                errors.append(f"Response schema validation failed: {exc.message}")
            if schema_valid is False:
                status = "FAILED"

        if execution.performance_threshold_ms and response_time > execution.performance_threshold_ms:
            errors.append(f"Response time {response_time:.1f}ms exceeded {execution.performance_threshold_ms:.1f}ms threshold")
            status = "FAILED"
    except (httpx.TimeoutException, httpx.RequestError) as exc:
        status = "ERROR"
        errors.append(f"{type(exc).__name__}: {exc}")
    except Exception as exc:
        status = "ERROR"
        errors.append(f"{type(exc).__name__}: {exc}")

    signature = _response_signature(actual_status, response_json)
    result = TestResult(
        execution_id=execution.id,
        case_id=case.id,
        fingerprint=case.fingerprint,
        status=status,
        expected_status=case.expected_status,
        actual_status=actual_status,
        response_time_ms=response_time,
        response_signature=signature,
        schema_valid=schema_valid,
        errors=errors,
        request_evidence=request_evidence,
        response_evidence=response_evidence,
    )
    db.add(result)
    db.flush()
    db.add(ExecutionLog(result_id=result.id, level="ERROR" if errors else "INFO", message="; ".join(errors) if errors else f"Test {status.lower()}", details={"status": status}))
    return result


def _build_url(base_url: str, path: str, parameters: dict) -> str:
    if not path.startswith("/") or path.startswith("//"):
        raise ValueError("Operation path must be a relative absolute-path template")
    rendered = path
    for name in re.findall(r"\{([^{}]+)\}", path):
        if name not in parameters:
            raise ValueError(f"Missing generated path parameter: {name}")
        rendered = rendered.replace("{" + name + "}", quote(str(parameters[name]), safe=""))
    if "{" in rendered or "}" in rendered:
        raise ValueError("Operation path contains an unresolved template parameter")
    return base_url.rstrip("/") + rendered


def _inject_environment_auth(headers: dict, environment_id: int) -> None:
    token = os.environ.get(f"TESTPILOT_ENV_{environment_id}_BEARER_TOKEN")
    if token:
        headers.setdefault("Authorization", f"Bearer {token}")


def _response_signature(status: int | None, body) -> str:
    def shape(value):
        if isinstance(value, dict):
            return {key: shape(item) for key, item in sorted(value.items())}
        if isinstance(value, list):
            return [shape(value[0])] if value else []
        if value is None:
            return "null"
        if isinstance(value, bool):
            return "boolean"
        if isinstance(value, (int, float)):
            return "number"
        return "string"
    raw = json.dumps({"status": status, "shape": shape(body)}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()
