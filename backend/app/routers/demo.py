import hmac
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field

from app.core import demo
from app.core.dependencies import require_admin
from app.core.timezone import WIB
from app.core.weather import SITE_LAT, SITE_LON
from app.routers.telemetry import EXPECTED_DEVICE_KEY

router = APIRouter(prefix="/api/v1/demo", tags=["Mode demo"])

WeatherPreset = Literal["clear", "cloudy", "rain"]
Fault = Literal["battery_low", "overload"]


class DemoState(BaseModel):
    weather: WeatherPreset | None = Field(None, description="Cuaca paksaan; null = cuaca asli Open-Meteo")
    fault: Fault | None = Field(None, description="Gangguan yang sedang disimulasikan")
    fault_until: datetime | None = None
    version: int


class DemoResponse(BaseModel):
    status: str = "success"
    data: DemoState


class WeatherBody(BaseModel):
    weather: WeatherPreset | None


class FaultBody(BaseModel):
    fault: Fault
    minutes: int = Field(3, ge=1, le=30)


class DeviceDemo(BaseModel):
    """Yang perlu diketahui simulator: radiasi paksaan (null = pakai Open-Meteo) dan gangguan aktif."""

    gti: float | None
    cloud_cover: float | None
    fault: Fault | None
    version: int


def _resp(s: dict) -> DemoResponse:
    return DemoResponse(data=DemoState(**s))


@router.get("", response_model=DemoResponse, summary="Status mode demo")
def get_demo(_=Depends(require_admin)):
    return _resp(demo.snapshot())


@router.put("/weather", response_model=DemoResponse, summary="Paksa cuaca (null = kembali ke cuaca asli)")
def put_weather(body: WeatherBody, _=Depends(require_admin)):
    return _resp(demo.set_weather(body.weather))


@router.post("/fault", response_model=DemoResponse, summary="Picu gangguan selama beberapa menit")
def post_fault(body: FaultBody, _=Depends(require_admin)):
    return _resp(demo.set_fault(body.fault, body.minutes))


@router.delete("/fault", response_model=DemoResponse, summary="Hentikan gangguan sekarang")
def delete_fault(_=Depends(require_admin)):
    return _resp(demo.set_fault(None))


@router.get("/device", response_model=DeviceDemo, summary="State demo untuk simulator ESP8266")
def device_demo(x_device_api_key: str = Header(..., alias="X-Device-API-Key")):
    if not hmac.compare_digest(x_device_api_key.encode(), EXPECTED_DEVICE_KEY.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Akses ditolak. Kredensial tidak valid.")
    s = demo.snapshot()
    preset = s["weather"]
    return DeviceDemo(
        gti=demo.forced_gti(preset, datetime.now(WIB), SITE_LAT, SITE_LON) if preset else None,
        cloud_cover=demo.WEATHER_PRESETS[preset]["cloud_cover"] if preset else None,
        fault=s["fault"],
        version=s["version"],
    )
