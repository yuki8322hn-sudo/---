"""入退室通知 画面モック（画面の行き来だけ）

基本設計書 v0.3 の 2.1〜2.3 の11画面（SCR-A1〜A3, B1〜B8）を、画面遷移だけ動くようにしたもの。
- データは見本の仮データ（保存しない）。メール送信・DB・QRの印刷などの処理はまだ書いていない。
- 押しても処理がないボタンは「モックなので まだ動きません」と出す。
- カードは QR 読み取り機と同じく「番号＋Enter」で読む（1001〜1003, 2001 は登録済み、9999 は知らないカード）。
- 暗証番号（見本）は 1234。
"""

import asyncio
import time
from datetime import datetime

import flet as ft

CLASSROOM = "ぶんたたプログラミング教室（仮）"
PIN = "1234"
YOUBI = "月火水木金土日"
ADMIN_TIMEOUT = 5 * 60  # 管理画面を5分さわらなかったら受付にもどる

# 見本の生徒（本番は SQLite）
STUDENTS = {
    "1001": {"name": "たろう", "course": "小学生", "contacts": 2, "state": "在籍中"},
    "1002": {"name": "はなこ", "course": "小学生", "contacts": 1, "state": "在籍中"},
    "1003": {"name": "じろう", "course": "小学生", "contacts": 3, "state": "休会"},
    "2001": {"name": "けん", "course": "中高生", "contacts": 2, "state": "在籍中"},
}

BLUE = "#1E6FD9"
ORANGE = "#F08C00"
GREY = "#6B7280"
PINK = "#E64980"


def today_text(now=None):
    now = now or datetime.now()
    return f"{now.month}月{now.day}日（{YOUBI[now.weekday()]}）"


def main(page: ft.Page):
    page.title = "入退室通知（画面モック）"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.padding = 0
    page.bgcolor = "#F7F7FA"

    state = {"screen": "A1", "inside": set(), "last_touch": time.time(), "token": 0, "pin": "", "miss": 0}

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
        state["screen"] = name
        state["last_touch"] = time.time()
        state["token"] += 1
        page.controls.clear()
        page.controls.append(SCREENS[name](**kw))
        page.update()

    def touch(e=None):
        state["last_touch"] = time.time()

    async def back_after(sec, token, to="A1"):
        await asyncio.sleep(sec)
        if state["token"] == token:
            go(to)

    async def idle_watch():
        while True:
            await asyncio.sleep(10)
            if state["screen"].startswith("B") and time.time() - state["last_touch"] > ADMIN_TIMEOUT:
                go("A1")
            elif state["screen"] == "A1" and state.get("clock") is not None:
                state["clock"].value = datetime.now().strftime("%H:%M")
                page.update()

    # ---------- 生徒が使う画面 ----------
    def scr_a1():
        async def on_submit(e):
            no = card.value.strip()
            card.value = ""
            s = STUDENTS.get(no)
            if s is None or s["state"] == "退会":
                go("A3")
            elif no in state["inside"]:
                state["inside"].discard(no)
                go("A2", no=no, kind="退室")
            else:
                state["inside"].add(no)
                go("A2", no=no, kind="入室")

        clock = ft.Text(datetime.now().strftime("%H:%M"), size=28, weight=ft.FontWeight.BOLD)
        state["clock"] = clock
        card = ft.TextField(label="カード番号（QR読み取り機のかわり。例 1001）", width=420, autofocus=True,
                            on_submit=on_submit, text_align=ft.TextAlign.CENTER)
        top = ft.Row([
            ft.Column([ft.Text(CLASSROOM, size=18, weight=ft.FontWeight.BOLD), ft.Text(today_text(), size=16)], spacing=2),
            ft.Row([clock,
                    ft.IconButton(ft.Icons.SETTINGS, icon_size=22, icon_color=GREY, on_click=lambda e: go("B1"))]),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        center = ft.Column([
            ft.Container(ft.Icon(ft.Icons.QR_CODE_SCANNER, size=120, color=BLUE), padding=20,
                         border=ft.Border.all(3, BLUE), border_radius=20),
            ft.Text("QRカードを かざしてね", size=40, weight=ft.FontWeight.BOLD),
            card,
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=20)
        foot = ft.Text(f"いま きょうしつに いる人：{len(state['inside'])}人", size=18, color=GREY)
        return ft.Container(
            ft.Column([top, ft.Container(center, expand=True, alignment=ft.Alignment.CENTER), foot],
                      horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            padding=24, expand=True,
        )

    def scr_a2(no, kind):
        s = STUDENTS[no]
        color = BLUE if kind == "入室" else ORANGE
        token = state["token"]
        page.run_task(back_after, 3, token)

        async def cancel(e):
            (state["inside"].discard if kind == "入室" else state["inside"].add)(no)
            state["token"] += 1
            page.controls.clear()
            page.controls.append(ft.Container(ft.Text("とりけしました", size=40, color=ft.Colors.WHITE),
                                              bgcolor=GREY, expand=True, alignment=ft.Alignment.CENTER))
            page.update()
            await back_after(1, state["token"])

        now = datetime.now()
        return ft.Container(
            ft.Column([
                ft.Text(f"{s['name']}さん", size=56, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                ft.Text(f"{kind}しました", size=44, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                ft.Text(f"{today_text(now)} {now:%H:%M}", size=28, color=ft.Colors.WHITE),
                ft.Text("こんにちは！" if kind == "入室" else "気をつけて帰ってね", size=26, color=ft.Colors.WHITE),
                ft.OutlinedButton("とりけし", on_click=cancel, style=ft.ButtonStyle(color=ft.Colors.WHITE)),
                ft.Text("3びょうで もどります", size=14, color="#E8F0FF"),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, alignment=ft.MainAxisAlignment.CENTER, spacing=14),
            bgcolor=color, expand=True, alignment=ft.Alignment.CENTER,
        )

    def scr_a3():
        page.run_task(back_after, 3, state["token"])
        return ft.Container(
            ft.Column([
                ft.Icon(ft.Icons.INFO_OUTLINE, size=80, color=ft.Colors.WHITE),
                ft.Text("このカードは つかえません", size=40, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                ft.Text("せんせいに こえを かけてね", size=28, color=ft.Colors.WHITE),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, alignment=ft.MainAxisAlignment.CENTER, spacing=14),
            bgcolor=GREY, expand=True, alignment=ft.Alignment.CENTER,
        )

    # ---------- ぶんたたさんが使う画面 ----------
    def scr_b1():
        state["pin"] = ""
        dots = ft.Text("", size=36)
        msg = ft.Text("", color=ft.Colors.RED_700, size=16)

        def refresh():
            dots.value = "●" * len(state["pin"]) + "○" * max(0, 4 - len(state["pin"]))
            page.update()

        def press(d):
            def h(e):
                touch()
                if len(state["pin"]) < 6:
                    state["pin"] += d
                if len(state["pin"]) >= 4:
                    if state["pin"] == PIN:
                        state["miss"] = 0
                        go("B2")
                        return
                    if len(state["pin"]) == 6 or len(state["pin"]) == len(PIN):
                        state["miss"] += 1
                        state["pin"] = ""
                        msg.value = "ばんごうが ちがいます" + ("（5回まちがえたので1分まってね）" if state["miss"] >= 5 else "")
                refresh()
            return h

        def erase(e):
            state["pin"] = state["pin"][:-1]
            refresh()

        def key(label, on_click, color=None):
            return ft.Button(label, on_click=on_click, width=120, height=72, bgcolor=color,
                             style=ft.ButtonStyle(text_style=ft.TextStyle(size=26 if len(label) == 1 else 18)))

        rows = [[str(n) for n in r] for r in ((1, 2, 3), (4, 5, 6), (7, 8, 9))]
        pad = [ft.Row([key(d, press(d)) for d in r], alignment=ft.MainAxisAlignment.CENTER) for r in rows]
        pad.append(ft.Row([key("けす", erase), key("0", press("0")), key("もどる", lambda e: go("A1"))],
                          alignment=ft.MainAxisAlignment.CENTER))
        dots.value = "○" * 4
        return ft.Column([
            header("暗証番号", "A1"),
            ft.Container(ft.Column([ft.Text("暗証番号を いれてください（見本：1234）", size=18), dots, msg] + pad,
                                   horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=10),
                         expand=True, alignment=ft.Alignment.CENTER),
        ], expand=True)

    def scr_b2():
        return ft.Column([
            header("管理メニュー", "A1", "受付にもどる"),
            body(
                ft.Row([big_button("今日の状況", lambda e: go("B3")), big_button("生徒", lambda e: go("B4"))],
                       alignment=ft.MainAxisAlignment.CENTER, spacing=20),
                ft.Row([big_button("履歴", lambda e: go("B7")), big_button("設定", lambda e: go("B8"))],
                       alignment=ft.MainAxisAlignment.CENTER, spacing=20),
                section("お知らせ", [
                    ft.Text("送れなかった通知：1件", color=ft.Colors.RED_700),
                    ft.Text("退室なし：0件"),
                    ft.Text(f"最後のバックアップ：{today_text()} 16:50（アプリを開いたとき）", color=GREY),
                ]),
            ),
        ], expand=True)

    def scr_b3():
        rows_in = [row_line([STUDENTS[n]["name"], STUDENTS[n]["course"], "入室 17:02", "済",
                             ft.TextButton("退室にする", on_click=lambda e: note())]) for n in sorted(state["inside"])]
        rows_in = rows_in or [ft.Text("（いまは いません。受付でカードを読むと ここに出ます）", color=GREY)]
        return ft.Column([
            header("今日の状況", "B2"),
            body(
                section("在室中", rows_in, BLUE),
                section("帰った", [row_line(["けん", "中高生", "17:00〜18:30", "済"])], ORANGE),
                section("まだ来ていない", [
                    row_line(["はなこ", "小学生", "開始から10分すぎ",
                              ft.TextButton("入室にする", on_click=lambda e: note()),
                              ft.TextButton("欠席", on_click=lambda e: note())], bg="#FDE2E2"),
                ], ft.Colors.RED_700),
                section("確かめる子", [
                    row_line(["（黄）退室なし：終了から10分すぎても退室がない子"], bg="#FFF3BF"),
                    row_line(["（ピンク）入室なしで退室した子"], bg="#FFDEEB"),
                    row_line(["通知の結果：済（緑）／待ち（黄）／失敗（赤）→ 失敗を押すと［送り直す］",
                              ft.TextButton("送り直す", on_click=lambda e: note())]),
                ]),
            ),
        ], expand=True)

    def scr_b4():
        course = ft.Dropdown(label="コース", value="すべて", width=180,
                             options=[ft.DropdownOption(key=k, text=k) for k in ("すべて", "小学生", "中高生")])
        st = ft.Dropdown(label="状態", value="在籍中", width=180,
                         options=[ft.DropdownOption(key=k, text=k) for k in ("在籍中", "休会", "退会した")])
        lines = [row_line([no, s["name"], s["course"], f"送り先 {s['contacts']}人", s["state"]],
                          on_click=lambda e, n=no: go("B5", no=n)) for no, s in STUDENTS.items()]
        return ft.Column([
            header("生徒一覧", "B2"),
            body(
                ft.Row([course, st, ft.TextField(label="名前で探す", width=220, on_change=touch),
                        ft.Button("＋ 新しく登録", on_click=lambda e: go("B5"))], wrap=True),
                ft.Text("名前を押すと 登録・編集へ", color=GREY),
                *lines,
            ),
        ], expand=True)

    def scr_b5(no=None):
        s = STUDENTS.get(no, {"name": "", "course": "小学生", "contacts": 1, "state": "在籍中"})
        contacts = ft.Column([
            ft.Row([ft.TextField(label="呼び名（任意）", width=160, value="お母さん" if no else ""),
                    ft.TextField(label="メールアドレス", width=300, value="sample@example.com" if no else ""),
                    ft.TextButton("テストで送る", on_click=lambda e: note()),
                    ft.TextButton("削除", on_click=lambda e: note())], wrap=True)
            for _ in range(max(1, s["contacts"]))
        ])
        return ft.Column([
            header("生徒の登録・編集" if no else "生徒の新規登録", "B4"),
            body(
                ft.Text(f"生徒番号：{no or '（保存すると自動でつきます）'}", size=18),
                ft.TextField(label="名前（必須・20文字まで）", value=s["name"], width=360),
                ft.Dropdown(label="コース（必須）", value=s["course"], width=200,
                            options=[ft.DropdownOption(key=k, text=k) for k in ("小学生", "中高生")]),
                ft.Row([ft.Dropdown(label="状態", value=s["state"], width=180,
                                    options=[ft.DropdownOption(key=k, text=k) for k in ("在籍中", "休会")]),
                        ft.TextField(label="退会日（退会するときだけ）", width=240)]),
                ft.TextField(label="メモ（200文字まで・生徒には見えない）", multiline=True, width=520),
                section("送り先（4人まで。入室・退室の両方が届く）", [
                    contacts, ft.TextButton("＋ 送り先を追加", on_click=lambda e: note()),
                ]),
                ft.Row([
                    ft.Button("QRカード", on_click=lambda e: go("B6", no=no), disabled=no is None),
                    ft.Button("保存", bgcolor=BLUE, color=ft.Colors.WHITE,
                              on_click=lambda e: (note("保存しました（モック）"), go("B4"))),
                ], spacing=16),
            ),
        ], expand=True)

    def scr_b6(no):
        s = STUDENTS[no]
        card = ft.Container(
            ft.Row([
                ft.Column([ft.Text(CLASSROOM, size=12), ft.Text(f"{s['name']}さん", size=26, weight=ft.FontWeight.BOLD),
                           ft.Text(f"生徒番号 {no}", size=16)], spacing=4),
                ft.Container(ft.Icon(ft.Icons.QR_CODE_2, size=110), border=ft.Border.all(1, GREY)),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            width=420, height=250, padding=20, bgcolor=ft.Colors.WHITE, border=ft.Border.all(2, BLUE), border_radius=12,
        )
        return ft.Column([
            header("QRカード", lambda e: go("B5", no=no)),
            body(
                ft.Text("名刺サイズ。QRの中身は生徒番号。なくしたら同じものを印刷し直す", color=GREY),
                card,
                ft.Row([ft.Button("印刷用に保存（PNG）", on_click=lambda e: note()),
                        ft.Button("A4に並べてPDF", on_click=lambda e: note()),
                        ft.TextButton("← もどる", on_click=lambda e: go("B5", no=no))]),
            ),
        ], expand=True)

    def scr_b7():
        def dd(label, value, items, w=160):
            return ft.Dropdown(label=label, value=value, width=w,
                               options=[ft.DropdownOption(key=k, text=k) for k in items])
        return ft.Column([
            header("履歴", "B2"),
            body(
                ft.Row([dd("期間", "今月", ("今月", "先月", "期間を選ぶ")), dd("コース", "すべて", ("すべて", "小学生", "中高生")),
                        dd("生徒", "すべて", ["すべて"] + [s["name"] for s in STUDENTS.values()]),
                        ft.Row([ft.Switch(value=False), ft.Text("取り消しも出す")])], wrap=True),
                row_line(["日付", "名前", "コース", "入室", "退室", "つけ方", "通知"], bg="#E5E7EB"),
                row_line(["11/7（金）", "たろう", "小学生", "17:02", "18:31", "QR", "済"]),
                row_line(["11/7（金）", "けん", "中高生", "17:00", "退室なし", "QR", "済"], bg="#FFF3BF"),
                row_line(["10/17（金）", "はなこ", "小学生", "17:05", "18:30", "手", "済"]),
                ft.Row([ft.Button("Excel で出す", on_click=lambda e: note()),
                        ft.Button("CSV で出す", on_click=lambda e: note())]),
            ),
        ], expand=True)

    def scr_b8():
        return ft.Column([
            header("設定", "B2"),
            body(
                section("教室の名前", [ft.TextField(value=CLASSROOM, width=420)]),
                section("通知の文面（{名前}{時刻}{日付}{教室名} を差しこめる）", [
                    ft.TextField(label="入室", value="{名前}さんが {日付} {時刻} に {教室名} に入室しました。", width=560),
                    ft.TextField(label="退室", value="{名前}さんが {日付} {時刻} に {教室名} を退室しました。", width=560),
                ]),
                section("メール（Gmail）", [
                    ft.TextField(label="送り元の Gmail", width=360),
                    ft.TextField(label="アプリ パスワード", password=True, width=360),
                    ft.TextButton("テストで送る", on_click=lambda e: note()),
                ]),
                section("暗証番号", [ft.Button("暗証番号を変える", on_click=lambda e: note())]),
                section("コース（曜日・時間帯）", [
                    row_line(["小学生（頭の数字 1）", "金曜", "17:00〜18:30"]),
                    row_line(["中高生（頭の数字 2）", "金曜", "17:00〜18:30"]),
                    ft.TextButton("＋ コースを追加", on_click=lambda e: note()),
                ]),
                section("バックアップ", [
                    ft.Text(f"最後に取った日時：{today_text()} 16:50", color=GREY),
                    ft.Row([ft.Button("今すぐ取る", on_click=lambda e: note()),
                            ft.Button("パソコンへ書き出す", on_click=lambda e: note()),
                            ft.Button("戻す", on_click=lambda e: note())], wrap=True),
                ]),
            ),
        ], expand=True)

    SCREENS = {"A1": scr_a1, "A2": scr_a2, "A3": scr_a3, "B1": scr_b1, "B2": scr_b2, "B3": scr_b3,
               "B4": scr_b4, "B5": scr_b5, "B6": scr_b6, "B7": scr_b7, "B8": scr_b8}

    page.run_task(idle_watch)
    go("A1")


ft.run(main)
