"""受付（A1〜A3）の画面のテスト。見本データ：1001 たろう・1002 はなこ・1003 じろう（休会）・2001 けん"""
from datetime import datetime, timedelta


def test_nyushitsu(app):
    """カードを読むと入室になり、3秒で受付にもどる。在室人数が1人ふえ、保護者2人分のメールができる。"""
    app.see("いま きょうしつに いる人：0人")
    app.scan(1001)
    app.see("たろうさん")
    app.see("入室しました")
    app.see("こんにちは！")
    app.back_to_reception()
    app.see("いま きょうしつに いる人：1人")
    assert [a["kind"] for a in app.attendances(1001)] == ["in"]
    app.page.wait_for_timeout(1500)  # メールは画面とは別に書く
    assert len(app.outbox()) == 2


def test_nidoyomi(app):
    """1分以内にもう一度読んでも、記録はふえない（「さっき よみとったよ」）。"""
    app.scan(1001)
    app.see("入室しました")
    app.back_to_reception()
    app.scan(1001)
    app.see("さっき よみとったよ")
    app.back_to_reception()
    assert len(app.attendances(1001)) == 1


def test_taishitsu(app):
    """入室から1分すぎて読むと退室になる。"""
    app.record(1001, "in", datetime.now() - timedelta(minutes=2))
    app.scan(1001)
    app.see("退室しました")
    app.see("気をつけて帰ってね")
    app.back_to_reception()
    assert [a["kind"] for a in app.attendances(1001)] == ["in", "out"]


def test_tsukaenai_card(app):
    """登録していない番号は「このカードは つかえません」。記録はしない。"""
    app.scan(9999)
    app.see("このカードは つかえません")
    app.see("せんせいに こえを かけてね")
    app.back_to_reception()
    assert app.attendances() == []
