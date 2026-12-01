import os

from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.core.thresholds import DEFAULT_THRESHOLDS
from app.models.thresholds import Thresholds
from app.models.users import User


def seed_superadmin(db: Session) -> None:
    """
    Membuat akun superadmin jika belum ada di database.
    Dipanggil otomatis saat server startup.
    """
    email = os.getenv("SUPERADMIN_EMAIL", "admin@plts.com")
    password = os.getenv("SUPERADMIN_PASSWORD", "")

    if not password:
        print("[Seeder] SUPERADMIN_PASSWORD belum dikonfigurasi di .env, skip seeding.")
        return

    # Cek apakah akun sudah ada (idempotent — aman dijalankan berulang kali)
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        # Superadmin dari versi lama belum punya role; pastikan tetap admin.
        if existing.role != "admin":
            existing.role = "admin"
            db.commit()
        print(f"[Seeder] Superadmin '{email}' sudah ada di database, skip seeding.")
        return

    superadmin = User(
        email=email,
        password=hash_password(password),
        role="admin",
        is_active=True,
    )
    db.add(superadmin)
    db.commit()
    print(f"[Seeder] Superadmin '{email}' berhasil dibuat.")


def seed_thresholds(db: Session) -> None:
    """Mengisi nilai threshold default jika belum ada di database."""
    created = 0
    for (metric, level), value in DEFAULT_THRESHOLDS.items():
        existing = (
            db.query(Thresholds)
            .filter(Thresholds.metric == metric, Thresholds.level == level)
            .first()
        )
        if not existing:
            db.add(Thresholds(metric=metric, level=level, threshold_value=value))
            created += 1

    if created > 0:
        db.commit()
        print(f"[Seeder] {created} threshold default berhasil dibuat.")
