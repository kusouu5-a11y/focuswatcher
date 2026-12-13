"""Shared vector eye drawing, app icons, and Windows ICO generation."""

from __future__ import annotations

import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient

from focuswatcher.ui.theme import (
    ACCENT_AMBER,
    ACCENT_DANGER,
    ACCENT_EMERALD,
    SLATE_MOSS,
)

EYE_STATE_COLORS: dict[str, QColor] = {
    "FOCUSED": QColor(ACCENT_EMERALD),
    "DEBOUNCING": QColor(ACCENT_AMBER),
    "CHECKING": QColor(ACCENT_AMBER),
    "WARNING": QColor(ACCENT_DANGER),
    "PAUSED": QColor(SLATE_MOSS),
    "IDLE": QColor(SLATE_MOSS),
    "ERROR": QColor("#FB923C"),
}


def paint_eye_badge(
    painter: QPainter,
    rect: QRectF,
    state: str = "FOCUSED",
    pulse: float = 0.5,
    countdown_ratio: float = 0.0,
) -> None:
    """Paint a refined Impeccable botanical-emerald or state-colored eye badge."""
    painter.setRenderHint(QPainter.Antialiasing, True)
    cx = rect.center().x()
    cy = rect.center().y()
    size = min(rect.width(), rect.height())
    radius = size * 0.43

    accent = EYE_STATE_COLORS.get(state, EYE_STATE_COLORS["FOCUSED"])
    is_muted = state in ("PAUSED", "IDLE")
    is_idle = state == "IDLE"

    # Subtle ambient halo (no harsh neon bloom).
    halo_alpha = int((34 if is_idle else 64) + pulse * (28 if not is_muted else 8))
    halo_color = QColor(accent)
    halo_color.setAlpha(halo_alpha)
    halo = QRadialGradient(QPointF(cx, cy), size * 0.50)
    halo.setColorAt(0.62, halo_color)
    halo.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
    painter.setPen(Qt.NoPen)
    painter.setBrush(halo)
    painter.drawEllipse(QPointF(cx, cy), size * 0.49, size * 0.49)

    # Warm obsidian circular disc with crisp 1px inner-tinted hairline.
    bg_rect = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
    painter.setBrush(QColor(13, 17, 15, 240))
    border_color = QColor(accent)
    border_color.setAlpha(165 if not is_muted else 100)
    painter.setPen(QPen(border_color, max(1.2, size * 0.030)))
    painter.drawEllipse(bg_rect)

    # Subtle inner rim highlight.
    inner_rect = bg_rect.adjusted(1.5, 1.5, -1.5, -1.5)
    painter.setPen(QPen(QColor(255, 255, 255, 20), max(0.8, size * 0.015)))
    painter.setBrush(Qt.NoBrush)
    painter.drawEllipse(inner_rect)

    # Countdown ring during WARNING state.
    if state == "WARNING" and countdown_ratio > 0.0:
        ring_pen = QPen(QColor(ACCENT_DANGER), max(2.2, size * 0.058), Qt.SolidLine, Qt.RoundCap)
        painter.setPen(ring_pen)
        painter.setBrush(Qt.NoBrush)
        span_angle = int(round(-360.0 * max(0.0, min(1.0, countdown_ratio)) * 16))
        painter.drawArc(bg_rect, 90 * 16, span_angle)

    # Almond eye contour.
    eye_w = radius * 1.30
    eye_h = radius * (0.40 if is_muted else 0.76)
    left = QPointF(cx - eye_w * 0.5, cy)
    right = QPointF(cx + eye_w * 0.5, cy)
    top_ctrl1 = QPointF(cx - eye_w * 0.22, cy - eye_h)
    top_ctrl2 = QPointF(cx + eye_w * 0.22, cy - eye_h)
    bot_ctrl1 = QPointF(cx + eye_w * 0.22, cy + eye_h)
    bot_ctrl2 = QPointF(cx - eye_w * 0.22, cy + eye_h)

    eye_path = QPainterPath(left)
    eye_path.cubicTo(top_ctrl1, top_ctrl2, right)
    eye_path.cubicTo(bot_ctrl1, bot_ctrl2, left)

    if is_muted:
        painter.setPen(QPen(QColor("#9AA8A0"), max(1.5, size * 0.036), Qt.SolidLine, Qt.RoundCap))
        painter.setBrush(QColor(26, 34, 30))
        painter.drawPath(eye_path)
        return

    sclera_color = QColor("#EDF2EF") if not is_idle else QColor("#DCE4DF")
    painter.setPen(QPen(QColor(237, 242, 239, 170), max(1.0, size * 0.022)))
    painter.setBrush(sclera_color)
    painter.drawPath(eye_path)

    painter.save()
    painter.setClipPath(eye_path)

    iris_r = radius * (0.37 if not is_idle else 0.34)
    iris_grad = QRadialGradient(QPointF(cx, cy), iris_r)
    if state in ("FOCUSED", "IDLE"):
        iris_grad.setColorAt(0.0, QColor("#6EE7B7"))
        iris_grad.setColorAt(0.65, QColor("#34D399"))
        iris_grad.setColorAt(1.0, QColor("#065F46"))
    else:
        iris_grad.setColorAt(0.0, accent.lighter(130))
        iris_grad.setColorAt(0.68, accent)
        iris_grad.setColorAt(1.0, accent.darker(155))
    painter.setPen(Qt.NoPen)
    painter.setBrush(iris_grad)
    painter.drawEllipse(QPointF(cx, cy), iris_r, iris_r)

    pupil_r = iris_r * 0.46
    painter.setBrush(QColor("#090D0B"))
    painter.drawEllipse(QPointF(cx, cy), pupil_r, pupil_r)

    glint_r = max(1.2, iris_r * 0.22)
    painter.setBrush(QColor(255, 255, 255, 235))
    painter.drawEllipse(QPointF(cx - iris_r * 0.28, cy - iris_r * 0.28), glint_r, glint_r)
    painter.restore()


def render_eye_pixmap(size: int = 64, state: str = "FOCUSED") -> QPixmap:
    """Render the green eye badge to a transparent QPixmap."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    try:
        paint_eye_badge(painter, QRectF(0, 0, size, size), state=state, pulse=0.6)
    finally:
        painter.end()
    return pixmap


def create_app_icon(state: str = "FOCUSED") -> QIcon:
    """Create a multi-resolution QIcon for window titlebars and system tray."""
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128):
        icon.addPixmap(render_eye_pixmap(sz, state=state))
    return icon


def save_app_ico(target_path: Path) -> Path:
    """Write a multi-size Windows .ico containing PNG-encoded green eye frames."""
    sizes = [16, 24, 32, 48, 64, 128, 256]
    frames: list[tuple[int, bytes]] = []
    for sz in sizes:
        pix = render_eye_pixmap(sz, state="FOCUSED")
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        pix.save(buf, "PNG")
        frames.append((sz, bytes(buf.data())))
        buf.close()

    header = struct.pack("<HHH", 0, 1, len(frames))
    directory = bytearray()
    offset = 6 + 16 * len(frames)
    image_data = bytearray()
    for sz, png_bytes in frames:
        dim = 0 if sz >= 256 else sz
        directory.extend(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png_bytes), offset))
        image_data.extend(png_bytes)
        offset += len(png_bytes)

    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(header + bytes(directory) + bytes(image_data))
    return target_path
