"""B3 今日の状況（基本設計書 F-04 取り消し・F-06 送り直し・F-09 今日の状況・F-10 手で打刻・F-20 確かめる子・F-21 欠席）。

画面（Flet）とは切りはなしてあるので、画面なしで試せる（tests/test_today.py）。

分け方
- 在室中：今日の最後の記録が「入室」
- 帰った：今日の最後の記録が「退室」
- まだ来ていない：今日が授業の日の生徒（在籍中・退会日まで）で、今日の記録がない子
- 欠席：休みの連絡があった子（まだ来ていない、から外す）

色（F-20。赤・黄が出ても保護者へ自動ではメールしない＝要件定義書 3.5）
- 赤：まだ来ていない子で、開始から10分すぎた
- 黄：在室中の子で、終了から10分すぎた（退室なし）
- ピンク：入室なしで退室した記録がある
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from . import db, reception

LATE_MINUTES = 10  # 開始・終了から何分すぎたら色をつけるか


@dataclass
class Notice:
    sent: int = 0
    pending: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.sent + self.pending + self.failed

    @property
    def label(self) -> str:
        """済（緑）／待ち（黄）／失敗（赤）／送り先なし。いちばん悪いものを出す。"""
        if self.total == 0:
            return "送り先なし"
        if self.failed:
            return "失敗"
        if self.pending:
            return "待ち"
        return "済"


@dataclass
class Row:
    student_id: int
    name: str
    course: str
    start: str = ""  # 今日の授業の時刻（授業の日でなければ空）
    end: str = ""
    in_at: str = ""  # 'HH:MM'
    out_at: str = ""
    last_attendance_id: int | None = None  # 取り消し・送り直しの対象（今日の最後の記録）
    last_method: str = ""
    notice: Notice = field(default_factory=Notice)
    red: bool = False
    yellow: bool = False
    pink: bool = False


@dataclass
class Today:
    inside: list[Row] = field(default_factory=list)
    gone: list[Row] = field(default_factory=list)
    not_yet: list[Row] = field(default_factory=list)
    absent: list[Row] = field(default_factory=list)


def _plus(hhmm: str, minutes: int) -> str:
    t = datetime.strptime(hhmm, "%H:%M") + timedelta(minutes=minutes)
    return t.strftime("%H:%M")


def _notice(con: sqlite3.Connection, attendance_id: int) -> Notice:
    n = Notice()
    for r in con.execute("SELECT status, error FROM notifications WHERE attendance_id = ?", (attendance_id,)):
        if r["status"] == "sent":
            n.sent += 1
        elif r["status"] == "failed":
            n.failed += 1
            if r["error"]:
                n.errors.append(r["error"])
        elif r["status"] == "pending":
            n.pending += 1
    return n


def status(con: sqlite3.Connection, now: datetime | None = None) -> Today:
    now = now or datetime.now()
    day = now.date()
    d = day.isoformat()
    hm = now.strftime("%H:%M")

    # 今日、記録がある生徒（授業の日でなくても出す）
    records: dict[int, list[sqlite3.Row]] = {}
    for a in con.execute(
        "SELECT * FROM attendances WHERE canceled_at IS NULL AND substr(recorded_at, 1, 10) = ? "
        "ORDER BY recorded_at, attendance_id",
        (d,),
    ):
        records.setdefault(a["student_id"], []).append(a)

    absent_ids = {r["student_id"] for r in con.execute("SELECT student_id FROM absences WHERE day = ?", (d,))}

    out = Today()
    for st in con.execute(
        "SELECT s.*, c.name AS course FROM students s JOIN courses c USING(course_id) ORDER BY s.student_id"
    ):
        sid = st["student_id"]
        recs = records.get(sid, [])
        times = reception.class_time_today(con, st["course_id"], day)
        row = Row(sid, st["name"], st["course"], *(times or ("", "")))

        if recs:
            last = recs[-1]
            row.last_attendance_id = last["attendance_id"]
            row.last_method = last["method"]
            row.notice = _notice(con, last["attendance_id"])
            row.pink = any(a["kind"] == "out" and a["no_entry"] for a in recs)
            ins = [a for a in recs if a["kind"] == "in"]
            if ins:
                row.in_at = ins[-1]["recorded_at"][11:16]
            if last["kind"] == "in":
                row.yellow = bool(row.end) and hm >= _plus(row.end, LATE_MINUTES)
                out.inside.append(row)
            else:
                row.out_at = last["recorded_at"][11:16]
                out.gone.append(row)
            continue

        # 記録がない子：授業の日で、在籍中、退会日まで の子だけ「まだ来ていない」に出す
        if times is None or st["status"] != "active" or (st["left_on"] and st["left_on"] < d):
            continue
        if sid in absent_ids:
            out.absent.append(row)
        else:
            row.red = hm >= _plus(row.start, LATE_MINUTES)
            out.not_yet.append(row)
    return out


# ---------- B3 のボタン ----------

def manual(con: sqlite3.Connection, student_id: int, kind: str, now: datetime | None = None) -> int:
    """F-10 手で入室・退室。通知も作る（保護者にも送る）。欠席の印があれば外す。"""
    now = now or datetime.now()
    att_id = reception.record(con, student_id, kind, now, method="manual")
    with con:
        con.execute("DELETE FROM absences WHERE student_id = ? AND day = ?", (student_id, now.date().isoformat()))
    return att_id


def set_absent(con: sqlite3.Connection, student_id: int, absent: bool = True, day: date | None = None) -> None:
    """F-21 欠席の印をつける／外す（その日だけ）。"""
    d = (day or date.today()).isoformat()
    with con:
        if absent:
            con.execute("INSERT OR IGNORE INTO absences(student_id, day) VALUES (?, ?)", (student_id, d))
        else:
            con.execute("DELETE FROM absences WHERE student_id = ? AND day = ?", (student_id, d))


def cancel(con: sqlite3.Connection, attendance_id: int, now: datetime | None = None) -> None:
    """F-04 取り消し：記録は消さずに印をつける。まだ送っていない通知は送らない。
    取り消しのメール（まちがいでした）は送らない（11/13）。"""
    with con:
        con.execute("UPDATE attendances SET canceled_at = ? WHERE attendance_id = ? AND canceled_at IS NULL",
                    (db.now_text(now), attendance_id))
        con.execute("UPDATE notifications SET status = 'skipped' WHERE attendance_id = ? AND status IN ('pending', 'failed')",
                    (attendance_id,))
