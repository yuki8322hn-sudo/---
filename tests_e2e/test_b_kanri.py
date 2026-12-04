"""管理画面（B1〜B8）のテスト。暗証番号は見本のまま 0000。"""
from datetime import datetime, timedelta


def test_anshou_machigai(app):
    """暗証番号がちがうと入れない。正しい番号なら管理メニューが出る。"""
    app.pin("1234")
    app.see("ばんごうが ちがいます")
    app.not_see("管理メニュー")
    for d in "0000":
        app.press(d)
    app.see("管理メニュー")
    app.see("メールは試験モード")


def test_b3_zaishitsu_to_te_de_taishitsu(app):
    """受付で読んだ子が B3 の在室中に出る。［退室にする］→ 確認 → 帰ったに移る。"""
    app.scan(1001)
    app.see("入室しました")
    app.back_to_reception()
    app.admin("今日の状況")
    app.see("在室中（1人）")
    app.see("たろうさん")
    app.press("退室にする")
    app.see("たろうさんを 退室にしますか？")
    app.page.get_by_role("button", name="退室にする").last.click()  # 確認の中のボタン
    app.see("帰った（1人）")
    app.see("たろうさん（手）")
    kinds = [(a["kind"], a["method"]) for a in app.attendances(1001)]
    assert kinds == [("in", "qr"), ("out", "manual")]


def test_b3_torikeshi(app):
    """まちがえた入室を取り消すと、在室中から消える（記録は消さずに印をつける）。"""
    app.scan(2001)
    app.see("入室しました")
    app.back_to_reception()
    app.admin("今日の状況")
    app.see("在室中（1人）")
    app.press("取り消し")
    app.press("取り消す")
    app.see("在室中（0人）")
    a, = app.attendances(2001)
    assert a["canceled_at"] is not None


def test_b4_ichiran(app):
    """生徒一覧に見本の生徒が出る。"""
    app.admin("生徒")
    app.see("生徒一覧")
    for name in ("たろう", "はなこ", "けん"):
        app.see(name)  # 表の1行が1つにまとまって読まれるので、一部で探す（12/04）


def test_b7_rireki_to_csv(app):
    """今日の来室が履歴に出て、CSV を保存できる。"""
    app.record(1001, "in", datetime.now() - timedelta(minutes=30))
    app.record(1001, "out", datetime.now() - timedelta(minutes=5))
    app.admin("履歴")
    app.see("1件")
    app.see("たろう")
    app.press("CSV で出す（Excel で開けます）")
    # 「CSV を保存しました：（場所）」の文は画面には出るが、読み上げ用の情報に入らないことがある（Flet の都合）
    # → 文ではなく、ファイルができたことで確かめる（12/04）
    for _ in range(50):
        csv_files = list((app.data / "exports").glob("入退室履歴_*.csv"))
        if csv_files:
            break
        app.page.wait_for_timeout(200)
    assert len(csv_files) == 1
    text = csv_files[0].read_bytes().decode("utf-8-sig")
    assert "たろう" in text
