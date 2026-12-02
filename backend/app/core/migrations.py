from sqlalchemy import text
from sqlalchemy.engine import Engine

# Proyek belum memakai Alembic; create_all tidak menambah kolom ke tabel lama,
# jadi kolom baru ditambahkan di sini secara idempotent.
# shortcut: cukup untuk perubahan aditif; pindah ke Alembic saat butuh rename/drop kolom.
STATEMENTS = [
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS role VARCHAR(20) NOT NULL DEFAULT 'viewer'",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS pending BOOLEAN NOT NULL DEFAULT false",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS password_changed_at TIMESTAMPTZ",
    "ALTER TABLE alert_logs ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ",
    "ALTER TABLE alert_logs ADD COLUMN IF NOT EXISTS resolved_at TIMESTAMPTZ",
    "ALTER TABLE alert_logs ADD COLUMN IF NOT EXISTS acknowledged_at TIMESTAMPTZ",
    "ALTER TABLE alert_logs ADD COLUMN IF NOT EXISTS acknowledged_by BIGINT REFERENCES users(id)",
    "ALTER TABLE alert_logs ADD COLUMN IF NOT EXISTS acknowledged_name VARCHAR(100)",
    "ALTER TABLE alert_logs ADD COLUMN IF NOT EXISTS acknowledged_via VARCHAR(20)",
    # Alert lama (sebelum ada episode) dianggap sudah selesai supaya tidak muncul sebagai aktif.
    "UPDATE alert_logs SET resolved_at = timestamp, last_seen_at = timestamp WHERE last_seen_at IS NULL",
    "CREATE INDEX IF NOT EXISTS ix_alert_logs_open ON alert_logs (metric) WHERE resolved_at IS NULL",
]


def run_migrations(engine: Engine) -> None:
    with engine.begin() as conn:
        for stmt in STATEMENTS:
            conn.execute(text(stmt))
