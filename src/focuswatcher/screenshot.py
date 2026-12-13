"""In-memory window screenshot capture for on-demand AI proof checks."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QBuffer, QIODevice, QRect, Qt
from PySide6.QtGui import QGuiApplication


def _get_window_rect(hwnd: int) -> QRect | None:
    rect = wintypes.RECT()
    if not hwnd or not ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    w = rect.right - rect.left
    h = rect.bottom - rect.top
    if w <= 20 or h <= 20:
        return None
    return QRect(rect.left, rect.top, w, h)


def capture_window_jpeg(hwnd: int, max_width: int = 1280, quality: int = 75) -> bytes:
    """Capture the target window (or primary screen fallback) directly into RAM JPEG bytes."""
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        return b""

    full_pixmap = screen.grabWindow(0)
    if full_pixmap.isNull():
        return b""

    screen_geom = screen.geometry()
    dpr = full_pixmap.devicePixelRatio() or 1.0
    target_rect = _get_window_rect(hwnd)
    if target_rect is not None:
        cropped_logical = target_rect.intersected(screen_geom)
        if cropped_logical.width() >= 100 and cropped_logical.height() >= 100:
            rel_x = int((cropped_logical.x() - screen_geom.x()) * dpr)
            rel_y = int((cropped_logical.y() - screen_geom.y()) * dpr)
            rel_w = int(cropped_logical.width() * dpr)
            rel_h = int(cropped_logical.height() * dpr)
            crop = full_pixmap.copy(rel_x, rel_y, rel_w, rel_h)
            if not crop.isNull():
                full_pixmap = crop

    if full_pixmap.width() > max_width:
        full_pixmap = full_pixmap.scaledToWidth(max_width, Qt.SmoothTransformation)

    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    try:
        full_pixmap.save(buf, "JPG", quality)
        return bytes(buf.data())
    finally:
        buf.close()
