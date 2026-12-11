"""シナリオテストの「中身」版（pytest・画面なし）。12/11 に足した。

画面のシナリオ（tests_e2e/test_c_scenario.py）と同じ場面を、時刻を自由に決めて確かめる。
画面のテストは「いまの時刻」に合わせるしかないが、こちらは 17:59 と 18:00 のような境目もぴったり試せる。

日付：2027-01-01 は第1金曜（小学生コースは 17:00〜18:00。conftest）。2027-01-08 は第2金曜で授業なし。
"""
from datetime import date, datetime

from nyutai import reception, settings, today

D = (2027, 1, 1)


def at(h, m, s=0, day=D):
    return datetime(*day, h, m, s)


def add_kids(con):
    """きょうだいのはなこ（送り先1人）と、休会中のじろうを足す。"""
    with con:
        con.execute("INSERT INTO students(student_id,name,course_id) VALUES (1002,'はなこ',1)")
        con.execute("INSERT INTO students(student_id,name,course_id,status) VALUES (1003,'じろう',1,'paused')")
        con.execute("INSERT INTO contacts(student_id,label,address) VALUES (1002,'母','c@example.com')")


def names(rows):
    return [r.name for r in rows]


def kinds(con, sid):
    """その子の記録（取り消しは除く）を、古い順に (入室/退室, つけ方) で返す。"""
    return [(r["kind"], r["method"]) for r in con.execute(
        "SELECT kind, method FROM attendances WHERE student_id=? AND canceled_at IS NULL ORDER BY attendance_id", (sid,))]


def mails(con):
    """作られた通知（メール）の数。"""
    return con.execute("SELECT COUNT(*) FROM notifications").fetchone()[0]


def no_checks(t):
    """赤・黄・ピンクのどれもない（先生が確かめる子がいない）。"""
    return not any(r.red for r in t.not_yet) and not any(r.yellow or r.pink for r in t.inside + t.gone)


def test_futsuu_no_ichinichi(con):
    """通常の1日：きょうだいが授業の前に入室し、授業のあとに退室する。
    メールは入室3通（たろうの母・父、はなこの母）＋退室3通。確かめる子は出ない。"""
    add_kids(con)
    assert reception.scan(con, "1001", at(16, 55)).status == "in"
    assert reception.scan(con, "1002", at(16, 56)).status == "in"
    t = today.status(con, at(17, 30))
    assert names(t.inside) == ["たろう", "はなこ"] and t.not_yet == [] and no_checks(t)
    assert reception.scan(con, "1001", at(18, 2)).status == "out"
    assert reception.scan(con, "1002", at(18, 3)).status == "out"
    t = today.status(con, at(18, 5))
    assert names(t.gone) == ["たろう", "はなこ"] and t.inside == [] and no_checks(t)
    assert reception.count_inside(con, date(*D)) == 0
    assert mails(con) == 6


def test_owari_girigiri_no_sakaime(con):
    """終わりの境目：17:59 に初めて読む → 入室。18:00 に初めて読む → 入室なしの退室（ピンク）。"""
    add_kids(con)
    assert reception.scan(con, "1001", at(17, 59)).status == "in"
    r = reception.scan(con, "1002", at(18, 0))
    assert (r.status, r.no_entry) == ("out", True)
    t = today.status(con, at(18, 1))
    assert names(t.inside) == ["たろう"] and names(t.gone) == ["はなこ"] and t.gone[0].pink


def test_wasuremono_de_modoru(con):
    """帰ったあと忘れ物で戻る：退室 → 2分後に読む → 入室。その30秒後は2回目あつかい（記録しない）。もう一度帰ると退室。"""
    reception.scan(con, "1001", at(17, 0))
    reception.scan(con, "1001", at(18, 1))
    assert reception.scan(con, "1001", at(18, 3)).status == "in"
    r = reception.scan(con, "1001", at(18, 3, 30))
    assert (r.status, r.duplicate) == ("in", True)
    assert reception.scan(con, "1001", at(18, 5)).status == "out"
    assert kinds(con, 1001) == [("in", "qr"), ("out", "qr"), ("in", "qr"), ("out", "qr")]


def test_kesseki_no_hazu_ga_kita(con):
    """欠席にしたのに来た → カードで入室でき、今日の状況では欠席より記録を優先して在室中に出る。"""
    today.set_absent(con, 1001, True, date(*D))
    assert names(today.status(con, at(17, 20)).absent) == ["たろう"]
    assert reception.scan(con, "1001", at(17, 25)).status == "in"
    t = today.status(con, at(17, 26))
    assert names(t.inside) == ["たろう"] and t.absent == []


def test_sensei_ga_uchimachigae(con):
    """先生がまちがえて手で入室 → 取り消す → 本人が来て読む。
    取り消した記録は数えないので、本人のカードは「退室」ではなく「入室」になる。取り消しのメールは作らない。"""
    att = today.manual(con, 1001, "in", at(17, 2))
    assert mails(con) == 2
    today.cancel(con, att, at(17, 3))
    assert mails(con) == 2  # 取り消しでは送らない
    assert names(today.status(con, at(17, 4)).inside) == []
    assert reception.scan(con, "1001", at(17, 5)).status == "in"
    assert kinds(con, 1001) == [("in", "qr")]
    assert mails(con) == 4


def test_furikae_no_hi(con):
    """振替：ふだん授業のない第2金曜（1/8）に 10:00〜11:00 の授業を登録 → その時刻で赤が出る。"""
    d8 = (2027, 1, 8)
    assert today.status(con, at(10, 15, day=d8)).not_yet == []  # 登録する前は授業の日ではない
    settings.add_class_day(con, 1, "2027/1/8", "extra", "10:00", "11:00", "1/1 の振替", today=date(2027, 1, 1))
    t = today.status(con, at(10, 15, day=d8))
    assert names(t.not_yet) == ["たろう"] and t.not_yet[0].red
    assert reception.scan(con, "1001", at(10, 20, day=d8)).status == "in"
    assert today.status(con, at(11, 15, day=d8)).inside[0].yellow  # 終わって10分すぎても退室がない


def test_yasumi_ni_shita_hi(con):
    """ふだんの授業の日（1/1）を「休み」にした → まだ来ていないに出ない。遅い時刻に来ても、ピンク（入室なしの退室）にしない。"""
    settings.add_class_day(con, 1, "2027/1/1", "off", today=date(2027, 1, 1))
    assert today.status(con, at(17, 30)).not_yet == []
    r = reception.scan(con, "1001", at(18, 30))
    assert (r.status, r.no_entry) == ("in", False)


def test_betsu_no_course_no_ko(con):
    """授業の日ではないコースの子（中高生・水曜）が金曜に来た → 入室として記録。時刻がないので赤・黄はつかない。"""
    with con:
        con.execute("INSERT INTO courses(course_id,name,prefix,weekday,weeks,start_time,end_time) "
                    "VALUES (2,'中高生',2,2,'','18:00','19:00')")
        con.execute("INSERT INTO students(student_id,name,course_id) VALUES (2001,'けん',2)")
    assert reception.scan(con, "2001", at(20, 0)).status == "in"
    t = today.status(con, at(23, 0))
    row = next(r for r in t.inside if r.name == "けん")
    assert row.start == "" and not row.yellow
    assert "けん" not in names(t.not_yet)
