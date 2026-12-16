from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.analyzer import SpecificationError, parse_specification, specification_checksum
from app.config import MAX_SPEC_BYTES
from app.db import get_db
from app.execution import execute_case
from app.generator import generate_cases
from app.models import ApiSpecification, Endpoint, Environment, Project, RegressionReport, TestCase, TestExecution, TestResult, TestSuite
from app.regression import compare_executions
from app.schemas import EnvironmentCreate, ExecutionCreate, ProjectCreate, RegressionCompare
from app.security import TargetRejected, validate_environment


router = APIRouter(prefix="/api")
health_router = APIRouter()


@health_router.get("/health")
def health():
    return {"status": "ok", "service": "testpilot"}


@router.post("/projects", status_code=status.HTTP_201_CREATED)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)):
    project = Project(name=payload.name.strip(), description=payload.description.strip())
    db.add(project)
    db.commit()
    db.refresh(project)
    return serialize_project(project)


@router.get("/projects")
def list_projects(db: Session = Depends(get_db)):
    rows = db.scalars(select(Project).order_by(Project.created_at.desc())).all()
    return [serialize_project(row) for row in rows]


@router.get("/projects/{project_id}")
def get_project(project_id: int, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return serialize_project(project)


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: int, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    db.delete(project)
    db.commit()


@router.post("/projects/{project_id}/environments", status_code=status.HTTP_201_CREATED)
def create_environment(project_id: int, payload: EnvironmentCreate, db: Session = Depends(get_db)):
    if not db.get(Project, project_id):
        raise HTTPException(404, "Project not found")
    hosts = [host.strip().lower().rstrip(".") for host in payload.allowed_hosts]
    environment = Environment(project_id=project_id, name=payload.name.strip(), base_url=payload.base_url.strip(), allowed_hosts=hosts)
    try:
        validate_environment(environment)
    except TargetRejected as exc:
        raise HTTPException(422, str(exc)) from exc
    db.add(environment)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(409, "An environment with this name already exists") from exc
    db.refresh(environment)
    return serialize_environment(environment)


@router.get("/projects/{project_id}/environments")
def list_environments(project_id: int, db: Session = Depends(get_db)):
    if not db.get(Project, project_id):
        raise HTTPException(404, "Project not found")
    rows = db.scalars(select(Environment).where(Environment.project_id == project_id).order_by(Environment.id)).all()
    return [serialize_environment(row) for row in rows]


@router.post("/projects/{project_id}/specifications", status_code=status.HTTP_201_CREATED)
async def upload_specification(project_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not db.get(Project, project_id):
        raise HTTPException(404, "Project not found")
    filename = file.filename or ""
    if not filename.lower().endswith((".json", ".yaml", ".yml")):
        raise HTTPException(415, "Upload a .json, .yaml, or .yml OpenAPI document")
    content = await file.read(MAX_SPEC_BYTES + 1)
    if len(content) > MAX_SPEC_BYTES:
        raise HTTPException(413, f"Specification exceeds the {MAX_SPEC_BYTES}-byte upload limit")
    try:
        document, operations = parse_specification(content, filename)
    except SpecificationError as exc:
        raise HTTPException(422, str(exc)) from exc
    checksum = specification_checksum(content)
    existing = db.scalar(select(ApiSpecification).where(ApiSpecification.project_id == project_id, ApiSpecification.checksum == checksum))
    if existing:
        return serialize_specification(existing, duplicate=True)
    info = document.get("info", {})
    specification = ApiSpecification(
        project_id=project_id, title=info.get("title", filename), version=str(info.get("version", "")),
        checksum=checksum, source_name=filename[:255], document=document,
    )
    db.add(specification)
    db.flush()
    for operation in operations:
        db.add(Endpoint(specification_id=specification.id, **operation))
    db.commit()
    db.refresh(specification)
    return serialize_specification(specification)


@router.get("/projects/{project_id}/specifications")
def list_specifications(project_id: int, db: Session = Depends(get_db)):
    if not db.get(Project, project_id):
        raise HTTPException(404, "Project not found")
    rows = db.scalars(select(ApiSpecification).where(ApiSpecification.project_id == project_id).order_by(ApiSpecification.created_at.desc())).all()
    return [serialize_specification(row) for row in rows]


@router.get("/specifications/{specification_id}/endpoints")
def list_endpoints(specification_id: int, db: Session = Depends(get_db)):
    if not db.get(ApiSpecification, specification_id):
        raise HTTPException(404, "Specification not found")
    rows = db.scalars(select(Endpoint).where(Endpoint.specification_id == specification_id).order_by(Endpoint.path, Endpoint.method)).all()
    return [serialize_endpoint(row) for row in rows]


@router.post("/specifications/{specification_id}/generate-tests", status_code=status.HTTP_201_CREATED)
def generate_tests(specification_id: int, db: Session = Depends(get_db)):
    specification = db.get(ApiSpecification, specification_id)
    if not specification:
        raise HTTPException(404, "Specification not found")
    suite_name = f"Generated {specification.version or specification.checksum[:8]}"
    suite = db.scalar(select(TestSuite).where(TestSuite.specification_id == specification_id, TestSuite.name == suite_name))
    if suite:
        return serialize_suite(suite, duplicate=True)
    suite = TestSuite(project_id=specification.project_id, specification_id=specification.id, name=suite_name)
    db.add(suite)
    db.flush()
    endpoints = db.scalars(select(Endpoint).where(Endpoint.specification_id == specification_id)).all()
    for endpoint in endpoints:
        for case in generate_cases(serialize_endpoint(endpoint)):
            db.add(TestCase(suite_id=suite.id, endpoint_id=endpoint.id, **case))
    db.commit()
    db.refresh(suite)
    return serialize_suite(suite)


@router.get("/suites/{suite_id}")
def get_suite(suite_id: int, db: Session = Depends(get_db)):
    suite = db.get(TestSuite, suite_id)
    if not suite:
        raise HTTPException(404, "Test suite not found")
    return serialize_suite(suite)


@router.get("/suites/{suite_id}/cases")
def list_cases(
    suite_id: int,
    category: str | None = Query(default=None, pattern="^(positive|negative|boundary)$"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    if not db.get(TestSuite, suite_id):
        raise HTTPException(404, "Test suite not found")
    statement = select(TestCase).where(TestCase.suite_id == suite_id)
    if category:
        statement = statement.where(TestCase.category == category)
    rows = db.scalars(statement.options(joinedload(TestCase.endpoint)).order_by(TestCase.id).offset(offset).limit(limit)).all()
    return [serialize_case(row) for row in rows]


@router.post("/executions", status_code=status.HTTP_201_CREATED)
def create_execution(payload: ExecutionCreate, db: Session = Depends(get_db)):
    suite = db.get(TestSuite, payload.suite_id)
    environment = db.get(Environment, payload.environment_id)
    if not suite or not environment:
        raise HTTPException(404, "Test suite or environment not found")
    if suite.project_id != environment.project_id:
        raise HTTPException(422, "Suite and environment must belong to the same project")
    try:
        validate_environment(environment)
    except TargetRejected as exc:
        raise HTTPException(422, str(exc)) from exc
    statement = select(TestCase).where(TestCase.suite_id == suite.id).options(joinedload(TestCase.endpoint)).order_by(TestCase.id)
    if payload.case_ids is not None:
        statement = statement.where(TestCase.id.in_(payload.case_ids))
    cases = db.scalars(statement).all()
    if not cases:
        raise HTTPException(422, "Select at least one test case from the suite")
    execution = TestExecution(
        project_id=suite.project_id, suite_id=suite.id, environment_id=environment.id,
        performance_threshold_ms=payload.performance_threshold_ms,
    )
    db.add(execution)
    db.flush()
    for case in cases:
        execute_case(db, execution, case, environment)
    results = db.scalars(select(TestResult).where(TestResult.execution_id == execution.id)).all()
    execution.status = "COMPLETED" if all(row.status != "ERROR" for row in results) else "COMPLETED_WITH_ERRORS"
    execution.completed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(execution)
    return serialize_execution(execution, results)


@router.get("/executions")
def list_executions(
    project_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=30, ge=1, le=100), offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    statement = select(TestExecution).order_by(TestExecution.started_at.desc())
    if project_id:
        statement = statement.where(TestExecution.project_id == project_id)
    rows = db.scalars(statement.offset(offset).limit(limit)).all()
    return [serialize_execution(row) for row in rows]


@router.get("/executions/{execution_id}")
def get_execution(execution_id: int, db: Session = Depends(get_db)):
    execution = db.get(TestExecution, execution_id)
    if not execution:
        raise HTTPException(404, "Execution not found")
    return serialize_execution(execution)


@router.get("/executions/{execution_id}/results")
def list_results(execution_id: int, db: Session = Depends(get_db)):
    if not db.get(TestExecution, execution_id):
        raise HTTPException(404, "Execution not found")
    rows = db.scalars(
        select(TestResult).where(TestResult.execution_id == execution_id)
        .options(joinedload(TestResult.case).joinedload(TestCase.endpoint)).order_by(TestResult.id)
    ).all()
    return [serialize_result(row) for row in rows]


@router.post("/executions/{execution_id}/compare", status_code=status.HTTP_201_CREATED)
def compare_execution(execution_id: int, payload: RegressionCompare, db: Session = Depends(get_db)):
    current = db.get(TestExecution, execution_id)
    baseline = db.get(TestExecution, payload.baseline_execution_id)
    if not current or not baseline:
        raise HTTPException(404, "Current or baseline execution not found")
    if current.id == baseline.id:
        raise HTTPException(422, "An execution cannot be compared to itself")
    baseline_results = db.scalars(select(TestResult).where(TestResult.execution_id == baseline.id)).all()
    current_results = db.scalars(select(TestResult).where(TestResult.execution_id == current.id)).all()
    try:
        reports, limitations = compare_executions(
            db, baseline, current, db.get(TestSuite, baseline.suite_id), db.get(TestSuite, current.suite_id),
            db.get(Environment, baseline.environment_id), db.get(Environment, current.environment_id),
            baseline_results, current_results,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return {"execution_id": current.id, "baseline_execution_id": baseline.id, "limitations": limitations, "findings": [serialize_regression(row) for row in reports]}


@router.get("/regressions/{regression_id}")
def get_regression(regression_id: int, db: Session = Depends(get_db)):
    report = db.get(RegressionReport, regression_id)
    if not report:
        raise HTTPException(404, "Regression finding not found")
    return serialize_regression(report)


@router.get("/analytics/overview")
def analytics_overview(db: Session = Depends(get_db)):
    projects = db.scalar(select(func.count(Project.id))) or 0
    executions = db.scalars(select(TestExecution).order_by(TestExecution.started_at.desc())).all()
    results = db.scalars(select(TestResult)).all()
    counts = {name: sum(row.status == name for row in results) for name in ("PASSED", "FAILED", "ERROR", "SKIPPED", "INCONCLUSIVE")}
    total = len(results)
    timed = [row.response_time_ms for row in results if row.response_time_ms is not None]
    regressions = db.scalar(select(func.count(RegressionReport.id)).where(RegressionReport.classification == "NEW REGRESSION")) or 0
    return {
        "total_projects": projects, "total_executions": len(executions), "total_test_results": total,
        "passed": counts["PASSED"], "failed": counts["FAILED"], "errors": counts["ERROR"],
        "skipped": counts["SKIPPED"], "inconclusive": counts["INCONCLUSIVE"],
        "pass_percentage": round(counts["PASSED"] * 100 / total, 1) if total else 0,
        "average_response_time_ms": round(sum(timed) / len(timed), 2) if timed else 0,
        "regression_count": regressions, "recent_executions": [serialize_execution(row) for row in executions[:8]],
    }


@router.get("/analytics/trends")
def analytics_trends(project_id: int | None = Query(default=None, gt=0), db: Session = Depends(get_db)):
    statement = select(TestExecution).order_by(TestExecution.started_at)
    if project_id:
        statement = statement.where(TestExecution.project_id == project_id)
    rows = db.scalars(statement).all()
    trend = []
    for execution in rows:
        grouped = db.execute(select(TestResult.status, func.count(TestResult.id)).where(TestResult.execution_id == execution.id).group_by(TestResult.status)).all()
        counts = {name.lower(): count for name, count in grouped}
        trend.append({"execution_id": execution.id, "date": _iso(execution.started_at), "passed": counts.get("passed", 0), "failed": counts.get("failed", 0), "errors": counts.get("error", 0)})
    return {"trends": trend}


def serialize_project(project):
    return {"id": project.id, "name": project.name, "description": project.description, "created_at": _iso(project.created_at)}


def serialize_environment(environment):
    return {"id": environment.id, "project_id": environment.project_id, "name": environment.name, "base_url": environment.base_url, "allowed_hosts": environment.allowed_hosts}


def serialize_specification(specification, duplicate=False):
    return {"id": specification.id, "project_id": specification.project_id, "title": specification.title, "version": specification.version, "checksum": specification.checksum, "source_name": specification.source_name, "created_at": _iso(specification.created_at), "duplicate": duplicate}


def serialize_endpoint(endpoint):
    return {"id": endpoint.id, "specification_id": endpoint.specification_id, "operation_id": endpoint.operation_id, "path": endpoint.path, "method": endpoint.method, "summary": endpoint.summary, "parameters": endpoint.parameters, "request_schema": endpoint.request_schema, "request_required": endpoint.request_required, "responses": endpoint.responses, "auth_required": endpoint.auth_required}


def serialize_suite(suite, duplicate=False):
    return {"id": suite.id, "project_id": suite.project_id, "specification_id": suite.specification_id, "name": suite.name, "case_count": len(suite.cases), "created_at": _iso(suite.created_at), "duplicate": duplicate}


def serialize_case(case):
    endpoint = case.endpoint
    return {"id": case.id, "fingerprint": case.fingerprint, "name": case.name, "category": case.category, "priority": case.priority, "method": endpoint.method, "path": endpoint.path, "auth_required": endpoint.auth_required, "request_data": case.request_data, "expected_status": case.expected_status, "expected_schema": case.expected_schema}


def serialize_execution(execution, results=None):
    results = execution.results if results is None else results
    counts = {name: sum(row.status == name for row in results) for name in ("PASSED", "FAILED", "ERROR", "SKIPPED", "INCONCLUSIVE")}
    return {"id": execution.id, "project_id": execution.project_id, "suite_id": execution.suite_id, "environment_id": execution.environment_id, "status": execution.status, "started_at": _iso(execution.started_at), "completed_at": _iso(execution.completed_at), "performance_threshold_ms": execution.performance_threshold_ms, "result_counts": counts, "total": len(results)}


def serialize_result(result):
    case = result.case
    return {"id": result.id, "case_id": case.id, "fingerprint": result.fingerprint, "name": case.name, "category": case.category, "method": case.endpoint.method, "path": case.endpoint.path, "status": result.status, "expected_status": result.expected_status, "actual_status": result.actual_status, "response_time_ms": result.response_time_ms, "schema_valid": result.schema_valid, "errors": result.errors, "request": result.request_evidence, "response": result.response_evidence}


def serialize_regression(report):
    return {"id": report.id, "execution_id": report.execution_id, "baseline_execution_id": report.baseline_execution_id, "classification": report.classification, "evidence": report.evidence, "limitations": report.limitations, "created_at": _iso(report.created_at)}


def _iso(value):
    return value.isoformat() if value else None