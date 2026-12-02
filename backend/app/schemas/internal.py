from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.alerts import AlertItem


class SubscriberUpsert(BaseModel):
    username: str | None = Field(None, max_length=100)


class SubscriberItem(BaseModel):
    chat_id: int
    username: str | None


class SubscribersResponse(BaseModel):
    status: str = "success"
    data: list[SubscriberItem]


class UndeliveredResponse(BaseModel):
    status: str = "success"
    data: list[AlertItem]


class DeliveryReport(BaseModel):
    alert_id: str = Field(..., description="Format alrt_<angka>")
    chat_id: int
    status: Literal["delivered", "failed"]
    error_message: str | None = Field(None, max_length=255)


class OkResponse(BaseModel):
    status: str = "success"
