"""カメラの絵から QR を読む（F-01）。

- カメラ（flet-camera）から来た JPEG／PNG の bytes を受け取り、QR の中身（生徒番号の文字）を返す。
- 読めなければ None。番号として正しいかどうかは reception.scan が確かめる。
- OpenCV（cv2.QRCodeDetector）を使う。Flet の iPad・Android 用の部品置き場にもある。
- 前のカメラは左右が反対の絵になることがあるので、読めなければ左右を反対にしてもう一度読む。
"""

from __future__ import annotations

import cv2
import numpy as np

_detector = cv2.QRCodeDetector()

# 大きすぎる絵は小さくしてから読む（タブレットで速くするため）
MAX_SIDE = 960


def _to_gray(data: bytes) -> np.ndarray | None:
    if not data:
        return None
    buf = np.frombuffer(bytes(data), dtype=np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
    if img is None:
        return None
    h, w = img.shape[:2]
    side = max(h, w)
    if side > MAX_SIDE:
        r = MAX_SIDE / side
        img = cv2.resize(img, (int(w * r), int(h * r)), interpolation=cv2.INTER_AREA)
    return img


def _read(img: np.ndarray) -> str | None:
    try:
        text, *_ = _detector.detectAndDecode(img)
    except cv2.error:
        return None
    text = (text or "").strip()
    return text or None


def decode(data: bytes) -> str | None:
    """絵の bytes から QR の中身を読む。読めなければ None。"""
    img = _to_gray(data)
    if img is None:
        return None
    return _read(img) or _read(cv2.flip(img, 1))
