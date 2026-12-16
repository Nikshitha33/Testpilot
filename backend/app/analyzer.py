from __future__ import annotations

import hashlib
import json
from typing import Any

import yaml
from openapi_spec_validator import validate_spec
from openapi_spec_validator.validation.exceptions import OpenAPIValidationError


HTTP_METHODS = {"get", "post", "put", "patch", "delete", "options", "head", "trace"}


class SpecificationError(ValueError):
    pass


def parse_specification(content: bytes, filename: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    try:
        text = content.decode("utf-8-sig")
        if filename.lower().endswith(".json"):
            document = json.loads(text)
        else:
            document = yaml.safe_load(text)
    except (UnicodeDecodeError, json.JSONDecodeError, yaml.YAMLError) as exc:
        raise SpecificationError(f"Could not parse specification: {exc}") from exc

    if not isinstance(document, dict):
        raise SpecificationError("Specification root must be an object")
    try:
        validate_spec(document)
    except (OpenAPIValidationError, Exception) as exc:
        raise SpecificationError(f"Invalid OpenAPI document: {exc}") from exc

    operations: list[dict[str, Any]] = []
    global_security = document.get("security", [])
    for path, path_item in document.get("paths", {}).items():
        if not isinstance(path_item, dict):
            continue
        path_parameters = path_item.get("parameters", [])
        for method, operation in path_item.items():
            if method.lower() not in HTTP_METHODS or not isinstance(operation, dict):
                continue
            parameters = _merge_parameters(path_parameters, operation.get("parameters", []), document)
            request_body = operation.get("requestBody", {})
            request_body = _resolve(document, request_body)
            content_types = request_body.get("content", {}) if isinstance(request_body, dict) else {}
            media = content_types.get("application/json") or next(iter(content_types.values()), {})
            request_schema = _resolve(document, media.get("schema", {})) if isinstance(media, dict) else {}
            responses = _resolve(document, operation.get("responses", {}))
            security = operation.get("security", global_security)
            operations.append({
                "path": path,
                "method": method.upper(),
                "operation_id": operation.get("operationId", f"{method}_{path}"),
                "summary": operation.get("summary", ""),
                "parameters": parameters,
                "request_schema": request_schema or None,
                "request_required": bool(request_body.get("required", False)) if isinstance(request_body, dict) else False,
                "responses": responses,
                "auth_required": bool(security),
            })

    if not operations:
        raise SpecificationError("No API operations were found in the specification")
    return document, operations


def specification_checksum(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _merge_parameters(path_parameters: list, operation_parameters: list, document: dict) -> list[dict[str, Any]]:
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for parameter in [*_resolve(document, path_parameters), *_resolve(document, operation_parameters)]:
        if not isinstance(parameter, dict) or "name" not in parameter or "in" not in parameter:
            continue
        schema = _resolve(document, parameter.get("schema", {}))
        merged[(parameter["name"], parameter["in"])] = {
            "name": parameter["name"],
            "in": parameter["in"],
            "required": bool(parameter.get("required", False)),
            "schema": schema,
        }
    return list(merged.values())


def _resolve(document: dict, value: Any, seen: set[str] | None = None) -> Any:
    if isinstance(value, list):
        return [_resolve(document, item, seen) for item in value]
    if not isinstance(value, dict):
        return value
    ref = value.get("$ref")
    if not ref:
        return {key: _resolve(document, item, seen) for key, item in value.items()}
    if not ref.startswith("#/" ):
        raise SpecificationError(f"External references are not supported: {ref}")
    seen = seen or set()
    if ref in seen:
        return {}
    target: Any = document
    try:
        for part in ref[2:].split("/"):
            target = target[part.replace("~1", "/").replace("~0", "~")]
    except (KeyError, TypeError) as exc:
        raise SpecificationError(f"Unresolvable reference: {ref}") from exc
    return _resolve(document, target, {*seen, ref})
