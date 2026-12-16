from types import SimpleNamespace

import pytest

from app.regression import compare_executions


def test_classifies_new_failure_continuing_failure_recovery_and_new_case():
    baseline = SimpleNamespace(id=1, project_id=1, performance_threshold_ms=None)
    current = SimpleNamespace(id=2, project_id=1, performance_threshold_ms=None)
    suite_a = SimpleNamespace(specification_id=1)
    suite_b = SimpleNamespace(specification_id=1)
    environment = SimpleNamespace(id=1, base_url="http://localhost:8000")
    old = [
        result("pass-to-fail", "PASSED"),
        result("fail-again", "FAILED"),
        result("fix", "FAILED"),
    ]
    new = [
        result("pass-to-fail", "FAILED"),
        result("fail-again", "FAILED"),
        result("fix", "PASSED"),
        result("new", "PASSED"),
    ]
    reports, limitations = compare_executions(SimpleNamespace(add=lambda _: None), baseline, current, suite_a, suite_b, environment, environment, old, new)
    labels = [report.classification for report in reports]
    assert labels.count("NEW REGRESSION") == 1
    assert labels.count("CONTINUING FAILURE") == 1
    assert labels.count("RECOVERED") == 1
    assert labels.count("NEW TEST") == 1
    assert limitations == []


def test_marks_environment_and_specification_mismatch():
    baseline = SimpleNamespace(id=1, project_id=1, performance_threshold_ms=None)
    current = SimpleNamespace(id=2, project_id=1, performance_threshold_ms=None)
    reports, limitations = compare_executions(
        SimpleNamespace(add=lambda _: None), baseline, current,
        SimpleNamespace(specification_id=10), SimpleNamespace(specification_id=11),
        SimpleNamespace(id=1, base_url="http://one"), SimpleNamespace(id=2, base_url="http://two"), [], [],
    )
    assert len(limitations) == 2
    assert reports == []


def test_rejects_baseline_from_another_project():
    with pytest.raises(ValueError):
        compare_executions(
            SimpleNamespace(add=lambda _: None),
            SimpleNamespace(id=1, project_id=1), SimpleNamespace(id=2, project_id=2),
            SimpleNamespace(specification_id=1), SimpleNamespace(specification_id=1),
            SimpleNamespace(id=1, base_url="http://same"), SimpleNamespace(id=1, base_url="http://same"), [], [],
        )


def result(fingerprint, status):
    return SimpleNamespace(
        fingerprint=fingerprint, status=status, actual_status=200 if status == "PASSED" else 500,
        response_signature=f"sig-{status}", response_time_ms=12.0,
    )