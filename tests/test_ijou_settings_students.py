"""設定（B8）と生徒の登録（B4・B5）の単体テスト：ありえない値と、まだ通っていなかった分岐（12/04）。

どれも「まちがった値を入れたら、ぶんたたさん向けの文（SettingError）が出て、何も保存しない」を確かめる。
"""
from datetime import date

import pytest

from nyutai import db, mailer, pin, settings, students
from nyutai.settings import SettingError
from nyutai.students import Contact

MAMA = [Contact(None, "母", "mama@example.com")]


# ---------- 設定：教室の名前・文面 ----------

def texts(**kw):
    v = {"classroom_name": "教室", "template_in_subject": "入室", "template_in": "{名前}さん",
         "template_out_subject": "退室", "template_out": "{名前}さん"}
    v.update(kw)
    return v


@pytest.mark.parametrize("kw, msg", [
    ({"classroom_name": "あ" * 31}, "30文字まで"),        # 教室名が長すぎる
    ({"template_in": "あ" * 501}, "500文字まで"),          # 本文が長すぎる
    ({"template_out": "{名前}さん {住所}"}, "使えません"),  # 決まっていない差しこみ
    ({"template_in": "{}"}, "使えません"),                 # 中身のないかっこ
])
def test_texts_bad(con, kw, msg):
    """教室名・メールの件名と本文に、長すぎる文・使えない差しこみを入れると、ことわる。"""
    with pytest.raises(SettingError, match=msg):
        settings.save_texts(con, texts(**kw))


def test_texts_limits_ok(con):
    """ちょうど上限（30文字・500文字）は保存できる。前後の空白は取る。"""
    settings.save_texts(con, texts(classroom_name=" " + "あ" * 30 + " ", template_in="あ" * 500))
    assert db.get_setting(con, "classroom_name") == "あ" * 30


def test_template_unknown_key_missing(con):
    """値が抜けている（None）→ 空としてあつかい、エラーの文を出す（止まらない）。"""
    with pytest.raises(SettingError, match="空"):
        settings.save_texts(con, {"classroom_name": "教室"})


# ---------- 設定：メール ----------

@pytest.mark.parametrize("user, password, mode, msg", [
    ("a@example.com", "", "fax", "送り方"),                 # ありえない送り方
    ("aexample.com", "", "outbox", "形がちがいます"),        # @ がない
    ("a@b", "", "outbox", "形がちがいます"),                 # ドメインに . がない
    ("a @example.com", "", "outbox", "形がちがいます"),      # 途中に空白
    ("a@example.com", "abcdefghijklmno!", "outbox", "16けた"),  # 記号入り
    ("a@example.com", "あいうえおかきくけこさしすせそた", "outbox", "16けた"),  # 日本語
])
def test_mail_bad(con, user, password, mode, msg):
    """送り元のアドレスやアプリ パスワードの形がおかしいと、ことわって何も保存しない。"""
    with pytest.raises(SettingError, match=msg):
        settings.save_mail(con, user, password, mode)
    assert db.get_setting(con, "smtp_user") == ""  # 何も保存しない


def test_send_test_smtp_message(con):
    """本当に送るモードのテスト送信 → 「届いたか確かめて」の文。"""
    settings.save_mail(con, "a@example.com", "abcdefghijklmnop", "smtp")
    sent = []
    assert "届いたか" in settings.send_test(con, "me@example.com", sent.append)
    assert len(sent) == 1


# ---------- 設定：暗証番号 ----------

@pytest.mark.parametrize("cur, n1, n2, msg", [
    ("1234", "1111", "1111", "今の暗証番号"),  # 今の番号がちがう
    ("0000", "1111", "2222", "2回で"),        # 2回がちがう
    ("0000", "123", "123", "4〜6けた"),       # 短い
    ("0000", "1234567", "1234567", "4〜6けた"),  # 長い
    ("0000", "12a4", "12a4", "4〜6けた"),     # 英字
    ("0000", "", "", "4〜6けた"),             # 空
    ("", "1234", "1234", "今の暗証番号"),     # 今の番号が空
])
def test_change_pin_bad(con, cur, n1, n2, msg):
    """暗証番号の変更：今の番号ちがい・2回ちがい・けた数や英字 → ことわって、前の番号のまま。"""
    with pytest.raises(SettingError, match=msg):
        settings.change_pin(con, cur, n1, n2)
    assert pin.check(con, "0000")  # 変わっていない


def test_set_pin_direct_bad(con):
    """画面を通さずに変な番号を入れようとしても、ことわる。"""
    with pytest.raises(ValueError):
        pin.set_pin(con, "abcd")


def test_change_pin_6_digits(con):
    """暗証番号は6けたにも変えられる。変えたら前の番号では入れない。"""
    settings.change_pin(con, "0000", "123456", "123456")
    assert pin.check(con, "123456") and not pin.check(con, "0000")


# ---------- 設定：コース ----------

def course(con, **kw):
    v = dict(course_id=None, name="中高生", prefix=2, weekday=4, weeks="1,3", start="18:00", end="19:00")
    v.update(kw)
    return settings.save_course(con, **v)


@pytest.mark.parametrize("kw, msg", [
    ({"name": ""}, "1〜20文字"),
    ({"name": "あ" * 21}, "1〜20文字"),
    ({"prefix": "x"}, "1〜9"),
    ({"prefix": None}, "1〜9"),
    ({"prefix": 0}, "1〜9"),
    ({"prefix": 10}, "1〜9"),
    ({"weekday": "金"}, "曜日"),
    ({"weekday": 7}, "曜日"),
    ({"weekday": -1}, "曜日"),
    ({"weeks": "0"}, "1〜5"),
    ({"weeks": "6"}, "1〜5"),
    ({"weeks": "1,a"}, "1〜5"),
    ({"start": "25:00"}, "17:00 のように"),
    ({"start": "17:60"}, "17:00 のように"),
    ({"start": "5時"}, "17:00 のように"),
    ({"end": ""}, "17:00 のように"),
    ({"start": "19:00", "end": "18:00"}, "後に"),    # 終わりが先
    ({"start": "18:00", "end": "18:00"}, "後に"),    # 同じ時刻
    ({"prefix": 1}, "「小学生」で使っています"),      # 頭の数字が重なる
    ({"course_id": 99}, "見つかりません"),
])
def test_course_bad(con, kw, msg):
    """コースの登録：名前・頭の数字・曜日・第何週・時刻のおかしな値（20通り）をことわる。"""
    with pytest.raises(SettingError, match=msg):
        course(con, **kw)


def test_course_input_is_cleaned(con):
    """全角のコロン・「、」区切り・重なり・順番ちがいは、きれいにして保存する。"""
    cid = course(con, weeks="3、1、3", start="9：00", end="9:30")
    c = con.execute("SELECT * FROM courses WHERE course_id=?", (cid,)).fetchone()
    assert (c["weeks"], c["start_time"], c["end_time"]) == ("1,3", "09:00", "09:30")
    assert settings.course_text(c) == "第1・3金曜 09:00〜09:30"


def test_course_every_week_text(con):
    """「第何週」が空のコースは「毎週〇曜」と表示する。"""
    cid = course(con, weeks="")
    c = con.execute("SELECT * FROM courses WHERE course_id=?", (cid,)).fetchone()
    assert settings.course_text(c) == "毎週金曜 18:00〜19:00"


def test_course_prefix_locked_when_students(con):
    """生徒がいるコースの頭の数字は変えられない（番号と QR カードが変わるため）。生徒がいなければ変えられる。"""
    with pytest.raises(SettingError, match="変えられません"):
        settings.save_course(con, 1, "小学生", 3, 4, "1,3", "17:00", "18:00")
    cid = course(con)
    assert settings.save_course(con, cid, "中高生", 3, 4, "1,3", "18:00", "19:00") == cid


# ---------- 設定：振替の日 ----------

TODAY = date(2026, 12, 1)


@pytest.mark.parametrize("day, kind, start, end, msg", [
    ("2026-12-10", "maybe", "", "", "選んでください"),       # ありえない種類
    ("2026-13-01", "extra", "", "", "日付は"),               # 13月
    ("2026-02-30", "extra", "", "", "日付は"),               # 2月30日
    ("あした", "extra", "", "", "日付は"),
    ("", "extra", "", "", "日付は"),
    ("2026-11-30", "extra", "", "", "過ぎた日"),              # 昨日
    ("2026-12-10", "extra", "18:00", "17:00", "後に"),        # 終わりが先
    ("2026-12-10", "extra", "18:00", "", "17:00 のように"),   # 片方だけ
])
def test_class_day_bad(con, day, kind, start, end, msg):
    """振替の日の登録：ありえない日付・過ぎた日・時刻の前後ちがいをことわる。"""
    with pytest.raises(SettingError, match=msg):
        settings.add_class_day(con, 1, day, kind, start, end, today=TODAY)


def test_class_day_unknown_course(con):
    """ないコースに振替の日を入れようとすると、ことわる。"""
    with pytest.raises(SettingError, match="コース"):
        settings.add_class_day(con, 99, "2026-12-10", "extra", today=TODAY)


def test_class_day_today_ok_and_overwrite(con):
    """今日は登録できる。同じ日をもう一度入れたら上書き（2件にならない）。メモは50文字で切る。"""
    settings.add_class_day(con, 1, "2026/12/1", "extra", today=TODAY)
    settings.add_class_day(con, 1, "2026-12-01", "off", memo="あ" * 80, today=TODAY)
    rows = settings.class_days(con, TODAY)
    assert len(rows) == 1 and rows[0]["kind"] == "off" and len(rows[0]["memo"]) == 50


# ---------- 生徒 ----------

def save(con, sid=None, **kw):
    v = dict(name="さくら", course_id=1, contacts_=MAMA)
    v.update(kw)
    return students.save(con, sid, **v)


@pytest.mark.parametrize("kw, msg", [
    ({"status": "left"}, "状態"),                     # 退会は状態ではなく退会日で
    ({"status": ""}, "状態"),
    ({"course_id": "x"}, "コース"),
    ({"course_id": None}, "コース"),
    ({"course_id": 99}, "コース"),                     # ないコース
    ({"memo": "あ" * 201}, "200文字"),
    ({"left_on": "2027-02-30"}, "退会日"),
    ({"contacts_": [Contact(None, "あ" * 11, "a@example.com")]}, "10文字"),
    ({"contacts_": [Contact(None, "母", "")]}, "メールアドレス"),       # 呼び名だけでアドレスが空
    ({"contacts_": [Contact(None, "母", "a@example.com"), Contact(None, "父", "A@Example.com")]}, "もう登録"),  # 大文字ちがいの重なり
    ({"contacts_": [Contact(None, "", ""), Contact(None, " ", " ")]}, "1人以上"),  # 空の行だけ
])
def test_student_bad(con, kw, msg):
    """生徒の登録：状態・コース・メモ・退会日・送り先のおかしな値（11通り）をことわり、何も保存しない。"""
    before = con.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    with pytest.raises(SettingError, match=msg):
        save(con, **kw)
    assert con.execute("SELECT COUNT(*) FROM students").fetchone()[0] == before


def test_student_name_limits(con):
    """名前は20文字ちょうどまで。前後の空白は取る。記号や絵文字もそのまま保存する。"""
    sid = save(con, name=" " + "あ" * 20 + " ")
    assert students.get(con, sid)["name"] == "あ" * 20
    sid2 = save(con, name="ルカ😀", contacts_=[Contact(None, "母", "luka@example.com")])
    assert students.get(con, sid2)["name"] == "ルカ😀"


def test_student_edit_missing(con):
    """いない生徒を直そうとすると、エラーの文が出る。"""
    with pytest.raises(SettingError, match="見つかりません"):
        save(con, 9999)


def test_student_numbers_full(con):
    """そのコースの番号が 999 まで使われている → 「いっぱい」の文。"""
    con.execute("INSERT INTO students(student_id,name,course_id) VALUES (1999,'さいご',1)")
    with pytest.raises(SettingError, match="いっぱい"):
        save(con)


def test_search_filters(con):
    """B4 の絞りこみ：コース・名前の一部・すべて（state=None）。"""
    with con:
        con.execute("INSERT INTO courses(course_id,name,prefix,weekday,start_time,end_time) VALUES (2,'中高生',2,4,'18:00','19:00')")
        con.execute("INSERT INTO students(student_id,name,course_id) VALUES (2001,'けん',2)")
    today = date(2026, 12, 4)
    assert [s["student_id"] for s in students.search(con, course_id=2, today=today)] == [2001]
    assert [s["student_id"] for s in students.search(con, query="たろ", today=today)] == [1001]
    assert len(students.search(con, state=None, today=today)) == 3


def test_send_test_error_is_friendly(con):
    """テストメールが送れない（サーバーにつながらない など）→ ぶんたたさん向けのやさしい文。"""
    def broken(msg):
        raise OSError("connection refused")
    with pytest.raises(SettingError, match="送れませんでした"):
        students.send_test(con, "a@example.com", broken)


def test_send_test_smtp_mode_message(con):
    """生徒の画面のテスト送信（本当に送るモード）→「送りました」の文。"""
    settings.save_mail(con, "a@example.com", "abcdefghijklmnop", "smtp")
    assert "送りました" in students.send_test(con, "a@example.com", lambda m: None)
