from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


SPEC_PATH = Path(__file__).parents[2] / "sample_app" / "openapi" / "testpilot-demo.yaml"


def test_project_spec_generation_and_review_workflow():
    with TestClient(app) as client:
        project = client.post("/api/projects", json={"name": "Workflow test"})
        assert project.status_code == 201
        project_id = project.json()["id"]

        uploaded = client.post(
            f"/api/projects/{project_id}/specifications",
            files={"file": (SPEC_PATH.name, SPEC_PATH.read_bytes(), "application/yaml")},
        )
        assert uploaded.status_code == 201, uploaded.text
        specification_id = uploaded.json()["id"]

        endpoints = client.get(f"/api/specifications/{specification_id}/endpoints")
        assert endpoints.status_code == 200
        assert len(endpoints.json()) == 8

        suite = client.post(f"/api/specifications/{specification_id}/generate-tests")
        assert suite.status_code == 201, suite.text
        suite_data = suite.json()
        assert suite_data["case_count"] > 8

        cases = client.get(f"/api/suites/{suite_data['id']}/cases")
        assert cases.status_code == 200
        assert {case["category"] for case in cases.json()} == {"positive", "negative", "boundary"}

        duplicate = client.post(f"/api/specifications/{specification_id}/generate-tests")
        assert duplicate.status_code == 201
        assert duplicate.json()["id"] == suite_data["id"]
        assert duplicate.json()["duplicate"] is True


def test_upload_rejects_non_spec_file():
    with TestClient(app) as client:
        project = client.post("/api/projects", json={"name": "Reject invalid upload"}).json()
        response = client.post(
            f"/api/projects/{project['id']}/specifications",
            files={"file": ("payload.txt", b"not an OpenAPI file", "text/plain")},
        )
        assert response.status_code == 415