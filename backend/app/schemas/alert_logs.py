from datetime import datetime
from typing import Literal, Self

from pydantic import Field, model_validator

from .base import BaseModel
from .monitoring import SEVERITY_LABELS

DOWNGRADED_LABEL = "已降級"


class AlertLog(BaseModel):
    id: int
    event_id: str
    host_name: str
    severity: int = Field(ge=0, le=5)
    severity_label: str
    occurred_at: datetime
    last_observed_at: datetime
    resolved_at: datetime | None = None
    acknowledged: bool
    source: str
    message: str

    status: Literal["active", "downgraded", "resolved"] = "active"

    @model_validator(mode="after")
    def set_status(self) -> Self:
        if self.severity_label == DOWNGRADED_LABEL:
            self.status = "downgraded"
            self.severity_label = SEVERITY_LABELS[self.severity]
        if self.resolved_at is not None:
            self.status = "resolved"
        return self


class AlertLogPage(BaseModel):
    items: list[AlertLog]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)
