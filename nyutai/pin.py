"""暗証番号（基本設計書 F-07、11/13 打ち合わせ）。

- 番号そのものは残さず、ハッシュ（PBKDF2）にして settings に持つ。
- はじめは 0000。
- 忘れたときの隠しコマンド（案）：暗証番号の画面で「000」まで入れて［けす］を押す、を3回続けると 0000 に戻る。
- 5回続けてまちがえたら1分入れない（画面の側で数える）。
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3

from . import db

INITIAL_PIN = "0000"
RESET_SEQUENCE = "000"
RESET_TIMES = 3


def _hash(pin: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 100_000).hex()


def set_pin(con: sqlite3.Connection, pin: str) -> None:
    if not (pin.isdigit() and 4 <= len(pin) <= 6):
        raise ValueError("暗証番号は4〜6けたの数字")
    salt = secrets.token_hex(16)
    db.set_setting(con, "pin_salt", salt)
    db.set_setting(con, "pin_hash", _hash(pin, salt))


def check(con: sqlite3.Connection, pin: str) -> bool:
    salt = db.get_setting(con, "pin_salt")
    stored = db.get_setting(con, "pin_hash")
    if not stored:
        set_pin(con, INITIAL_PIN)
        return check(con, pin)
    return hmac.compare_digest(_hash(pin, salt), stored)


def reset(con: sqlite3.Connection) -> None:
    set_pin(con, INITIAL_PIN)
