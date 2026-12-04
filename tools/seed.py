"""見本データを入れる（11/13 打ち合わせ「マスターは DB に直接入れてもよい」）。

使い方（アプリ/ で）:  uv run python tools/seed.py
- コース2つ（小学生=1、中高生=2、第1・第3金曜）と、生徒4人（1001〜1003, 2001）、送り先を入れる。
- 送り先は example.com（届かない見本のアドレス）。本物を入れるときは、このファイルを写して書きかえる。
- すでに同じ番号があれば入れない（何回動かしても同じ）。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nyutai import db  # noqa: E402

COURSES = [  # (course_id, name, prefix, weekday, weeks, start, end)
    (1, "小学生", 1, 4, "1,3", "17:00", "18:00"),
    (2, "中高生", 2, 4, "1,3", "18:00", "19:00"),
]
STUDENTS = [  # (student_id, name, course_id, status, [送り先])
    (1001, "たろう", 1, "active", [("お母さん", "taro-mama@example.com"), ("お父さん", "taro-papa@example.com")]),
    (1002, "はなこ", 1, "active", [("お母さん", "hanako-mama@example.com")]),
    (1003, "じろう", 1, "paused", [("お母さん", "jiro-mama@example.com")]),
    (2001, "けん", 2, "active", [("お父さん", "ken-papa@example.com")]),
]


def main():
    con = db.connect()
    db.init(con)
    with con:
        for c in COURSES:
            con.execute("INSERT OR IGNORE INTO courses(course_id, name, prefix, weekday, weeks, start_time, end_time) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)", c)
        for sid, name, cid, status, contacts in STUDENTS:
            cur = con.execute("INSERT OR IGNORE INTO students(student_id, name, course_id, status) VALUES (?, ?, ?, ?)",
                              (sid, name, cid, status))
            if cur.rowcount:
                for label, addr in contacts:
                    con.execute("INSERT INTO contacts(student_id, label, address) VALUES (?, ?, ?)", (sid, label, addr))
    print("見本データを入れました:", db.db_path())


if __name__ == "__main__":
    main()
