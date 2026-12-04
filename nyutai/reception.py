"""受付の処理（基本設計書 F-02 打刻・F-03 二重読み取り防止・F-05 の通知の準備・F-19 1日の締め）。

画面（Flet）とは切りはなしてあるので、画面なしで試せる（tests/test_reception.py）。
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from . import db


@dataclass
class ScanResult:
    status: str  # in / out / unknown / error
    student_id: int | None = None
    name: str = ""
    recorded_at: str = ""
    attendance_id: int | None = None
    duplicate: bool = False  # 1分以内の2回目（記録していない）
    no_entry: bool = False  # 入室なしの退室（ピンク）
    message: str = ""


def _parse_card(text: str) -> int | None:
    text = (text or "").strip()
    # isdigit() だと「²」のような上つきの数字も通って int() で止まる → isdecimal() にする（12/04 単体テストで見つけた）
    return int(text) if text.isdecimal() and len(text) <= 6 else None


def class_time_today(con: sqlite3.Connection, course_id: int, day: date) -> tuple[str, str] | None:
    """その日がそのコースの授業の日なら (開始, 終了)。振替（class_days）を先に見る。"""
    c = con.execute("SELECT * FROM courses WHERE course_id = ?", (course_id,)).fetchone()
    if c is None:
        return None
    ex = con.execute(
        "SELECT * FROM class_days WHERE course_id = ? AND day = ?", (course_id, day.isoformat())
    ).fetchone()
    if ex is not None:
        if ex["kind"] == "off":
            return None
        return (ex["start_time"] or c["start_time"], ex["end_time"] or c["end_time"])
    if not c["active"] or day.weekday() != c["weekday"]:
        return None
    weeks = [int(w) for w in c["weeks"].split(",") if w.strip()]
    nth = (day.day - 1) // 7 + 1  # 第何週（その曜日の何回目）
    if weeks and nth not in weeks:
        return None
    return (c["start_time"], c["end_time"])


def scan(con: sqlite3.Connection, card_text: str, now: datetime | None = None) -> ScanResult:
    now = now or datetime.now()
    sid = _parse_card(card_text)
    if sid is None:
        return ScanResult("unknown", message="番号として読めない")

    st = con.execute("SELECT * FROM students WHERE student_id = ?", (sid,)).fetchone()
    if st is None:
        return ScanResult("unknown", sid, message="登録されていない番号")
    if st["left_on"] and st["left_on"] < now.date().isoformat():
        return ScanResult("unknown", sid, st["name"], message="退会日を過ぎている")
    # 休会（paused）でも記録する（基本設計書 F-02 例外。要確認）

    today = now.date().isoformat()
    last = con.execute(
        "SELECT * FROM attendances WHERE student_id = ? AND canceled_at IS NULL "
        "AND substr(recorded_at, 1, 10) = ? ORDER BY recorded_at DESC, attendance_id DESC LIMIT 1",
        (sid, today),
    ).fetchone()

    # F-03：同じカードを1分以内 → 記録せず、前と同じ結果を出す
    dup_sec = int(db.get_setting(con, "duplicate_seconds", "60"))
    if last is not None:
        last_dt = datetime.strptime(last["recorded_at"], "%Y-%m-%d %H:%M:%S")
        if timedelta(0) <= now - last_dt < timedelta(seconds=dup_sec):
            return ScanResult(last["kind"], sid, st["name"], last["recorded_at"],
                              last["attendance_id"], duplicate=True, no_entry=bool(last["no_entry"]))

    # 入室か退室か：その日の最後の記録が「なし／退室」→ 入室、「入室」→ 退室
    kind = "out" if (last is not None and last["kind"] == "in") else "in"
    no_entry = False
    if last is None:
        # 入室なしで、授業の終わりの時刻より後に読んだ → 退室として記録（ピンク）
        times = class_time_today(con, st["course_id"], now.date())
        if times and now.strftime("%H:%M") >= times[1]:
            kind, no_entry = "out", True

    recorded_at = db.now_text(now)
    try:
        att_id = record(con, sid, kind, now, method="qr", no_entry=no_entry)
    except sqlite3.Error as e:
        return ScanResult("error", sid, st["name"], message=f"保存できない: {e}")

    return ScanResult(kind, sid, st["name"], recorded_at, att_id, no_entry=no_entry)


def record(con: sqlite3.Connection, sid: int, kind: str, now: datetime | None = None,
           method: str = "qr", no_entry: bool = False) -> int:
    """入退室を1件記録して、送り先ごとに「待ち」の通知を作る（送るのは mailer が別に行う）。
    受付（scan）と、B3 の手で打刻（F-10）の両方が使う。"""
    with con:
        cur = con.execute(
            "INSERT INTO attendances(student_id, kind, recorded_at, method, no_entry) "
            "VALUES (?, ?, ?, ?, ?)",
            (sid, kind, db.now_text(now), method, int(no_entry)),
        )
        att_id = cur.lastrowid
        con.execute(
            "INSERT INTO notifications(attendance_id, contact_id) "
            "SELECT ?, contact_id FROM contacts WHERE student_id = ? AND deleted_at IS NULL "
            "ORDER BY contact_id LIMIT 4",
            (att_id, sid),
        )
    return att_id


def count_inside(con: sqlite3.Connection, day: date | None = None) -> int:
    """いま教室にいる人数（今日の最後の記録が入室の生徒の数）。"""
    d = (day or date.today()).isoformat()
    row = con.execute(
        """
        SELECT COUNT(*) AS n FROM (
          SELECT a.student_id, a.kind FROM attendances a
          WHERE a.canceled_at IS NULL AND substr(a.recorded_at, 1, 10) = ?
            AND a.attendance_id = (
              SELECT b.attendance_id FROM attendances b
              WHERE b.student_id = a.student_id AND b.canceled_at IS NULL
                AND substr(b.recorded_at, 1, 10) = ?
              ORDER BY b.recorded_at DESC, b.attendance_id DESC LIMIT 1)
        ) WHERE kind = 'in'
        """,
        (d, d),
    ).fetchone()
    return row["n"]


def close_past_days(con: sqlite3.Connection, today: date | None = None) -> int:
    """F-19 1日の締め：前の日までの「入室のまま」の最後の記録に「退室なし」の印をつける。"""
    d = (today or date.today()).isoformat()
    with con:
        cur = con.execute(
            """
            UPDATE attendances SET no_exit = 1
            WHERE kind = 'in' AND canceled_at IS NULL AND no_exit = 0
              AND substr(recorded_at, 1, 10) < ?
              AND NOT EXISTS (
                SELECT 1 FROM attendances b
                WHERE b.student_id = attendances.student_id AND b.canceled_at IS NULL
                  AND substr(b.recorded_at, 1, 10) = substr(attendances.recorded_at, 1, 10)
                  AND (b.recorded_at > attendances.recorded_at
                       OR (b.recorded_at = attendances.recorded_at AND b.attendance_id > attendances.attendance_id)))
            """,
            (d,),
        )
    return cur.rowcount
