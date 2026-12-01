# PLTS Monitoring System — Backend & Ingestion API

Sistem backend berbasis untuk monitoring kondisi kelistrikan Pembangkit Listrik Tenaga Surya (PLTS) secara *real-time*. Sistem ini menyediakan API terotentikasi untuk kebutuhan **Web Dashboard** dan **Telegram Bot**, dilengkapi dengan modul **IoT Simulator / Dummy Data Generator** yang mereplikasi perilaku mikrokontroler (ESP8266) dengan mekanisme *fallback* ke CSV lokal.

Proyek ini dikembangkan sebagai bagian dari **Proyek Mandiri Lintas Disiplin Ilmu (PMLD)**.

---

## 🏗️ Arsitektur Sistem

```text
┌─────────────────────────────────┐
│     ESP8266 / IoT Simulator    │
│  (Mengirim data tiap 60 detik)  │
└────────────────┬────────────────┘
                 │ HTTP POST (X-Device-API-Key)
                 ▼
┌────────────────────────────────────────────────────────┐
│               FastAPI Ingestion Engine                 │
│                 (Port 3000 /api/v1)                    │
└───────┬──────────────────────────────┬─────────────────┘
        │                              │
        │ Tulis Data (Hypertable)      │ Baca Data (JWT Protected)
        ▼                              ▼
┌─────────────────────────┐    ┌─────────────────────────────────┐
│   TimescaleDB (PG 17)   │    │     Web Dashboard & Telegram    │
│ (Time-Series Partition) │    │      (/latest & /history)       │
└─────────────────────────┘    └─────────────────────────────────┘
        ▲
        │ (Koneksi DBeaver via Port 5433)
```

---

## 🚀 Tech Stack

| Kategori | Teknologi | Deskripsi |
| :--- | :--- | :--- |
| **Framework** | [FastAPI](https://fastapi.tiangolo.com/) (Python 3.12) | REST API performa tinggi, async-ready, dokumentasi otomatis OpenAPI/Swagger. |
| **Server ASGI** | [Uvicorn](https://www.uvicorn.org/) | Server ASGI standar industri untuk menjalankan aplikasi FastAPI. |
| **Database** | [TimescaleDB](https://www.timescale.com/) (PostgreSQL 17) | Database relasional time-series dengan fitur *Hypertables* dan partisi otomatis. |
| **ORM & Driver** | SQLAlchemy 2.0 & Psycopg 3 | Database toolkit modern dengan driver PostgreSQL generasi terbaru berbasis C/binary. |
| **Autentikasi** | JWT (python-jose) & Bcrypt | Keamanan ganda: API Key untuk mikrokontroler/simulator, JWT Bearer untuk user dashboard. |
| **Validasi Data** | Pydantic v2 | Validasi skema request/response dan penanganan zona waktu ISO 8601 (WIB / UTC+7). |
| **Container** | Docker & Docker Compose | Orkestrasi multi-container dengan *Multi-Stage Builds* untuk efisiensi ukuran image. |
| **Testing** | Pytest & HTTPX | Pengujian otomatis end-to-end (Auth, Ingestion, Realtime, & History). |
| **CI/CD** | GitHub Actions | Pipeline otomatis untuk Unit Testing & Build Docker Image pada branch `dev` dan `main`. |

---

## 📋 Prasyarat (Pre-requisites)

Sebelum memulai instalasi, pastikan perangkat Anda telah terpasang:

1. **Docker & Docker Desktop** *(Sangat Direkomendasikan)*
   * [Download Docker Desktop](https://www.docker.com/products/docker-desktop/)
   * Cukup gunakan Docker untuk menjalankan seluruh sistem (Database, Backend, dan Simulator) sekaligus tanpa perlu menginstal dependensi manual.
2. **Git**
   * [Download Git](https://git-scm.com/)
3. **DBeaver** *(Opsional, untuk melihat isi database visual)*
   * [Download DBeaver Community](https://dbeaver.io/)
4. **Python 3.12+** *(Hanya jika ingin menjalankan lokal tanpa Docker)*

---

## ⚙️ Instalasi dan Setup

### 1. Clone Repository
```bash
git clone https://github.com/username/monitoring-plts-backend.git
cd monitoring-plts-backend
```

### 2. Konfigurasi Environment Variables (`.env`)
Salin file template `.env.example` menjadi `.env` pada root project:

```bash
# Windows PowerShell
copy .env.example .env

# Linux / macOS
cp .env.example .env
```

Sesuaikan konfigurasi pada file [`.env`](.env):

```env
# ============================================================
# Environment Variables - PLTS Monitoring
# ============================================================

# Database Configuration (TimescaleDB Lokal via Docker Compose)
POSTGRES_DB=plts_db
POSTGRES_USER=postgres
POSTGRES_PASSWORD=postgres
DATABASE_URL=postgresql+psycopg://postgres:postgres@db:5432/plts_db

# Port host laptop untuk DBeaver/koneksi luar (Default: 5433 agar tidak bentrok)
DB_HOST_PORT=5433

# Device Ingestion API Key (Digunakan oleh Simulator & Backend). Wajib diisi, tanpa default.
DEVICE_API_KEY=ganti_dengan_string_acak

# Kunci untuk Telegram bot (endpoint /api/v1/internal). Wajib diisi.
SERVICE_API_KEY=ganti_dengan_string_acak

# Superadmin Credentials (Otomatis dibuat saat pertama kali server start)
SUPERADMIN_EMAIL=admin@plts.com
SUPERADMIN_PASSWORD=Admin@PLTS2026!

# JWT Authentication
JWT_SECRET_KEY=plts_jwt_secret_key_super_secure_2026_antigravity
JWT_ALGORITHM=HS256
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=480

# CORS (Pisahkan dengan koma jika lebih dari satu origin, atau '*' untuk development)
CORS_ORIGINS=*

# Simulator Configuration
INTERVAL_SECONDS=60
SCENARIO=NORMAL
```

---

## 💻 Penggunaan (Usage)

### Opsi 1: Menjalankan dengan Docker Compose *(Rekomendasi Utama)*

Cukup jalankan satu perintah berikut di root folder project:

```bash
docker compose up -d --build
```

Perintah ini akan secara otomatis:
1. Menyalakan container **TimescaleDB** di background.
2. Mem-build dan menyalakan **Backend FastAPI** di port `3000`.
3. Menginisialisasi tabel skema dan mengonversi tabel `telemetry` menjadi **Hypertable** TimescaleDB.
4. Melakukan *auto-seeding* akun Superadmin.
5. Menyalakan **Simulator IoT** yang langsung mengirim data telemetri berkala ke Backend.

#### Perintah Docker Compose Penting Lainnya:
```bash
# Melihat log aktivitas sistem secara live
docker compose logs -f

# Melihat log khusus simulator saja
docker compose logs -f simulator

# Menghentikan seluruh container
docker compose down

# Menghentikan container sekaligus menghapus database volume (reset bersih)
docker compose down -v
```

---

### Opsi 2: Menjalankan Manual di Host (Local Development)

Jika ingin mengembangkan tanpa Docker (pastikan PostgreSQL/TimescaleDB lokal sudah berjalan):

```bash
# 1. Buat dan aktifkan Virtual Environment
python -m venv venv
# Windows:
.\venv\Scripts\Activate.ps1
# Linux/macOS:
source venv/bin/activate

# 2. Install Dependencies
pip install -r backend/requirements.txt

# 3. Jalankan Backend
cd backend
uvicorn app.main:app --port 3000 --reload

# 4. Jalankan Simulator (Buka terminal baru)
python simulator/main.py
```

---

## 🌤️ Simulator Berbasis Cuaca

Selama PLTS fisik belum ada, simulator meniru ESP8266 dengan model fisik sederhana, bukan angka acak:

- **Desain (asumsi, bisa diubah lewat env `SITE_*` / `PANEL_*` / `BATTERY_WH`):** panel 20 Wp di Yogyakarta, menghadap utara dengan kemiringan 12°, aki VRLA 12 V 7,2 Ah, controller PWM, dan beban 5 V berupa ESP8266, lampu malam, isi daya HP sore, serta kipas siang.
- **Beban stokastik tapi tetap mengikuti siklus harian** (`simulator/load.py`, gaya model bottom-up RAMP). Tiap tanggal punya jadwal acak sendiri yang konsisten:
  - lampu menyala saat matahari terbenam (photocell)
  - isi daya HP sekitar pukul 19 ± 30 menit (tidak setiap hari), dengan arus konstan lalu menurun
  - kipas siang dalam beberapa jeda
  - ESP8266 sesekali menarik arus lebih saat mengirim WiFi
- **Kedipan radiasi per menit karena awan** (`simulator/flicker.py`). Fluktuasinya terbesar saat langit berawan sebagian.
- **Radiasi matahari** pada bidang panel diambil dari Open-Meteo (gratis, tanpa API key). Kalau offline, simulator memakai model langit cerah dengan awan acak.
- **Perilaku sistem:** aki mengisi dan mengosong mengikuti selisih daya. Controller memotong arus panel saat aki penuh dan memutus beban saat aki hampir habis. Tegangan dan arus diturunkan dari kondisi itu.
- **Skenario uji** (`SCENARIO`): `LOW_BATTERY`, `HIGH_LOAD`, `LOW_PANEL_OUTPUT` (lihat `simulator/scenario.py`).
- **Isi riwayat N hari ke belakang** dari cuaca historis, supaya grafik langsung terisi:
  ```bash
  docker compose run --rm simulator python backfill.py 7
  ```
- **Self-check model:** `cd simulator && python -m unittest test_plant`

Backend memakai sumber cuaca dan rumus daya yang sama di `GET /api/v1/weather` (cuaca terkini, jam terbit/terbenam, perkiraan daya panel per jam, dan perkiraan energi hari ini).

---

## 📡 Dokumentasi Endpoint API

Setelah backend aktif, dokumentasi interaktif OpenAPI dapat diakses langsung melalui browser di:
* **Swagger UI:** [http://localhost:3000/docs](http://localhost:3000/docs)
* **ReDoc:** [http://localhost:3000/redoc](http://localhost:3000/redoc)

### Ringkasan Endpoint Utama:

| Method | Endpoint | Auth | Deskripsi |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/auth/login` | Publik | Login Superadmin menggunakan email & password, mengembalikan Bearer JWT Token. |
| `POST` | `/api/v1/auth/logout` | JWT Bearer | Logout sesi aktif. |
| `POST` | `/api/v1/telemetry/ingest` | `X-Device-API-Key` | Endpoint penerimaan data telemetri dari mikrokontroler ESP8266 / Simulator (otomatis mencatat alert jika melewati threshold). |
| `GET` | `/api/v1/telemetry/latest` | JWT Bearer | Mengambil pembacaan 9 metrik sensor terakhir dan status sistem (*normal/warning/critical*). |
| `GET` | `/api/v1/telemetry/history` | JWT Bearer | Mengambil riwayat data historis/grafik tren dengan interval agregasi (`raw`, `5m`, `10m`, `1h`, `1d`). |
| `GET` | `/api/v1/telemetry/export/csv` | JWT Bearer | Mengunduh riwayat telemetri dalam format CSV (default 7 hari terakhir). |
| `GET` | `/api/v1/alerts/config` | JWT Bearer | Mengambil konfigurasi ambang batas *warning* & *critical* saat ini. |
| `PUT` | `/api/v1/alerts/config` | JWT Bearer | Memperbarui ambang batas *warning* & *critical* pada database. |
| `GET` | `/api/v1/alerts/log` | JWT Bearer | Mengambil riwayat log peringatan (`from`, `to`, `level`, `limit`) untuk Web Dashboard. |
| `GET` | `/api/v1/system/status` | JWT Bearer | Mengecek status koneksi device (`device_online`, `ingest_last_seen`) dan versi API. |
| `GET` | `/health/db` | Publik | Health-check konektivitas engine database. |
| `GET` | `/api/v1/auth/me` | JWT Bearer | Profil dan role pengguna yang sedang login. |
| `POST` | `/api/v1/auth/change-password` | JWT Bearer | Ganti password sendiri (token lama dicabut). |
| `GET/POST/PATCH` | `/api/v1/users` | JWT Bearer (admin) | Kelola pengguna dan role (`admin` / `viewer`). |
| `GET` | `/api/v1/telemetry/daily` | JWT Bearer | Rekap energi harian (Wh), puncak panel, min/maks baterai, jumlah alert per hari WIB. |
| `GET` | `/api/v1/alerts/config/audit` | JWT Bearer | Riwayat perubahan ambang batas. |
| `POST` | `/api/v1/alerts/log/{id}/ack` | JWT Bearer | Tandai alert sudah dilihat. |
| `*` | `/api/v1/internal/...` | `X-Service-Key` | Endpoint untuk Telegram bot: subscriber dan catatan pengiriman alert. |

> **Alert berbentuk episode.** Satu baris dibuka saat batas terlampaui dan ditutup saat nilai pulih (histeresis 0,1 V / 100 mA). Watchdog membuka alert `device.offline` bila tidak ada data lebih dari 3 menit. Logout mencabut token.

---

## 📊 Akses Database via DBeaver

Untuk memantau tabel dan data time-series secara langsung:
* **Host:** `127.0.0.1` (atau `localhost`)
* **Port:** `5433` *(sesuai nilai `DB_HOST_PORT`)*
* **Database:** `plts_db`
* **Username:** `postgres`
* **Password:** `postgres` *(sesuai file `.env`)*

> 💡 **Verifikasi TimescaleDB Hypertable di DBeaver:**  
> Jalankan query berikut di SQL Editor DBeaver untuk memastikan status hypertable:
> ```sql
> SELECT * FROM timescaledb_information.hypertables;
> ```

---

## 🧪 Menjalankan Unit Testing

Proyek ini dilengkapi dengan pengujian otomatis mencakup autentikasi, telemetri, alerting/thresholds, dan status sistem.

**Menjalankan test secara cepat dan steril via Docker:**
```bash
docker run --rm -v "${PWD}/backend:/app" -w /app --env-file backend/.env python:3.12-slim sh -c "pip install --no-cache-dir -r requirements.txt pytest httpx && pytest tests/ -v"
```

**Atau jalankan langsung di terminal lokal (jika venv terpasang):**
```bash
cd backend
pytest tests/ -v
```

---

## 📁 Struktur Direktori Proyek

```text
monitoring-plts-backend/
├── .github/
│   └── workflows/
│       └── ci.yml               # Pipeline CI GitHub Actions (Test & Docker Build)
│
├── backend/
│   ├── app/
│   │   ├── core/
│   │   │   ├── database.py      # SQLAlchemy engine, session maker, timezone config
│   │   │   ├── dependencies.py  # Dependency injection (JWT User Verification)
│   │   │   ├── jwt.py           # Pembuatan & verifikasi token JWT
│   │   │   ├── security.py      # Hashing & verifikasi password via bcrypt
│   │   │   ├── seeder.py        # Idempotent seeder untuk Superadmin & Thresholds
│   │   │   ├── thresholds.py    # Pembacaan, evaluasi status, & logging alert
│   │   │   └── timezone.py      # Konverter zona waktu WIB (UTC+7)
│   │   ├── models/
│   │   │   ├── telemetry.py     # Model Telemetry TimescaleDB Hypertable
│   │   │   ├── users.py         # Model User & Auth
│   │   │   └── ...              # Model Thresholds, AlertLog, AlertDeliveries, TelegramUser
│   │   ├── routers/
│   │   │   ├── alerts.py        # Handler route /alerts/config & /alerts/log
│   │   │   ├── auth.py          # Handler route /login & /logout
│   │   │   ├── system.py        # Handler route /system/status
│   │   │   └── telemetry.py     # Handler route /ingest, /latest, /history
│   │   ├── schemas/
│   │   │   ├── alerts.py        # Pydantic schema threshold & alert log
│   │   │   ├── auth.py          # Pydantic schema request/response auth
│   │   │   ├── system.py        # Pydantic schema status sistem
│   │   │   └── telemetry.py     # Pydantic schema metrik telemetri & agregasi
│   │   └── main.py              # Entrypoint FastAPI, CORS, router, lifespan hypertable
│   ├── tests/
│   │   ├── conftest.py          # Pytest fixtures, test database setup, mock client
│   │   ├── test_alerts.py       # Unit tests /alerts/config & /alerts/log
│   │   ├── test_auth.py         # Unit tests login, logout, & security tokens
│   │   ├── test_system.py       # Unit tests /system/status
│   │   └── test_telemetry.py    # Unit tests ingest, auth guard, latest, & history
│   ├── Dockerfile               # Multi-stage production Dockerfile untuk backend
│   └── requirements.txt         # Daftar dependensi Python backend
│
├── simulator/
│   ├── main.py                  # Client HTTP ingestion loop (mengirim data ke API)
│   ├── generate.py              # Generator 9 metrik sensor berbasis skenario (WIB +07:00)
│   ├── scenario.py              # Definisi skenario (NORMAL, LOW_BATTERY, HIGH_LOAD, dll)
│   ├── csv_writer.py            # Local backup CSV writer (fallback jika API unreachable)
│   └── Dockerfile               # Multi-stage production Dockerfile untuk simulator
│
├── data/
│   └── plts_telemetry.csv       # File backup CSV lokal simulator (di-ignore dari git)
│
├── .dockerignore                # Mencegah file rahasia/cache masuk ke Docker image
├── .gitignore                   # Proteksi git dari credentials, venv, & cache
├── docker-compose.yml           # Orkestrasi container Database, Backend, & Simulator
├── .env.example                 # Template environment variables
└── README.md                    # Dokumentasi utama proyek
```

---

## 🌿 Alur Kerja Git & Branching Strategy

Proyek ini menerapkan aturan branch protection: branch `main` dan `dev` **hanya dapat digabungkan melalui Pull Request**.

| Branch | Tujuan | Aturan Akses |
| :--- | :--- | :--- |
| `feature/<nama-fitur>` | Tempat pengerjaan fitur baru atau perbaikan oleh developer. | Bebas push langsung oleh developer. |
| `dev` | Tempat integrasi seluruh fitur dan target testing. | Dilindungi; merge via Pull Request dari `feature/*`. |
| `main` | Source code versi stabil yang siap rilis/produksi. | Dilindungi; merge via Pull Request dari `dev`. |

### Format Standar Pesan Commit
Gunakan konvensi commit standar industri berikut:
* `feat:` Fitur baru (contoh: `feat: add date_bin aggregation for history endpoint`)
* `fix:` Perbaikan bug (contoh: `fix: handle timezone mismatch on ingest`)
* `test:` Menambah atau mengubah unit test (contoh: `test: add unit tests for jwt logout`)
* `ci:` Konfigurasi pipeline CI/CD (contoh: `ci: configure timescaledb service in test job`)
* `docs:` Pembaruan dokumentasi (contoh: `docs: update setup and usage instructions`)
* `refactor:` Restrukturisasi kode tanpa mengubah fungsionalitas (contoh: `refactor: extract to_wib timezone converter`)

---

## 👥 Pengembang

Dikembangkan oleh Tim PMLD — Sistem Monitoring PLTS Berbasis Web Dashboard dan Telegram Bot.
