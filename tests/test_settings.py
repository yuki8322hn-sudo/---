from datetime import date, datetime

import pytest

from nyutai import db, pin, reception, settings
from nyutai.settings import SettingError

TODAY = date(2026, 12, 1)


def good_texts(**kw):
    v = {"classroom_name": "テスト教室",
         "template_in_subject": "【{教室名}】{名前}さん 入室", "template_in": "{名前}さんが {時刻} に着きました",
         "template_out_subject": "【{教室名}】{名前}さん 退室", "template_out": "{名前}さんが {時刻} に出ました"}
    v.update(kw)
    return v


def test_save_texts_and_used_in_mail(con):
    """教室名・文面を保存すると、メールの見本にも使われる。"""
    settings.save_texts(con, good_texts())
    assert db.get_setting(con, "classroom_name") == "テスト教室"
    assert settings.preview(con, "{名前}さん {教室名}") == "たろうさん テスト教室"


@pytest.mark.parametrize("kw, msg", [
    ({"classroom_name": " "}, "教室の名前が空"),
    ({"template_in": "{なまえ}さん"}, "使えません"),
    ({"template_out_subject": ""}, "退室の件名が空"),
    ({"template_in_subject": "あ" * 61}, "60文字まで"),
])
def test_save_texts_errors_keep_old(con, kw, msg):
    """文面がおかしいときは、何も保存せず前のまま。"""
    old = settings.texts(con)
    with pytest.raises(SettingError, match=msg):
        settings.save_texts(con, good_texts(**kw))
    assert settings.texts(con) == old  # 何も保存しない


def test_save_mail(con):
    """送り元の設定：アドレスとアプリ パスワードの確かめ。パスワードを空で保存すると前のものを使う。"""
    with pytest.raises(SettingError, match="アドレスが必要"):
        settings.save_mail(con, "", "", "smtp")
    with pytest.raises(SettingError, match="アプリ パスワードが必要"):
        settings.save_mail(con, "info@example.com", "", "smtp")
    with pytest.raises(SettingError, match="16けた"):
        settings.save_mail(con, "info@example.com", "abc", "smtp")
    settings.save_mail(con, "info@example.com", "abcd efgh ijkl mnop", "smtp")
    assert db.get_setting(con, "smtp_app_password") == "abcdefghijklmnop"
    # パスワードを空で保存 → 前のものを使う
    settings.save_mail(con, "info@example.com", "", "outbox")
    assert db.get_setting(con, "smtp_app_password") == "abcdefghijklmnop"
    assert settings.mail(con) == {"user": "info@example.com", "has_password": True, "mode": "outbox"}


def test_send_test_outbox(con):
    """設定画面のテスト送信：試験モードではファイルに書く。アドレスがおかしいとことわる。"""
    sent = []
    assert "ファイル" in settings.send_test(con, "me@example.com", sent.append)
    assert sent[0]["To"] == "me@example.com"
    with pytest.raises(SettingError):
        settings.send_test(con, "まちがい", sent.append)


def test_change_pin(con):
    """暗証番号の変更：正しく入れれば変わる。"""
    with pytest.raises(SettingError, match="今の暗証番号"):
        settings.change_pin(con, "1111", "1234", "1234")
    with pytest.raises(SettingError, match="2回で"):
        settings.change_pin(con, "0000", "1234", "1235")
    with pytest.raises(SettingError, match="4〜6けた"):
        settings.change_pin(con, "0000", "12", "12")
    settings.change_pin(con, "0000", "123456", "123456")
    assert pin.check(con, "123456") and not pin.check(con, "0000")


def test_course_add_edit(con):
    """コースを足せる・直せる。"""
    cid = settings.save_course(con, None, "中高生", 2, 4, "1、3", "18:00", "19:30")
    c = con.execute("SELECT * FROM courses WHERE course_id=?", (cid,)).fetchone()
    assert (c["weeks"], c["start_time"]) == ("1,3", "18:00")
    assert settings.course_text(c) == "第1・3金曜 18:00〜19:30"
    with pytest.raises(SettingError, match="頭の数字 2"):
        settings.save_course(con, None, "べつ", 2, 4, "", "18:00", "19:00")
    with pytest.raises(SettingError, match="終了は開始より後"):
        settings.save_course(con, cid, "中高生", 2, 4, "", "19:00", "18:00")
    with pytest.raises(SettingError, match="1〜5"):
        settings.save_course(con, cid, "中高生", 2, 4, "6", "18:00", "19:00")
    # 生徒がいるコース(1=小学生)の頭の数字は変えられない。時刻は変えられる
    with pytest.raises(SettingError, match="変えられません"):
        settings.save_course(con, 1, "小学生", 3, 4, "1,3", "17:00", "18:00")
    settings.save_course(con, 1, "小学生", 1, 4, "", "17:30", "18:30")
    assert reception.class_time_today(con, 1, date(2027, 1, 8)) == ("17:30", "18:30")  # 毎週になった


def test_class_days(con):
    """振替の日を足す・一覧に出す・消すことができる。"""
    with pytest.raises(SettingError, match="過ぎた日"):
        settings.add_class_day(con, 1, "2026/11/30", "off", today=TODAY)
    with pytest.raises(SettingError, match="日付は"):
        settings.add_class_day(con, 1, "あした", "off", today=TODAY)
    settings.add_class_day(con, 1, "2027/1/9", "extra", "10:00", "11:00", "1/1の振替", today=TODAY)
    settings.add_class_day(con, 1, "2027-01-01", "off", today=TODAY)
    assert reception.class_time_today(con, 1, date(2027, 1, 9)) == ("10:00", "11:00")
    assert reception.class_time_today(con, 1, date(2027, 1, 1)) is None
    rows = settings.class_days(con, TODAY)
    assert [(r["day"], r["kind"]) for r in rows] == [("2027-01-01", "off"), ("2027-01-09", "extra")]
    # 同じ日を入れ直すと上書き
    settings.add_class_day(con, 1, "2027-01-09", "extra", today=TODAY)
    assert reception.class_time_today(con, 1, date(2027, 1, 9)) == ("17:00", "18:00")
    settings.delete_class_day(con, 1, "2027-01-01")
    assert reception.class_time_today(con, 1, date(2027, 1, 1)) == ("17:00", "18:00")
