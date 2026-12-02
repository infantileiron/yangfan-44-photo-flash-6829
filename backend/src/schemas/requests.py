from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints
from typing import Annotated

from src.constants.workflow import Decision

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Request):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class Import(Request):
    name: Name
    csv: Annotated[str, StringConstraints(min_length=1, max_length=1_000_000)]


class RunRequest(Request):
    dataset_id: Annotated[str, StringConstraints(min_length=36, max_length=36)]
    label: Name
    parameter: FiniteFloat


class ReviewRequest(Request):
    decision: Decision
    samples: Annotated[list[Annotated[str, StringConstraints(min_length=1, max_length=120)]], Field(max_length=500)]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=1000)]


class WithdrawalRequest(BaseModel):
    """撤回单： canonical 字段之外允许仪器/时段的常见别名，由服务层归一。"""

    model_config = ConfigDict(extra="allow")

    instrument: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=120)] = None
    start_at: Annotated[str | None, StringConstraints(max_length=60)] = None
    end_at: Annotated[str | None, StringConstraints(max_length=60)] = None
    period: Annotated[str | None, StringConstraints(max_length=200)] = None
    reason: Annotated[str | None, StringConstraints(max_length=1000)] = None
