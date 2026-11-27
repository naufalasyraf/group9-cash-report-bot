"""Konfigurasi dibaca dari file .env (atau variabel lingkungan)."""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


def _wajib(nama: str) -> str:
    nilai = os.getenv(nama, "").strip()
    if not nilai:
        raise RuntimeError(f"Variabel {nama} belum diisi di file .env")
    return nilai


def _bool(nama: str, default: bool) -> bool:
    nilai = os.getenv(nama)
    if nilai is None or nilai.strip() == "":
        return default
    return nilai.strip().lower() in ("1", "true", "ya", "yes")


@dataclass(frozen=True)
class Settings:
    telegram_token: str
    allowed_ids: frozenset
    gemini_api_key: str
    gemini_model: str
    gemini_model_cadangan: str
    spreadsheet_id: str
    sa_file: str
    use_tesseract: bool
    tesseract_cmd: str
    match_days: int
    data_dir: str


def load_settings() -> Settings:
    load_dotenv()
    ids_mentah = os.getenv("TELEGRAM_ALLOWED_IDS", "").replace(" ", "")
    ids = frozenset(int(x) for x in ids_mentah.split(",") if x)
    if not ids:
        raise RuntimeError(
            "TELEGRAM_ALLOWED_IDS kosong. Isi dengan ID Telegram yang boleh memakai bot "
            "(pisahkan dengan koma), supaya bot tidak bisa dipakai orang lain."
        )
    return Settings(
        telegram_token=_wajib("TELEGRAM_BOT_TOKEN"),
        allowed_ids=ids,
        gemini_api_key=_wajib("GEMINI_API_KEY"),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
        gemini_model_cadangan=os.getenv("GEMINI_MODEL_CADANGAN", "").strip(),
        spreadsheet_id=_wajib("SPREADSHEET_ID"),
        sa_file=os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "service_account.json").strip(),
        use_tesseract=_bool("USE_TESSERACT", True),
        tesseract_cmd=os.getenv("TESSERACT_CMD", "").strip(),
        match_days=int(os.getenv("MATCH_DAYS", "3") or 3),
        data_dir=os.getenv("DATA_DIR", "data").strip(),
    )
