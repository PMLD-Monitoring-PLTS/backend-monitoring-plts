from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ThresholdLevel(BaseModel):
    warning: float = Field(..., description="Ambang batas peringatan dini (warning)")
    critical: float = Field(..., description="Ambang batas kritis (critical)")


class BateraiThresholdConfig(BaseModel):
    voltage_low: ThresholdLevel = Field(..., description="Satuan Volt (V)")
    discharge_current: ThresholdLevel = Field(
        ...,
        description="Satuan mA. Nilai negatif (arah keluar dari baterai)",
    )


class ThresholdsConfig(BaseModel):
    baterai: BateraiThresholdConfig


class ThresholdsResponse(BaseModel):
    status: str = "success"
    data: ThresholdsConfig


class AlertItem(BaseModel):
    id: str = Field(..., description="ID alert terformat, contoh: alrt_0001")
    timestamp: datetime
    level: Literal["warning", "critical"]
    metric: str
    value: float
    threshold: float
    message: str
    delivered_to_telegram: bool


class AlertsLogData(BaseModel):
    alerts: list[AlertItem]


class AlertsLogResponse(BaseModel):
    status: str = "success"
    data: AlertsLogData
