from datetime import date, datetime

import pytest

from nyutai import reception, students
from nyutai.settings import SettingError
from nyutai.students import Contact

C = [Contact(None, "母", "mama@example.com")]


def test_new_student_gets_next_number(con):
    """新しい生徒の番号は、コースの頭の数字＋次の番号（1004 など）になる。"""
    sid = students.save(con, None, name="はなこ", course_id=1, contacts_=C)
    assert sid == 1010  # conftest に 1001 と 1009 がいる → 1010
    with con:
        con.execute("INSERT INTO courses(course_id,name,prefix,weekday,start_time,end_time) VALUES (2,'中高生',2,4,'18:00','19:00')")
    assert students.save(con, None, name="けん", course_id=2, contacts_=C) == 2001
    # 新しい生徒のカードがすぐ使える
    assert reception.scan(con, "2001", datetime(2027, 1, 1, 17, 0)).status == "in"


@pytest.mark.parametrize("kw, msg", [
    ({"name": ""}, "名前を入れて"),
    ({"name": "あ" * 21}, "20文字まで"),
    ({"contacts_": []}, "1人以上"),
    ({"contacts_": [Contact(None, "", "")] }, "1人以上"),
    ({"contacts_": [Contact(None, str(i), f"a{i}@example.com") for i in range(5)]}, "4人まで"),
    ({"contacts_": [Contact(None, "母", "mama.example.com")]}, "確かめて"),
    ({"contacts_": [Contact(None, "母", "a@example.com"), Contact(None, "父", "A@example.com")]}, "もう登録"),
    ({"left_on": "らいげつ"}, "退会日"),
    ({"memo": "あ" * 201}, "200文字"),
])
def test_errors_save_nothing(con, kw, msg):
    """名前が空・長すぎる・送り先がおかしいなど → ことわって、何も保存しない。"""
    before = con.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    args = {"name": "はなこ", "course_id": 1, "contacts_": C, **kw}
    with pytest.raises(SettingError, match=msg):
        students.save(con, None, **args)
    assert con.execute("SELECT COUNT(*) FROM students").fetchone()[0] == before


def test_edit_contacts_soft_delete(con):
    """送り先を消しても行は残して印をつける（通知の記録とつながっているため）。"""
    cs = students.contacts(con, 1001)
    assert [c.label for c in cs] == ["母", "父"]
    # 母を書きかえ、父を消し、祖母を足す
    students.save(con, 1001, name="たろう", course_id=1, contacts_=[
        Contact(cs[0].contact_id, "お母さん", "new-mama@example.com"), Contact(None, "祖母", "baba@example.com")])
    now = students.contacts(con, 1001)
    assert [(c.label, c.address) for c in now] == [("お母さん", "new-mama@example.com"), ("祖母", "baba@example.com")]
    # 消した父の行は残る（印だけ）
    assert con.execute("SELECT deleted_at IS NOT NULL FROM contacts WHERE address='b@example.com'").fetchone()[0] == 1
    # 通知は今の送り先にだけ作る
    r = reception.scan(con, "1001", datetime(2027, 1, 1, 17, 0))
    assert con.execute("SELECT COUNT(*) FROM notifications WHERE attendance_id=?", (r.attendance_id,)).fetchone()[0] == 2


def test_course_cannot_change(con):
    """一度保存した生徒のコースは変えられない（番号と QR カードが変わるため）。"""
    with con:
        con.execute("INSERT INTO courses(course_id,name,prefix,weekday,start_time,end_time) VALUES (2,'中高生',2,4,'18:00','19:00')")
    with pytest.raises(SettingError, match="コースは変えられません"):
        students.save(con, 1001, name="たろう", course_id=2, contacts_=C)


def test_search_and_left(con):
    """生徒一覧の絞りこみ（在籍中・休会・退会した）。"""
    students.save(con, 1001, name="たろう", course_id=1, status="paused", contacts_=C)
    today = date(2027, 1, 1)
    assert [r["name"] for r in students.search(con, state="paused", today=today)] == ["たろう"]
    assert [r["name"] for r in students.search(con, state="left", today=today)] == ["やめた"]  # 2026-12-01 退会
    assert [r["name"] for r in students.search(con, state=None, query="た", today=today)] == ["たろう", "やめた"]
    assert students.search(con, state="active", today=today) == []
    # 退会日を入れると、次の日からカードが使えない
    students.save(con, 1001, name="たろう", course_id=1, left_on="2027/1/1", contacts_=C)
    assert reception.scan(con, "1001", datetime(2027, 1, 1, 17, 0)).status == "in"
    assert reception.scan(con, "1001", datetime(2027, 1, 2, 17, 0)).status == "unknown"


def test_send_test(con):
    """生徒の画面から送り先へテストメールを送れる。"""
    sent = []
    assert "ファイル" in students.send_test(con, "mama@example.com", sent.append)

    def broken(m):
        raise OSError("x")
    with pytest.raises(SettingError, match="送れませんでした"):
        students.send_test(con, "mama@example.com", broken)
