-- 入退室通知システム テーブル定義（SQLite） v0.2 2026-11-18
-- v0.2：振替の日の表（class_days）を追加。通知の送り直しは3回まで（settings の max_tries）
-- 日時は日本時間の文字列 'YYYY-MM-DD HH:MM:SS'、日付は 'YYYY-MM-DD'
PRAGMA foreign_keys = ON;

-- コース（時間帯）
CREATE TABLE IF NOT EXISTS courses (
  course_id   INTEGER PRIMARY KEY AUTOINCREMENT,
  name        TEXT    NOT NULL,                       -- 小学生 など
  prefix      INTEGER NOT NULL UNIQUE CHECK (prefix BETWEEN 1 AND 9),  -- 生徒番号の頭の数字
  weekday     INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),        -- 0=月 … 4=金 … 6=日
  weeks       TEXT    NOT NULL DEFAULT '',            -- 第何週か '1,3'。空なら毎週
  start_time  TEXT    NOT NULL,                       -- '17:00'
  end_time    TEXT    NOT NULL,                       -- '18:30'
  active      INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);

-- 生徒
CREATE TABLE IF NOT EXISTS students (
  student_id  INTEGER PRIMARY KEY,                    -- 頭の数字＋3けた（1001）。QRの中身
  name        TEXT    NOT NULL CHECK (length(name) BETWEEN 1 AND 20),
  course_id   INTEGER NOT NULL REFERENCES courses(course_id),
  status      TEXT    NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused')),
  left_on     TEXT,                                   -- 退会日。この日より後は使えない
  memo        TEXT    NOT NULL DEFAULT '' CHECK (length(memo) <= 200),
  created_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
  updated_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 送り先（1人の生徒に4件まで。件数はアプリで確かめる）
CREATE TABLE IF NOT EXISTS contacts (
  contact_id  INTEGER PRIMARY KEY AUTOINCREMENT,
  student_id  INTEGER NOT NULL REFERENCES students(student_id),
  label       TEXT    NOT NULL DEFAULT '' CHECK (length(label) <= 10),
  address     TEXT    NOT NULL CHECK (address LIKE '%_@_%'),
  deleted_at  TEXT                                    -- 消したときの日時（通知の記録とつながるので行は残す）
);
CREATE INDEX IF NOT EXISTS idx_contacts_student ON contacts(student_id);

-- 入退室の記録（消さない・書きかえない。印をつけるだけ）
CREATE TABLE IF NOT EXISTS attendances (
  attendance_id INTEGER PRIMARY KEY AUTOINCREMENT,
  student_id    INTEGER NOT NULL REFERENCES students(student_id),
  kind          TEXT    NOT NULL CHECK (kind IN ('in', 'out')),
  recorded_at   TEXT    NOT NULL,
  method        TEXT    NOT NULL DEFAULT 'qr' CHECK (method IN ('qr', 'manual')),
  canceled_at   TEXT,
  no_exit       INTEGER NOT NULL DEFAULT 0 CHECK (no_exit IN (0, 1)),
  no_entry      INTEGER NOT NULL DEFAULT 0 CHECK (no_entry IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_att_day ON attendances(recorded_at);
CREATE INDEX IF NOT EXISTS idx_att_student_day ON attendances(student_id, recorded_at);

-- 授業の日の例外（振替）。ふだんは courses の曜日＋第何週。
--   kind='extra' … この日も授業がある（振替の日）
--   kind='off'   … この日は授業がない（お休み・振替で動かした元の日）
CREATE TABLE IF NOT EXISTS class_days (
  course_id   INTEGER NOT NULL REFERENCES courses(course_id),
  day         TEXT    NOT NULL,                       -- '2027-01-09'
  kind        TEXT    NOT NULL CHECK (kind IN ('extra', 'off')),
  start_time  TEXT,                                   -- extra のときだけ。空ならコースの時刻
  end_time    TEXT,
  memo        TEXT    NOT NULL DEFAULT '',
  created_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
  PRIMARY KEY (course_id, day)
);

-- 欠席（休みの連絡があった日）
CREATE TABLE IF NOT EXISTS absences (
  student_id  INTEGER NOT NULL REFERENCES students(student_id),
  day         TEXT    NOT NULL,
  created_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
  PRIMARY KEY (student_id, day)
);

-- 通知の記録（1件の入退室 × 送り先の数）
CREATE TABLE IF NOT EXISTS notifications (
  notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
  attendance_id   INTEGER NOT NULL REFERENCES attendances(attendance_id),
  contact_id      INTEGER NOT NULL REFERENCES contacts(contact_id),
  status          TEXT    NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending', 'sent', 'failed', 'skipped')),
  error           TEXT,
  tries           INTEGER NOT NULL DEFAULT 0,
  sent_at         TEXT,
  UNIQUE (attendance_id, contact_id)
);
CREATE INDEX IF NOT EXISTS idx_notif_status ON notifications(status);

-- 設定（1行＝1項目）
CREATE TABLE IF NOT EXISTS settings (
  key    TEXT PRIMARY KEY,
  value  TEXT NOT NULL
);
-- key の一覧: classroom_name, template_in(_subject), template_out(_subject),
--             smtp_host, smtp_port, smtp_security, smtp_user, smtp_app_password, mail_mode,
--             max_tries, duplicate_seconds, pin_hash, pin_salt, last_backup_at, schema_version
