import csv
import hmac
import io
import os
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import text
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.thresholds import (
    evaluate_causes,
    get_thresholds_map,
    process_alerts,
    readings_from_record,
)
from app.core.timezone import WIB, to_wib
from app.models.telemetry import Telemetry
from app.models.users import User
from app.schemas.telemetry import (
    DailyResponse,
    DailySummary,
    ElectricalReading,
    StatusCause,
    HistoryData,
    HistoryPoint,
    HistoryResponse,
    IngestResponse,
    RealtimeData,
    RealtimeResponse,
    TelemetryIngestRequest,
)

router = APIRouter(
    prefix="/api/v1/telemetry",
    tags=["Telemetry"],
)

EXPECTED_DEVICE_KEY = os.getenv("DEVICE_API_KEY", "")
if not EXPECTED_DEVICE_KEY:
    raise RuntimeError("DEVICE_API_KEY belum dikonfigurasi di .env")

EXPORT_MAX_RANGE = timedelta(days=93)
EXPORT_COLUMNS = (
    Telemetry.timestamp,
    Telemetry.device_id,
    Telemetry.load_voltage_panel,
    Telemetry.current_panel,
    Telemetry.power_panel,
    Telemetry.load_voltage_beban,
    Telemetry.current_beban,
    Telemetry.power_beban,
    Telemetry.load_voltage_baterai,
    Telemetry.current_baterai,
    Telemetry.power_baterai,
)

# Pemetaan nilai interval dari query param ke interval SQL
INTERVAL_MAP = {
    "5m":  "5 minutes",
    "10m": "10 minutes",
    "1h":  "1 hour",
    "1d":  "1 day",
}


@router.post(
    "/ingest",
    response_model=IngestResponse,
    status_code=status.HTTP_200_OK,
    summary="Ingest data telemetry dari sensor/simulator",
)
def ingest_telemetry(
    payload: TelemetryIngestRequest,
    x_device_api_key: str = Header(..., alias="X-Device-API-Key"),
    db: Session = Depends(get_db),
):
    if not hmac.compare_digest(x_device_api_key.encode(), EXPECTED_DEVICE_KEY.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Akses ditolak. Kredensial tidak valid.",
        )

    telemetry_record = Telemetry(
        timestamp=payload.timestamp,
        device_id=payload.device_id,
        load_voltage_panel=payload.metrics.panel.voltage,
        current_panel=payload.metrics.panel.current,
        power_panel=payload.metrics.panel.power,
        load_voltage_beban=payload.metrics.beban.voltage,
        current_beban=payload.metrics.beban.current,
        power_beban=payload.metrics.beban.power,
        load_voltage_baterai=payload.metrics.baterai.voltage,
        current_baterai=payload.metrics.baterai.current,
        power_baterai=payload.metrics.baterai.power,
    )

    try:
        db.add(telemetry_record)
        process_alerts(db, payload.timestamp, readings_from_record(telemetry_record))
        db.commit()
    except SQLAlchemyError as err:
        db.rollback()
        print(f"[Ingest] Gagal menyimpan: {err}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Gagal menyimpan data ke database.",
        )

    return IngestResponse(
        status="success",
        message="Telemetry data successfully recorded.",
    )


@router.get(
    "/latest",
    response_model=RealtimeResponse,
    status_code=status.HTTP_200_OK,
    summary="Fetch Data Realtime",
)
def get_latest_telemetry(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """
    Mengambil 9 metrik sensor terkini untuk Web Dashboard.
    """
    record = (
        db.query(Telemetry)
        .order_by(Telemetry.timestamp.desc())
        .first()
    )

    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Belum ada data telemetri yang tersedia.",
        )

    causes = evaluate_causes(readings_from_record(record), get_thresholds_map(db))
    system_status = (
        "critical" if any(c.level == "critical" for c in causes) else "warning" if causes else "normal"
    )

    return RealtimeResponse(
        status="success",
        data=RealtimeData(
            panel=ElectricalReading(
                voltage=record.load_voltage_panel,
                current=record.current_panel,
                power=record.power_panel,
            ),
            beban=ElectricalReading(
                voltage=record.load_voltage_beban,
                current=record.current_beban,
                power=record.power_beban,
            ),
            baterai=ElectricalReading(
                voltage=record.load_voltage_baterai,
                current=record.current_baterai,
                power=record.power_baterai,
            ),
            system_status=system_status,
            causes=[StatusCause(metric=c.metric, level=c.level, value=c.value, threshold=c.threshold) for c in causes],
            last_updated=to_wib(record.timestamp),
        ),
    )


@router.get(
    "/history",
    response_model=HistoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Fetch Riwayat Data (Grafik Tren)",
)
def get_telemetry_history(
    from_: datetime | None = Query(
        default=None,
        alias="from",
        description="Batas awal rentang waktu. Default 24 jam sebelum `to`.",
    ),
    to: datetime | None = Query(
        default=None,
        description="Batas akhir rentang waktu. Default sekarang.",
    ),
    interval: str = Query(
        default="10m",
        pattern="^(raw|5m|10m|1h|1d)$",
        description="Interval agregasi rata-rata. Pilihan: raw, 5m, 10m, 1h, 1d.",
    ),
    limit: int = Query(
        default=200,
        ge=1,
        le=1000,
        description="Batas maksimum jumlah titik data yang dikembalikan.",
    ),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """
    Mengambil data historis untuk grafik tren panel/beban/baterai.
    - interval=raw          : Data mentah per row.
    - interval=5m/10m/1h/1d : Rata-rata (AVG) per bucket waktu.
    """
    # Waktu sekarang dalam zona WIB
    now = datetime.now(WIB)

    resolved_to: datetime = to if isinstance(to, datetime) else now
    if resolved_to.tzinfo is None:
        resolved_to = resolved_to.replace(tzinfo=WIB)

    resolved_from: datetime = (
        from_ if isinstance(from_, datetime) else resolved_to - timedelta(hours=24)
    )
    if resolved_from.tzinfo is None:
        resolved_from = resolved_from.replace(tzinfo=WIB)

    resolved_interval: str = interval if isinstance(interval, str) else "10m"
    resolved_limit: int = limit if isinstance(limit, int) else 200

    if resolved_from >= resolved_to:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Parameter `from` harus lebih awal dari `to`.",
        )

    if resolved_interval == "raw":
        # Ambil titik TERBARU (DESC) lalu balik ke urutan waktu; +1 untuk mendeteksi data terpotong.
        rows = (
            db.query(Telemetry)
            .filter(Telemetry.timestamp >= resolved_from, Telemetry.timestamp <= resolved_to)
            .order_by(Telemetry.timestamp.desc())
            .limit(resolved_limit + 1)
            .all()
        )
        truncated = len(rows) > resolved_limit
        rows = list(reversed(rows[:resolved_limit]))
        points = [
            HistoryPoint(
                timestamp=to_wib(row.timestamp),
                panel=ElectricalReading(
                    voltage=row.load_voltage_panel,
                    current=row.current_panel,
                    power=row.power_panel,
                ),
                beban=ElectricalReading(
                    voltage=row.load_voltage_beban,
                    current=row.current_beban,
                    power=row.power_beban,
                ),
                baterai=ElectricalReading(
                    voltage=row.load_voltage_baterai,
                    current=row.current_baterai,
                    power=row.power_baterai,
                ),
            )
            for row in rows
        ]
    else:
        # Hitung rata-rata per bucket waktu menggunakan date_bin (PostgreSQL 14+)
        sql_interval = INTERVAL_MAP[resolved_interval]
        rows = db.execute(
            text("""
                SELECT
                    date_bin(
                        CAST(:interval AS INTERVAL),
                        timestamp,
                        TIMESTAMPTZ '2000-01-01'
                    ) AS bucket,
                    AVG(load_voltage_panel)   AS voltage_panel,
                    AVG(current_panel)        AS current_panel,
                    AVG(power_panel)          AS power_panel,
                    AVG(load_voltage_beban)   AS voltage_beban,
                    AVG(current_beban)        AS current_beban,
                    AVG(power_beban)          AS power_beban,
                    AVG(load_voltage_baterai) AS voltage_baterai,
                    AVG(current_baterai)      AS current_baterai,
                    AVG(power_baterai)        AS power_baterai
                FROM telemetry
                WHERE timestamp >= :from_ts AND timestamp <= :to_ts
                GROUP BY bucket
                ORDER BY bucket DESC
                LIMIT :limit
            """),
            {
                "interval": sql_interval,
                "from_ts": resolved_from,
                "to_ts": resolved_to,
                "limit": resolved_limit + 1,
            },
        ).fetchall()
        truncated = len(rows) > resolved_limit
        rows = list(reversed(rows[:resolved_limit]))

        points = [
            HistoryPoint(
                timestamp=to_wib(row.bucket),
                panel=ElectricalReading(
                    voltage=round(row.voltage_panel, 2),
                    current=round(row.current_panel, 2),
                    power=round(row.power_panel, 2),
                ),
                beban=ElectricalReading(
                    voltage=round(row.voltage_beban, 2),
                    current=round(row.current_beban, 2),
                    power=round(row.power_beban, 2),
                ),
                baterai=ElectricalReading(
                    voltage=round(row.voltage_baterai, 2),
                    current=round(row.current_baterai, 2),
                    power=round(row.power_baterai, 2),
                ),
            )
            for row in rows
        ]

    return HistoryResponse(
        status="success",
        data=HistoryData(**{
            "from": to_wib(resolved_from),
            "to": to_wib(resolved_to),
            "interval": resolved_interval,
            "points": points,
            "truncated": truncated,
        }),
    )


@router.get(
    "/export/csv",
    summary="Download riwayat data telemetri dalam format CSV",
    response_class=StreamingResponse,
)
def export_telemetry_csv(
    from_: datetime | None = Query(
        default=None,
        alias="from",
        description="Batas awal rentang waktu. Default 7 hari sebelum `to`.",
    ),
    to: datetime | None = Query(
        default=None,
        description="Batas akhir rentang waktu. Default saat ini (WIB).",
    ),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """
    Mengekspor data telemetri dari database ke file CSV.
    Dilindungi token JWT. Default rentang waktu: 7 hari terakhir.
    """
    now = datetime.now(WIB)
    resolved_to: datetime = to if isinstance(to, datetime) else now
    if resolved_to.tzinfo is None:
        resolved_to = resolved_to.replace(tzinfo=WIB)

    resolved_from = from_ if isinstance(from_, datetime) else resolved_to - timedelta(days=7)
    if resolved_from.tzinfo is None:
        resolved_from = resolved_from.replace(tzinfo=WIB)

    if resolved_from >= resolved_to:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Parameter `from` harus lebih awal dari `to`.",
        )
    # Semua baris dimuat ke memori sebelum dikirim, jadi rentang dibatasi (±134 ribu baris per 93 hari)
    if resolved_to - resolved_from > EXPORT_MAX_RANGE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Rentang ekspor maksimal {EXPORT_MAX_RANGE.days} hari.",
        )

    records = (
        db.query(*EXPORT_COLUMNS)
        .filter(Telemetry.timestamp >= resolved_from, Telemetry.timestamp <= resolved_to)
        .order_by(Telemetry.timestamp.asc())
        .all()
    )

    def iter_csv():
        output = io.StringIO()
        writer = csv.writer(output)

        writer.writerow([
            "timestamp",
            "device_id",
            "load_voltage_panel",
            "current_panel",
            "power_panel",
            "load_voltage_beban",
            "current_beban",
            "power_beban",
            "load_voltage_baterai",
            "current_baterai",
            "power_baterai",
        ])

        yield output.getvalue()
        output.seek(0)
        output.truncate(0)

        for row in records:
            writer.writerow([
                to_wib(row.timestamp).isoformat(),
                row.device_id,
                row.load_voltage_panel,
                row.current_panel,
                row.power_panel,
                row.load_voltage_beban,
                row.current_beban,
                row.power_beban,
                row.load_voltage_baterai,
                row.current_baterai,
                row.power_baterai,
            ])
            yield output.getvalue()
            output.seek(0)
            output.truncate(0)

    filename = f"telemetry_{resolved_to.strftime('%Y%m%d_%H%M%S')}.csv"

    return StreamingResponse(
        iter_csv(),
        media_type="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename={filename}",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


DAILY_SQL = text("""
    WITH buckets AS (
        SELECT
            date_bin(CAST('5 minutes' AS INTERVAL), timestamp, TIMESTAMPTZ '2000-01-01 00:00:00+07') AS bucket,
            AVG(power_panel)   AS p_panel,
            AVG(power_beban)   AS p_load,
            AVG(power_baterai) AS p_batt
        FROM telemetry
        WHERE timestamp >= :from_ts AND timestamp < :to_ts
        GROUP BY bucket
    ),
    energy AS (
        SELECT
            (bucket AT TIME ZONE 'Asia/Jakarta')::date AS day,
            SUM(p_panel) * 5 / 60.0                 AS panel_wh,
            SUM(p_load) * 5 / 60.0                  AS load_wh,
            SUM(GREATEST(p_batt, 0)) * 5 / 60.0     AS batt_in_wh,
            SUM(GREATEST(-p_batt, 0)) * 5 / 60.0    AS batt_out_wh,
            COUNT(*)                                AS n_buckets
        FROM buckets
        GROUP BY day
    ),
    extremes AS (
        SELECT
            (timestamp AT TIME ZONE 'Asia/Jakarta')::date AS day,
            MAX(power_panel)          AS pmax,
            MIN(load_voltage_baterai) AS vmin,
            MAX(load_voltage_baterai) AS vmax
        FROM telemetry
        WHERE timestamp >= :from_ts AND timestamp < :to_ts
        GROUP BY day
    ),
    alerts AS (
        SELECT
            (timestamp AT TIME ZONE 'Asia/Jakarta')::date AS day,
            COUNT(*) FILTER (WHERE level = 'warning')  AS n_warning,
            COUNT(*) FILTER (WHERE level = 'critical') AS n_critical
        FROM alert_logs
        WHERE timestamp >= :from_ts AND timestamp < :to_ts
        GROUP BY day
    )
    SELECT e.*, x.pmax, x.vmin, x.vmax,
           COALESCE(a.n_warning, 0) AS n_warning, COALESCE(a.n_critical, 0) AS n_critical
    FROM energy e
    JOIN extremes x USING (day)
    LEFT JOIN alerts a USING (day)
    ORDER BY day
""")

BUCKETS_PER_DAY = 24 * 60 // 5


@router.get(
    "/daily",
    response_model=DailyResponse,
    summary="Rekap energi harian (per hari WIB)",
)
def get_daily_summary(
    from_: datetime | None = Query(default=None, alias="from", description="Default: 00.00 WIB, 6 hari sebelum `to`."),
    to: datetime | None = Query(default=None, description="Default: sekarang."),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """
    Energi (Wh) dihitung dari rata-rata daya per bucket 5 menit dikali 5/60 jam.
    Bucket tanpa data tidak dijembatani, jadi energi adalah batas bawah bila `coverage` < 100.
    """
    now = datetime.now(WIB)
    resolved_to = to.replace(tzinfo=to.tzinfo or WIB) if to else now
    if from_:
        resolved_from = from_.replace(tzinfo=from_.tzinfo or WIB)
    else:
        start_today = to_wib(resolved_to).replace(hour=0, minute=0, second=0, microsecond=0)
        resolved_from = start_today - timedelta(days=6)
    if resolved_from >= resolved_to:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Parameter `from` harus lebih awal dari `to`.")
    if resolved_to - resolved_from > timedelta(days=366):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Rentang maksimal 366 hari.")

    rows = db.execute(DAILY_SQL, {"from_ts": resolved_from, "to_ts": resolved_to}).fetchall()
    today = to_wib(now).date()
    elapsed_today = max(1, int((now - now.replace(hour=0, minute=0, second=0, microsecond=0)).total_seconds() // 300))

    def coverage(day, n: int) -> float:
        expected = elapsed_today if day == today else BUCKETS_PER_DAY
        return round(min(100.0, n / expected * 100), 1)

    return DailyResponse(
        data=[
            DailySummary(
                date=row.day.isoformat(),
                panel_wh=round(row.panel_wh, 2),
                load_wh=round(row.load_wh, 2),
                battery_in_wh=round(row.batt_in_wh, 2),
                battery_out_wh=round(row.batt_out_wh, 2),
                panel_pmax=round(row.pmax, 2),
                battery_vmin=round(row.vmin, 2),
                battery_vmax=round(row.vmax, 2),
                coverage=coverage(row.day, row.n_buckets),
                alerts_warning=row.n_warning,
                alerts_critical=row.n_critical,
            )
            for row in rows
        ]
    )
