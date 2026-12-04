"""バックアップ（基本設計書 F-18、11/13 打ち合わせ）。

- アプリを開いたときに自動で1回、［今すぐ取る］ボタンでも取る。
- data/backup/nyutaishitsu_YYYY-MM-DD_HHMMSS.sqlite3 の名前で丸ごと写す。
- 日付で数えて 7日分 を残し、それより古い日のものは消す。
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from . import db

KEEP_DAYS = 7


def backup_dir() -> Path:
    path = db.data_dir() / "backup"
    path.mkdir(parents=True, exist_ok=True)
    return path


def take(con: sqlite3.Connection, now: datetime | None = None, keep_days: int = KEEP_DAYS) -> Path:
    now = now or datetime.now()
    dest = backup_dir() / f"nyutaishitsu_{now:%Y-%m-%d_%H%M%S}.sqlite3"
    with sqlite3.connect(str(dest)) as out:
        con.backup(out)  # 使っている途中でも安全に写せる SQLite の機能
    out.close()
    db.set_setting(con, "last_backup_at", db.now_text(now))
    prune(keep_days)
    return dest


def prune(keep_days: int = KEEP_DAYS) -> list[Path]:
    files = sorted(backup_dir().glob("nyutaishitsu_*.sqlite3"))
    days = sorted({f.name[len("nyutaishitsu_"):][:10] for f in files}, reverse=True)
    keep = set(days[:keep_days])
    removed = []
    for f in files:
        if f.name[len("nyutaishitsu_"):][:10] not in keep:
            f.unlink()
            removed.append(f)
    return removed
