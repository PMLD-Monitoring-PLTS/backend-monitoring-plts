from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ThresholdLevel(BaseModel):
    warning: float = Field(..., description="Ambang batas peringatan dini (warning)")
    critical: float = Field(..., description="Ambang batas kritis (critical)")


class BateraiThresholdConfig(BaseModel):
    voltage_low: ThresholdLevel = Field(..., description="Satuan Volt (V). Semakin rendah semakin buruk")
    discharge_current: ThresholdLevel = Field(
        ...,
        description="Satuan mA. Nilai negatif (arah keluar dari baterai), semakin negatif semakin buruk",
    )
    voltage_high: ThresholdLevel | None = Field(
        None, description="Satuan Volt (V). Semakin tinggi semakin buruk. Opsional saat PUT (nilai lama dipakai)"
    )


class BebanThresholdConfig(BaseModel):
    current_high: ThresholdLevel = Field(..., description="Satuan mA. Semakin tinggi semakin buruk")


class ThresholdsConfig(BaseModel):
    baterai: BateraiThresholdConfig
    beban: BebanThresholdConfig | None = Field(None, description="Opsional saat PUT (nilai lama dipakai)")
    version: str | None = Field(
        None,
        description="Versi config dari GET. Kirim saat PUT; bila sudah diubah orang lain, server membalas 409",
    )


class ThresholdsResponse(BaseModel):
    status: str = "success"
    data: ThresholdsConfig


class ThresholdAuditItem(BaseModel):
    changed_at: datetime
    user_email: str | None
    metric: str
    level: str
    old_value: float | None
    new_value: float


class ThresholdAuditResponse(BaseModel):
    status: str = "success"
    data: list[ThresholdAuditItem]


class AlertItem(BaseModel):
    id: str = Field(..., description="ID alert terformat, contoh: alrt_0001")
    timestamp: datetime = Field(..., description="Waktu episode dimulai")
    level: Literal["warning", "critical"]
    metric: str
    value: float = Field(..., description="Nilai saat episode dimulai")
    threshold: float
    message: str
    state: Literal["active", "resolved"]
    last_seen_at: datetime | None = Field(None, description="Pembacaan terakhir yang masih melewati batas")
    resolved_at: datetime | None = None
    acknowledged_at: datetime | None = None
    acknowledged_by: str | None = Field(None, description="Siapa yang menandai dilihat: email (web) atau nama Telegram")
    acknowledged_via: Literal["web", "telegram"] | None = Field(None, description="Ditandai dari dashboard atau dari Telegram")
    delivered_to_telegram: bool


class AlertsLogData(BaseModel):
    alerts: list[AlertItem]
    next_cursor: str | None = Field(None, description="Kirim sebagai `cursor` untuk halaman berikutnya (lebih lama)")


class AlertsLogResponse(BaseModel):
    status: str = "success"
    data: AlertsLogData


class AlertResponse(BaseModel):
    status: str = "success"
    data: AlertItem
