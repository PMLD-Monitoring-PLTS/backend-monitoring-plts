from datetime import datetime
from enum import Enum
from pydantic import BaseModel, Field


class SystemStatusEnum(str, Enum):
    NORMAL = "normal"
    WARNING = "warning"
    CRITICAL = "critical"


class ElectricalReading(BaseModel):
    voltage: float = Field(..., description="Tegangan dalam Volt (V)")
    current: float = Field(..., description="Arus dalam mA (boleh negatif untuk baterai)")
    power: float = Field(..., description="Daya dalam Watt (W)")


class TelemetryMetrics(BaseModel):
    panel: ElectricalReading
    beban: ElectricalReading
    baterai: ElectricalReading


class TelemetryIngestRequest(BaseModel):
    device_id: str = Field(..., description="ID perangkat ESP8266")
    timestamp: datetime = Field(..., description="Waktu pembacaan ISO 8601")
    metrics: TelemetryMetrics


class IngestResponse(BaseModel):
    status: str = "success"
    message: str = "Telemetry data successfully recorded."



# Latest endpoint
class StatusCause(BaseModel):
    metric: str = Field(..., description="Metrik penyebab, sama dengan `metric` di log alert")
    level: str = Field(..., description="warning atau critical")
    value: float
    threshold: float


class RealtimeData(BaseModel):
    panel: ElectricalReading
    beban: ElectricalReading
    baterai: ElectricalReading
    system_status: SystemStatusEnum
    causes: list[StatusCause] = Field(default_factory=list, description="Metrik yang membuat status tidak normal")
    last_updated: datetime


class RealtimeResponse(BaseModel):
    status: str = "success"
    data: RealtimeData


class HistoryPoint(BaseModel):
    timestamp: datetime
    panel: ElectricalReading
    beban: ElectricalReading
    baterai: ElectricalReading


class HistoryData(BaseModel):
    interval: str
    from_: datetime = Field(..., alias="from")
    to: datetime
    points: list[HistoryPoint]
    truncated: bool = Field(
        False,
        description="True bila titik melebihi `limit`; yang dikirim adalah `limit` titik TERBARU",
    )

    model_config = {"populate_by_name": True}


class HistoryResponse(BaseModel):
    status: str = "success"
    data: HistoryData


class DailySummary(BaseModel):
    date: str = Field(..., description="Tanggal WIB, YYYY-MM-DD")
    panel_wh: float = Field(..., description="Energi panel (Wh), dari rata-rata daya per 5 menit")
    load_wh: float = Field(..., description="Energi beban (Wh)")
    battery_in_wh: float = Field(..., description="Energi masuk ke baterai (Wh)")
    battery_out_wh: float = Field(..., description="Energi keluar dari baterai (Wh)")
    panel_pmax: float = Field(..., description="Daya panel tertinggi (W) dari data mentah")
    battery_vmin: float
    battery_vmax: float
    coverage: float = Field(..., description="Persentase bucket 5 menit yang berisi data (0–100)")
    alerts_warning: int
    alerts_critical: int


class DailyResponse(BaseModel):
    status: str = "success"
    data: list[DailySummary]
