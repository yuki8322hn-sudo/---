"""受付（A1）でカメラから QR を読むテスト（2026-12-03）。

Chrome の「にせのカメラ」を使う：QR カード（1001 たろう）を写した動画（.y4m）をカメラのかわりに流す。
本物のカメラ・iPad での確認は手で行う。
"""
import sys

import numpy as np
import pytest
from playwright.sync_api import expect

from conftest import APP_DIR, App

sys.path.insert(0, str(APP_DIR))


def write_y4m(path, img_rgb: np.ndarray, frames=10):
    """絵を、Chrome のにせカメラが読める y4m（YUV420）の動画にする。"""
    import cv2
    h, w = img_rgb.shape[:2]
    yuv = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2YUV_I420)
    with open(path, "wb") as f:
        f.write(f"YUV4MPEG2 W{w} H{h} F10:1 Ip A1:1 C420jpeg\n".encode())
        for _ in range(frames):
            f.write(b"FRAME\n")
            f.write(yuv.tobytes())


def card_frame(student_id=1001, w=640, h=480):
    """カメラにカードを見せたような絵（灰色の背景に、白いカードと QR）。"""
    from PIL import Image
    from nyutai import cards

    card = Image.new("RGB", (400, 242), "white")
    q = cards.qr_image(str(student_id), 200).convert("RGB")
    card.paste(q, (180, 21))
    bg = Image.new("RGB", (w, h), "#808080")
    bg.paste(card, ((w - card.width) // 2, (h - card.height) // 2))
    return np.array(bg)


@pytest.fixture
def camera_page(playwright, tmp_path):
    video = tmp_path / "card1001.y4m"
    write_y4m(video, card_frame())
    browser = playwright.chromium.launch(channel="chrome", args=[
        "--use-fake-ui-for-media-stream",
        "--use-fake-device-for-media-stream",
        f"--use-file-for-fake-video-capture={video}",
    ])
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="ja-JP", permissions=["camera"])
    page = ctx.new_page()
    yield page
    ctx.close()
    browser.close()


def test_camera_reads_card(server, camera_page):
    """カメラにカードを見せるだけで入室になる（番号は打たない）。"""
    url, data = server
    app = App(camera_page, data)
    app.open(url)
    app.see("たろうさん")  # カメラの映像から読めた
    app.see("入室しました")
    app.back_to_reception()
    # 受付にもどっても、同じカードをすぐまた読まない（8秒待つ）。読んでも1分以内なので記録はふえない
    camera_page.wait_for_timeout(3000)
    assert [a["kind"] for a in app.attendances(1001)] == ["in"]
    expect(camera_page.get_by_text("カメラが つかえません")).to_have_count(0)
