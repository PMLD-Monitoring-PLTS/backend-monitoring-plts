import bcrypt


def hash_password(plain_password: str) -> str:
    """Hash password menggunakan bcrypt."""
    return bcrypt.hashpw(
        plain_password.encode("utf-8"),
        bcrypt.gensalt(),
    ).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifikasi password dengan hash yang tersimpan di database."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except ValueError:
        # bcrypt 5 menolak input > 72 byte; anggap salah, bukan error 500
        return False


# Dipakai saat email tidak terdaftar supaya waktu respons sama (tidak membocorkan email yang ada)
DUMMY_HASH = bcrypt.hashpw(b"solarpulse-dummy", bcrypt.gensalt()).decode("utf-8")
