"""受付（reception）の単体テスト：ありえない値と、まだ通っていなかった分岐（12/04 打ち合わせ）。

読み方：1つの test_ が1つの確かめごと。上の説明（docstring）に「何を入れたら、どうなるはずか」を書いた。
"""
import sqlite3
from datetime import date, datetime

import pytest

from nyutai import reception

FRI = datetime(2026, 12, 4, 17, 5)  # 第1金曜（小学生の授業の日 17:00〜18:00）


@pytest.mark.parametrize("text", [
    "",          # 何も読めなかった
    "   ",       # 空白だけ
    "abc",       # 英字
    "10O1",      # 0 と O（オー）のまちがい
    "-1001",     # マイナス
    "1001.0",    # 小数
    "1e3",       # 指数の書き方
    "1234567",   # 7けた（番号は6けたまで）
    "²",         # 上つきの数字（isdigit では通ってしまい、int() で止まっていた → 直した）
    "1001;DROP TABLE students",  # データベースをこわそうとする文字
    None,        # 値がない
])
def test_card_text_not_a_number(con, text):
    """番号として読めない文字 → 止まらずに「unknown（つかえないカード）」になり、何も記録しない。"""
    r = reception.scan(con, text, FRI)
    assert r.status == "unknown"
    assert con.execute("SELECT COUNT(*) FROM attendances").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM students").fetchone()[0] == 2  # 表はこわれていない


@pytest.mark.parametrize("text", ["１００１", " 1001 ", "1001\n", "001001"])
def test_card_text_variants_still_read(con, text):
    """全角の数字・前後の空白・改行（QR 読み取り機が最後に Enter を送る）・頭の 0 → 1001 として読める。"""
    r = reception.scan(con, text, FRI)
    assert (r.status, r.student_id) == ("in", 1001)


@pytest.mark.parametrize("text", ["0", "999999", "9999"])
def test_number_not_registered(con, text):
    """数字だけれど、登録されていない番号 → unknown（記録しない）。"""
    r = reception.scan(con, text, FRI)
    assert r.status == "unknown" and r.message == "登録されていない番号"


def test_left_on_is_last_day(con):
    """退会日の「当日」はまだ使える。次の日から使えない（1009 は 2026-12-01 退会）。"""
    assert reception.scan(con, "1009", datetime(2026, 12, 1, 17, 0)).status == "in"
    assert reception.scan(con, "1009", datetime(2026, 12, 2, 17, 0)).status == "unknown"


def test_paused_student_is_recorded(con):
    """休会中の子が読んでも記録する（基本設計 F-02 の例外）。"""
    con.execute("UPDATE students SET status='paused' WHERE student_id=1001")
    assert reception.scan(con, "1001", FRI).status == "in"


def test_duplicate_boundary_59_and_60_seconds(con):
    """同じカードの2回目：59秒後は「さっき読んだ」（記録しない）、60秒後は退室として記録する。"""
    reception.scan(con, "1001", FRI)
    r59 = reception.scan(con, "1001", FRI.replace(second=59))
    assert r59.duplicate and r59.status == "in"
    r60 = reception.scan(con, "1001", FRI.replace(minute=6))
    assert not r60.duplicate and r60.status == "out"


def test_clock_went_back(con):
    """iPad の時計が戻った（前の記録より前の時刻）→ 「さっき読んだ」あつかいにせず、ふつうに記録する。"""
    reception.scan(con, "1001", FRI)
    r = reception.scan(con, "1001", FRI.replace(minute=0))
    assert not r.duplicate


def test_in_out_in_out_same_day(con):
    """1日に何回も出入り → 入室・退室・入室・退室 と交互になる。"""
    kinds = [reception.scan(con, "1001", FRI.replace(minute=m)).status for m in (5, 20, 35, 50)]
    assert kinds == ["in", "out", "in", "out"]


def test_next_day_starts_with_in(con):
    """前の日に退室を読み忘れても、次の日の最初は「入室」になる。"""
    reception.scan(con, "1001", FRI)
    assert reception.scan(con, "1001", datetime(2026, 12, 5, 10, 0)).status == "in"


def test_no_entry_exactly_at_end_time(con):
    """入室なしで、終わりの時刻ちょうど（18:00）に読む → 退室（入室なし・ピンク）。17:59 なら入室。"""
    r = reception.scan(con, "1001", FRI.replace(hour=18, minute=0))
    assert (r.status, r.no_entry) == ("out", True)


def test_before_end_is_in(con):
    """終わりの1分前（17:59）に初めて読む → ふつうの入室。"""
    r = reception.scan(con, "1001", FRI.replace(hour=17, minute=59))
    assert (r.status, r.no_entry) == ("in", False)


def test_no_entry_only_on_class_day(con):
    """授業のない日（第2金曜）の夜に読んだ → 退室あつかいにせず、入室。"""
    r = reception.scan(con, "1001", datetime(2026, 12, 11, 20, 0))
    assert (r.status, r.no_entry) == ("in", False)


def test_class_time_unknown_course(con):
    """コースが見つからない → 授業の日ではない（None）。"""
    assert reception.class_time_today(con, 99, date(2026, 12, 4)) is None


def test_class_time_inactive_course(con):
    """使っていない（active=0）コース → 授業の日ではない。"""
    con.execute("UPDATE courses SET active=0 WHERE course_id=1")
    assert reception.class_time_today(con, 1, date(2026, 12, 4)) is None


def test_class_time_every_week(con):
    """「第何週」が空 → 毎週。第2金曜も授業の日になる。"""
    con.execute("UPDATE courses SET weeks='' WHERE course_id=1")
    assert reception.class_time_today(con, 1, date(2026, 12, 11)) == ("17:00", "18:00")


def test_fifth_week(con):
    """第5金曜（2027-01-29）：「1,3」のコースでは授業なし、「5」を入れると授業あり。"""
    assert reception.class_time_today(con, 1, date(2027, 1, 29)) is None
    con.execute("UPDATE courses SET weeks='5' WHERE course_id=1")
    assert reception.class_time_today(con, 1, date(2027, 1, 29)) == ("17:00", "18:00")


def test_save_error_is_shown_not_crash(con):
    """データベースに書けない（こわれた・いっぱい）→ 止まらずに「error」を返して画面で知らせる。"""
    con.execute("CREATE TRIGGER no_write BEFORE INSERT ON attendances BEGIN SELECT RAISE(ABORT, 'disk full'); END")
    r = reception.scan(con, "1001", FRI)
    assert r.status == "error" and "保存できない" in r.message


def test_record_max_four_contacts(con):
    """送り先が5件あっても（DB に直接入れた場合）、通知は4件まで。"""
    for i in range(3):
        con.execute("INSERT INTO contacts(student_id,label,address) VALUES (1001,?,?)", (f"x{i}", f"x{i}@example.com"))
    att = reception.record(con, 1001, "in", FRI)
    assert con.execute("SELECT COUNT(*) FROM notifications WHERE attendance_id=?", (att,)).fetchone()[0] == 4


def test_count_inside(con):
    """在室人数：入室で1、退室で0、取り消した記録は数えない。"""
    day = FRI.date()
    reception.scan(con, "1001", FRI)
    assert reception.count_inside(con, day) == 1
    reception.scan(con, "1001", FRI.replace(minute=30))
    assert reception.count_inside(con, day) == 0
    assert reception.count_inside(con, date(2026, 12, 5)) == 0  # 次の日は0
