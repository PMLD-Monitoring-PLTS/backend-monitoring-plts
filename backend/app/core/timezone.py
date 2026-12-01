from datetime import datetime, timedelta, timezone

# Zona waktu Indonesia Barat (WIB / UTC+7)
WIB = timezone(timedelta(hours=7))


def to_wib(dt: datetime) -> datetime:
    """Mengonversi objek datetime apapun ke zona waktu WIB (UTC+7)."""
    if dt is None:
        return dt
    if dt.tzinfo is None:
        return dt.replace(tzinfo=WIB)
    return dt.astimezone(WIB)
