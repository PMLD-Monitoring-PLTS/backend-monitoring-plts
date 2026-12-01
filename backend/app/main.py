import os
import sys
from contextlib import asynccontextmanager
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
from app.core.seeder import seed_superadmin, seed_thresholds
from app.routers.alerts import router as alerts_router
from app.routers.auth import router as auth_router
from app.routers.system import router as system_router
from app.routers.telemetry import router as telemetry_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    1. Buat tabel schema standar SQLAlchemy.
    2. Aktifkan ekstensi TimescaleDB & ubah tabel telemetry menjadi Hypertable.
    3. Auto-seed superadmin saat server pertama kali start.
    """
    # 1. Buat tabel schema standar SQLAlchemy
    Base.metadata.create_all(bind=engine)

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
    yield


app = FastAPI(
    title="PLTS Monitoring API",
    description="API Monitoring PLTS untuk Web Dashboard dan Telegram Bot",
    version="1.2.0",
    lifespan=lifespan,
)

# Konfigurasi CORS agar Web Dashboard dapat mengakses API dari origin berbeda
raw_origins = os.getenv("CORS_ORIGINS", "*")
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
app.include_router(telemetry_router)
app.include_router(alerts_router)
app.include_router(system_router)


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
