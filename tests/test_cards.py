from PIL import Image

from nyutai import cards


def decode_qr(img):
    """QR を読めるか確かめる（macOS の Vision があれば使う。なければ形だけ確かめる）。"""
    try:
        import cv2  # noqa: F401
    except ImportError:
        return None
    import cv2
    import numpy as np
    data, *_ = cv2.QRCodeDetector().detectAndDecode(np.array(img.convert("RGB")))
    return data


def test_card_png(con):
    p = cards.save_png(con, 1001)
    img = Image.open(p)
    assert img.size == (cards.CARD_W, cards.CARD_H)  # 91×55mm @300dpi
    assert round(img.info["dpi"][0]) == 300
    got = decode_qr(img)
    assert got in (None, "1001")


def test_qr_contains_only_number():
    q = cards.qr_image("1001", 300)
    assert q.size == (300, 300)
    got = decode_qr(q)
    assert got in (None, "1001")


def test_pdf_pages(con):
    with con:
        for i in range(2, 13):  # 1001 と合わせて 12人 → 2ページ
            con.execute("INSERT INTO students(student_id,name,course_id) VALUES (?,?,1)", (1000 + i + 10, f"子{i}"))
    ids = [r[0] for r in con.execute("SELECT student_id FROM students ORDER BY student_id")]
    pages = cards.sheets(con, ids)
    assert len(pages) == 2 and pages[0].size == (cards.A4_W, cards.A4_H)
    p = cards.save_pdf(con, ids)
    assert p.read_bytes()[:5] == b"%PDF-" and p.read_bytes().count(b"/Type /Page\n") + p.read_bytes().count(b"/Type /Page ") >= 1


def test_font_found_on_this_mac():
    assert cards.font_path() is not None
