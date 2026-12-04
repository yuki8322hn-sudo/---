from datetime import date, datetime

from nyutai import reception

FRI = datetime(2027, 1, 1, 17, 2, 0)  # 2027-01-01 は第1金曜


def test_in_then_out_and_notifications(con):
    """1回めは入室、2回めは退室。送り先ごとに「待ち」の通知ができる。"""
    r = reception.scan(con, "1001", FRI)
    assert (r.status, r.name, r.duplicate) == ("in", "たろう", False)
    assert con.execute("SELECT COUNT(*) FROM notifications WHERE attendance_id=?", (r.attendance_id,)).fetchone()[0] == 2
    assert reception.count_inside(con, FRI.date()) == 1
    r2 = reception.scan(con, "1001", datetime(2027, 1, 1, 18, 1))
    assert r2.status == "out"
    assert reception.count_inside(con, FRI.date()) == 0


def test_duplicate_within_one_minute(con):
    """同じカードを1分以内にもう一度 → 記録せず「さっき読んだ」。"""
    r = reception.scan(con, "1001", FRI)
    r2 = reception.scan(con, "1001", datetime(2027, 1, 1, 17, 2, 50))
    assert r2.duplicate and r2.status == "in" and r2.attendance_id == r.attendance_id
    assert con.execute("SELECT COUNT(*) FROM attendances").fetchone()[0] == 1


def test_unknown_and_left(con):
    """登録されていない番号・退会日を過ぎた子 → 「つかえないカード」。"""
    assert reception.scan(con, "9999", FRI).status == "unknown"
    assert reception.scan(con, "abc", FRI).status == "unknown"
    assert reception.scan(con, "1009", datetime(2026, 11, 30, 17, 0)).status == "in"  # 退会日まではつかえる
    assert reception.scan(con, "1009", FRI).status == "unknown"  # 退会日のあと


def test_no_entry_after_class_end(con):
    """入室なしで、授業の終わりより後に読んだ → 退室（入室なし・ピンク）。"""
    r = reception.scan(con, "1001", datetime(2027, 1, 1, 18, 5))
    assert r.status == "out" and r.no_entry


def test_class_days_extra_and_off(con):
    """振替の日：「この日もある」日は授業の日、「休み」の日は授業の日ではない。"""
    assert reception.class_time_today(con, 1, date(2027, 1, 1)) == ("17:00", "18:00")  # 第1金
    assert reception.class_time_today(con, 1, date(2027, 1, 8)) is None  # 第2金
    with con:
        con.execute("INSERT INTO class_days(course_id,day,kind) VALUES (1,'2027-01-01','off')")
        con.execute("INSERT INTO class_days(course_id,day,kind,start_time,end_time) VALUES (1,'2027-01-09','extra','10:00','11:00')")
    assert reception.class_time_today(con, 1, date(2027, 1, 1)) is None
    assert reception.class_time_today(con, 1, date(2027, 1, 9)) == ("10:00", "11:00")


def test_close_past_days(con):
    """1日の締め：前の日に入室のままの記録に「退室なし」の印をつける。"""
    reception.scan(con, "1001", FRI)
    assert reception.close_past_days(con, date(2027, 1, 2)) == 1
    assert con.execute("SELECT no_exit FROM attendances").fetchone()[0] == 1
