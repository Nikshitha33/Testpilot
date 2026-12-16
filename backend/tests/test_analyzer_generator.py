from pathlib import Path

import pytest

from app.analyzer import SpecificationError, parse_specification
from app.generator import generate_cases


SPEC_PATH = Path(__file__).parents[2] / "sample_app" / "openapi" / "testpilot-demo.yaml"


def test_extracts_operations_and_authentication():
    document, operations = parse_specification(SPEC_PATH.read_bytes(), SPEC_PATH.name)
    assert document["info"]["title"] == "TestPilot Demo API"
    assert len(operations) == 8
    order = next(operation for operation in operations if operation["operation_id"] == "createOrder")
    assert order["auth_required"] is True
    assert order["request_schema"]["required"] == ["product_id", "quantity"]


def test_rejects_malformed_specification():
    with pytest.raises(SpecificationError):
        parse_specification(b"not: [valid", "bad.yaml")


def test_generation_is_deterministic_and_covers_categories():
    _, operations = parse_specification(SPEC_PATH.read_bytes(), SPEC_PATH.name)
    create_user = next(operation for operation in operations if operation["operation_id"] == "createUser")
    first = generate_cases(create_user)
    second = generate_cases(create_user)
    assert [case["fingerprint"] for case in first] == [case["fingerprint"] for case in second]
    assert {case["category"] for case in first} == {"positive", "negative", "boundary"}
    assert any("Missing required body field" in case["name"] for case in first)


def test_undefined_expected_status_is_not_invented():
    endpoint = {"method": "GET", "path": "/items", "parameters": [], "responses": {}}
    assert generate_cases(endpoint)[0]["expected_status"] is None