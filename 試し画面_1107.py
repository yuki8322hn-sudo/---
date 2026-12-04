"""入退室通知（試し）

カードの番号を入れて Enter → 入室／退室を交互に表示する試作。
QR読み取り機はキーボードのように「番号＋Enter」を打つので、同じ動きになる。
メール送信や保存はまだしない（画面の動きを確かめるだけ）。
"""

from datetime import datetime

import flet as ft

# 試し用の生徒（本番は SQLite から読む）
STUDENTS = {"0001": "さくら", "0002": "はると", "0003": "ゆい"}
YOUBI = "月火水木金土日"


def main(page: ft.Page):
    page.title = "入退室通知（試し）"
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
    page.vertical_alignment = ft.MainAxisAlignment.CENTER
    page.padding = 24
    page.theme_mode = ft.ThemeMode.LIGHT

    inside: set[str] = set()  # いま教室にいる生徒の番号

    title = ft.Text("QRカードを かざしてね", size=32, weight=ft.FontWeight.BOLD)
    result = ft.Text("", size=28, weight=ft.FontWeight.BOLD, color=ft.Colors.BLACK, text_align=ft.TextAlign.CENTER)
    when = ft.Text("", size=20, color=ft.Colors.BLACK, text_align=ft.TextAlign.CENTER)
    box = ft.Container(
        content=ft.Column([result, when], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
        padding=24,
        border_radius=16,
        width=480,
        visible=False,
    )

    async def on_submit(e):
        no = number.value.strip()
        number.value = ""
        name = STUDENTS.get(no)
        now = datetime.now()
        when.value = f"{now.month}月{now.day}日（{YOUBI[now.weekday()]}） {now:%H:%M}"
        if name is None:
            result.value = f"番号 {no or '（なし）'} は登録されていません"
            box.bgcolor = ft.Colors.GREY_300
        elif no in inside:
            inside.discard(no)
            result.value = f"{name}さん　退室しました"
            box.bgcolor = ft.Colors.ORANGE_200
        else:
            inside.add(no)
            result.value = f"{name}さん　入室しました"
            box.bgcolor = ft.Colors.GREEN_200
        box.visible = True
        page.update()
        await number.focus()

    number = ft.TextField(
        label="カード番号（試し：0001〜0003）",
        width=480,
        autofocus=True,
        keyboard_type=ft.KeyboardType.NUMBER,
        on_submit=on_submit,
    )

    page.add(title, number, box, ft.Text("開発環境の確認用です", size=14, color=ft.Colors.GREY_600))


ft.run(main)
