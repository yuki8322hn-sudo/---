"""画面のテスト（Playwright）の土台。

- テストごとに、空のデータの場所を作って見本データ（tools/seed.py）を入れ、アプリをブラウザ版で起動する。
  いつも使っているデータ（.flet/storage/data/）にはさわらない。
- ブラウザは Mac に入っている Google Chrome を使う（別にダウンロードしない）。
- 使い方は tests_e2e/README.md
"""
import os
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

expect.set_options(timeout=10_000)  # Flutter の画面は描くのに少し時間がかかる


# ---------- ブラウザの設定（pytest-playwright の設定を上書き） ----------
@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args):
    # 受付はカメラを使う。カメラのない環境だと画面の読み上げ情報がこわれるので、Chrome の「にせのカメラ」を入れておく（12/04）
    return {**browser_type_launch_args, "channel": "chrome",
            "args": ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"]}


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    # 10インチのタブレット（横向き）と同じ大きさ
    return {**browser_context_args, "viewport": {"width": 1280, "height": 800}, "locale": "ja-JP",
            "permissions": ["camera"]}


# ---------- アプリの起動 ----------
def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server(tmp_path):
    """見本データ入りのアプリを1つ起動して、(URL, データの場所) を返す。テストが終わったら止める。"""
    data = tmp_path / "data"
    data.mkdir()
    port = free_port()
    env = {**os.environ, "NYUTAI_DATA_DIR": str(data), "NYUTAI_ADMIN_TIMEOUT": os.getenv("NYUTAI_ADMIN_TIMEOUT", "300"), "FLET_FORCE_WEB_SERVER": "true",
           "FLET_SERVER_PORT": str(port), "FLET_SERVER_IP": "127.0.0.1"}
    subprocess.run([sys.executable, "tools/seed.py"], cwd=APP_DIR, env=env, check=True, capture_output=True)
    # テストを動かす日・時刻で結果が変わらないように、ふだんは「今日は授業の日ではない」にしておく（12/04）
    # （授業の日の夜に動かすと、カードを読んだだけで「入室なしの退室」になってしまうため）
    # 時刻が大事なシナリオは test_c_scenario.py の class_today() で、授業の時刻をいまに合わせる
    con = sqlite3.connect(data / "nyutaishitsu.sqlite3")
    with con:
        con.execute("UPDATE courses SET weekday = ?", ((datetime.now().weekday() + 3) % 7,))
    con.close()
    log = open(tmp_path / "app.log", "w")
    proc = subprocess.Popen([sys.executable, "main.py"], cwd=APP_DIR, env=env, stdout=log, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            urllib.request.urlopen(url, timeout=1)
            break
        except OSError:
            if proc.poll() is not None:
                raise RuntimeError("アプリが起動しませんでした：" + (tmp_path / "app.log").read_text())
            time.sleep(0.5)
    else:
        proc.kill()
        raise RuntimeError("アプリが30秒たっても起動しませんでした")
    yield url, data
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.close()


@pytest.fixture
def app(server, page: Page):
    """受付の画面を開いた状態の App を返す。"""
    url, data = server
    a = App(page, data)
    a.open(url)
    return a


# ---------- 画面を動かす道具 ----------
CARD = "カード番号（QR読み取り機を使うときはここ。例 1001）"


class App:
    def __init__(self, page: Page, data: Path):
        self.page = page
        self.data = data

    # 開く
    def open(self, url):
        self.page.goto(url)
        # Flutter は、読み上げ用のしくみ（semantics）を入れると画面の文字やボタンを HTML に出す。
        # Playwright はそれを使って文字を探したりボタンを押したりする。
        ph = self.page.locator("flt-semantics-placeholder")
        ph.wait_for(state="attached", timeout=30_000)
        ph.evaluate("e => e.click()")
        self.see("QRカードを かざしてね")

    # 見る
    def see(self, text, exact=False):
        """その文字が画面に出ていることを確かめる。"""
        expect(self.page.get_by_text(text, exact=exact).first).to_be_visible()

    def not_see(self, text):
        expect(self.page.get_by_text(text)).to_have_count(0)

    def text(self) -> str:
        """いまの画面の文字を全部返す（うまくいかないときに print して見る用）。"""
        return self.page.locator("flt-semantics-host").inner_text()

    # さわる
    def press(self, name, exact=True):
        """ボタンを押す（ボタンの文字で探す）。"""
        # Flet 1.0 のブラウザ版では、ボタンの「読み上げ用の箱」を click() しても押せないことがある
        # → 画面のその位置を本物のマウスで押す（12/04）
        b = self.page.get_by_role("button", name=name, exact=exact).first
        expect(b).to_be_visible()
        b.scroll_into_view_if_needed()
        self.page.wait_for_timeout(400)  # 画面が切りかわった直後の押しは取りこぼすことがある
        box = b.bounding_box()
        self.page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    def fill(self, label, value):
        """入力欄（欄の名前で探す）に文字を入れる。"""
        box = self.page.get_by_label(label, exact=True)
        # 画面が切りかわった直後は、入れた文字が消えることがある（12/11 の通しで2回あった）
        # → 入ったかを確かめて、入っていなければ3回までやり直す
        for _ in range(3):
            box.click()
            box.fill(value)
            self.page.wait_for_timeout(200)
            if box.input_value() == value:
                return
            self.page.wait_for_timeout(500)
        expect(box).to_have_value(value)

    def scan(self, no):
        """受付でカードを読む（QR 読み取り機は「番号＋Enter」を打つので同じことをする）。"""
        box = self.page.get_by_label(CARD)
        expect(box).to_be_visible()
        box.fill(str(no))
        box.press("Enter")

    def back_to_reception(self):
        """A2・A3 は3秒で受付にもどる。それを待つ。"""
        self.see("QRカードを かざしてね")

    def pin(self, code="0000"):
        """受付の歯車 → 暗証番号を入れる。"""
        # 歯車のボタンは、いまの Flet だと「button」の役がつかず、名前（管理）だけが別につく → 名前で探す（12/04）
        self.page.get_by_label("管理", exact=True).first.click()
        self.see("暗証番号を いれて")
        self.page.wait_for_timeout(800)  # 画面が切りかわった直後の押しは取りこぼすことがある（12/04）
        for d in code:
            self.press(d)
            self.page.wait_for_timeout(150)
        self.press("OK")  # 12/05 から、番号を入れたら［OK］で答え合わせ（4〜6けたの番号に対応）

    def admin(self, menu=None):
        """暗証番号 0000 で管理メニューへ。menu を渡したら、そのボタンも押す。"""
        self.pin("0000")
        self.see("管理メニュー")
        if menu:
            self.press(menu)

    # データを用意する・確かめる（アプリと同じ DB ファイルを直接開く）
    def db(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.data / "nyutaishitsu.sqlite3")
        con.row_factory = sqlite3.Row
        return con

    def record(self, sid, kind, at: datetime, method="qr"):
        """前の時刻の打刻を入れておく（例：2分前に入室 → 次に読むと退室になる）。"""
        from nyutai import reception
        con = self.db()
        try:
            return reception.record(con, sid, kind, at, method=method)
        finally:
            con.close()

    def attendances(self, sid=None):
        con = self.db()
        try:
            sql = "SELECT * FROM attendances" + (" WHERE student_id = ?" if sid else "") + " ORDER BY attendance_id"
            return [dict(r) for r in con.execute(sql, (sid,) if sid else ())]
        finally:
            con.close()

    def outbox(self):
        """試験モードで書かれたメール（.eml）の一覧。"""
        d = self.data / "outbox"
        return sorted(d.glob("*.eml")) if d.exists() else []
