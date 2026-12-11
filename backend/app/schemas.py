from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---- auth ----
class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=6, max_length=200)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class UserOut(ORM):
    id: int
    name: str
    email: str


class TokenOut(BaseModel):
    token: str
    user: UserOut


# ---- projects ----
class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    url: HttpUrl
    icon: str = "globe"
    test_email: str | None = None
    test_password: str | None = None
    reset_url: str | None = None


class ProjectPatch(BaseModel):
    name: str | None = None
    url: HttpUrl | None = None
    icon: str | None = None
    test_email: str | None = None
    test_password: str | None = None
    reset_url: str | None = None


class ProjectOut(ORM):
    id: int
    name: str
    url: str
    icon: str
    test_email: str | None
    has_test_password: bool = False
    reset_url: str | None
    created_at: datetime
    case_count: int = 0
    last_pass_rate: float | None = None
    last_run_at: datetime | None = None
    last_run_id: int | None = None


# ---- test cases ----
class CaseIn(BaseModel):
    case_id: str | None = None
    scenario: str = ""
    steps: str = ""
    expected: str = ""
    type: str = "Functional"
    priority: str = "Medium"


class CasePatch(BaseModel):
    case_id: str | None = None
    scenario: str | None = None
    steps: str | None = None
    expected: str | None = None
    type: str | None = None
    priority: str | None = None
    position: int | None = None


class CaseOut(ORM):
    id: int
    case_id: str
    scenario: str
    steps: str
    expected: str
    type: str
    priority: str
    position: int


class ImportCommitIn(BaseModel):
    token: str
    mapping: dict[str, str | None]   # field -> column header
    replace: bool = False


# ---- runs ----
class RunIn(BaseModel):
    types: list[str] = ["Functional", "UI", "Security", "Performance"]
    browsers: list[str] = ["chrome"]
    sizes: list[str] = ["desktop"]
    load_users: int = 100


class ResultOut(ORM):
    id: int
    test_case_id: int | None
    case_id: str
    scenario: str
    type: str
    priority: str
    browser: str
    screen: str
    status: str
    reason: str
    screenshot: str | None
    duration_ms: int
    details: dict
    overridden: bool


class RunOut(ORM):
    id: int
    project_id: int
    status: str
    settings: dict
    total_jobs: int
    done_jobs: int
    passed: int
    failed: int
    errors: int
    pass_rate: float
    metrics: dict
    summary: str
    verdict: str
    error: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    case_count: int = 0


class RunDetail(RunOut):
    project_name: str = ""
    project_url: str = ""
    results: list[ResultOut] = []


class OverrideIn(BaseModel):
    status: str = Field(pattern="^(Pass|Fail|Error)$")
    reason: str | None = None
