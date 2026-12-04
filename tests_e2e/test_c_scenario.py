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
    app.see("さくら", exact=True)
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
