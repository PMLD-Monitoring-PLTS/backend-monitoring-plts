from datetime import datetime

from pydantic import BaseModel, Field


class SystemStatusData(BaseModel):
    device_online: bool = Field(..., description="True jika ada data masuk dalam 3 menit terakhir")
    ingest_last_seen: datetime | None = Field(
        default=None,
        description="Waktu terakhir data telemetri diterima (WIB)",
    )
    api_version: str = Field(..., description="Versi API saat ini")
    server_now: datetime = Field(..., description="Waktu server (WIB), untuk mengoreksi jam klien")


class SystemStatusResponse(BaseModel):
    status: str = "success"
    data: SystemStatusData
