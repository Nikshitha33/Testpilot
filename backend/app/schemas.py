from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)


class EnvironmentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    base_url: str = Field(min_length=8, max_length=2048)
    allowed_hosts: list[str] = Field(min_length=1, max_length=20)


class ExecutionCreate(BaseModel):
    suite_id: int = Field(gt=0)
    environment_id: int = Field(gt=0)
    case_ids: list[int] | None = Field(default=None, max_length=200)
    performance_threshold_ms: float | None = Field(default=None, gt=0, le=120000)


class RegressionCompare(BaseModel):
    baseline_execution_id: int = Field(gt=0)
