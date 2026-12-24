from pydantic import BaseModel, Field

from app.state_machine import ALLOWED_STATUSES


class InternalJobStartResponse(BaseModel):
    job_id: str
    status: str = Field(pattern="^(queued|processing|done|failed)$")


class InternalJobStatusResponse(BaseModel):
    job_id: str
    status: str = Field(pattern="^(queued|processing|done|failed)$")
    result_url: str | None = None
    error: str | None = None


class InternalOrderStatusResponse(BaseModel):
    order_id: int
    status: str
    preview_status: str | None = None
    full_status: str | None = None
    preview_url: str | None = None
    full_url: str | None = None


class InternalOrderUpdateRequest(BaseModel):
    kind: str = Field(pattern="^(preview|full)$")
    status: str
    result_url: str | None = None
    error: str | None = None

    @classmethod
    def validate_status(cls, status: str) -> str:
        if status not in ALLOWED_STATUSES:
            raise ValueError("status must be one of queued/processing/done/failed")
        return status


class StartPreviewRequest(BaseModel):
    order_id: int
    text: str | None = None


class StartFullRequest(BaseModel):
    order_id: int
    text: str | None = None
