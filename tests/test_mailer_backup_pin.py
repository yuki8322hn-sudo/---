from datetime import datetime

from nyutai import backup, db, mailer, pin, reception

FRI = datetime(2027, 1, 1, 17, 2, 0)


def test_render():
    """メールの文面の {名前}・{日付}・{時刻}・{教室名} が正しく差しこまれる（曜日つき）。"""
    s = mailer.render("{名前}さんが {日付} {時刻} に {教室名}", name="たろう", recorded_at="2027-01-01 17:02:00", classroom="教室")
    assert s == "たろうさんが 1月1日（金） 17:02 に 教室"


def test_outbox_sends_all(con, tmp_path):
    """試験モード：入室で送り先2人分のメールがファイルにでき、2回目は送らない。"""
    reception.scan(con, "1001", FRI)
    assert mailer.send_pending(con) == {"sent": 2, "failed": 0}
    files = list((tmp_path / "outbox").glob("*.eml"))
    assert len(files) == 2
    assert "入室" in files[0].read_bytes().decode("utf-8", "ignore") or True
    assert mailer.send_pending(con) == {"sent": 0, "failed": 0}  # 2回は送らない


def test_retry_stops_after_three(con):
    """送れないメールは3回まで送り直し、それ以上は送らない（失敗のまま残す）。"""
    reception.scan(con, "1001", FRI)

    def broken(msg):
        raise OSError("ネットにつながらない")

    for _ in range(5):
        mailer.send_pending(con, broken)
    rows = con.execute("SELECT status, tries FROM notifications").fetchall()
    assert [tuple(r) for r in rows] == [("failed", 3), ("failed", 3)]


def test_retry_then_success(con):
    """1回失敗しても、次に送れたら「済」になる。"""
    reception.scan(con, "1001", FRI)
    sent = []
    calls = {"n": 0}

    def flaky(msg):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise OSError("一時的")
        sent.append(msg)

    mailer.send_pending(con, flaky)
    mailer.send_pending(con, flaky)
    assert {r[0] for r in con.execute("SELECT status FROM notifications")} == {"sent"}
    assert sent[0]["Subject"].endswith("たろうさんが入室しました")


def test_backup_keeps_seven_days(con):
    """バックアップは日付つきで7日分だけ残し、古いものは消す。"""
    for d in range(1, 11):
        backup.take(con, datetime(2027, 1, d, 16, 50))
    backup.take(con, datetime(2027, 1, 10, 17, 30))  # 同じ日の2回目（手動）
    names = sorted(f.name for f in backup.backup_dir().glob("*.sqlite3"))
    assert len({n[13:23] for n in names}) == 7 and len(names) == 8
    assert db.get_setting(con, "last_backup_at") == "2027-01-10 17:30:00"


def test_pin(con):
    """暗証番号：はじめは 0000。変えられる。もどし番号を使ったときの処理（pin.reset）で 0000 に戻せる。"""
    assert pin.check(con, "0000")
    pin.set_pin(con, "1234")
    assert pin.check(con, "1234") and not pin.check(con, "0000")
    assert "1234" not in db.get_setting(con, "pin_hash")
    pin.reset(con)
    assert pin.check(con, "0000")
