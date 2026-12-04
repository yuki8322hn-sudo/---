"""通知メール（基本設計書 F-05 送信・F-06 送り直し、7章）。

- 送り方は設定 mail_mode で切りかえる。
  - outbox：本当には送らず、data/outbox/ に .eml ファイルを書く（試験用。最初はこれ）
  - smtp  ：Gmail（Google Workspace）の SMTP で本当に送る。アプリ パスワードは B8 か tools/set_mail.py で
            ぶんたたさん（またはこわんこさん）が自分で入れる。コードやファイルには書かない。
- 送り直しは 3回まで（11/13 打ち合わせ）。3回失敗したら「失敗」のまま止める。
- 取り消したときの「まちがいでした」メールは送らない（11/13 打ち合わせ）。
"""

from __future__ import annotations

import re
import smtplib
import sqlite3
import ssl
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path
from typing import Callable

from . import db

YOUBI = "月火水木金土日"

Sender = Callable[[EmailMessage], None]


def render(template: str, *, name: str, recorded_at: str, classroom: str) -> str:
    dt = datetime.strptime(recorded_at, "%Y-%m-%d %H:%M:%S")
    values = {
        "名前": name,
        "日付": f"{dt.month}月{dt.day}日（{YOUBI[dt.weekday()]}）",
        "時刻": dt.strftime("%H:%M"),
        "教室名": classroom,
    }
    # 1回で置きかえる（名前に「{日付}」などが入っていても、もう一度置きかえない。12/04 単体テストで見つけた）
    return re.sub(r"\{(名前|日付|時刻|教室名)\}", lambda m: values[m[1]], template)


def build_message(con: sqlite3.Connection, row: sqlite3.Row) -> EmailMessage:
    kind = row["kind"]
    classroom = db.get_setting(con, "classroom_name")
    subject = render(db.get_setting(con, f"template_{kind}_subject"),
                     name=row["name"], recorded_at=row["recorded_at"], classroom=classroom)
    body = render(db.get_setting(con, f"template_{kind}"),
                  name=row["name"], recorded_at=row["recorded_at"], classroom=classroom)
    msg = EmailMessage()
    sender = db.get_setting(con, "smtp_user") or "test@localhost"
    msg["From"] = formataddr((classroom, sender))
    msg["To"] = row["address"]
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1] if "@" in sender else "localhost")
    msg.set_content(body)
    return msg


def make_sender(con: sqlite3.Connection) -> Sender:
    """設定を読んで、メールを1通送る関数を作る。"""
    mode = db.get_setting(con, "mail_mode", "outbox")
    if mode == "outbox":
        outbox = db.data_dir() / "outbox"
        outbox.mkdir(parents=True, exist_ok=True)

        def to_file(msg: EmailMessage) -> None:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            (outbox / f"{stamp}.eml").write_bytes(bytes(msg))

        return to_file

    host = db.get_setting(con, "smtp_host", "smtp.gmail.com")
    port = int(db.get_setting(con, "smtp_port", "465"))
    security = db.get_setting(con, "smtp_security", "ssl")
    user = db.get_setting(con, "smtp_user")
    password = db.get_setting(con, "smtp_app_password").replace(" ", "")

    def by_smtp(msg: EmailMessage) -> None:
        if security == "ssl":
            server = smtplib.SMTP_SSL(host, port, timeout=20, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(host, port, timeout=20)
            if security == "starttls":
                server.starttls(context=ssl.create_default_context())
        with server:
            if user and password:
                server.login(user, password)
            server.send_message(msg)

    return by_smtp


PENDING_SQL = """
SELECT n.notification_id, n.tries, a.kind, a.recorded_at, s.name, c.address
FROM notifications n
JOIN attendances a ON a.attendance_id = n.attendance_id
JOIN students s ON s.student_id = a.student_id
JOIN contacts c ON c.contact_id = n.contact_id
WHERE n.status IN ('pending', 'failed') AND n.tries < ?
  AND a.canceled_at IS NULL AND c.deleted_at IS NULL
ORDER BY n.notification_id
"""


def send_pending(con: sqlite3.Connection, sender: Sender | None = None) -> dict[str, int]:
    """「待ち」と「失敗（3回未満）」の通知を送る。結果の件数を返す。"""
    max_tries = int(db.get_setting(con, "max_tries", "3"))
    return _send_rows(con, con.execute(PENDING_SQL, (max_tries,)).fetchall(), sender)


def resend_attendance(con: sqlite3.Connection, attendance_id: int, sender: Sender | None = None) -> dict[str, int]:
    """B3 の［送り直す］（F-06 手動）：その入退室の「失敗」を、回数に関係なくその場で送る。"""
    rows = con.execute(
        PENDING_SQL.replace("WHERE n.status IN ('pending', 'failed') AND n.tries < ?",
                            "WHERE n.status = 'failed' AND n.attendance_id = ?"),
        (attendance_id,),
    ).fetchall()
    return _send_rows(con, rows, sender)


def _send_rows(con: sqlite3.Connection, rows, sender: Sender | None) -> dict[str, int]:
    sender = sender or make_sender(con)
    done = {"sent": 0, "failed": 0}
    for row in rows:
        try:
            sender(build_message(con, row))
        except Exception as e:  # 1人に送れなくても、ほかの人には送る
            with con:
                con.execute(
                    "UPDATE notifications SET status = 'failed', tries = tries + 1, error = ? "
                    "WHERE notification_id = ?",
                    (f"{type(e).__name__}: {e}"[:300], row["notification_id"]),
                )
            done["failed"] += 1
        else:
            with con:
                con.execute(
                    "UPDATE notifications SET status = 'sent', tries = tries + 1, error = NULL, sent_at = ? "
                    "WHERE notification_id = ?",
                    (db.now_text(), row["notification_id"]),
                )
            done["sent"] += 1
    return done


def send_test(con: sqlite3.Connection, to_address: str, sender: Sender | None = None) -> None:
    """設定画面の［テストで送る］。失敗したら例外がそのまま上がる。"""
    classroom = db.get_setting(con, "classroom_name")
    msg = EmailMessage()
    user = db.get_setting(con, "smtp_user") or "test@localhost"
    msg["From"] = formataddr((classroom, user))
    msg["To"] = to_address
    msg["Subject"] = f"【{classroom}】テストメール"
    msg.set_content(f"入退室通知システムからのテストメールです（{db.now_text()}）。\nこのメールが届けば、設定はできています。")
    (sender or make_sender(con))(msg)


def outbox_dir() -> Path:
    return db.data_dir() / "outbox"
