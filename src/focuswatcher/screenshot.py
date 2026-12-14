"""In-memory window screenshot capture for on-demand AI proof checks."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QBuffer, QIODevice, QRect, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QScreen


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def _get_window_rect(hwnd: int) -> QRect | None:
    user32 = ctypes.windll.user32
    if not hwnd:
        return None
    try:
        if user32.IsIconic(hwnd):
            return None
    except Exception:
        pass
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    w = rect.right - rect.left
    h = rect.bottom - rect.top
    if w <= 20 or h <= 20:
        return None
    return QRect(rect.left, rect.top, w, h)


def _get_monitor_rect_for_hwnd(hwnd: int) -> QRect | None:
    user32 = ctypes.windll.user32
    try:
        hmon = user32.MonitorFromWindow(hwnd, 0)  # MONITOR_DEFAULTTONULL
        if not hmon:
            return None
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            return None
        rc = info.rcMonitor
        return QRect(rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top)
    except Exception:
        return None


def _screen_physical_rect(screen: QScreen) -> QRect:
    """Compute a QScreen's physical virtual-desktop rectangle from its DIP geometry and DPR."""
    geom = screen.geometry()
    dpr = float(screen.devicePixelRatio() or 1.0)
    return QRect(
        geom.x(),
        geom.y(),
        max(1, int(round(geom.width() * dpr))),
        max(1, int(round(geom.height() * dpr))),
    )


def _find_target_screen(
    hwnd: int, target_phys: QRect, screens: list[QScreen]
) -> tuple[QScreen, QRect] | None:
    best_screen: QScreen | None = None
    best_rect: QRect | None = None
    best_area = 0

    for screen in screens:
        phys_rect = _screen_physical_rect(screen)
        inter = target_phys.intersected(phys_rect)
        if inter.width() >= 20 and inter.height() >= 20:
            area = inter.width() * inter.height()
            if area > best_area:
                best_area = area
                best_screen = screen
                best_rect = phys_rect

    if best_screen is not None and best_rect is not None:
        return best_screen, best_rect

    # Fallback: match Win32 HMONITOR physical rect if Qt virtual-screen origin differs.
    mon_phys = _get_monitor_rect_for_hwnd(hwnd)
    if mon_phys is None or not target_phys.intersects(mon_phys):
        return None

    for screen in screens:
        phys_rect = _screen_physical_rect(screen)
        if abs(phys_rect.width() - mon_phys.width()) <= 2 and abs(phys_rect.height() - mon_phys.height()) <= 2:
            if abs(phys_rect.x() - mon_phys.x()) <= 2 and abs(phys_rect.y() - mon_phys.y()) <= 2:
                return screen, mon_phys
    for screen in screens:
        phys_rect = _screen_physical_rect(screen)
        if abs(phys_rect.width() - mon_phys.width()) <= 2 and abs(phys_rect.height() - mon_phys.height()) <= 2:
            return screen, mon_phys
    return None


def capture_window_jpeg(hwnd: int, max_width: int = 1280, quality: int = 75) -> bytes:
    """Capture the target window across monitors/DPI directly into RAM JPEG bytes."""
    target_phys = _get_window_rect(hwnd)
    if target_phys is None:
        return b""

    screens = list(QGuiApplication.screens() or [])
    if not screens:
        primary = QGuiApplication.primaryScreen()
        if primary is None:
            return b""
        screens = [primary]

    matched = _find_target_screen(hwnd, target_phys, screens)
    if matched is None:
        return b""

    screen, screen_phys = matched
    geom = screen.geometry()
    dpr = float(screen.devicePixelRatio() or 1.0)

    # Map Win32 physical GetWindowRect coordinates into the target QScreen's local DIP space.
    target_local_dip = QRectF(
        (target_phys.x() - screen_phys.x()) / dpr,
        (target_phys.y() - screen_phys.y()) / dpr,
        target_phys.width() / dpr,
        target_phys.height() / dpr,
    )
    screen_local_dip = QRectF(0.0, 0.0, float(geom.width()), float(geom.height()))
    cropped_dip = target_local_dip.intersected(screen_local_dip)
    if cropped_dip.width() < 20.0 or cropped_dip.height() < 20.0:
        return b""

    full_pixmap = screen.grabWindow(0)
    if full_pixmap.isNull():
        return b""

    pix_scale_x = full_pixmap.width() / max(1.0, float(geom.width()))
    pix_scale_y = full_pixmap.height() / max(1.0, float(geom.height()))
    rel_x = max(0, int(round(cropped_dip.x() * pix_scale_x)))
    rel_y = max(0, int(round(cropped_dip.y() * pix_scale_y)))
    rel_w = min(full_pixmap.width() - rel_x, max(1, int(round(cropped_dip.width() * pix_scale_x))))
    rel_h = min(full_pixmap.height() - rel_y, max(1, int(round(cropped_dip.height() * pix_scale_y))))
    if rel_w < 20 or rel_h < 20:
        return b""

    cropped = full_pixmap.copy(rel_x, rel_y, rel_w, rel_h)
    if cropped.isNull():
        return b""

    if cropped.width() > max_width:
        cropped = cropped.scaledToWidth(max_width, Qt.SmoothTransformation)

    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    try:
        cropped.save(buf, "JPG", quality)
        return bytes(buf.data())
    finally:
        buf.close()
