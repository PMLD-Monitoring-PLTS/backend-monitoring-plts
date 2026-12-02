import asyncio
import os
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

import app.models  # Import semua model agar terdaftar di Base
from app.core.database import Base, SessionLocal, engine
from app.core.migrations import run_migrations
from app.core.seeder import seed_superadmin, seed_thresholds
from app.core.thresholds import check_device_offline
from app.routers.alerts import router as alerts_router
from app.routers.auth import router as auth_router
from app.routers.auth_google import router as auth_google_router
from app.routers.demo import router as demo_router
from app.routers.internal import router as internal_router
from app.routers.system import router as system_router
from app.routers.telemetry import router as telemetry_router
from app.routers.users import router as users_router
from app.routers.weather import router as weather_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    1. Buat tabel schema standar SQLAlchemy.
    2. Aktifkan ekstensi TimescaleDB & ubah tabel telemetry menjadi Hypertable.
    3. Auto-seed superadmin saat server pertama kali start.
    """
    # 1. Buat tabel schema standar SQLAlchemy, lalu tambah kolom baru ke tabel lama
    Base.metadata.create_all(bind=engine)
    run_migrations(engine)

    # 2. Aktifkan ekstensi TimescaleDB & ubah tabel telemetry menjadi Hypertable
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE;"))
            conn.execute(text("SELECT create_hypertable('telemetry', 'timestamp', if_not_exists => TRUE);"))
    except Exception as e:
        print(f"[TimescaleDB] Info/Warning: {e}")

    # 3. Auto-seed superadmin & default thresholds
    db = SessionLocal()
    try:
        seed_superadmin(db)
        seed_thresholds(db)
    finally:
        db.close()

    # 4. Cek perangkat offline tiap menit (ingest tidak terjadi saat perangkat mati, jadi perlu pemeriksa terpisah)
    task = asyncio.create_task(offline_watchdog())
    yield
    task.cancel()


OFFLINE_CHECK_SECONDS = 60


async def offline_watchdog():
    while True:
        await asyncio.sleep(OFFLINE_CHECK_SECONDS)
        db = SessionLocal()
        try:
            await asyncio.to_thread(check_device_offline, db, datetime.now(timezone.utc))
        except Exception as e:  # pemeriksa tidak boleh mematikan server
            print(f"[Watchdog] Gagal cek perangkat offline: {e}")
            db.rollback()
        finally:
            db.close()


app = FastAPI(
    title="PLTS Monitoring API",
    description="API Monitoring PLTS untuk Web Dashboard dan Telegram Bot",
    version="1.3.0",
    lifespan=lifespan,
)

# Konfigurasi CORS agar Web Dashboard dapat mengakses API dari origin berbeda
# Default tanpa CORS: dashboard disajikan dari origin yang sama lewat nginx.
raw_origins = os.getenv("CORS_ORIGINS", "")
cors_origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]
allow_all_origins = cors_origins == ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=not allow_all_origins,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

# Registrasi Router
app.include_router(auth_router)
app.include_router(auth_google_router)
app.include_router(telemetry_router)
app.include_router(alerts_router)
app.include_router(system_router)
app.include_router(users_router)
app.include_router(internal_router)
app.include_router(weather_router)
app.include_router(demo_router)


@app.get("/health/db", tags=["System"])
def check_database():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"database": "connected"}
    except SQLAlchemyError:
        raise HTTPException(
            status_code=503,
            detail="Database connection failed",
        )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=3000, reload=True)
