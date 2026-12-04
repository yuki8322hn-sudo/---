"""B4 生徒一覧・B5 生徒の登録と編集（基本設計書 F-11 生徒の登録・変更、F-12 送り先の登録・テスト送信、6章のエラー文）。

画面（Flet）とは切りはなしてあるので、画面なしで試せる（tests/test_students.py）。
- 生徒番号は自動。頭の数字がコース（コースの prefix × 1000 ＋ 001〜999）。QR の中身もこの番号。
- 番号が変わるとカードを作り直すことになるので、一度保存した生徒のコースは変えない。
- 送り先は4人まで。消した送り先は行を残して deleted_at の印（通知の記録とつながっているため）。
- 退会：退会日を入れる。その日までは使え、その次の日からカードもメールも止まる（記録は消さない）。
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import date

from . import db, mailer
from .settings import SettingError

MAX_CONTACTS = 4
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
STATES = {"active": "在籍中", "paused": "休会", "left": "退会した"}


@dataclass
class Contact:
    contact_id: int | None
    label: str
    address: str


def state_of(row, today: date | None = None) -> str:
    """active / paused / left（退会日を過ぎた）"""
    d = (today or date.today()).isoformat()
    if row["left_on"] and row["left_on"] < d:
        return "left"
    return row["status"]


def search(con: sqlite3.Connection, course_id: int | None = None, state: str | None = "active",
           query: str = "", today: date | None = None) -> list[dict]:
    """B4 の一覧。state=None ならすべて。"""
    rows = con.execute(
        "SELECT s.*, c.name AS course, "
        "(SELECT COUNT(*) FROM contacts t WHERE t.student_id = s.student_id AND t.deleted_at IS NULL) AS n_contacts "
        "FROM students s JOIN courses c USING(course_id) ORDER BY s.student_id").fetchall()
    out = []
    q = (query or "").strip()
    for r in rows:
        st = state_of(r, today)
        if course_id is not None and r["course_id"] != course_id:
            continue
        if state is not None and st != state:
            continue
        if q and q not in r["name"]:
            continue
        out.append({**dict(r), "state": st})
    return out


def get(con: sqlite3.Connection, student_id: int) -> sqlite3.Row | None:
    return con.execute("SELECT s.*, c.name AS course FROM students s JOIN courses c USING(course_id) "
                       "WHERE student_id = ?", (student_id,)).fetchone()


def contacts(con: sqlite3.Connection, student_id: int) -> list[Contact]:
    return [Contact(r["contact_id"], r["label"], r["address"]) for r in con.execute(
        "SELECT * FROM contacts WHERE student_id = ? AND deleted_at IS NULL ORDER BY contact_id", (student_id,))]


def next_id(con: sqlite3.Connection, course_id: int) -> int:
    c = con.execute("SELECT prefix FROM courses WHERE course_id = ?", (course_id,)).fetchone()
    if c is None:
        raise SettingError("コースを選んでください。")
    lo, hi = c["prefix"] * 1000 + 1, c["prefix"] * 1000 + 999
    top = con.execute("SELECT MAX(student_id) FROM students WHERE student_id BETWEEN ? AND ?", (lo, hi)).fetchone()[0]
    n = (top or lo - 1) + 1
    if n > hi:
        raise SettingError("このコースの生徒番号がいっぱいです（999人まで）。")
    return n


def parse_day(text: str) -> str | None:
    t = (text or "").strip().replace("/", "-")
    if not t:
        return None
    try:
        return date.fromisoformat("-".join(p.zfill(2) for p in t.split("-"))).isoformat()
    except ValueError:
        raise SettingError("退会日は 2027/3/31 のように入れてください。") from None


def _check_contacts(items: list[Contact]) -> list[Contact]:
    items = [Contact(c.contact_id, (c.label or "").strip(), (c.address or "").strip()) for c in items]
    items = [c for c in items if c.label or c.address]  # 空の行は無視
    if not items:
        raise SettingError("送り先を1人以上入れてください。")
    if len(items) > MAX_CONTACTS:
        raise SettingError("送り先は4人までです。")
    seen = set()
    for c in items:
        if len(c.label) > 10:
            raise SettingError("呼び名は10文字までにしてください。")
        if not EMAIL.fullmatch(c.address):
            raise SettingError(f"メールアドレスを確かめてください。（{c.address or '空'}）")
        key = c.address.lower()
        if key in seen:
            raise SettingError("このアドレスはもう登録されています。")
        seen.add(key)
    return items


def save(con: sqlite3.Connection, student_id: int | None, *, name: str, course_id, status: str = "active",
         left_on: str = "", memo: str = "", contacts_: list[Contact] | None = None) -> int:
    """生徒と送り先をまとめて保存して、生徒番号を返す。おかしいときは SettingError（何も保存しない）。"""
    name = (name or "").strip()
    if not name:
        raise SettingError("名前を入れてください。")
    if len(name) > 20:
        raise SettingError("名前は20文字までにしてください。")
    if status not in ("active", "paused"):
        raise SettingError("状態を選んでください。")
    memo = (memo or "").strip()
    if len(memo) > 200:
        raise SettingError("メモは200文字までにしてください。")
    left = parse_day(left_on)
    items = _check_contacts(contacts_ or [])
    try:
        course_id = int(course_id)
    except (TypeError, ValueError):
        raise SettingError("コースを選んでください。") from None

    if student_id is None:
        sid = next_id(con, course_id)
    else:
        old = get(con, student_id)
        if old is None:
            raise SettingError("その生徒は見つかりません。")
        if old["course_id"] != course_id:
            raise SettingError("一度保存した生徒のコースは変えられません（生徒番号とQRカードが変わるため）。")
        sid = student_id

    now = db.now_text()
    with con:
        if student_id is None:
            con.execute("INSERT INTO students(student_id, name, course_id, status, left_on, memo) VALUES (?,?,?,?,?,?)",
                        (sid, name, course_id, status, left, memo))
        else:
            con.execute("UPDATE students SET name=?, status=?, left_on=?, memo=?, updated_at=? WHERE student_id=?",
                        (name, status, left, memo, now, sid))
        keep = {c.contact_id for c in items if c.contact_id}
        for old_c in contacts(con, sid):
            if old_c.contact_id not in keep:
                con.execute("UPDATE contacts SET deleted_at = ? WHERE contact_id = ?", (now, old_c.contact_id))
        for c in items:
            if c.contact_id:
                con.execute("UPDATE contacts SET label=?, address=? WHERE contact_id=? AND student_id=?",
                            (c.label, c.address, c.contact_id, sid))
            else:
                con.execute("INSERT INTO contacts(student_id, label, address) VALUES (?,?,?)", (sid, c.label, c.address))
    return sid


def send_test(con: sqlite3.Connection, address: str, sender=None) -> str:
    address = (address or "").strip()
    if not EMAIL.fullmatch(address):
        raise SettingError("メールアドレスを確かめてください。")
    try:
        mailer.send_test(con, address, sender)
    except Exception as e:
        print("テストメールでエラー:", type(e).__name__, e)  # 細かい内容はログだけ（6章）
        raise SettingError("送れませんでした。アドレスと、設定のメールを確かめてください。") from None
    if db.get_setting(con, "mail_mode") == "outbox":
        return "試験モードなので、送らずにファイルへ書きました"
    return f"{address} にテストメールを送りました"
