"""B8 設定（基本設計書 F-17 設定の変更・F-22 振替の日、F-07 暗証番号の変更）。

画面（Flet）とは切りはなしてあるので、画面なしで試せる（tests/test_settings.py）。
入力がおかしいときは SettingError（ぶんたたさんに見せる文）を上げ、何も保存しない。
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime

from . import db, mailer, pin

PLACEHOLDERS = ("{名前}", "{日付}", "{時刻}", "{教室名}")
WEEKDAYS = "月火水木金土日"
TEXT_KEYS = ("classroom_name", "template_in_subject", "template_in", "template_out_subject", "template_out")


class SettingError(ValueError):
    pass


# ---------- ① 教室の名前 ② 通知の件名・本文 ----------

def texts(con: sqlite3.Connection) -> dict[str, str]:
    return {k: db.get_setting(con, k) for k in TEXT_KEYS}


def _check_template(label: str, text: str, limit: int) -> None:
    if not text.strip():
        raise SettingError(f"{label}が空です")
    if len(text) > limit:
        raise SettingError(f"{label}は{limit}文字までです（いま {len(text)}文字）")
    for p in re.findall(r"\{[^{}]*\}", text):
        if p not in PLACEHOLDERS:
            raise SettingError(f"{label}の「{p}」は使えません。使えるのは {'・'.join(PLACEHOLDERS)} です")


def save_texts(con: sqlite3.Connection, values: dict[str, str]) -> None:
    v = {k: (values.get(k) or "").strip() for k in TEXT_KEYS}
    name = v["classroom_name"]
    if not name:
        raise SettingError("教室の名前が空です")
    if len(name) > 30:
        raise SettingError("教室の名前は30文字までです")
    _check_template("入室の件名", v["template_in_subject"], 60)
    _check_template("入室の本文", v["template_in"], 500)
    _check_template("退室の件名", v["template_out_subject"], 60)
    _check_template("退室の本文", v["template_out"], 500)
    for k in TEXT_KEYS:
        db.set_setting(con, k, v[k])


def preview(con: sqlite3.Connection, template: str, classroom: str | None = None, when: datetime | None = None) -> str:
    """文面の見本（たろうさん・いまの時刻で差しこむ）。"""
    return mailer.render(template, name="たろう", recorded_at=db.now_text(when),
                         classroom=classroom or db.get_setting(con, "classroom_name"))


# ---------- ③ 送り元のメール ----------

def mail(con: sqlite3.Connection) -> dict[str, str | bool]:
    return {"user": db.get_setting(con, "smtp_user"),
            "has_password": bool(db.get_setting(con, "smtp_app_password")),
            "mode": db.get_setting(con, "mail_mode", "outbox")}


def save_mail(con: sqlite3.Connection, user: str, password: str | None, mode: str) -> None:
    """password が空なら、前に入れたものをそのまま使う（画面には出さないため）。"""
    user = (user or "").strip()
    if mode not in ("outbox", "smtp"):
        raise SettingError("送り方は「試験（ファイルに書く）」か「本当に送る」です")
    if user and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", user):
        raise SettingError("送り元のアドレスの形がちがいます")
    password = (password or "").replace(" ", "")
    if password and not re.fullmatch(r"[A-Za-z0-9]{16}", password):
        raise SettingError("アプリ パスワードは16けたの英字です（スペースは入れなくてよい）")
    if mode == "smtp":
        if not user:
            raise SettingError("本当に送るには、送り元のアドレスが必要です")
        if not password and not db.get_setting(con, "smtp_app_password"):
            raise SettingError("本当に送るには、アプリ パスワードが必要です")
    db.set_setting(con, "smtp_user", user)
    if password:
        db.set_setting(con, "smtp_app_password", password)
    db.set_setting(con, "mail_mode", mode)


def send_test(con: sqlite3.Connection, to_address: str, sender=None) -> str:
    to_address = (to_address or "").strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", to_address):
        raise SettingError("テストの送り先のアドレスを入れてください")
    mailer.send_test(con, to_address, sender)
    if db.get_setting(con, "mail_mode") == "outbox":
        return "試験モードなので、送らずにファイルへ書きました"
    return f"{to_address} にテストメールを送りました。届いたか確かめてください"


# ---------- ④ 暗証番号 ----------

def change_pin(con: sqlite3.Connection, current: str, new1: str, new2: str) -> None:
    if not pin.check(con, current or ""):
        raise SettingError("今の暗証番号がちがいます")
    if new1 != new2:
        raise SettingError("新しい暗証番号が2回で ちがいます")
    if not (new1.isdigit() and 4 <= len(new1) <= 6):
        raise SettingError("暗証番号は4〜6けたの数字です")
    pin.set_pin(con, new1)


# ---------- ⑤ コース ----------

def _check_time(label: str, t: str) -> str:
    t = (t or "").strip().replace("：", ":")
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", t)
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise SettingError(f"{label}は 17:00 のように入れてください")
    return f"{int(m[1]):02d}:{m[2]}"


def _check_weeks(weeks: str) -> str:
    weeks = (weeks or "").replace("、", ",").replace(" ", "").strip(",")
    if not weeks:
        return ""
    parts = weeks.split(",")
    if not all(p.isdigit() and 1 <= int(p) <= 5 for p in parts):
        raise SettingError("第何週は 1,3 のように、1〜5の数字で入れてください（毎週なら空）")
    return ",".join(str(n) for n in sorted({int(p) for p in parts}))


def courses(con: sqlite3.Connection) -> list[sqlite3.Row]:
    return con.execute("SELECT * FROM courses ORDER BY prefix").fetchall()


def course_text(c) -> str:
    weeks = c["weeks"]
    when = f"第{weeks.replace(',', '・')}{WEEKDAYS[c['weekday']]}曜" if weeks else f"毎週{WEEKDAYS[c['weekday']]}曜"
    return f"{when} {c['start_time']}〜{c['end_time']}"


def save_course(con: sqlite3.Connection, course_id: int | None, name: str, prefix, weekday, weeks: str,
                start: str, end: str, active: bool = True) -> int:
    name = (name or "").strip()
    if not name or len(name) > 20:
        raise SettingError("コースの名前は1〜20文字です")
    try:
        prefix = int(prefix)
    except (TypeError, ValueError):
        raise SettingError("番号の頭の数字は1〜9です") from None
    if not 1 <= prefix <= 9:
        raise SettingError("番号の頭の数字は1〜9です")
    try:
        weekday = int(weekday)
    except (TypeError, ValueError):
        raise SettingError("曜日を選んでください") from None
    if not 0 <= weekday <= 6:
        raise SettingError("曜日を選んでください")
    weeks = _check_weeks(weeks)
    start, end = _check_time("開始", start), _check_time("終了", end)
    if start >= end:
        raise SettingError("終了は開始より後にしてください")
    other = con.execute("SELECT name FROM courses WHERE prefix = ? AND course_id IS NOT ?", (prefix, course_id)).fetchone()
    if other:
        raise SettingError(f"頭の数字 {prefix} は「{other['name']}」で使っています")
    if course_id is not None:
        old = con.execute("SELECT prefix FROM courses WHERE course_id = ?", (course_id,)).fetchone()
        if old is None:
            raise SettingError("そのコースは見つかりません")
        if old["prefix"] != prefix and con.execute(
                "SELECT 1 FROM students WHERE course_id = ? LIMIT 1", (course_id,)).fetchone():
            raise SettingError("生徒がいるコースの頭の数字は変えられません（生徒番号とQRカードが変わるため）")
    with con:
        if course_id is None:
            cur = con.execute(
                "INSERT INTO courses(name, prefix, weekday, weeks, start_time, end_time, active) VALUES (?,?,?,?,?,?,?)",
                (name, prefix, weekday, weeks, start, end, int(active)))
            return cur.lastrowid
        con.execute(
            "UPDATE courses SET name=?, prefix=?, weekday=?, weeks=?, start_time=?, end_time=?, active=? WHERE course_id=?",
            (name, prefix, weekday, weeks, start, end, int(active), course_id))
        return course_id


# ---------- ⑤ 振替の日（F-22） ----------

def class_days(con: sqlite3.Connection, since: date | None = None) -> list[sqlite3.Row]:
    """今日から先の振替の日（過ぎた日は出さない。記録は残る）。"""
    d = (since or date.today()).isoformat()
    return con.execute(
        "SELECT d.*, c.name AS course, c.start_time AS c_start, c.end_time AS c_end FROM class_days d "
        "JOIN courses c USING(course_id) WHERE d.day >= ? ORDER BY d.day, c.prefix", (d,)).fetchall()


def _parse_day(text: str) -> date:
    t = (text or "").strip().replace("/", "-")
    try:
        return date.fromisoformat("-".join(p.zfill(2) for p in t.split("-")))
    except ValueError:
        raise SettingError("日付は 2027-01-09 か 2027/1/9 のように入れてください") from None


def add_class_day(con: sqlite3.Connection, course_id: int, day_text: str, kind: str,
                  start: str = "", end: str = "", memo: str = "", today: date | None = None) -> date:
    if kind not in ("extra", "off"):
        raise SettingError("「この日もある」か「この日は休み」を選んでください")
    day = _parse_day(day_text)
    if day < (today or date.today()):
        raise SettingError("過ぎた日は登録できません")
    if con.execute("SELECT 1 FROM courses WHERE course_id = ?", (course_id,)).fetchone() is None:
        raise SettingError("コースを選んでください")
    s = e = None
    if kind == "extra" and (start or end):
        s, e = _check_time("開始", start), _check_time("終了", end)
        if s >= e:
            raise SettingError("終了は開始より後にしてください")
    memo = (memo or "").strip()[:50]
    with con:
        con.execute(
            "INSERT INTO class_days(course_id, day, kind, start_time, end_time, memo) VALUES (?,?,?,?,?,?) "
            "ON CONFLICT(course_id, day) DO UPDATE SET kind=excluded.kind, start_time=excluded.start_time, "
            "end_time=excluded.end_time, memo=excluded.memo",
            (course_id, day.isoformat(), kind, s, e, memo))
    return day


def delete_class_day(con: sqlite3.Connection, course_id: int, day: str) -> None:
    with con:
        con.execute("DELETE FROM class_days WHERE course_id = ? AND day = ?", (course_id, day))
