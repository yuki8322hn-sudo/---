import io

from PIL import Image, ImageFilter, ImageOps

from nyutai import cards, qr


def to_bytes(img: Image.Image, fmt="JPEG") -> bytes:
    b = io.BytesIO()
    img.convert("RGB").save(b, fmt, quality=80)
    return b.getvalue()


def photo_like(con, student_id=1001, mirror=False, angle=0):
    """カメラで撮ったような絵：カードを灰色の背景の真ん中に置き、少しぼかす。"""
    card = cards.card_image(con, student_id).resize((455, 275))
    if angle:
        card = card.rotate(angle, expand=True, fillcolor="#888888")
    bg = Image.new("RGB", (1280, 720), "#888888")
    bg.paste(card, ((1280 - card.width) // 2, (720 - card.height) // 2))
    bg = bg.filter(ImageFilter.GaussianBlur(1))
    return ImageOps.mirror(bg) if mirror else bg


def test_read_card_photo(con):
    """カードを写した写真（JPEG）から 1001 が読める。"""
    assert qr.decode(to_bytes(photo_like(con))) == "1001"


def test_read_png(con):
    """PNG の絵からも読める。"""
    assert qr.decode(to_bytes(photo_like(con), "PNG")) == "1001"


def test_read_mirrored(con):
    # 前のカメラの左右反対の絵でも読める
    """左右が反対の絵（前のカメラは鏡のように写る）でも読める。"""
    assert qr.decode(to_bytes(photo_like(con, mirror=True))) == "1001"


def test_read_tilted(con):
    """カードが15度かたむいていても読める。"""
    assert qr.decode(to_bytes(photo_like(con, angle=15))) == "1001"


def test_no_qr():
    """QR が写っていない絵 → 「読めなかった」（None）。止まらない。"""
    assert qr.decode(to_bytes(Image.new("RGB", (640, 480), "white"))) is None


def test_broken_bytes():
    """こわれたデータ（絵ではないもの）→ 「読めなかった」（None）。止まらない。"""
    assert qr.decode(b"") is None
    assert qr.decode(b"not an image") is None
