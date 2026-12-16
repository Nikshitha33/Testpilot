from __future__ import annotations

from collections import defaultdict

from app.models import RegressionReport, TestExecution, TestResult, TestSuite


def compare_executions(
    db,
    baseline: TestExecution,
    current: TestExecution,
    baseline_suite: TestSuite,
    current_suite: TestSuite,
    baseline_environment,
    current_environment,
    baseline_results: list[TestResult],
    current_results: list[TestResult],
) -> tuple[list[RegressionReport], list[str]]:
    if baseline.project_id != current.project_id:
        raise ValueError("Baseline and current executions must belong to the same project")

    limitations: list[str] = []
    if baseline_environment.id != current_environment.id or baseline_environment.base_url != current_environment.base_url:
        limitations.append("Executions used different environment registrations or base URLs; compare findings cautiously.")
    if baseline_suite.specification_id != current_suite.specification_id:
        limitations.append("Executions used different specification versions; endpoint expectations may have changed.")

    old_by_fingerprint = _result_map(baseline_results)
    new_by_fingerprint = _result_map(current_results)
    reports: list[RegressionReport] = []
    threshold = current.performance_threshold_ms

    for fingerprint, result in new_by_fingerprint.items():
        previous = old_by_fingerprint.get(fingerprint)
        evidence = {
            "fingerprint": fingerprint,
            "previous_status": previous.status if previous else None,
            "current_status": result.status,
            "previous_http_status": previous.actual_status if previous else None,
            "current_http_status": result.actual_status,
            "previous_response_signature": previous.response_signature if previous else None,
            "current_response_signature": result.response_signature,
            "previous_response_time_ms": previous.response_time_ms if previous else None,
            "current_response_time_ms": result.response_time_ms,
        }

        if previous is None:
            _add(reports, current, baseline, "NEW TEST", evidence)
            continue

        old_passed = previous.status == "PASSED"
        new_passed = result.status == "PASSED"
        if old_passed and not new_passed:
            _add(reports, current, baseline, "NEW REGRESSION", evidence)
        elif not old_passed and not new_passed:
            _add(reports, current, baseline, "CONTINUING FAILURE", evidence)
        elif not old_passed and new_passed:
            _add(reports, current, baseline, "RECOVERED", evidence)

        if previous.response_signature and result.response_signature and previous.response_signature != result.response_signature:
            _add(reports, current, baseline, "RESPONSE CHANGE", evidence)

        if threshold and result.response_time_ms is not None and result.response_time_ms > threshold:
            was_within_threshold = previous.response_time_ms is None or previous.response_time_ms <= threshold
            if was_within_threshold:
                _add(reports, current, baseline, "PERFORMANCE REGRESSION", evidence | {"threshold_ms": threshold})

    for report in reports:
        report.limitations = limitations
        db.add(report)
    return reports, limitations


def _result_map(results: list[TestResult]) -> dict[str, TestResult]:
    grouped: dict[str, list[TestResult]] = defaultdict(list)
    for result in results:
        grouped[result.fingerprint].append(result)
    return {fingerprint: records[-1] for fingerprint, records in grouped.items()}


def _add(reports, current, baseline, classification, evidence):
    reports.append(RegressionReport(
        execution_id=current.id,
        baseline_execution_id=baseline.id,
        classification=classification,
        evidence=evidence,
        limitations=[],
    ))
