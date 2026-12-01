from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.core import weather
from app.core.dependencies import get_current_user
from app.models.users import User

router = APIRouter(prefix="/api/v1/weather", tags=["Weather"])


class CurrentWeather(BaseModel):
    time: datetime
    is_day: bool
    temperature: float = Field(..., description="°C")
    cloud_cover: float = Field(..., description="%")
    precipitation: float = Field(..., description="mm dalam 15 menit terakhir")
    weather_code: int = Field(..., description="Kode cuaca WMO")
    condition: str = Field(..., description="clear | partly_cloudy | overcast | fog | drizzle | rain | storm")
    gti: float = Field(..., description="Radiasi pada bidang panel (W/m²)")
    expected_power_w: float


class HourForecast(BaseModel):
    time: datetime = Field(..., description="Label jam; nilainya rata-rata satu jam sebelum label")
    gti: float
    cloud_cover: float
    condition: str
    precipitation_probability: float | None
    expected_power_w: float


class PanelSpec(BaseModel):
    wp: float
    tilt: float
    azimuth: float = Field(..., description="0 selatan, ±180 utara")
    performance_ratio: float


class Site(BaseModel):
    latitude: float
    longitude: float


class WeatherData(BaseModel):
    current: CurrentWeather
    sunrise: datetime
    sunset: datetime
    forecast_today: list[HourForecast]
    expected_wh_today: float = Field(..., description="Perkiraan energi panel hari ini (Wh) dari prakiraan radiasi")
    panel: PanelSpec
    site: Site
    stale: bool = Field(..., description="True bila Open-Meteo gagal dihubungi dan data adalah cache lama")


class WeatherResponse(BaseModel):
    status: str = "success"
    data: WeatherData


@router.get("", response_model=WeatherResponse, summary="Cuaca lokasi PLTS dan perkiraan daya panel hari ini")
def get_weather(_: User = Depends(get_current_user)):
    data, stale = weather.get_weather()
    if data is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Data cuaca belum tersedia.")
    return WeatherResponse(data=WeatherData(**data, stale=stale))
