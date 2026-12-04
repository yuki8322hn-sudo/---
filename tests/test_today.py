from datetime import datetime

from nyutai import mailer, reception, today

# 2027-01-01 は第1金曜。小学生コースは 17:00〜18:00（conftest）
D = (2027, 1, 1)


def at(h, m, s=0):
    return datetime(*D, h, m, s)


def add_hanako(con):
    with con:
        con.execute("INSERT INTO students(student_id,name,course_id) VALUES (1002,'はなこ',1)")
        con.execute("INSERT INTO students(student_id,name,course_id,status) VALUES (1003,'じろう',1,'paused')")


def names(rows):
    return [r.name for r in rows]


def test_split_inside_gone_not_yet(con):
    """今日の状況：在室中・帰った・まだ来ていない に分かれる。"""
    add_hanako(con)
    reception.scan(con, "1001", at(16, 55))
    t = today.status(con, at(17, 5))
    assert names(t.inside) == ["たろう"] and t.inside[0].in_at == "16:55"
    assert names(t.not_yet) == ["はなこ"]  # 休会のじろうは出さない
    assert not t.not_yet[0].red  # 開始から10分たっていない
    reception.scan(con, "1001", at(18, 2))
    t = today.status(con, at(18, 3))
    assert names(t.gone) == ["たろう"] and (t.gone[0].in_at, t.gone[0].out_at) == ("16:55", "18:02")


def test_left_student_until_left_on(con):
    # 1009 は 2026-12-01 退会。2027-01-01 は「まだ来ていない」に出さない
    """退会日までは「まだ来ていない」に出る。次の日からは出ない。"""
    t = today.status(con, at(17, 30))
    assert "やめた" not in names(t.not_yet)
    assert "じろう" not in names(t.not_yet)


def test_red_after_start_plus_10(con):
    """開始から10分すぎても来ていない子は赤。"""
    add_hanako(con)
    t = today.status(con, at(17, 10))
    assert all(r.red for r in t.not_yet)


def test_yellow_after_end_plus_10(con):
    """終了から10分すぎても退室がない子は黄。"""
    reception.scan(con, "1001", at(17, 0))
    assert not today.status(con, at(18, 9)).inside[0].yellow
    assert today.status(con, at(18, 10)).inside[0].yellow


def test_pink_no_entry(con):
    """入室なしで退室した子はピンク。"""
    reception.scan(con, "1001", at(18, 5))  # 終わりの時刻より後に初めて読んだ → 退室（ピンク）
    t = today.status(con, at(18, 6))
    assert names(t.gone) == ["たろう"] and t.gone[0].pink and t.gone[0].in_at == ""


def test_no_class_day_shows_only_records(con):
    # 2027-01-08 は第2金曜（授業なし）：記録がなければだれも出ない、記録があれば出る
    """授業の日でない日は「まだ来ていない」を出さず、来た子の記録だけ出す。"""
    t = today.status(con, datetime(2027, 1, 8, 17, 30))
    assert t.not_yet == [] and t.inside == []
    reception.scan(con, "1001", datetime(2027, 1, 8, 17, 30))
    t = today.status(con, datetime(2027, 1, 8, 17, 31))
    assert names(t.inside) == ["たろう"] and not t.inside[0].yellow


def test_absent_and_manual(con):
    """欠席の印をつける・外す。手で入室・退室にできる（手の印つき）。"""
    add_hanako(con)
    today.set_absent(con, 1002, True, at(0, 0).date())
    t = today.status(con, at(17, 30))
    assert names(t.absent) == ["はなこ"] and "はなこ" not in names(t.not_yet)
    # 欠席だったけど来た → 手で入室すると欠席の印は外れ、通知も作る
    att = today.manual(con, 1002, "in", at(17, 40))
    t = today.status(con, at(17, 41))
    assert names(t.inside) == ["はなこ"] and t.absent == []
    assert t.inside[0].last_method == "manual" and t.inside[0].notice.label == "送り先なし"
    att = today.manual(con, 1001, "in", at(17, 42))
    assert con.execute("SELECT COUNT(*) FROM notifications WHERE attendance_id=?", (att,)).fetchone()[0] == 2


def test_cancel_moves_back_and_skips_mail(con):
    """取り消すと前の状態にもどり、まだ送っていないメールは送らない。"""
    r = reception.scan(con, "1001", at(17, 0))
    today.cancel(con, r.attendance_id, at(17, 1))
    t = today.status(con, at(17, 2))
    assert names(t.not_yet) == ["たろう"] and t.inside == []
    sent = []
    assert mailer.send_pending(con, sent.append) == {"sent": 0, "failed": 0}
    assert sent == []


def test_notice_label_and_manual_resend(con):
    """通知の印（済・待ち・失敗）と、失敗したメールの［送り直す］。"""
    r = reception.scan(con, "1001", at(17, 0))
    assert today.status(con, at(17, 0)).inside[0].notice.label == "待ち"

    def broken(msg):
        raise OSError("つながらない")
    for _ in range(3):
        mailer.send_pending(con, broken)
    n = today.status(con, at(17, 5)).inside[0].notice
    assert n.label == "失敗" and n.failed == 2 and "つながらない" in n.errors[0]
    # 3回で自動の送り直しは止まる
    assert mailer.send_pending(con, broken) == {"sent": 0, "failed": 0}
    # B3 の［送り直す］は回数に関係なく送る
    sent = []
    assert mailer.resend_attendance(con, r.attendance_id, sent.append) == {"sent": 2, "failed": 0}
    assert today.status(con, at(17, 6)).inside[0].notice.label == "済"
