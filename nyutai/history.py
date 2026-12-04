"""B7 履歴（基本設計書 F-15 履歴の検索、F-16 CSV 出力、6章のエラー文）。

画面（Flet）とは切りはなしてあるので、画面なしで試せる（tests/test_history.py）。
- 期間・コース・生徒で絞る。最初は「今月」、取り消しは出さない。
- 1行＝1回の来室。同じ日・同じ生徒の記録を時刻の順に見て、入室と、その次の退室を組にする。
  - 退室がない → 「退室なし」（今日で、まだ締めていなければ「在室中」）
  - 入室がないのに退室 → 入室の欄は「入室なし」
- 取り消しも出すときは、取り消した記録を1件ずつ別の行にして「取り消し」の印をつける（組にはしない）。
- CSV は UTF-8（BOM つき）。Excel で開いても文字化けしない（11/13 で CSV でよいと決まった）。
"""

from __future__ import annotations

import csv
import io
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from . import db
from .settings import SettingError
from .today import Notice, _notice

WEEK = "月火水木金土日"
COLUMNS = ["日付", "生徒番号", "名前", "コース", "入室時刻", "退室時刻", "つけ方", "通知の結果", "取り消し"]
NO_EXIT, INSIDE, NO_ENTRY = "退室なし", "在室中", "入室なし"


@dataclass
class Visit:
    day: str  # '2026-11-07'
    student_id: int
    name: str
    course: str
    in_at: str = ""  # 'HH:MM'（ないときは空）
    out_at: str = ""
    methods: set[str] = field(default_factory=set)
    notice: Notice = field(default_factory=Notice)
    canceled: bool = False
    open: bool = False  # 今日で、まだ退室していない

    @property
    def day_label(self) -> str:
        d = date.fromisoformat(self.day)
        return f"{d.month}/{d.day}（{WEEK[d.weekday()]}）"

    @property
    def in_text(self) -> str:
        if self.canceled:  # 取り消しは1件ずつなので、ない側は「—」
            return self.in_at or "—"
        return self.in_at or NO_ENTRY

    @property
    def out_text(self) -> str:
        if self.out_at:
            return self.out_at
        if self.canceled:
            return "—"
        return INSIDE if self.open else NO_EXIT

    @property
    def method_text(self) -> str:
        return "・".join(t for k, t in (("qr", "QR"), ("manual", "手")) if k in self.methods)

    @property
    def notice_text(self) -> str:
        if self.canceled and self.notice.total == 0:
            return "送らず"  # 送る前に取り消した
        return self.notice.label

    @property
    def warn(self) -> bool:
        """色をつける行（退室なし・入室なし）"""
        return not self.canceled and (not self.in_at or (not self.out_at and not self.open))

    def cells(self) -> list[str]:
        return [self.day_label, str(self.student_id), self.name, self.course, self.in_text, self.out_text,
                self.method_text, self.notice_text, "取り消し" if self.canceled else ""]


# ---------- 期間 ----------
def parse_day(text: str) -> date:
    t = (text or "").strip().replace("/", "-")
    try:
        return date.fromisoformat("-".join(p.zfill(2) for p in t.split("-")))
    except ValueError:
        raise SettingError("期間を確かめてください。") from None


def period(kind: str, start: str = "", end: str = "", today: date | None = None) -> tuple[date, date]:
    """kind：this_month（今月）／last_month（先月）／custom（期間を選ぶ）"""
    t = today or date.today()
    first = t.replace(day=1)
    if kind == "this_month":
        nxt = (first + timedelta(days=32)).replace(day=1)
        return first, nxt - timedelta(days=1)
    if kind == "last_month":
        last = first - timedelta(days=1)
        return last.replace(day=1), last
    s, e = parse_day(start), parse_day(end)
    if s > e:
        raise SettingError("期間を確かめてください。")
    return s, e


# ---------- 絞りこみ ----------
def _merge(a: Notice, b: Notice) -> Notice:
    return Notice(a.sent + b.sent, a.pending + b.pending, a.failed + b.failed, a.errors + b.errors)


def visits(con: sqlite3.Connection, start: date, end: date, course_id: int | None = None,
           student_id: int | None = None, include_canceled: bool = False,
           today: date | None = None) -> list[Visit]:
    if start > end:
        raise SettingError("期間を確かめてください。")
    today_s = (today or date.today()).isoformat()
    sql = ("SELECT a.*, s.name, c.name AS course FROM attendances a "
           "JOIN students s USING(student_id) JOIN courses c ON c.course_id = s.course_id "
           "WHERE substr(a.recorded_at, 1, 10) BETWEEN ? AND ?")
    args: list = [start.isoformat(), end.isoformat()]
    if course_id is not None:
        sql += " AND s.course_id = ?"
        args.append(course_id)
    if student_id is not None:
        sql += " AND a.student_id = ?"
        args.append(student_id)
    if not include_canceled:
        sql += " AND a.canceled_at IS NULL"
    sql += " ORDER BY substr(a.recorded_at, 1, 10), a.student_id, a.recorded_at, a.attendance_id"

    out: list[Visit] = []
    opened: dict[tuple[str, int], Visit] = {}  # 今、退室を待っている来室
    for r in con.execute(sql, args).fetchall():
        day = r["recorded_at"][:10]
        hm = r["recorded_at"][11:16]
        base = dict(day=day, student_id=r["student_id"], name=r["name"], course=r["course"])
        n = _notice(con, r["attendance_id"])
        if r["canceled_at"]:
            v = Visit(**base, canceled=True, methods={r["method"]}, notice=n)
            v.in_at, v.out_at = (hm, "") if r["kind"] == "in" else ("", hm)
            out.append(v)
            continue
        key = (day, r["student_id"])
        if r["kind"] == "in":
            v = Visit(**base, in_at=hm, methods={r["method"]}, notice=n)
            v.open = day == today_s and not r["no_exit"]
            opened.pop(key, None)  # 前の来室は退室なしのまま
            opened[key] = v
            out.append(v)
        else:
            v = opened.pop(key, None)
            if v is None:  # 入室なしで退室（F-20 ピンク）
                out.append(Visit(**base, out_at=hm, methods={r["method"]}, notice=n))
            else:
                v.out_at, v.open = hm, False
                v.methods.add(r["method"])
                v.notice = _merge(v.notice, n)
    for v in opened.values():
        if v.day != today_s:
            v.open = False
    out.sort(key=lambda v: (v.day, v.in_at or v.out_at, v.student_id), reverse=True)  # 新しい順
    return out


# ---------- CSV ----------
def csv_text(rows: list[Visit]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(COLUMNS)
    for v in sorted(rows, key=lambda v: (v.day, v.in_at or v.out_at, v.student_id)):  # ファイルは古い順
        c = v.cells()
        c[0] = v.day.replace("-", "/")  # Excel で日付として並べかえられる形
        w.writerow(c)
    return buf.getvalue()


def file_name(start: date, end: date) -> str:
    return f"入退室履歴_{start:%Y%m%d}-{end:%Y%m%d}.csv"


def exports_dir() -> Path:
    path = db.data_dir() / "exports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_csv(rows: list[Visit], start: date, end: date, folder: Path | None = None) -> Path:
    if not rows:
        raise SettingError("この条件の記録はありません。")
    path = (folder or exports_dir()) / file_name(start, end)
    path.write_bytes(csv_text(rows).encode("utf-8-sig"))  # BOM つき
    return path
