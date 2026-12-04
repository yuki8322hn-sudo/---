"""データベース（SQLite）の開け閉めと、設定の読み書き。

- DB のファイルの場所は data_dir() で決める。
  Android アプリでは Flet が教えてくれるアプリ専用の場所（FLET_APP_STORAGE_DATA）、
  Mac で動かすときも、flet run と同じ アプリ/.flet/storage/data/ に置く（tools/ のスクリプトと同じ DB を見るため）。
  別の場所で試すときは NYUTAI_DATA_DIR で変える（テストはこれを使う）。
- テーブルの形は db/schema.sql（schema_version で版を持つ）。
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
SCHEMA_FILE = APP_DIR / "db" / "schema.sql"
DB_NAME = "nyutaishitsu.sqlite3"
SCHEMA_VERSION = "2"

# はじめて開いたときに入れておく設定（B8 で変えられる）
DEFAULT_SETTINGS = {
    "classroom_name": "ぶんたたプログラミング教室（仮）",
    "template_in_subject": "【{教室名}】{名前}さんが入室しました",
    "template_in": "{名前}さんが {日付} {時刻} に {教室名} に着きました。\n\n※このメールは送信専用です。",
    "template_out_subject": "【{教室名}】{名前}さんが退室しました",
    "template_out": "{名前}さんが {日付} {時刻} に {教室名} を出ました。気をつけて帰ります。\n\n※このメールは送信専用です。",
    "smtp_host": "smtp.gmail.com",
    "smtp_port": "465",
    "smtp_security": "ssl",  # ssl / starttls / none（none はローカルの試験用だけ）
    "smtp_user": "",
    "smtp_app_password": "",
    "mail_mode": "outbox",  # outbox＝送らずにファイルへ書く（試験用）／smtp＝本当に送る
    "max_tries": "3",
    "duplicate_seconds": "60",
}


def now_text(now: datetime | None = None) -> str:
    return (now or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")


def data_dir() -> Path:
    base = os.getenv("NYUTAI_DATA_DIR") or os.getenv("FLET_APP_STORAGE_DATA")
    path = Path(base) if base else APP_DIR / ".flet" / "storage" / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    return data_dir() / DB_NAME


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(str(path or db_path()), timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init(con: sqlite3.Connection) -> None:
    """テーブルを作り、足りない設定を入れる（何回呼んでも同じ）。"""
    con.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
    for key, value in DEFAULT_SETTINGS.items():
        con.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, value))
    con.execute(
        "INSERT INTO settings(key, value) VALUES ('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (SCHEMA_VERSION,),
    )
    con.commit()


def get_setting(con: sqlite3.Connection, key: str, default: str = "") -> str:
    row = con.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(con: sqlite3.Connection, key: str, value: str) -> None:
    con.execute(
        "INSERT INTO settings(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
    con.commit()
