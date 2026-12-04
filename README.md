# 入退室通知 アプリ（Flet＋SQLite）

第1段階：受付（A1〜A3）→ SQLite に記録 → 保護者へメール。管理画面（B1〜B8）もすべて本物。

## 動かし方（Mac、このフォルダで）

```bash
uv sync
uv run python tools/seed.py          # 見本の生徒（1001〜1003, 2001）を DB に入れる
uv run flet run main.py              # Mac の窓で開く
uv run flet run --web --port 8550 main.py   # ブラウザで開く（http://localhost:8550）
uv run pytest                        # 自動テスト
```

- カード番号の欄に `1001` と打って Enter → 入室。1分たってからもう一度 → 退室。`9999` → 使えないカード。
- 右上の歯車 → 暗証番号（はじめは `0000`）→ 管理メニュー。
- 隠しコマンド：暗証番号の画面で「000」まで入れて［けす］を3回 → 0000 に戻る。

## データの場所

- Mac：`.flet/storage/data/`（`nyutaishitsu.sqlite3`、`backup/`、`outbox/`）
- Android：Flet が用意するアプリ専用の場所（`FLET_APP_STORAGE_DATA`）
- 試験用に場所を変えるとき：`NYUTAI_DATA_DIR=/どこか uv run ...`

## メール

- はじめは試験モード（`mail_mode=outbox`）：本当には送らず、`.flet/storage/data/outbox/*.eml` に書く。
- 本当に送るとき（自分のターミナルで。パスワードは画面に出ない入力で聞かれる）：

```bash
uv run python tools/set_mail.py
```

- 試験モードに戻す：`uv run python tools/set_mail.py --outbox`
- 送り直しは3回まで。取り消しのメールは送らない。

## ファイル

| ファイル | 中身 |
|---|---|
| `main.py` | 画面（A1〜A3、B1〜B8） |
| `nyutai/db.py` | DB を開く・設定の読み書き |
| `nyutai/reception.py` | 打刻・二重読み取り防止・振替の日・1日の締め |
| `nyutai/mailer.py` | メールの文面・送信・送り直し |
| `nyutai/backup.py` | バックアップ（7日分） |
| `nyutai/pin.py` | 暗証番号 |
| `db/schema.sql` | テーブル定義 v0.2（前の版は `db/schema_v0.1.sql`） |
| `tools/seed.py` | 見本データ |
| `tools/set_mail.py` | 送り元の設定とテストメール |
| `tests/` | 自動テスト |
| `モック_1113.py` | 11/13 に見せた画面モック（参考に残す） |
| `assets/onepoint.png` | 受付のワンポイント画像（置くと出る） |
