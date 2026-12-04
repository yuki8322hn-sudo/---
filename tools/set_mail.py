"""送り元の Gmail（Google Workspace）を設定し、テストメールを1通送る。

使い方（アプリ/ で、ご自分のターミナルで）:  uv run python tools/set_mail.py
- アプリ パスワードは画面に出ない入力（getpass）で聞く。コードやファイルには書かない（DB の settings にだけ入る）。
- 設定が済むと mail_mode が smtp になり、受付の通知が本当に送られるようになる。
- outbox（ファイルに書くだけ）に戻すとき:  uv run python tools/set_mail.py --outbox
"""
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nyutai import db, mailer  # noqa: E402


def main():
    con = db.connect()
    db.init(con)
    if "--outbox" in sys.argv:
        db.set_setting(con, "mail_mode", "outbox")
        print("送らずにファイルへ書く形（outbox）に戻しました:", mailer.outbox_dir())
        return
    user = input("送り元の Gmail アドレス: ").strip()
    password = getpass.getpass("アプリ パスワード（16けた。画面には出ません）: ").strip()
    to = input("テストメールの送り先: ").strip()
    db.set_setting(con, "smtp_user", user)
    db.set_setting(con, "smtp_app_password", password)
    db.set_setting(con, "mail_mode", "smtp")
    try:
        mailer.send_test(con, to)
    except Exception as e:
        print("送れませんでした:", type(e).__name__, e)
        print("（アドレス・アプリ パスワード・2段階認証・Workspace 管理者の許可を確かめてください）")
        db.set_setting(con, "mail_mode", "outbox")
        sys.exit(1)
    print("テストメールを送りました。届いたか確かめてください。")


if __name__ == "__main__":
    main()
