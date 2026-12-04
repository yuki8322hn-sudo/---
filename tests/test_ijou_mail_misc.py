"""メール・カード・QR・履歴の単体テスト：まだ通っていなかった分岐と、こわれた入力（12/04）。

本物の Gmail にはつながない。smtplib を「にせもの」に入れかえて、どう呼ばれたかを確かめる。
"""
from datetime import date, datetime

import pytest

from nyutai import cards, db, history, mailer, pin, qr, reception, settings, today
from nyutai.settings import SettingError

FRI = datetime(2026, 12, 4, 17, 5)


# ---------- メール：送り方ごとの分岐 ----------

class FakeSMTP:
    """smtplib.SMTP / SMTP_SSL のかわり。呼ばれたことを calls に残す。"""
    calls = []

    def __init__(self, host, port, timeout=None, context=None):
        FakeSMTP.calls.append(("connect", type(self).__name__, host, port))

    def starttls(self, context=None):
        FakeSMTP.calls.append(("starttls",))

    def login(self, user, password):
        FakeSMTP.calls.append(("login", user, password))

    def send_message(self, msg):
        FakeSMTP.calls.append(("send", msg["To"]))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeSSL(FakeSMTP):
    pass


@pytest.fixture
def fake_smtp(monkeypatch):
    FakeSMTP.calls = []
    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSSL)
    return FakeSMTP.calls


def test_smtp_ssl_gmail(con, fake_smtp):
    """ふつうの設定（Gmail・465・SSL）→ SSL でつないで、ログインして、送る。パスワードの空白は取る。"""
    settings.save_mail(con, "info@example.com", "abcd efgh ijkl mnop", "smtp")
    reception.scan(con, "1001", FRI)
    assert mailer.send_pending(con) == {"sent": 2, "failed": 0}
    assert fake_smtp[0] == ("connect", "FakeSSL", "smtp.gmail.com", 465)
    assert ("login", "info@example.com", "abcdefghijklmnop") in fake_smtp


def test_smtp_starttls(con, fake_smtp):
    """587 番・STARTTLS の設定 → ふつうにつないでから暗号化する。"""
    settings.save_mail(con, "info@example.com", "abcdefghijklmnop", "smtp")
    db.set_setting(con, "smtp_port", "587")
    db.set_setting(con, "smtp_security", "starttls")
    mailer.send_test(con, "me@example.com")
    assert [c[0] for c in fake_smtp] == ["connect", "starttls", "login", "send"]
    assert fake_smtp[0][1] == "FakeSMTP"


def test_smtp_relay_without_login(con, fake_smtp):
    """リレー（暗号化なし・ログインなし）の設定 → login を呼ばずに送る。"""
    db.set_setting(con, "mail_mode", "smtp")
    db.set_setting(con, "smtp_security", "none")
    mailer.send_test(con, "me@example.com")
    assert [c[0] for c in fake_smtp] == ["connect", "send"]


def test_one_address_fails_others_sent(con):
    """2人のうち1人に送れない → もう1人には送る。失敗の理由を記録して、回数を数える。"""
    reception.scan(con, "1001", FRI)

    def sender(msg):
        if msg["To"] == "a@example.com":
            raise OSError("550 宛先がありません")
    assert mailer.send_pending(con, sender) == {"sent": 1, "failed": 1}
    r = con.execute("SELECT * FROM notifications WHERE status='failed'").fetchone()
    assert r["tries"] == 1 and "550" in r["error"]


def test_canceled_record_not_mailed(con):
    """取り消した入退室の通知は送らない。"""
    r = reception.scan(con, "1001", FRI)
    today.cancel(con, r.attendance_id, FRI)
    assert mailer.send_pending(con, lambda m: None) == {"sent": 0, "failed": 0}


def test_deleted_contact_not_mailed(con):
    """消した送り先には送らない。"""
    reception.scan(con, "1001", FRI)
    con.execute("UPDATE contacts SET deleted_at='2026-12-04 17:06:00' WHERE address='b@example.com'")
    to = []
    mailer.send_pending(con, lambda m: to.append(m["To"]))
    assert to == ["a@example.com"]


def test_name_with_braces_in_mail(con):
    """名前に { } が入っていても、文面の差しこみがこわれない。"""
    s = mailer.render("{名前}さん", name="{日付}", recorded_at="2026-12-04 17:05:00", classroom="教室")
    assert s == "{日付}さん"


# ---------- 暗証番号 ----------

def test_pin_first_time_is_0000(con):
    """まだ暗証番号がない（はじめて）→ 0000 で入れる。ほかの番号ではだめ。"""
    con.execute("DELETE FROM settings WHERE key IN ('pin_hash','pin_salt')")
    assert not pin.check(con, "1234")
    assert pin.check(con, "0000")


# ---------- QR ----------

def test_qr_huge_image_is_shrunk(con):
    """大きな写真（4000×3000）でも読める（960 に小さくしてから読む）。"""
    import cv2
    import numpy as np
    img = np.full((3000, 4000, 3), 255, np.uint8)
    q = np.array(cards.qr_image("1001", 900).convert("L"))
    img[1000:1900, 1500:2400] = q[..., None]
    ok, buf = cv2.imencode(".jpg", img)
    assert qr.decode(buf.tobytes()) == "1001"


def test_qr_detector_error_is_none(monkeypatch):
    """読み取りの部品（OpenCV）がエラーを出しても、止まらずに「読めなかった」(None) になる。"""
    import cv2

    class Broken:
        def detectAndDecode(self, img):
            raise cv2.error("broken")
    monkeypatch.setattr(qr, "_detector", Broken())
    import numpy as np
    ok, buf = cv2.imencode(".png", np.array(cards.qr_image("1001", 300).convert("L")))
    assert qr.decode(buf.tobytes()) is None


# ---------- カード ----------

def test_card_unknown_student(con):
    """登録されていない番号でカードを作ろうとすると、エラーの文が出る。"""
    with pytest.raises(ValueError, match="見つかりません"):
        cards.card_image(con, 9999)


def test_card_sheets_empty(con):
    """生徒を1人も選ばずにカードを印刷しようとすると、エラーの文が出る。"""
    with pytest.raises(ValueError, match="いません"):
        cards.sheets(con, [])


def test_card_long_name_fits(con):
    """名前が20文字・教室名が30文字でも、カードの幅に収まるように小さくする（止まらない）。"""
    con.execute("UPDATE students SET name=? WHERE student_id=1001", ("あ" * 20,))
    db.set_setting(con, "classroom_name", "い" * 30)
    img = cards.card_image(con, 1001)
    assert img.size == (cards.CARD_W, cards.CARD_H)


def test_card_png_scaled(con):
    """縮小したカード（画面の見本用）も PNG で作れる。"""
    from io import BytesIO

    from PIL import Image
    data = cards.png_bytes(con, 1001, scale=0.5)
    assert Image.open(BytesIO(data)).size == (round(cards.CARD_W * 0.5), round(cards.CARD_H * 0.5))


def test_card_without_japanese_font(con, monkeypatch):
    """日本語のフォントが見つからない機械でも、止まらずにカードを作る（ふつうのフォントで代用）。"""
    monkeypatch.setattr(cards, "FONT_CANDIDATES", [])
    assert cards.font_path() is None
    assert cards.card_image(con, 1001).size == (cards.CARD_W, cards.CARD_H)


# ---------- 履歴 ----------

def test_history_period_reversed(con):
    """期間の始まりが終わりより後 → エラーの文。"""
    with pytest.raises(SettingError, match="期間"):
        history.visits(con, date(2026, 12, 31), date(2026, 12, 1))


def test_history_csv_default_folder(con):
    """保存先を指定しない → アプリのデータの exports フォルダに CSV ができる。"""
    reception.scan(con, "1001", FRI)
    rows = history.visits(con, date(2026, 12, 1), date(2026, 12, 31), today=date(2026, 12, 4))
    path = history.save_csv(rows, date(2026, 12, 1), date(2026, 12, 31))
    assert path.parent == history.exports_dir() and path.exists()


def test_today_notice_counts_failed_and_pending(con):
    """B3 の通知の印：送れた・待ち・失敗（理由つき）を数え分ける。"""
    r = reception.scan(con, "1001", FRI)

    def sender(msg):
        if msg["To"] == "a@example.com":
            raise OSError("だめ")
    mailer.send_pending(con, sender)
    reception.scan(con, "1001", FRI.replace(minute=30))  # 退室（まだ送っていない）
    n1 = today._notice(con, r.attendance_id)
    assert (n1.sent, n1.failed, n1.pending) == (1, 1, 0) and "だめ" in n1.errors[0]


# ---------- 暗証番号：もどし番号（12/05 コードレビューで、隠しコマンドのかわりに入れた） ----------

def test_recovery_code_is_8_digits_and_kept(con):
    """もどし番号は8けたの数字。一度作ったら、毎回同じ番号（紙に書いておけるように）。"""
    code = pin.recovery_code(con)
    assert len(code) == 8 and code.isdecimal()
    assert pin.recovery_code(con) == code


def test_recovery_resets_to_0000(con):
    """正しい もどし番号 → 暗証番号が 0000 に戻る。"""
    pin.set_pin(con, "2580")
    assert not pin.is_initial(con)
    assert pin.try_recover(con, pin.recovery_code(con))
    assert pin.is_initial(con)


@pytest.mark.parametrize("bad", ["", "0000", "000", "1234567", "123456789", "abcdefgh", "１２３４５６７８"])
def test_recovery_wrong_code(con, bad):
    """まちがった もどし番号・けた数ちがい・英字・全角 → 戻らない（暗証番号はそのまま）。"""
    pin.set_pin(con, "2580")
    pin.recovery_code(con)
    assert not pin.try_recover(con, bad)
    assert pin.check(con, "2580")
