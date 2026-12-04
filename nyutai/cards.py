"""B6 QRカード（基本設計書 F-13 QRカード発行、R-15）。

- カードは名刺サイズ（91×55mm）。教室名・名前・生徒番号・QRコード（中身は生徒番号だけ）。
- 印刷用に 300dpi の PNG を保存する。A4（210×297mm）に 2列×5段＝10枚ずつ並べた PDF も作る。
- なくしたら同じカードを印刷し直す（QR の中身は番号だけなので、何回作っても同じ）。
- 日本語の文字は、その機械にある日本語フォントを探して使う（Mac＝ヒラギノ、Android＝Noto Sans CJK）。
  見つからないときは文字が出ないことがあるので、画面で知らせる。
"""

from __future__ import annotations

import io
import sqlite3
import unicodedata
from datetime import datetime
from pathlib import Path

import qrcode
from PIL import Image, ImageDraw, ImageFont

from . import db

DPI = 300
MM = DPI / 25.4
CARD_W, CARD_H = round(91 * MM), round(55 * MM)  # 1075 × 650
A4_W, A4_H = round(210 * MM), round(297 * MM)  # 2480 × 3508
COLS, ROWS = 2, 5
BLUE = (30, 111, 217)

FONT_CANDIDATES = [
    "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc",  # Mac
    "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/system/fonts/NotoSansCJK-Regular.ttc",  # Android
    "/system/fonts/NotoSansJP-Regular.otf",
    "/system/fonts/DroidSansJapanese.ttf",
    "C:/Windows/Fonts/meiryo.ttc",  # 予備の Windows
    "C:/Windows/Fonts/msgothic.ttc",
]


def font_path() -> str | None:
    for p in FONT_CANDIDATES:
        for cand in (p, unicodedata.normalize("NFD", p)):  # Mac のファイル名は濁点が分かれていることがある
            if Path(cand).exists():
                return cand
    return None


def _font(size: int):
    p = font_path()
    return ImageFont.truetype(p, size) if p else ImageFont.load_default(size)


def cards_dir() -> Path:
    path = db.data_dir() / "cards"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _student(con: sqlite3.Connection, student_id: int) -> sqlite3.Row:
    s = con.execute("SELECT * FROM students WHERE student_id = ?", (student_id,)).fetchone()
    if s is None:
        raise ValueError("その生徒は見つかりません")
    return s


def qr_image(text: str, size: int) -> Image.Image:
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=2, box_size=10)
    qr.add_data(text)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").convert("RGB").resize((size, size), Image.NEAREST)


def _fit(draw: ImageDraw.ImageDraw, text: str, size: int, max_w: int):
    """幅に入るまで文字を小さくする。"""
    while size > 20:
        f = _font(size)
        if draw.textlength(text, font=f) <= max_w:
            return f
        size -= 4
    return _font(size)


def card_image(con: sqlite3.Connection, student_id: int) -> Image.Image:
    s = _student(con, student_id)
    classroom = db.get_setting(con, "classroom_name")
    img = Image.new("RGB", (CARD_W, CARD_H), "white")
    d = ImageDraw.Draw(img)
    pad = round(4 * MM)
    d.rounded_rectangle([3, 3, CARD_W - 4, CARD_H - 4], radius=round(3 * MM), outline=BLUE, width=6)
    qr_size = CARD_H - pad * 2 - round(4 * MM)
    qr_x, qr_y = CARD_W - pad - qr_size, (CARD_H - qr_size) // 2
    img.paste(qr_image(str(student_id), qr_size), (qr_x, qr_y))
    left_w = qr_x - pad * 2
    d.text((pad + 10, pad + 10), classroom, fill=(60, 60, 60), font=_fit(d, classroom, 44, left_w))
    name = f"{s['name']} さん"
    d.text((pad + 10, CARD_H // 2 - 70), name, fill="black", font=_fit(d, name, 110, left_w))
    d.text((pad + 10, CARD_H - pad - 90), f"生徒番号 {student_id}", fill=BLUE, font=_font(56))
    return img


def png_bytes(con: sqlite3.Connection, student_id: int, scale: float = 1.0) -> bytes:
    img = card_image(con, student_id)
    if scale != 1.0:
        img = img.resize((round(CARD_W * scale), round(CARD_H * scale)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def save_png(con: sqlite3.Connection, student_id: int) -> Path:
    path = cards_dir() / f"card_{student_id}.png"
    card_image(con, student_id).save(path, "PNG", dpi=(DPI, DPI))
    return path


def sheets(con: sqlite3.Connection, student_ids: list[int]) -> list[Image.Image]:
    """A4 に 2列×5段で並べたページ。切りやすいように、カードの間は少しあけて薄い線を引く。"""
    if not student_ids:
        raise ValueError("カードにする生徒がいません")
    gap = round(4 * MM)
    mx = (A4_W - COLS * CARD_W - (COLS - 1) * gap) // 2
    my = (A4_H - ROWS * CARD_H - (ROWS - 1) * gap) // 2
    pages = []
    per = COLS * ROWS
    for start in range(0, len(student_ids), per):
        page = Image.new("RGB", (A4_W, A4_H), "white")
        d = ImageDraw.Draw(page)
        for i, sid in enumerate(student_ids[start:start + per]):
            r, c = divmod(i, COLS)
            x, y = mx + c * (CARD_W + gap), my + r * (CARD_H + gap)
            page.paste(card_image(con, sid), (x, y))
            d.rectangle([x - gap // 2, y - gap // 2, x + CARD_W + gap // 2, y + CARD_H + gap // 2], outline=(210, 210, 210), width=2)
        pages.append(page)
    return pages


def save_pdf(con: sqlite3.Connection, student_ids: list[int], now: datetime | None = None) -> Path:
    pages = sheets(con, student_ids)
    path = cards_dir() / f"cards_{(now or datetime.now()):%Y%m%d_%H%M%S}.pdf"
    pages[0].save(path, "PDF", resolution=DPI, save_all=True, append_images=pages[1:])
    return path
