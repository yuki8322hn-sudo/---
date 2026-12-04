import csv
import io
from datetime import date, datetime

import pytest

from nyutai import history, reception, today
from nyutai.settings import SettingError


def rec(con, sid, kind, ts, method="qr", no_entry=False):
    return reception.record(con, sid, kind, datetime.fromisoformat(ts), method=method, no_entry=no_entry)


@pytest.fixture
def data(con):
    with con:
        con.execute("INSERT INTO courses(course_id,name,prefix,weekday,start_time,end_time) VALUES (2,'中高生',2,4,'18:00','19:00')")
        con.execute("INSERT INTO students(student_id,name,course_id) VALUES (2001,'けん',2)")
    rec(con, 1001, "in", "2026-11-05 17:02:00")
    rec(con, 1001, "out", "2026-11-05 18:31:00", method="manual")
    rec(con, 2001, "in", "2026-11-05 18:00:00")  # 退室なし
    rec(con, 2001, "out", "2026-11-19 19:05:00", no_entry=True)  # 入室なしで退室
    a = rec(con, 1001, "in", "2026-11-19 17:00:00")
    today.cancel(con, a, datetime(2026, 11, 19, 17, 1))  # まちがえて取り消し
    rec(con, 1001, "in", "2026-10-15 17:05:00")
    rec(con, 1001, "out", "2026-10-15 18:30:00")
    return con


def test_pairs_in_and_out(data):
    """履歴：入室と退室を1行（1回の来室）にまとめる。退室なし・入室なしも1行になる。"""
    rows = history.visits(data, date(2026, 11, 1), date(2026, 11, 30), today=date(2026, 11, 27))
    got = [(v.day, v.name, v.in_text, v.out_text, v.method_text) for v in rows]
    assert got == [  # 新しい順
        ("2026-11-19", "けん", "入室なし", "19:05", "QR"),
        ("2026-11-05", "けん", "18:00", "退室なし", "QR"),
        ("2026-11-05", "たろう", "17:02", "18:31", "QR・手"),
    ]
    assert rows[2].day_label == "11/5（木）"
    assert rows[0].warn and rows[1].warn and not rows[2].warn
    # 入室と退室の通知を合わせて数える（送り先2人 × 2回）
    assert rows[2].notice.total == 4 and rows[2].notice.label == "待ち"


def test_filters(data):
    """履歴：コース・生徒・期間で絞りこめる。取り消しは、ふだんは出さない。"""
    s, e = date(2026, 10, 1), date(2026, 11, 30)
    assert {v.name for v in history.visits(data, s, e, course_id=2)} == {"けん"}
    assert [v.day for v in history.visits(data, s, e, student_id=1001)] == ["2026-11-05", "2026-10-15"]
    with_c = history.visits(data, s, e, student_id=1001, include_canceled=True)
    c = with_c[0]
    assert (c.day, c.canceled, c.in_text, c.out_text, c.notice_text, c.cells()[-1]) == (
        "2026-11-19", True, "17:00", "—", "送らず", "取り消し")
    assert not c.warn


def test_today_still_inside(con):
    """履歴：今日まだ在室中の子は「在室中」と出る（退室なしにしない）。"""
    rec(con, 1001, "in", "2026-11-27 17:00:00")
    v, = history.visits(con, date(2026, 11, 27), date(2026, 11, 27), today=date(2026, 11, 27))
    assert v.out_text == "在室中" and not v.warn
    v, = history.visits(con, date(2026, 11, 27), date(2026, 11, 27), today=date(2026, 11, 28))
    assert v.out_text == "退室なし"


def test_in_twice_without_out(con):
    """履歴：退室なしで入室が2回続いた → 2行に分ける。"""
    rec(con, 1001, "in", "2026-11-05 17:00:00")
    rec(con, 1001, "in", "2026-11-05 17:30:00")
    rec(con, 1001, "out", "2026-11-05 18:00:00")
    rows = history.visits(con, date(2026, 11, 5), date(2026, 11, 5), today=date(2026, 11, 27))
    assert [(v.in_text, v.out_text) for v in rows] == [("17:30", "18:00"), ("17:00", "退室なし")]


def test_period():
    """履歴の期間（今月・先月・今年度など）の始まりと終わりの日が正しい。"""
    t = date(2026, 11, 27)
    assert history.period("this_month", today=t) == (date(2026, 11, 1), date(2026, 11, 30))
    assert history.period("last_month", today=t) == (date(2026, 10, 1), date(2026, 10, 31))
    assert history.period("this_month", today=date(2026, 12, 5)) == (date(2026, 12, 1), date(2026, 12, 31))
    assert history.period("last_month", today=date(2027, 1, 5)) == (date(2026, 12, 1), date(2026, 12, 31))
    assert history.period("custom", "2026/11/1", "2026/11/7") == (date(2026, 11, 1), date(2026, 11, 7))
    for a, b in (("2026/11/8", "2026/11/7"), ("らいげつ", "2026/11/7"), ("", "")):
        with pytest.raises(SettingError, match="期間を確かめてください"):
            history.period("custom", a, b)


def test_csv_opens_in_excel(data, tmp_path):
    """CSV を Excel で開いても文字化けしない（BOM つき UTF-8）。中身も正しい。"""
    rows = history.visits(data, date(2026, 11, 1), date(2026, 11, 30), today=date(2026, 11, 27))
    p = history.save_csv(rows, date(2026, 11, 1), date(2026, 11, 30), tmp_path)
    assert p.name == "入退室履歴_20261101-20261130.csv"
    raw = p.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # BOM：Excel で文字化けしない
    table = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    assert table[0] == history.COLUMNS
    assert table[1] == ["2026/11/05", "1001", "たろう", "小学生", "17:02", "18:31", "QR・手", "待ち", ""]  # 古い順
    assert len(table) == 4


def test_no_rows(con, tmp_path):
    """記録が1件もない期間で CSV を出そうとすると、エラーの文が出る（空のファイルを作らない）。"""
    with pytest.raises(SettingError, match="この条件の記録はありません"):
        history.save_csv([], date(2026, 11, 1), date(2026, 11, 30), tmp_path)
