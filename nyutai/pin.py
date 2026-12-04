"""暗証番号（基本設計書 F-07、11/13 打ち合わせ）。

- 番号そのものは残さず、ハッシュ（PBKDF2）にして settings に持つ。
- はじめは 0000。
- 忘れたとき（12/05 コードレビューで変更）：前の「000 →［けす］3回」の隠しコマンドは、生徒が知ると
  だれでも管理画面に入れてしまうのでやめた。かわりに **8けたの「もどし番号」** を使う。
  もどし番号は設定（B8）にだけ出るので、ぶんたたさんが紙に書いて、iPad とは別の所にしまっておく。
  暗証番号の画面で、もどし番号（8けた）を入れて［OK］→ 暗証番号が 0000 に戻る。
- 5回続けてまちがえたら1分入れない（画面の側で数える）。
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3

from . import db

INITIAL_PIN = "0000"
PIN_LENGTHS = (4, 5, 6)
RECOVERY_LENGTH = 8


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


def is_initial(con: sqlite3.Connection) -> bool:
    """暗証番号が、はじめの 0000 のままか（管理メニューで「変えてください」と出すため）。"""
    return check(con, INITIAL_PIN)


def recovery_code(con: sqlite3.Connection) -> str:
    """8けたの もどし番号。まだなければ作る（だれにも当てられないように、ばらばらの数字）。"""
    code = db.get_setting(con, "pin_recovery_code")
    if not code:
        code = "".join(secrets.choice("0123456789") for _ in range(RECOVERY_LENGTH))
        db.set_setting(con, "pin_recovery_code", code)
    return code


def try_recover(con: sqlite3.Connection, code: str) -> bool:
    """もどし番号が合っていたら、暗証番号を 0000 に戻して True。"""
    if len(code) != RECOVERY_LENGTH or not (code.isascii() and code.isdecimal()):
        return False
    if hmac.compare_digest(code, recovery_code(con)):
        reset(con)
        return True
    return False
