import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture
def con(tmp_path, monkeypatch):
    monkeypatch.setenv("NYUTAI_DATA_DIR", str(tmp_path))
    from nyutai import db
    c = db.connect()
    db.init(c)
    with c:
        c.execute("INSERT INTO courses(course_id,name,prefix,weekday,weeks,start_time,end_time) "
                  "VALUES (1,'小学生',1,4,'1,3','17:00','18:00')")
        c.execute("INSERT INTO students(student_id,name,course_id) VALUES (1001,'たろう',1)")
        c.execute("INSERT INTO students(student_id,name,course_id,left_on) VALUES (1009,'やめた',1,'2026-12-01')")
        c.execute("INSERT INTO contacts(student_id,label,address) VALUES (1001,'母','a@example.com')")
        c.execute("INSERT INTO contacts(student_id,label,address) VALUES (1001,'父','b@example.com')")
    yield c
    c.close()
