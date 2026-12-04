"""管理画面を開いたまま時間がたったとき（12/05 コードレビューの3件め）。

このファイルだけ、「さわらなかったら受付にもどる」時間を5分から15秒に短くして試す。
"""
import pytest


@pytest.fixture(autouse=True)
def short_timeout(monkeypatch):
    monkeypatch.setenv("NYUTAI_ADMIN_TIMEOUT", "15")


def test_kakunin_no_mado_ga_nokoranai(app):
    """先生が「退室にしますか？」の窓を開いたまま席を立つ → 時間がたって受付にもどると、窓も消えている。
    （前は窓が受付の上に残り、生徒が暗証番号なしで［退室にする］を押せた）"""
    app.scan(1001)
    app.see("入室しました")
    app.back_to_reception()
    app.admin("今日の状況")
    app.press("退室にする")
    app.see("たろうさんを 退室にしますか？")
    # 15秒＋見回りの10秒を待つ
    app.page.wait_for_timeout(28_000)
    app.see("QRカードを かざしてね")
    app.not_see("退室にしますか？")
    assert [a["kind"] for a in app.attendances(1001)] == ["in"]  # 退室にはなっていない
