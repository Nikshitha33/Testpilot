from __future__ import annotations

import hashlib
import json
from typing import Any


def generate_cases(endpoint: dict[str, Any]) -> list[dict[str, Any]]:
    base = _valid_request(endpoint)
    cases = [_case(endpoint, "positive", "Valid request", base, _success_status(endpoint), _success_schema(endpoint))]

    for parameter in endpoint.get("parameters", []):
        if parameter.get("required"):
            request = _copy(base)
            request[_location(parameter["in"])].pop(parameter["name"], None)
            cases.append(_case(endpoint, "negative", f"Missing required {parameter['in']} parameter: {parameter['name']}", request, _error_status(endpoint), None))
        schema = parameter.get("schema", {})
        if parameter.get("in") == "path" and schema.get("type") in {"integer", "number"}:
            minimum = schema.get("minimum", 1)
            for label, value, category in (("minimum", minimum, "boundary"), ("below minimum", minimum - 1, "negative")):
                request = _copy(base)
                request["path_params"][parameter["name"]] = value
                expected = _success_status(endpoint) if category == "boundary" else _resource_error_status(endpoint)
                cases.append(_case(endpoint, category, f"{label.title()} path boundary: {parameter['name']}", request, expected, _success_schema(endpoint) if category == "boundary" else None))

    if endpoint.get("auth_required"):
        request = _copy(base)
        request.setdefault("headers", {})["Authorization"] = "Bearer invalid-testpilot-token"
        cases.append(_case(endpoint, "negative", "Invalid bearer authentication", request, _auth_error_status(endpoint), None))

    schema = endpoint.get("request_schema") or {}
    properties = schema.get("properties", {})
    for name in schema.get("required", []):
        request = _copy(base)
        request.setdefault("body", {}).pop(name, None)
        cases.append(_case(endpoint, "negative", f"Missing required body field: {name}", request, _error_status(endpoint), None))

    for name, field in properties.items():
        path = _field_location(schema, name)
        if field.get("enum"):
            invalid = "__invalid_enum__"
            if invalid in field["enum"]:
                invalid = "__not_a_valid_value__"
            request = _copy(base)
            _set_path(request.setdefault("body", {}), path, invalid)
            cases.append(_case(endpoint, "negative", f"Invalid enum value: {name}", request, _error_status(endpoint), None))
        elif field.get("type") in {"integer", "number"}:
            minimum = field.get("minimum", 0)
            maximum = field.get("maximum", minimum + 10)
            for label, value in (("minimum", minimum), ("maximum", maximum), ("below minimum", minimum - 1), ("above maximum", maximum + 1)):
                request = _copy(base)
                _set_path(request.setdefault("body", {}), path, value)
                category = "boundary" if label in {"minimum", "maximum"} else "negative"
                cases.append(_case(endpoint, category, f"{label.title()} boundary: {name}", request, _success_status(endpoint) if category == "boundary" else _error_status(endpoint), _success_schema(endpoint) if category == "boundary" else None))
            request = _copy(base)
            _set_path(request.setdefault("body", {}), path, "invalid-number")
            cases.append(_case(endpoint, "negative", f"Invalid numeric type: {name}", request, _error_status(endpoint), None))
        elif field.get("type") == "string":
            minimum = field.get("minLength", 1)
            maximum = field.get("maxLength", max(minimum, 32))
            for label, value in (("minimum", "x" * minimum), ("maximum", "x" * min(maximum, 256)), ("empty", "")):
                request = _copy(base)
                _set_path(request.setdefault("body", {}), path, value)
                category = "boundary" if label != "empty" or minimum == 0 else "negative"
                cases.append(_case(endpoint, category, f"{label.title()} string boundary: {name}", request, _success_status(endpoint) if category == "boundary" else _error_status(endpoint), _success_schema(endpoint) if category == "boundary" else None))

    unique: dict[str, dict[str, Any]] = {}
    for case in cases:
        unique.setdefault(case["fingerprint"], case)
    return list(unique.values())


def _valid_request(endpoint: dict[str, Any]) -> dict[str, Any]:
    request: dict[str, Any] = {"path_params": {}, "query": {}, "headers": {}, "body": None}
    for parameter in endpoint.get("parameters", []):
        if not parameter.get("required"):
            continue
        request[_location(parameter["in"])][parameter["name"]] = _example(parameter.get("schema", {}))
    schema = endpoint.get("request_schema") or {}
    if endpoint.get("request_required") or schema:
        request["body"] = _object_example(schema)
    return request


def _object_example(schema: dict[str, Any]) -> Any:
    if "example" in schema:
        return schema["example"]
    if "default" in schema:
        return schema["default"]
    if schema.get("type") == "array":
        return [_example(schema.get("items", {}))]
    if schema.get("type") == "object" or "properties" in schema:
        required = set(schema.get("required", schema.get("properties", {}).keys()))
        return {name: _example(field) for name, field in schema.get("properties", {}).items() if name in required}
    return _example(schema)


def _example(schema: dict[str, Any]) -> Any:
    if "example" in schema:
        return schema["example"]
    if "default" in schema:
        return schema["default"]
    if schema.get("enum"):
        return schema["enum"][0]
    kind = schema.get("type", "string")
    if kind == "integer":
        return int(schema.get("minimum", 1))
    if kind == "number":
        return float(schema.get("minimum", 1))
    if kind == "boolean":
        return True
    if kind == "array":
        return [_example(schema.get("items", {}))]
    if kind == "object":
        return _object_example(schema)
    return "test-value"


def _case(endpoint: dict, category: str, name: str, request: dict, expected_status: int | None, expected_schema: dict | None) -> dict:
    normalized = {"method": endpoint["method"], "path": endpoint["path"], "category": category, "name": name, "request": request}
    fingerprint = hashlib.sha256(json.dumps(normalized, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {
        "fingerprint": fingerprint,
        "name": name,
        "category": category,
        "priority": "high" if category == "negative" else "medium",
        "request_data": request,
        "expected_status": expected_status,
        "expected_schema": expected_schema,
    }


def _success_status(endpoint: dict) -> int | None:
    codes = [int(code) for code in endpoint.get("responses", {}) if str(code).isdigit() and 200 <= int(code) < 300]
    return min(codes) if codes else None


def _error_status(endpoint: dict) -> int | None:
    codes = [int(code) for code in endpoint.get("responses", {}) if str(code).isdigit() and 400 <= int(code) < 500]
    preferred = [code for code in (400, 422, 404, 409) if code in codes]
    return preferred[0] if preferred else min((code for code in codes if code not in {401, 403}), default=None)


def _auth_error_status(endpoint: dict) -> int | None:
    codes = [int(code) for code in endpoint.get("responses", {}) if str(code).isdigit()]
    return next((code for code in (401, 403) if code in codes), None)


def _resource_error_status(endpoint: dict) -> int | None:
    codes = [int(code) for code in endpoint.get("responses", {}) if str(code).isdigit()]
    return 404 if 404 in codes else _error_status(endpoint)


def _success_schema(endpoint: dict) -> dict | None:
    status = _success_status(endpoint)
    response = endpoint.get("responses", {}).get(str(status), {}) if status else {}
    content = response.get("content", {}) if isinstance(response, dict) else {}
    media = content.get("application/json") or next(iter(content.values()), {})
    return media.get("schema") if isinstance(media, dict) else None


def _location(location: str) -> str:
    return "path_params" if location == "path" else "headers" if location == "header" else "query"


def _field_location(schema: dict, name: str) -> list[str]:
    return [name]


def _set_path(target: dict, path: list[str], value: Any) -> None:
    current = target
    for segment in path[:-1]:
        current = current.setdefault(segment, {})
    current[path[-1]] = value


def _copy(value: Any) -> Any:
    return json.loads(json.dumps(value))