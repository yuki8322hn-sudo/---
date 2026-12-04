"""シナリオテスト（11/19 の打ち合わせ：人の行動を話にして、そのとおりに画面を動かす）。

ここに1本だけ見本を入れた。ほかの話（大遅刻・打刻忘れ など）は、この形をまねて足していく。
"""

NAME_LABEL = "名前（必須・20文字まで。下の名前・呼び名でよい）"


def test_nyujuku_shite_hajimete_kuru(app):
    """新しい子が入塾 → 先生が B5 で登録 → その子がカードで入室 → 先生が B3 で見る。"""
    # 1. 先生が登録する
    app.admin("生徒")
    app.press("＋ 新しく登録")
    app.fill(NAME_LABEL, "さくら")
    app.fill("呼び名（任意）", "お母さん")
    app.fill("メールアドレス", "sakura-mama@example.com")
    app.press("保存")
    app.see("保存しました（生徒番号 1004）")

    # 2. 受付にもどる
    app.press("← もどる")
    app.see("生徒一覧")
    app.see("さくら")
    app.press("← もどる")
    app.press("← 受付にもどる")

    # 3. さくらさんがカード（1004）をかざす
    app.scan(1004)
    app.see("さくらさん")
    app.see("入室しました")
    app.back_to_reception()

    # 4. 先生が今日の状況で確かめる。お母さんにメールが1通できている
    app.admin("今日の状況")
    app.see("在室中（1人）")
    app.see("さくらさん")
    assert len(app.attendances(1004)) == 1
    app.page.wait_for_timeout(1500)
    mails = app.outbox()
    assert len(mails) == 1
    assert "sakura-mama@example.com" in mails[0].read_text(errors="ignore")


# ============================================================
# ここから 12/04 の打ち合わせで足したシナリオ（人の行動パターン）
#
# 時刻が大事な話（遅刻・ギリギリ・読み忘れ）は、「いまの時刻」を動かせないので、
# かわりに **授業の時刻のほうを、いまに合わせて動かす**（例：30分前に始まったことにする）。
# 小学生コース（たろう 1001・はなこ 1002・じろう 1003 休会中）だけを今日の授業にし、中高生は休みにする。
# ============================================================
from datetime import datetime, timedelta

import pytest


def hhmm(minutes_from_now):
    return (datetime.now() + timedelta(minutes=minutes_from_now)).strftime("%H:%M")


def class_today(app, start_min, end_min):
    """今日を小学生コースの授業の日にする。start_min・end_min は「いまから何分後」（前ならマイナス）。"""
    now = datetime.now()
    s, e = now + timedelta(minutes=start_min), now + timedelta(minutes=end_min)
    if s.date() != now.date() or e.date() != now.date():
        pytest.skip("授業の時刻が日をまたいでしまう時間帯（夜中の0時前後）は、このやり方が使えないので飛ばす")
    con = app.db()
    with con:
        con.execute("UPDATE courses SET weekday=?, weeks='', start_time=?, end_time=?, active=1 WHERE course_id=1",
                    (now.weekday(), hhmm(start_min), hhmm(end_min)))
        con.execute("UPDATE courses SET active=0 WHERE course_id=2")
    con.close()


def test_30pun_chikoku(app):
    """授業に30分おくれて来た。
    1. 授業は30分前に始まっている。先生が今日の状況を見ると、たろう・はなこが赤（開始から10分すぎ）。
    2. たろうが来てカードをかざす → 遅れても「入室」になる（退室にはならない）。
    3. 先生がもう一度見ると、たろうは在室中、はなこは赤のまま。
    """
    class_today(app, -30, 5)
    app.admin("今日の状況")
    app.see("まだ来ていない（2人）")
    app.see("赤：開始から10分すぎても来ていない子が 2人")
    app.press("← もどる")
    app.press("← 受付にもどる")

    app.scan(1001)
    app.see("たろうさん")
    app.see("入室しました")
    app.back_to_reception()

    app.admin("今日の状況")
    app.see("在室中（1人）")
    app.see("赤：開始から10分すぎても来ていない子が 1人")
    assert [a["kind"] for a in app.attendances(1001)] == ["in"]


def test_owari_girigiri(app):
    """授業の終わりギリギリ（終わる1分前）に来た → 「入室」になる。授業の終わりが近くても退室あつかいにしない。"""
    class_today(app, -59, 1)
    app.scan(1002)
    app.see("はなこさん")
    app.see("入室しました")
    app.back_to_reception()
    app.admin("今日の状況")
    app.see("在室中（1人）")
    assert [(a["kind"], a["no_entry"]) for a in app.attendances(1002)] == [("in", 0)]


def test_nyushitsu_yomiwasure(app):
    """来たときにカードを読み忘れ、帰りだけ読んだ。
    1. 授業は5分前に終わっている。たろうは今日まだ記録がない。
    2. 帰りにカードをかざす → 「退室」として記録し、ピンク（入室なし）の印。保護者には退室のメール。
    3. 先生の今日の状況に「ピンク：入室なしで退室した子が 1人」と出る。
    """
    class_today(app, -65, -5)
    app.scan(1001)
    app.see("退室しました")
    app.back_to_reception()
    a, = app.attendances(1001)
    assert (a["kind"], a["no_entry"]) == ("out", 1)

    app.admin("今日の状況")
    app.see("帰った（1人）")
    app.see("ピンク：入室なしで退室した子が 1人")
    app.see("たろうさん（入室なし）")
    app.page.wait_for_timeout(1500)
    assert len(app.outbox()) == 2  # お母さん・お父さんに1通ずつ


def test_taishitsu_yomiwasure_sensei_ga_naosu(app):
    """帰るときにカードを読み忘れた → 先生が気づいて手で退室にする。
    1. はなこは授業のはじめに入室した。授業は15分前に終わっている。
    2. 今日の状況に黄（終了から10分すぎても退室がない）が出る。
    3. 先生が［退室にする］→ 確認 → 帰ったに移り、黄が消える。
    """
    class_today(app, -75, -15)
    app.record(1002, "in", datetime.now() - timedelta(minutes=74))
    app.admin("今日の状況")
    app.see("黄：終了から10分すぎても退室がない子が 1人", exact=False)
    app.see("はなこさん（退室なし）")
    app.press("退室にする")
    app.page.get_by_role("button", name="退室にする").last.click()
    app.see("帰った（1人）")
    app.not_see("黄：終了から10分すぎても")
    assert [(a["kind"], a["method"]) for a in app.attendances(1002)] == [("in", "qr"), ("out", "manual")]


def test_yasumi_no_renraku(app):
    """お休みの連絡があった → 先生が［欠席］にすると、赤（来ていない）から外れて欠席に移る。メールは送らない。"""
    class_today(app, -20, 5)
    app.admin("今日の状況")
    app.see("赤：開始から10分すぎても来ていない子が 2人")
    app.page.get_by_role("button", name="欠席", exact=True).first.click()
    app.see("欠席（1人）")
    app.see("赤：開始から10分すぎても来ていない子が 1人")
    assert app.outbox() == []


def test_kyoudai_tsuzukete(app):
    """きょうだい（たろう・はなこ）が続けてカードをかざす → 2人とも入室、受付の在室人数は2人。"""
    class_today(app, -5, 5)
    app.scan(1001)
    app.see("たろうさん")
    app.back_to_reception()
    app.scan(1002)
    app.see("はなこさん")
    app.back_to_reception()
    app.see("いま きょうしつに いる人：2人")


def test_kyuukai_no_ko(app):
    """休会中の子（じろう）がカードをかざした → 記録してメールも作る（11/19 の案「休会中でも記録する」）。"""
    class_today(app, -5, 5)
    app.scan(1003)
    app.see("じろうさん")
    app.see("入室しました")
    assert [a["kind"] for a in app.attendances(1003)] == ["in"]


def test_taikai_shita_ko(app):
    """退会した子（退会日は昨日）がカードをかざした → 「つかえません」。記録しない。"""
    con = app.db()
    with con:
        con.execute("UPDATE students SET left_on=? WHERE student_id=1002",
                    ((datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d"),))
    con.close()
    app.scan(1002)
    app.see("このカードは つかえません")
    assert app.attendances(1002) == []
