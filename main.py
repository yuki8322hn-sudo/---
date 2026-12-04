"""入退室通知 アプリ（第1段階：受付＋記録＋メール）

11/13 の打ち合わせで決めた「まず受付（A1〜A3）で読み取って、保護者にメールが届くところまで」を本物にした版。
- 受付 A1〜A3：SQLite に記録（nyutai/reception.py）→ 入室・退室の自動判定 → 1分以内の2回目は記録しない
  → 通知メールを画面とは別に送る（nyutai/mailer.py。最初は outbox＝ファイルに書くだけ）。
- アプリを開いたとき：1日の締め（退室なし）とバックアップ（7日分）。
- 暗証番号 B1：本物（はじめは 0000。4〜6けた＋［OK］。忘れたら設定 B8 の もどし番号8けた＋［OK］で 0000 に戻る）。
- B2 のお知らせ、B3 今日の状況（today.py）、B4・B5 生徒と送り先（students.py）、B8 設定（settings.py）は本物。
  B6 QRカード（cards.py）も本物。B7 履歴はまだモック。
- 生徒・送り先は B5 で登録する（見本データは tools/seed.py でも入れられる）。
- カードは カメラで QR を読む（2026-12-03、flet-camera＋nyutai/qr.py。iPad・Android・ブラウザ版だけ）。
  QR 読み取り機（USB）を使うときのために「番号＋Enter」も残している。
"""

import asyncio
import os
import threading
import time
from datetime import datetime
from pathlib import Path

import flet as ft
import flet_camera as fc

from nyutai import backup, cards, db, history, mailer, pin, qr, reception, settings, students, today

CON = db.connect()
db.init(CON)
ASSETS = Path(__file__).resolve().parent / "assets"
SEND_LOCK = threading.Lock()


def send_in_background():
    """メールは画面とは別に送る（送信を待たずに次の子がかざせるように）。"""
    def work():
        if not SEND_LOCK.acquire(blocking=False):
            return  # もう送っている途中
        try:
            con = db.connect()
            try:
                mailer.send_pending(con)
            finally:
                con.close()
        except Exception as e:  # 送れなくても受付は止めない
            print("メール送信でエラー:", e)
        finally:
            SEND_LOCK.release()
    threading.Thread(target=work, daemon=True).start()
YOUBI = "月火水木金土日"
ADMIN_TIMEOUT = int(os.getenv("NYUTAI_ADMIN_TIMEOUT", 5 * 60))  # 管理画面を5分さわらなかったら受付にもどる（テストでは短くする）

BLUE = "#1E6FD9"
ORANGE = "#F08C00"
GREY = "#6B7280"
PINK = "#E64980"

SCAN_EVERY = 0.4   # カメラの絵を何秒ごとに読むか
SAME_CARD_WAIT = 8  # 受付にもどってすぐ、同じカードをまた読んでしまわないように待つ秒数
# iPad でカードが読めないときの調べ用（2026-12-04）：3秒に1枚、カメラの絵と読んだ結果を data/debug に残す
DEBUG_CAMERA = False  # 調べ終わり（12/04 カードも読めた）。教室の様子が写るので、ふだんはオフ
_debug = {"at": 0.0, "n": 0}


def save_debug_frame(e, no):
    _debug["n"] += 1
    if time.time() - _debug["at"] < 3:
        return
    _debug["at"] = time.time()
    d = db.data_dir() / "debug"
    d.mkdir(exist_ok=True)
    k = _debug["n"]
    (d / f"frame_{k % 10}.jpg").write_bytes(e.bytes or b"")
    info = {x: getattr(e, x, None) for x in ("width", "height", "format", "encoded_format", "rotation")}
    with open(d / "log.txt", "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%H:%M:%S} n={k} bytes={len(e.bytes or b'')} head={bytes(e.bytes or b'')[:4].hex()} {info} -> {no!r}\n")


def today_text(now=None):
    now = now or datetime.now()
    return f"{now.month}月{now.day}日（{YOUBI[now.weekday()]}）"


def main(page: ft.Page):
    if not DEBUG_CAMERA:  # 調べ用に残したカメラの絵は消しておく
        import shutil
        shutil.rmtree(db.data_dir() / "debug", ignore_errors=True)
    page.title = "入退室通知"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.padding = 0
    page.bgcolor = "#F7F7FA"

    state = {"screen": "A1", "inside": set(), "last_touch": time.time(), "token": 0, "pin": "", "miss": 0,
             "locked_until": 0.0, "last_retry": time.time()}

    # ---------- 共通の部品 ----------
    def note(msg="モックなので まだ動きません"):
        page.show_dialog(ft.SnackBar(ft.Text(msg), duration=1500))

    def big_button(text, on_click, color=BLUE, width=260, height=72):
        return ft.Button(
            text, on_click=on_click, width=width, height=height,
            bgcolor=color, color=ft.Colors.WHITE,
            style=ft.ButtonStyle(text_style=ft.TextStyle(size=20, weight=ft.FontWeight.BOLD),
                                 shape=ft.RoundedRectangleBorder(radius=12)),
        )

    def header(title, back_to=None, back_label="もどる"):
        if back_to is None:
            left = ft.Container(width=1)
        else:
            left = ft.TextButton(f"← {back_label}",
                                 on_click=back_to if callable(back_to) else (lambda e: go(back_to)))
        return ft.Container(
            ft.Row([left, ft.Text(title, size=22, weight=ft.FontWeight.BOLD), ft.Text(f"SCR-{state['screen']}", color=GREY)],
                   alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            padding=ft.Padding(16, 10, 16, 10), bgcolor=ft.Colors.WHITE,
        )

    def section(title, controls, color=None):
        return ft.Container(
            ft.Column([ft.Text(title, size=18, weight=ft.FontWeight.BOLD, color=color)] + controls, spacing=6),
            padding=14, bgcolor=ft.Colors.WHITE, border_radius=12,
        )

    def row_line(cells, bg=None, on_click=None):
        return ft.Container(
            ft.Row([ft.Text(c, size=15, expand=True) if isinstance(c, str) else c for c in cells]),
            padding=ft.Padding(10, 8, 10, 8), bgcolor=bg or "#F3F4F6", border_radius=8, on_click=on_click,
        )

    def body(*controls, scroll=True):
        return ft.Container(
            ft.Column(list(controls), spacing=12, scroll=ft.ScrollMode.AUTO if scroll else None,
                      horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
            padding=16, expand=True,
        )

    # ---------- 画面の切りかえ ----------
    def go(name, **kw):
        # カメラに頼みごと（写真をとる・準備する）をしている最中に受付の画面を消すと、
        # 返事が「もう無いカメラ」に届いて Flet の受け取りが止まり、どのボタンも効かなくなる（12/04 画面テストで見つけた）
        # → 返事が来るまで画面の切りかえを待つ。返事が来たら cam() が切りかえる。
        if state.get("cam_busy"):
            state["token"] += 1  # カメラの読み取りを止める
            state["after_cam"] = (name, kw)
            return
        state["after_cam"] = None
        if name == "A1":
            close_dialogs()
        state["screen"] = name
        state["last_touch"] = time.time()
        state["token"] += 1
        page.controls.clear()
        page.controls.append(SCREENS[name](**kw))
        page.update()

    def close_dialogs():
        """開いている確認の窓をすべて閉じる。受付に戻るときに呼ぶ（12/05 コードレビュー）。
        閉じないと、5分で受付に戻ったあとも「退室にしますか？」などの窓が受付の上に残り、
        生徒が暗証番号なしで押せてしまう。"""
        while page.pop_dialog() is not None:
            pass
        state["dialog"] = False

    def touch(e=None):
        state["last_touch"] = time.time()

    async def back_after(sec, token, to="A1"):
        await asyncio.sleep(sec)
        if state["token"] == token:
            go(to)

    async def idle_watch():
        while True:
            await asyncio.sleep(10)
            if time.time() - state["last_retry"] > 60:  # 失敗した通知を1分ごとに送り直す（3回まで）
                state["last_retry"] = time.time()
                send_in_background()
            if state["screen"].startswith("B") and time.time() - state["last_touch"] > ADMIN_TIMEOUT:
                go("A1")
            elif state["screen"] == "B3" and time.time() - state.get("b3_at", 0) > 60:
                state["b3_at"] = time.time()  # 今日の状況は1分ごとに作り直す（さわった時刻は変えない）
                page.controls.clear()
                page.controls.append(SCREENS["B3"]())
                page.update()
            elif state["screen"] == "A1" and state.get("clock") is not None:
                state["clock"].value = datetime.now().strftime("%H:%M")
                page.update()

    # ---------- 生徒が使う画面 ----------
    def camera_ok():
        # カメラ（flet-camera）が使えるのは iPad・Android・ブラウザ版だけ。Mac のアプリでは「番号＋Enter」だけ
        return page.web or page.platform in (ft.PagePlatform.IOS, ft.PagePlatform.ANDROID)

    def scr_a1():
        token = state["token"]

        def handle(no):
            r = reception.scan(CON, no)
            if r.status == "unknown":
                go("A3")
            elif r.status == "error":
                go("A3", msg="うまく きろく できませんでした")
            else:
                if not r.duplicate:
                    send_in_background()
                go("A2", result=r)

        async def on_submit(e):
            no = card.value.strip()
            card.value = ""
            handle(no)

        # ---- カメラで QR を読む（F-01）----
        cam_msg = ft.Text("", size=16, color=GREY)
        busy = {"now": False, "at": 0.0}

        async def on_frame(e):
            # iPad・Android：カメラから流れてくる絵を SCAN_EVERY 秒ごとに読む（シャッター音が出ない）
            if busy["now"] or time.time() - busy["at"] < SCAN_EVERY or state["token"] != token:
                return
            busy["now"], busy["at"] = True, time.time()
            try:
                no = await asyncio.to_thread(qr.decode, e.bytes)
                if DEBUG_CAMERA:
                    await asyncio.to_thread(save_debug_frame, e, no)
                if no and state["token"] == token:
                    read_qr_text(no)
            finally:
                busy["now"] = False

        def read_qr_text(no):
            """読めた番号を受付の処理へ。受付にもどってすぐ同じカードをまた読まないようにする。"""
            last_no, last_at = state.get("last_qr", ("", 0.0))
            if no == last_no and time.time() - last_at < SAME_CARD_WAIT:
                return
            state["last_qr"] = (no, time.time())
            handle(no)

        camera = fc.Camera(width=400, height=300, on_stream_image=on_frame) if camera_ok() else None

        async def cam(awaitable):
            """カメラへの頼みごと。最中は画面の切りかえを待たせる（go の説明）。
            受付の画面がもう切りかわっていたら、頼まない（消えたカメラに頼むと同じく止まる）。"""
            if state["token"] != token:
                awaitable.close()
                raise RuntimeError("受付の画面はもう閉じた")
            state["cam_busy"] = state.get("cam_busy", 0) + 1
            try:
                return await awaitable
            finally:
                state["cam_busy"] -= 1
                if not state["cam_busy"] and state.get("after_cam"):
                    name, kw = state["after_cam"]
                    go(name, **kw)

        async def camera_loop():
            await asyncio.sleep(0.3)  # 画面に出てから動かす
            if state["token"] != token:
                return
            cam_msg.value = "カメラを じゅんびしています…"
            page.update()
            try:
                cams = await cam(camera.get_available_cameras())
                if not cams:
                    raise RuntimeError("カメラがありません")
                # 受付のタブレットは子どもの方を向いている → 前のカメラを先に使う
                front = [c for c in cams if c.lens_direction == fc.CameraLensDirection.FRONT]
                await cam(camera.initialize((front or cams)[0], fc.ResolutionPreset.MEDIUM, enable_audio=False))
                streaming = await cam(camera.supports_image_streaming())
                if streaming:
                    await cam(camera.start_image_stream())
            except Exception as ex:
                print("カメラのエラー:", ex)
                if state["token"] == token:
                    cam_msg.value = "カメラが つかえません（せんせいに こえを かけてね）"
                    page.update()
                return
            if state["token"] != token:
                return
            cam_msg.value = ""
            page.update()
            if streaming:
                return  # あとは on_frame が読む
            # ブラウザ版：絵を流せないので、SCAN_EVERY 秒ごとに1枚とって読む
            while state["token"] == token:
                try:
                    data = await cam(camera.take_picture())
                    no = await asyncio.to_thread(qr.decode, data)
                    if no and state["token"] == token:
                        read_qr_text(no)
                except Exception as ex:
                    if state["token"] != token:
                        break
                    print("カメラで とれませんでした:", ex)
                    await asyncio.sleep(1)
                await asyncio.sleep(SCAN_EVERY)

        clock = ft.Text(datetime.now().strftime("%H:%M"), size=28, weight=ft.FontWeight.BOLD)
        state["clock"] = clock
        card = ft.TextField(label="カード番号（QR読み取り機を使うときはここ。例 1001）", width=420,
                            autofocus=not camera_ok() or page.web,  # iPad で画面のキーボードが映像をかくさないように
                            on_submit=on_submit, text_align=ft.TextAlign.CENTER)
        top = ft.Row([
            ft.Column([ft.Text(db.get_setting(CON, "classroom_name"), size=18, weight=ft.FontWeight.BOLD), ft.Text(today_text(), size=16)], spacing=2),
            ft.Row([clock,
                    ft.IconButton(ft.Icons.SETTINGS, icon_size=22, icon_color=GREY, tooltip="管理", on_click=lambda e: go("B1"))]),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        # カメラが使えるときはカメラの映像（基本設計 A1 ③）。使えないときはワンポイント画像（11/13）か QR の絵
        if camera is not None:
            picture = ft.Column([
                ft.Container(camera, border=ft.Border.all(4, BLUE), border_radius=16,
                             clip_behavior=ft.ClipBehavior.ANTI_ALIAS),
                cam_msg,
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=6)
            page.run_task(camera_loop)
        elif (ASSETS / "onepoint.png").exists():
            picture = ft.Image(src="onepoint.png", height=180, fit=ft.BoxFit.CONTAIN)
        else:
            picture = ft.Container(ft.Icon(ft.Icons.QR_CODE_SCANNER, size=120, color=BLUE), padding=20,
                                   border=ft.Border.all(3, BLUE), border_radius=20)
        center = ft.Column([
            picture,
            ft.Text("QRカードを かざしてね", size=40, weight=ft.FontWeight.BOLD),
            card,
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=20)
        foot = ft.Text(f"いま きょうしつに いる人：{reception.count_inside(CON)}人", size=18, color=GREY)
        return ft.Container(
            ft.Column([top, ft.Container(center, expand=True, alignment=ft.Alignment.CENTER), foot],
                      horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            padding=24, expand=True,
        )

    def scr_a2(result):
        # とりけしボタンは外した（11/13）。まちがえたら先生が B3 で直す
        kind = "入室" if result.status == "in" else "退室"
        color = BLUE if kind == "入室" else ORANGE
        page.run_task(back_after, 3, state["token"])
        now = datetime.strptime(result.recorded_at, "%Y-%m-%d %H:%M:%S")
        return ft.Container(
            ft.Column([
                ft.Text(f"{result.name}さん", size=56, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                ft.Text(f"{kind}しました", size=44, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                ft.Text(f"{today_text(now)} {now:%H:%M}", size=28, color=ft.Colors.WHITE),
                ft.Text("こんにちは！" if kind == "入室" else "気をつけて帰ってね", size=26, color=ft.Colors.WHITE),
                ft.Text("（さっき よみとったよ）" if result.duplicate else "", size=18, color="#E8F0FF"),
                ft.Text("3びょうで もどります", size=14, color="#E8F0FF"),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, alignment=ft.MainAxisAlignment.CENTER, spacing=14),
            bgcolor=color, expand=True, alignment=ft.Alignment.CENTER,
        )

    def scr_a3(msg="このカードは つかえません"):
        page.run_task(back_after, 3, state["token"])
        return ft.Container(
            ft.Column([
                ft.Icon(ft.Icons.INFO_OUTLINE, size=80, color=ft.Colors.WHITE),
                ft.Text(msg, size=40, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                ft.Text("せんせいに こえを かけてね", size=28, color=ft.Colors.WHITE),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, alignment=ft.MainAxisAlignment.CENTER, spacing=14),
            bgcolor=GREY, expand=True, alignment=ft.Alignment.CENTER,
        )

    # ---------- ぶんたたさんが使う画面 ----------
    def scr_b1():
        """暗証番号（4〜6けた）を入れて［OK］。忘れたときは もどし番号（8けた）を入れて［OK］（nyutai/pin.py）。
        12/05 コードレビューで直した：前は4けた目で答え合わせをしていて5〜6けたの番号では入れなかった。
        隠しコマンド（000 →［けす］3回）は、生徒が知ると入れてしまうのでやめた。"""
        state["pin"] = ""
        dots = ft.Text("", size=36)
        msg = ft.Text("", color=ft.Colors.RED_700, size=16)

        def refresh():
            n = len(state["pin"])
            dots.value = "●" * n + "○" * max(0, 4 - n)
            page.update()

        def locked():
            if time.time() < state["locked_until"]:
                msg.value = "1分たってから、もう一度入れてください"
                refresh()
                return True
            return False

        def press(d):
            def h(e):
                touch()
                if locked():
                    return
                if len(state["pin"]) < pin.RECOVERY_LENGTH:
                    state["pin"] += d
                refresh()
            return h

        def miss():
            state["miss"] += 1
            msg.value = "ばんごうが ちがいます"
            if state["miss"] >= 5:
                state["miss"] = 0
                state["locked_until"] = time.time() + 60
                msg.value = "5回まちがえたので、1分まってね"

        def ok(e):
            touch()
            if locked():
                return
            code, state["pin"] = state["pin"], ""
            if len(code) in pin.PIN_LENGTHS and pin.check(CON, code):
                state["miss"] = 0
                go("B2")
                return
            if len(code) == pin.RECOVERY_LENGTH and pin.try_recover(CON, code):
                state["miss"] = 0
                msg.value = "暗証番号を 0000 に もどしました。入ったら すぐ変えてください"
            else:
                miss()
            refresh()

        def erase(e):
            touch()
            state["pin"] = state["pin"][:-1]
            refresh()

        def key(label, on_click, color=None, text_color=None):
            return ft.Button(label, on_click=on_click, width=120, height=72, bgcolor=color, color=text_color,
                             style=ft.ButtonStyle(text_style=ft.TextStyle(size=26 if len(label) == 1 else 18)))

        rows = [[str(n) for n in r] for r in ((1, 2, 3), (4, 5, 6), (7, 8, 9))]
        pad = [ft.Row([key(d, press(d)) for d in r], alignment=ft.MainAxisAlignment.CENTER) for r in rows]
        pad.append(ft.Row([key("けす", erase), key("0", press("0")), key("OK", ok, BLUE, ft.Colors.WHITE)],
                          alignment=ft.MainAxisAlignment.CENTER))
        dots.value = "○" * 4
        return ft.Column([
            header("暗証番号", "A1"),
            ft.Container(ft.Column([ft.Text("暗証番号を いれて［OK］を おしてください", size=18), dots, msg] + pad,
                                   horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=10),
                         expand=True, alignment=ft.Alignment.CENTER),
        ], expand=True)

    def notices():
        failed = CON.execute("SELECT COUNT(*) FROM notifications WHERE status = 'failed'").fetchone()[0]
        waiting = CON.execute("SELECT COUNT(*) FROM notifications WHERE status = 'pending'").fetchone()[0]
        no_exit = CON.execute("SELECT COUNT(*) FROM attendances WHERE no_exit = 1 AND canceled_at IS NULL").fetchone()[0]
        mode = db.get_setting(CON, "mail_mode")
        first = [ft.Text("暗証番号が はじめの 0000 のままです。設定の ④ で変えてください", color=ft.Colors.RED_700,
                         weight=ft.FontWeight.BOLD)] if pin.is_initial(CON) else []
        return first + [
            ft.Text(f"送れなかった通知：{failed}件　送る前の通知：{waiting}件",
                    color=ft.Colors.RED_700 if failed else None),
            ft.Text(f"退室なし：{no_exit}件"),
            ft.Text(f"最後のバックアップ：{db.get_setting(CON, 'last_backup_at') or 'まだ'}", color=GREY),
            ft.Text("メールは試験モード（送らずにファイルへ書く）" if mode == "outbox" else "メールは本当に送る設定", color=GREY),
        ]

    def scr_b2():
        return ft.Column([
            header("管理メニュー", "A1", "受付にもどる"),
            body(
                ft.Row([big_button("今日の状況", lambda e: go("B3")), big_button("生徒", lambda e: go("B4"))],
                       alignment=ft.MainAxisAlignment.CENTER, spacing=20),
                ft.Row([big_button("履歴", lambda e: go("B7")), big_button("設定", lambda e: go("B8"))],
                       alignment=ft.MainAxisAlignment.CENTER, spacing=20),
                section("お知らせ", notices()),
            ),
        ], expand=True)

    # ---------- B3 今日の状況（本物。nyutai/today.py） ----------
    def confirm(title, text, ok_label, on_ok, ok_color=BLUE):
        """確認を出す。続けて押されても、確認は1つだけ・処理は1回だけ。"""
        if state.get("dialog"):
            return
        done = {"v": False}

        def close(e=None):
            state["dialog"] = False
            page.pop_dialog()

        def ok(e):
            if done["v"]:
                return
            done["v"] = True
            close()
            on_ok()

        touch()  # 窓を開いたのも「さわった」に数える
        state["dialog"] = True
        page.show_dialog(ft.AlertDialog(
            modal=True, title=ft.Text(title), content=ft.Text(text, size=16),
            actions=[ft.TextButton("やめる", on_click=close),
                     ft.Button(ok_label, on_click=ok, bgcolor=ok_color, color=ft.Colors.WHITE)],
        ))

    def b3_do(action, done_msg, mail=False):
        """B3 のボタンの処理をして、画面を作り直す。"""
        touch()
        try:
            action()
        except Exception as e:
            note(f"うまくいきませんでした：{e}")
            return
        if mail:
            send_in_background()
        go("B3")
        note(done_msg)

    def notice_chip(r):
        n = r.notice
        color = {"済": "#2F9E44", "待ち": "#E8A200", "失敗": ft.Colors.RED_700}.get(n.label, GREY)
        chip = ft.Container(ft.Text(f"通知：{n.label}", size=14, color=ft.Colors.WHITE if n.label != "送り先なし" else GREY,
                                    weight=ft.FontWeight.BOLD),
                            padding=ft.Padding(8, 4, 8, 4), border_radius=12,
                            bgcolor=color if n.label != "送り先なし" else "#E5E7EB")
        if n.label != "失敗":
            return chip
        why = "\n".join(dict.fromkeys(n.errors)) or "（理由は記録されていません）"

        def show(e):
            confirm("送れなかった通知",
                    f"{r.name}さん：{n.failed}件 送れませんでした（済 {n.sent}件）\n\n理由：{why}",
                    "送り直す",
                    lambda: b3_do(lambda: mailer.resend_attendance(CON, r.last_attendance_id),
                                  "送り直しました（結果は通知の色で）"))
        chip.on_click = show
        chip.tooltip = "押すと理由と［送り直す］"
        return chip

    def name_cell(r, extra=""):
        flags = []
        if r.yellow:
            flags.append("退室なし")
        if r.pink:
            flags.append("入室なし")
        if r.last_method == "manual":
            flags.append("手")
        tail = f"（{'・'.join(flags)}）" if flags else ""
        return ft.Column([ft.Text(f"{r.name}さん{tail}", size=16, weight=ft.FontWeight.BOLD),
                          ft.Text(f"{r.course}{extra}", size=13, color=GREY)], spacing=0, expand=True)

    def cancel_button(r, what):
        return ft.TextButton("取り消し", on_click=lambda e: confirm(
            "記録の取り消し", f"{r.name}さんの「{what}」の記録を取り消しますか？\n（記録は消さずに印をつけます。保護者へのメールは送りません）",
            "取り消す", lambda: b3_do(lambda: today.cancel(CON, r.last_attendance_id), "取り消しました"),
            ok_color=ft.Colors.RED_700))

    def scr_b3():
        t = today.status(CON)
        now = datetime.now()

        def course_time(r):
            return f"　{r.start}〜{r.end}" if r.start else "　今日は授業の日ではない"

        rows_in = []
        for r in t.inside:
            rows_in.append(row_line([
                name_cell(r, course_time(r)), ft.Text(f"入室 {r.in_at}", size=15, width=90), notice_chip(r),
                ft.Button("退室にする", on_click=lambda e, r=r: confirm(
                    "手で退室", f"{r.name}さんを 退室にしますか？\n保護者にも退室のメールを送ります。", "退室にする",
                    lambda: b3_do(lambda: today.manual(CON, r.student_id, "out"), f"{r.name}さんを退室にしました", mail=True),
                    ok_color=ORANGE)),
                cancel_button(r, "入室"),
            ], bg="#FFF3BF" if r.yellow else ("#FFDEEB" if r.pink else None)))
        rows_gone = []
        for r in t.gone:
            rows_gone.append(row_line([
                name_cell(r, course_time(r)), ft.Text(f"{r.in_at or '―'}〜{r.out_at}", size=15, width=120),
                notice_chip(r), cancel_button(r, "退室"),
            ], bg="#FFDEEB" if r.pink else None))
        rows_not = []
        for r in t.not_yet:
            rows_not.append(row_line([
                name_cell(r, course_time(r)),
                ft.Text("開始から10分すぎ" if r.red else "まだ時間前", size=14,
                        color=ft.Colors.RED_700 if r.red else GREY, width=120),
                ft.Button("入室にする", on_click=lambda e, r=r: confirm(
                    "手で入室", f"{r.name}さんを 入室にしますか？\n保護者にも入室のメールを送ります。", "入室にする",
                    lambda: b3_do(lambda: today.manual(CON, r.student_id, "in"), f"{r.name}さんを入室にしました", mail=True))),
                ft.TextButton("欠席", on_click=lambda e, r=r: b3_do(
                    lambda: today.set_absent(CON, r.student_id, True), f"{r.name}さんを欠席にしました")),
            ], bg="#FDE2E2" if r.red else None))
        rows_abs = [row_line([
            name_cell(r, course_time(r)),
            ft.TextButton("欠席を外す", on_click=lambda e, r=r: b3_do(
                lambda: today.set_absent(CON, r.student_id, False), f"{r.name}さんの欠席を外しました")),
        ], bg="#EEF2F6") for r in t.absent]

        def empty(text):
            return [ft.Text(text, color=GREY)]

        n_red = sum(r.red for r in t.not_yet)
        n_yellow = sum(r.yellow for r in t.inside)
        n_pink = sum(r.pink for r in t.inside + t.gone)
        summary = ft.Row([
            ft.Text(f"{today_text(now)} {now:%H:%M} 時点", size=15, color=GREY),
            ft.Text(f"在室 {len(t.inside)}人・帰った {len(t.gone)}人・まだ {len(t.not_yet)}人・欠席 {len(t.absent)}人", size=15),
            ft.TextButton("最新にする", icon=ft.Icons.REFRESH, on_click=lambda e: go("B3")),
        ], wrap=True, spacing=16)
        checks = []
        if n_red:
            checks.append(row_line([f"赤：開始から10分すぎても来ていない子が {n_red}人"], bg="#FDE2E2"))
        if n_yellow:
            checks.append(row_line([f"黄：終了から10分すぎても退室がない子が {n_yellow}人（声をかけて かざしてもらう／帰っていたら［退室にする］）"], bg="#FFF3BF"))
        if n_pink:
            checks.append(row_line([f"ピンク：入室なしで退室した子が {n_pink}人（あとで確かめる）"], bg="#FFDEEB"))

        controls = [summary]
        if checks:
            controls.append(section("確かめる子", checks + [
                ft.Text("赤・黄の子が出ても、保護者へ自動ではメールしません", size=13, color=GREY)]))
        controls += [
            section(f"在室中（{len(t.inside)}人）", rows_in or empty("いまは いません。受付でカードを読むと ここに出ます"), BLUE),
            section(f"まだ来ていない（{len(t.not_yet)}人）", rows_not or empty("今日来る予定の子は、みんな来ています（または今日は授業の日ではありません）"),
                    ft.Colors.RED_700 if n_red else None),
            section(f"帰った（{len(t.gone)}人）", rows_gone or empty("まだ だれも帰っていません"), ORANGE),
        ]
        if rows_abs:
            controls.append(section(f"欠席（{len(t.absent)}人）", rows_abs, GREY))
        controls.append(ft.Text("通知の結果：済（緑）／待ち（黄）／失敗（赤）。失敗を押すと理由と［送り直す］", size=13, color=GREY))
        return ft.Column([header("今日の状況", "B2"), body(*controls)], expand=True)

    # ---------- B4 生徒一覧・B5 登録と編集（本物。nyutai/students.py） ----------
    def scr_b4():
        f = state.setdefault("b4", {"course": "all", "state": "active", "q": ""})
        cs = settings.courses(CON)
        course = ft.Dropdown(label="コース", value=f["course"], width=180,
                             options=[ft.DropdownOption(key="all", text="すべて")] +
                                     [ft.DropdownOption(key=str(c["course_id"]), text=c["name"]) for c in cs])
        st = ft.Dropdown(label="状態", value=f["state"], width=180,
                         options=[ft.DropdownOption(key=k, text=v) for k, v in students.STATES.items()] +
                                 [ft.DropdownOption(key="all", text="すべて")])
        q = ft.TextField(label="名前で探す", value=f["q"], width=220)
        listing = ft.Column(spacing=6)
        color = {"active": None, "paused": "#FFF3BF", "left": "#E5E7EB"}

        def refresh(e=None):
            touch()
            f.update(course=course.value, state=st.value, q=q.value or "")
            rows = students.search(CON, None if f["course"] == "all" else int(f["course"]),
                                   None if f["state"] == "all" else f["state"], f["q"])
            listing.controls = [row_line([str(r["student_id"]), r["name"], r["course"],
                                          f"送り先 {r['n_contacts']}人", students.STATES[r["state"]]],
                                         bg=color[r["state"]], on_click=lambda e, n=r["student_id"]: go("B5", no=n))
                                for r in rows] or [ft.Text("この条件の生徒はいません", color=GREY)]
            if e is not None:
                page.update()

        course.on_select = refresh
        st.on_select = refresh
        q.on_change = refresh
        refresh()
        return ft.Column([
            header("生徒一覧", "B2"),
            body(
                ft.Row([course, st, q, ft.Button("＋ 新しく登録", on_click=lambda e: go("B5"))], wrap=True),
                ft.Text("名前を押すと 登録・編集へ（黄＝休会、灰＝退会した）", color=GREY),
                row_line(["生徒番号", "名前", "コース", "送り先", "状態"], bg="#E5E7EB"),
                listing,
            ),
        ], expand=True)

    def scr_b5(no=None):
        s = students.get(CON, no) if no else None
        cs = settings.courses(CON)
        if not cs:
            return ft.Column([header("生徒の新規登録", "B4"),
                              body(ft.Text("先に 設定 ⑤ でコースを登録してください", color=ft.Colors.RED_700))], expand=True)
        dirty = {"v": False}

        def changed(e=None):
            dirty["v"] = True
            touch()

        name = ft.TextField(label="名前（必須・20文字まで。下の名前・呼び名でよい）", value=s["name"] if s else "",
                            width=420, on_change=changed)
        course = ft.Dropdown(label="コース（必須）", width=220, value=str(s["course_id"] if s else cs[0]["course_id"]),
                             disabled=s is not None, on_select=changed,
                             options=[ft.DropdownOption(key=str(c["course_id"]), text=f"{c['name']}（頭の数字 {c['prefix']}）")
                                      for c in cs])
        status = ft.Dropdown(label="状態", width=160, value=s["status"] if s else "active", on_select=changed,
                             options=[ft.DropdownOption(key="active", text="在籍中"),
                                      ft.DropdownOption(key="paused", text="休会")])
        left = ft.TextField(label="退会日（退会するときだけ。例 2027/3/31）", width=300,
                            value=(s["left_on"] or "").replace("-", "/") if s else "", on_change=changed)
        memo = ft.TextField(label="メモ（200文字まで・生徒には見えない）", multiline=True, width=520,
                            value=s["memo"] if s else "", on_change=changed)

        items = [{"id": c.contact_id, "label": c.label, "address": c.address} for c in students.contacts(CON, no)] if s else []
        items = items or [{"id": None, "label": "", "address": ""}]
        contacts_col = ft.Column(spacing=6)
        msg = ft.Text("", color=ft.Colors.RED_700)

        def draw_contacts():
            rows = []
            for i, it in enumerate(items):
                lab = ft.TextField(label="呼び名（任意）", value=it["label"], width=150)
                adr = ft.TextField(label="メールアドレス", value=it["address"], width=300)

                def on_lab(e, it=it, f=lab):
                    it["label"] = f.value
                    changed()

                def on_adr(e, it=it, f=adr):
                    it["address"] = f.value
                    changed()
                lab.on_change, adr.on_change = on_lab, on_adr
                rows.append(ft.Row([lab, adr,
                                    ft.TextButton("テストで送る", on_click=lambda e, it=it: test_send(it["address"])),
                                    ft.TextButton("削除", on_click=lambda e, i=i: remove(i))], wrap=True))
            contacts_col.controls = rows

        def remove(i):
            items.pop(i)
            if not items:
                items.append({"id": None, "label": "", "address": ""})
            changed()
            draw_contacts()
            page.update()

        def add(e):
            if len(items) >= students.MAX_CONTACTS:
                msg.value = "送り先は4人までです。"
            else:
                items.append({"id": None, "label": "", "address": ""})
                changed()
                draw_contacts()
            page.update()

        def test_send(address):
            touch()
            try:
                note(students.send_test(CON, address))
                msg.value = ""
            except settings.SettingError as ex:
                msg.value = str(ex)
            page.update()

        def save(e):
            touch()
            try:
                sid = students.save(CON, no, name=name.value, course_id=course.value, status=status.value,
                                    left_on=left.value, memo=memo.value,
                                    contacts_=[students.Contact(it["id"], it["label"], it["address"]) for it in items])
            except settings.SettingError as ex:
                msg.value = str(ex)
                page.update()
                return
            go("B5", no=sid)
            note(f"保存しました（生徒番号 {sid}）" if no is None else "保存しました")

        def back(e):
            if dirty["v"]:
                confirm("保存していません", "入れたものを保存せずに もどりますか？", "保存せずに もどる",
                        lambda: go("B4"), ok_color=ft.Colors.RED_700)
            else:
                go("B4")

        draw_contacts()
        st_text = ""
        if s and students.state_of(s) == "left":
            st_text = "（退会日を過ぎています。カードは使えず、メールも送りません）"
        return ft.Column([
            header("生徒の登録・編集" if s else "生徒の新規登録", back),
            body(
                ft.Text(f"生徒番号：{no}{st_text}" if s else "生徒番号：（保存すると自動でつきます）", size=18),
                name,
                ft.Row([course, ft.Text("コースは保存したあと変えられません（生徒番号が変わるため）" if not s else "", size=13, color=GREY)],
                       wrap=True),
                ft.Row([status, left], wrap=True),
                memo,
                section("送り先（4人まで。入室・退室の両方が届く）", [
                    contacts_col, ft.TextButton("＋ 送り先を追加", on_click=add)]),
                msg,
                ft.Row([
                    ft.Button("QRカード", on_click=lambda e: go("B6", no=no), disabled=s is None),
                    ft.Button("保存", bgcolor=BLUE, color=ft.Colors.WHITE, on_click=save),
                ], spacing=16),
            ),
        ], expand=True)

    def scr_b6(no):
        s = students.get(CON, no)
        saved = ft.Text("", selectable=True, size=14)
        warn = [] if cards.font_path() else [ft.Text(
            "日本語のフォントが見つかりません。カードの名前が正しく出ないかもしれません", color=ft.Colors.RED_700)]

        def run(make, label):
            def h(e):
                touch()
                try:
                    path = make()
                except Exception as ex:
                    print("カードの保存でエラー:", type(ex).__name__, ex)
                    saved.value = "うまく保存できませんでした"
                    saved.color = ft.Colors.RED_700
                else:
                    saved.value = f"{label}を保存しました：{path}"
                    saved.color = None
                    note(f"{label}を保存しました")
                page.update()
            return h

        active_ids = [r["student_id"] for r in students.search(CON, state="active")]
        return ft.Column([
            header("QRカード", lambda e: go("B5", no=no)),
            body(
                ft.Text(f"{s['name']}さん（生徒番号 {no}）のカード。名刺サイズ（91×55mm）。QRの中身は生徒番号だけ", color=GREY),
                ft.Container(ft.Image(src=cards.png_bytes(CON, no, 0.4), width=430, height=260, fit=ft.BoxFit.CONTAIN),
                             alignment=ft.Alignment.CENTER_LEFT),
                *warn,
                ft.Row([
                    ft.Button("印刷用に保存（PNG）", on_click=run(lambda: cards.save_png(CON, no), "カードの画像")),
                    ft.Button(f"在籍中の全員（{len(active_ids)}人）を A4 の PDF に",
                              on_click=run(lambda: cards.save_pdf(CON, active_ids), "A4 の PDF"),
                              disabled=not active_ids),
                ], wrap=True),
                saved,
                ft.Text("A4 には 2列×5段で10枚ずつ並びます。なくしたら同じカードを印刷し直してください（何回作っても同じです）",
                        size=13, color=GREY),
                ft.TextButton("← もどる", on_click=lambda e: go("B5", no=no)),
            ),
        ], expand=True)

    # ---------- B7 履歴（本物。nyutai/history.py） ----------
    def scr_b7():
        f = state.setdefault("b7", {"kind": "this_month", "start": "", "end": "", "course": "all",
                                    "student": "all", "canceled": False})
        cs = settings.courses(CON)
        kind = ft.Dropdown(label="期間", value=f["kind"], width=160, options=[
            ft.DropdownOption(key="this_month", text="今月"), ft.DropdownOption(key="last_month", text="先月"),
            ft.DropdownOption(key="custom", text="期間を選ぶ")])
        d_from = ft.TextField(label="はじめ（2026/11/1）", value=f["start"], width=190)
        d_to = ft.TextField(label="おわり（2026/11/30）", value=f["end"], width=190)
        course = ft.Dropdown(label="コース", value=f["course"], width=160,
                             options=[ft.DropdownOption(key="all", text="すべて")] +
                                     [ft.DropdownOption(key=str(c["course_id"]), text=c["name"]) for c in cs])
        who = ft.Dropdown(label="生徒", value=f["student"], width=200)
        sw = ft.Switch(value=f["canceled"])
        info = ft.Text("", color=GREY)
        err = ft.Text("", color=ft.Colors.RED_700)
        saved = ft.Text("", selectable=True, size=14)
        listing = ft.Column(spacing=6)
        cur = {"rows": [], "range": None}

        def student_options():
            rows = students.search(CON, None if course.value == "all" else int(course.value), state=None)
            ids = {str(r["student_id"]) for r in rows}
            if who.value not in ids:
                who.value = "all"
            who.options = [ft.DropdownOption(key="all", text="すべて")] + [
                ft.DropdownOption(key=str(r["student_id"]), text=f"{r['name']}（{r['student_id']}）") for r in rows]

        def refresh(e=None):
            touch()
            student_options()
            if kind.value == "custom" and not (d_from.value or d_to.value):  # はじめは今月の日付を入れておく
                s0, t0 = history.period("this_month")
                d_from.value, d_to.value = (f"{d.year}/{d.month}/{d.day}" for d in (s0, t0))
            f.update(kind=kind.value, start=d_from.value or "", end=d_to.value or "", course=course.value,
                     student=who.value, canceled=sw.value)
            custom = f["kind"] == "custom"
            d_from.visible = d_to.visible = custom
            err.value = saved.value = ""
            try:
                if custom and not (f["start"] and f["end"]):
                    raise settings.SettingError("はじめと おわりの日を入れてください。")
                s, t = history.period(f["kind"], f["start"], f["end"])
                rows = history.visits(CON, s, t, None if f["course"] == "all" else int(f["course"]),
                                      None if f["student"] == "all" else int(f["student"]), f["canceled"])
            except settings.SettingError as ex:
                err.value, rows, s, t = str(ex), [], None, None
            cur.update(rows=rows, range=(s, t) if s else None)
            info.value = f"{s:%Y/%m/%d}〜{t:%Y/%m/%d}　{len(rows)}件" if s else ""

            def color(v):
                if v.canceled:
                    return "#E5E7EB"
                return "#FFF3BF" if v.warn else None
            listing.controls = [row_line(v.cells()[:1] + v.cells()[2:], bg=color(v)) for v in rows] or (
                [ft.Text("この条件の記録はありません。", color=GREY)] if s else [])
            if e is not None:
                page.update()

        def export(e):
            touch()
            if cur["range"] is None:
                return
            try:
                path = history.save_csv(cur["rows"], *cur["range"])
            except settings.SettingError as ex:
                saved.value, saved.color = str(ex), ft.Colors.RED_700
            except Exception as ex:
                print("CSV でエラー:", type(ex).__name__, ex)
                saved.value, saved.color = "うまく保存できませんでした", ft.Colors.RED_700
            else:
                saved.value, saved.color = f"CSV を保存しました：{path}", None
            page.update()

        for c in (kind, course, who):
            c.on_select = refresh
        for c in (d_from, d_to):
            c.on_change = refresh
        sw.on_change = refresh
        refresh()
        return ft.Column([
            header("履歴", "B2"),
            body(
                ft.Row([kind, d_from, d_to, course, who, ft.Row([sw, ft.Text("取り消しも出す")])], wrap=True),
                ft.Row([info, err], wrap=True),
                ft.Text("1行＝1回の来室（黄＝退室なし・入室なし、灰＝取り消し）", color=GREY),
                row_line(["日付", "名前", "コース", "入室", "退室", "つけ方", "通知", "取り消し"], bg="#E5E7EB"),
                listing,
                ft.Row([ft.Button("CSV で出す（Excel で開けます）", on_click=export, bgcolor=BLUE, color=ft.Colors.WHITE)]),
                saved,
            ),
        ], expand=True)

    # ---------- B8 設定（本物。nyutai/settings.py） ----------
    def form_dialog(title, controls, ok_label, on_ok):
        """入力つきのダイアログ。on_ok が SettingError を上げたら、閉じずに赤い字で出す。"""
        if state.get("dialog"):
            return
        err = ft.Text("", color=ft.Colors.RED_700)

        def close(e=None):
            state["dialog"] = False
            page.pop_dialog()

        def ok(e):
            try:
                msg = on_ok()
            except settings.SettingError as ex:
                err.value = str(ex)
                page.update()
                return
            close()
            go("B8")
            note(msg or "保存しました")

        touch()  # 窓を開いたのも「さわった」に数える
        state["dialog"] = True
        page.show_dialog(ft.AlertDialog(
            modal=True, title=ft.Text(title),
            content=ft.Column(controls + [err], tight=True, spacing=10, width=520, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("やめる", on_click=close),
                     ft.Button(ok_label, on_click=ok, bgcolor=BLUE, color=ft.Colors.WHITE)],
        ))

    def save_button(label, action, done="保存しました", color=BLUE):
        msg = ft.Text("", color=ft.Colors.RED_700)

        def click(e):
            touch()
            try:
                r = action()
            except settings.SettingError as ex:
                msg.value = str(ex)
                page.update()
                return
            except Exception as ex:  # メールが送れない など
                msg.value = f"うまくいきませんでした：{type(ex).__name__} {ex}"
                page.update()
                return
            msg.value = ""
            page.update()  # 画面は作り直さない（スクロールと、ほかの欄の入力をそのまま残す）
            note(r or done)

        return ft.Row([ft.Button(label, on_click=click, bgcolor=color, color=ft.Colors.WHITE), msg], wrap=True)

    def dd(label, value, items, width=160):
        """items は (値, 見せる文字) の並び。"""
        return ft.Dropdown(label=label, value=str(value), width=width,
                           options=[ft.DropdownOption(key=str(k), text=t) for k, t in items])

    def scr_b8():
        t = settings.texts(CON)
        name = ft.TextField(label="教室の名前（30文字まで）", value=t["classroom_name"], width=420, on_change=touch)
        in_s = ft.TextField(label="入室の件名", value=t["template_in_subject"], width=560, on_change=touch)
        in_b = ft.TextField(label="入室の本文", value=t["template_in"], width=560, multiline=True, min_lines=2, on_change=touch)
        out_s = ft.TextField(label="退室の件名", value=t["template_out_subject"], width=560, on_change=touch)
        out_b = ft.TextField(label="退室の本文", value=t["template_out"], width=560, multiline=True, min_lines=2, on_change=touch)

        def text_values():
            return {"classroom_name": name.value, "template_in_subject": in_s.value, "template_in": in_b.value,
                    "template_out_subject": out_s.value, "template_out": out_b.value}

        def show_preview(e):
            touch()
            cls = (name.value or "").strip()
            body_ = []
            for label, sub, bod in (("入室", in_s, in_b), ("退室", out_s, out_b)):
                body_ += [ft.Text(label, weight=ft.FontWeight.BOLD),
                          ft.Text("件名：" + settings.preview(CON, sub.value or "", cls)),
                          ft.Text(settings.preview(CON, bod.value or "", cls), color=GREY)]
            page.show_dialog(ft.AlertDialog(title=ft.Text("メールの見本（たろうさん・いまの時刻）"),
                                            content=ft.Column(body_, tight=True, width=520),
                                            actions=[ft.TextButton("閉じる", on_click=lambda e: page.pop_dialog())]))

        m = settings.mail(CON)
        mode = ft.RadioGroup(value=m["mode"], content=ft.Row([
            ft.Radio(value="outbox", label="試験（送らずにファイルへ書く）"),
            ft.Radio(value="smtp", label="本当に送る")], wrap=True))
        user = ft.TextField(label="送り元のアドレス（教室の Google Workspace）", value=m["user"], width=420, on_change=touch)
        pw = ft.TextField(label="アプリ パスワード（16けた）", password=True, can_reveal_password=True, width=420,
                          hint_text="入れてあります（変えるときだけ入れる）" if m["has_password"] else "まだ入っていません",
                          on_change=touch)
        test_to = ft.TextField(label="テストの送り先", width=320, on_change=touch)

        cur = ft.TextField(label="今の暗証番号", password=True, width=180, on_change=touch)
        new1 = ft.TextField(label="新しい暗証番号（4〜6けた）", password=True, width=220, on_change=touch)
        new2 = ft.TextField(label="もう一度", password=True, width=180, on_change=touch)

        cs = settings.courses(CON)
        course_rows = [row_line([
            f"{c['name']}（頭の数字 {c['prefix']}）", settings.course_text(c), "使う" if c["active"] else "使わない",
            ft.TextButton("変える", on_click=lambda e, c=c: course_form(c)),
        ]) for c in cs] or [ft.Text("まだコースがありません", color=GREY)]

        cd = settings.class_days(CON)
        day_rows = []
        for r in cd:
            d = datetime.strptime(r["day"], "%Y-%m-%d")
            if r["kind"] == "off":
                what = "休み"
            else:
                what = f"授業あり {r['start_time'] or r['c_start']}〜{r['end_time'] or r['c_end']}"
            day_rows.append(row_line([
                f"{d.month}/{d.day}（{YOUBI[d.weekday()]}）", r["course"], what, r["memo"],
                ft.TextButton("消す", on_click=lambda e, r=r: confirm(
                    "振替の日を消す", f"{r['day']} {r['course']} の登録を消しますか？", "消す",
                    lambda: (settings.delete_class_day(CON, r["course_id"], r["day"]), go("B8"), note("消しました")),
                    ok_color=ft.Colors.RED_700)),
            ], bg="#EEF2F6" if r["kind"] == "off" else "#E7F5FF"))
        day_rows = day_rows or [ft.Text("これから先の振替の日は、まだありません", color=GREY)]

        return ft.Column([
            header("設定", "B2"),
            body(
                section("① 教室の名前 ② 通知の文面", [
                    name,
                    ft.Text("件名・本文には {名前} {日付} {時刻} {教室名} を入れられます", size=13, color=GREY),
                    in_s, in_b, out_s, out_b,
                    ft.Row([ft.TextButton("見本を見る", icon=ft.Icons.VISIBILITY, on_click=show_preview),
                            save_button("文面を保存", lambda: settings.save_texts(CON, text_values()))], wrap=True),
                ]),
                section("③ 送り元のメール", [
                    mode, user, pw,
                    save_button("メールの設定を保存", lambda: settings.save_mail(CON, user.value, pw.value, mode.value)),
                    ft.Row([test_to, save_button("テストで送る", lambda: settings.send_test(CON, test_to.value))], wrap=True),
                    ft.Text("先に［メールの設定を保存］を押してから、テストで送ってください", size=13, color=GREY),
                ]),
                section("④ 暗証番号", [
                    ft.Row([cur, new1, new2], wrap=True),
                    ft.Text(f"忘れたときの もどし番号：{pin.recovery_code(CON)}（8けた）", size=16, weight=ft.FontWeight.BOLD),
                    ft.Text("紙に書いて、iPad とは別の所にしまってください。暗証番号の画面で この8けたを入れて［OK］を押すと、"
                            "暗証番号が 0000 に戻ります。生徒には見せないでください", size=13, color=GREY),
                    save_button("暗証番号を変える", lambda: settings.change_pin(CON, cur.value, new1.value, new2.value),
                                "暗証番号を変えました"),
                ]),
                section("⑤ コース（曜日・時間帯）", course_rows + [
                    ft.TextButton("＋ コースを追加", on_click=lambda e: course_form(None))]),
                section("⑤ 振替の日（この日もある／この日は休み）", day_rows + [
                    ft.TextButton("＋ 振替の日を登録", on_click=lambda e: class_day_form())]),
                section("⑥ バックアップ", [
                    ft.Text(f"最後に取った日時：{db.get_setting(CON, 'last_backup_at') or 'まだ'}（アプリを開くたびに自動で取る・7日分）",
                            color=GREY),
                    ft.Row([ft.Button("今すぐ取る", on_click=lambda e: (backup.take(CON), go("B8"), note("バックアップを取りました"))),
                            ft.Button("パソコンへ書き出す", disabled=True),
                            ft.Button("戻す", disabled=True)], wrap=True),
                    ft.Text("［書き出す］［戻す］は、タブレット（Android）で作るときに付けます", size=13, color=GREY),
                ]),
            ),
        ], expand=True)

    def course_form(c):
        c = c or {"course_id": None, "name": "", "prefix": "", "weekday": 4, "weeks": "", "start_time": "17:00",
                  "end_time": "18:00", "active": 1}
        f_name = ft.TextField(label="名前（小学生 など）", value=c["name"], width=240)
        f_prefix = ft.TextField(label="番号の頭の数字（1〜9）", value=str(c["prefix"]), width=200)
        f_wd = dd("曜日", c["weekday"], [(i, f"{w}曜") for i, w in enumerate(settings.WEEKDAYS)], 120)
        f_weeks = ft.TextField(label="第何週（例 1,3。毎週なら空）", value=c["weeks"], width=240)
        f_start = ft.TextField(label="開始", value=c["start_time"], width=120)
        f_end = ft.TextField(label="終了", value=c["end_time"], width=120)
        f_active = ft.Switch(label="このコースを使う", value=bool(c["active"]))
        form_dialog("コースを変える" if c["course_id"] else "コースを追加", [
            f_name, f_prefix, ft.Row([f_wd, f_weeks], wrap=True), ft.Row([f_start, f_end]), f_active,
            ft.Text("生徒がいるコースの頭の数字は変えられません（生徒番号が変わるため）", size=13, color=GREY),
        ], "保存", lambda: settings.save_course(CON, c["course_id"], f_name.value, f_prefix.value, f_wd.value,
                                               f_weeks.value, f_start.value, f_end.value, f_active.value) and None)

    def class_day_form():
        cs = settings.courses(CON)
        if not cs:
            note("先にコースを登録してください")
            return
        f_course = dd("コース", cs[0]["course_id"], [(c["course_id"], c["name"]) for c in cs], 180)
        f_day = ft.TextField(label="日付（例 2027/1/9）", width=200)
        f_kind = dd("どうする", "extra", [("extra", "この日も授業がある"), ("off", "この日は休み")], 220)
        f_start = ft.TextField(label="開始（空ならコースの時刻）", width=200)
        f_end = ft.TextField(label="終了", width=120)
        f_memo = ft.TextField(label="メモ（例 1/1 の振替）", width=300)

        def ok():
            day = settings.add_class_day(CON, int(f_course.value), f_day.value, f_kind.value,
                                         f_start.value, f_end.value, f_memo.value)
            return f"{day.month}/{day.day} を登録しました"

        form_dialog("振替の日を登録", [
            f_course, f_day, f_kind, ft.Row([f_start, f_end]), f_memo,
            ft.Text("「休み」にした日は「まだ来ていない」に出ません。「授業がある」日は、その時刻で赤・黄を出します",
                    size=13, color=GREY),
        ], "登録", ok)

    SCREENS = {"A1": scr_a1, "A2": scr_a2, "A3": scr_a3, "B1": scr_b1, "B2": scr_b2, "B3": scr_b3,
               "B4": scr_b4, "B5": scr_b5, "B6": scr_b6, "B7": scr_b7, "B8": scr_b8}

    page.run_task(idle_watch)
    go("A1")


def startup():
    """アプリを開いたとき：1日の締め（F-19）→ バックアップ（F-18）→ 残っている通知を送る。"""
    closed = reception.close_past_days(CON)
    if closed:
        print(f"退室なしの印をつけた記録：{closed}件")
    backup.take(CON)
    send_in_background()


startup()
ft.run(main, assets_dir="assets")
