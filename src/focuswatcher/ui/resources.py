"""Shared vector eye drawing, smooth 60fps animation frames, app icons, and ICO generation."""

from __future__ import annotations

import math
import struct
from pathlib import Path
from typing import Optional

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


def _build_eye_path(ecx: float, ecy: float, eye_w: float, eye_h: float) -> QPainterPath:
    left = QPointF(ecx - eye_w * 0.5, ecy)
    right = QPointF(ecx + eye_w * 0.5, ecy)
    path = QPainterPath(left)
    path.cubicTo(
        QPointF(ecx - eye_w * 0.22, ecy - eye_h),
        QPointF(ecx + eye_w * 0.22, ecy - eye_h),
        right,
    )
    path.cubicTo(
        QPointF(ecx + eye_w * 0.22, ecy + eye_h),
        QPointF(ecx - eye_w * 0.22, ecy + eye_h),
        left,
    )
    return path


def paint_eye_badge(
    painter: QPainter,
    rect: QRectF,
    state: str = "FOCUSED",
    pulse: float = 0.5,
    countdown_ratio: float = 0.0,
    lid_open: Optional[float] = None,
    spinner_alpha: float = 0.0,
    spinner_angle: float = 0.0,
    alert_alpha: float = 0.0,
    jitter_x: float = 0.0,
    jitter_y: float = 0.0,
    glitch_strength: float = 0.0,
    accent_override: Optional[QColor] = None,
) -> None:
    """Paint an animated botanical-emerald or state-colored eye badge."""
    painter.setRenderHint(QPainter.Antialiasing, True)
    cx = rect.center().x()
    cy = rect.center().y()
    size = min(rect.width(), rect.height())
    radius = size * 0.43

    accent = QColor(accent_override) if accent_override is not None else QColor(
        EYE_STATE_COLORS.get(state, EYE_STATE_COLORS["FOCUSED"])
    )
    is_inactive = state in ("PAUSED", "IDLE")
    if lid_open is None:
        lid_open = 0.0 if is_inactive else 1.0
    lid_open = max(0.0, min(1.0, float(lid_open)))
    spinner_alpha = max(0.0, min(1.0, float(spinner_alpha)))
    alert_alpha = max(0.0, min(1.0, float(alert_alpha)))
    glitch_strength = max(0.0, min(1.0, float(glitch_strength)))

    # Subtle ambient halo (scaled gently by lid openness).
    halo_alpha = int((24 if is_inactive else 42 + 24 * lid_open) + pulse * (24 if not is_inactive else 6))
    halo_color = QColor(accent)
    halo_color.setAlpha(halo_alpha)
    halo = QRadialGradient(QPointF(cx, cy), size * 0.50)
    halo.setColorAt(0.62, halo_color)
    halo.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
    painter.setPen(Qt.NoPen)
    painter.setBrush(halo)
    painter.drawEllipse(QPointF(cx, cy), size * 0.49, size * 0.49)

    # Warm obsidian circular disc with crisp 1px border.
    bg_rect = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
    painter.setBrush(QColor(13, 17, 15, 240))
    border_color = QColor(accent)
    border_color.setAlpha(175 if not is_inactive else 110)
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

    # Clip internal eye + glitch artifacts cleanly inside the circular disc.
    badge_clip = QPainterPath()
    badge_clip.addEllipse(inner_rect)
    painter.save()
    painter.setClipPath(badge_clip)

    ecx = cx + jitter_x
    ecy = cy + jitter_y
    eye_w = radius * 1.30

    if lid_open <= 0.04:
        left = QPointF(ecx - eye_w * 0.5, ecy)
        right = QPointF(ecx + eye_w * 0.5, ecy)
        sleep_path = QPainterPath(left)
        sleep_path.cubicTo(
            QPointF(ecx - eye_w * 0.22, ecy + radius * 0.24),
            QPointF(ecx + eye_w * 0.22, ecy + radius * 0.24),
            right,
        )
        lid_pen = QPen(QColor("#8C9A92"), max(1.7, size * 0.036), Qt.SolidLine, Qt.RoundCap)
        painter.setPen(lid_pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(sleep_path)
        painter.restore()
        return

    eye_h = radius * (0.05 + 0.72 * lid_open)
    eye_path = _build_eye_path(ecx, ecy, eye_w, eye_h)

    # Chromatic ghost slices behind the eye during brief warning glitch bursts.
    if glitch_strength > 0.05:
        ghost_dx = 2.4 * glitch_strength
        cyan_ghost = _build_eye_path(ecx - ghost_dx, ecy - 0.5 * glitch_strength, eye_w, eye_h)
        red_ghost = _build_eye_path(ecx + ghost_dx, ecy + 0.5 * glitch_strength, eye_w, eye_h)
        painter.setPen(QPen(QColor(56, 189, 248, int(95 * glitch_strength)), max(1.0, size * 0.024)))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(cyan_ghost)
        painter.setPen(QPen(QColor(248, 113, 113, int(120 * glitch_strength)), max(1.0, size * 0.024)))
        painter.drawPath(red_ghost)

    sclera_color = QColor("#EDF2EF") if not is_inactive else QColor("#CBD5CE")
    painter.setPen(QPen(QColor(237, 242, 239, 175), max(1.0, size * 0.022)))
    painter.setBrush(sclera_color)
    painter.drawPath(eye_path)

    # Clip iris and pupil cleanly inside animated eyelid contour.
    painter.save()
    painter.setClipPath(eye_path)

    iris_r = radius * 0.37
    iris_grad = QRadialGradient(QPointF(ecx, ecy), iris_r)
    iris_grad.setColorAt(0.0, accent.lighter(132))
    iris_grad.setColorAt(0.68, accent)
    iris_grad.setColorAt(1.0, accent.darker(155))
    painter.setPen(Qt.NoPen)
    painter.setBrush(iris_grad)
    painter.drawEllipse(QPointF(ecx, ecy), iris_r, iris_r)

    special_pupil = max(spinner_alpha, alert_alpha)
    pupil_r = iris_r * (0.46 + 0.16 * special_pupil)
    pupil_alpha = int(255 * (1.0 - 0.12 * spinner_alpha))
    painter.setBrush(QColor(9, 13, 11, pupil_alpha))
    painter.drawEllipse(QPointF(ecx, ecy), pupil_r, pupil_r)

    if special_pupil < 0.98:
        glint_r = max(1.2, iris_r * 0.22)
        glint_alpha = int(235 * (1.0 - special_pupil))
        painter.setBrush(QColor(255, 255, 255, glint_alpha))
        painter.drawEllipse(QPointF(ecx - iris_r * 0.28, ecy - iris_r * 0.28), glint_r, glint_r)

    # Dotted loading spinner inside the pupil while AI thinks.
    if spinner_alpha > 0.02:
        num_dots = 8
        orbit_r = pupil_r * 0.56
        for i in range(num_dots):
            theta = spinner_angle - (i * 2.0 * math.pi / num_dots)
            px = ecx + orbit_r * math.cos(theta)
            py = ecy + orbit_r * math.sin(theta)
            trail_factor = 1.0 - (i / num_dots) * 0.82
            dot_r = max(0.9, iris_r * (0.065 + 0.075 * trail_factor))
            dot_color = QColor("#FEF3C7")
            dot_color.setAlpha(int(255 * trail_factor * spinner_alpha))
            painter.setBrush(dot_color)
            painter.drawEllipse(QPointF(px, py), dot_r, dot_r)

    # Glowing red exclamation mark inside the pupil during WARNING.
    if alert_alpha > 0.02:
        bang_color = QColor("#FF4D5A")
        bang_color.setAlpha(int(255 * alert_alpha))
        stem_pen = QPen(bang_color, max(1.9, pupil_r * 0.34), Qt.SolidLine, Qt.RoundCap)
        painter.setPen(stem_pen)
        painter.drawLine(
            QPointF(ecx, ecy - pupil_r * 0.54),
            QPointF(ecx, ecy + pupil_r * 0.08),
        )
        painter.setPen(Qt.NoPen)
        painter.setBrush(bang_color)
        dot_r = max(1.0, pupil_r * 0.18)
        painter.drawEllipse(QPointF(ecx, ecy + pupil_r * 0.45), dot_r, dot_r)

    painter.restore()

    # Thin scanline glitch bars across the badge during glitch bursts.
    if glitch_strength > 0.05:
        painter.setPen(Qt.NoPen)
        bar_h = max(1.2, size * 0.022)
        bar1_y = cy - radius * 0.35 + jitter_y * 1.4
        bar2_y = cy + radius * 0.28 - jitter_y * 1.2
        painter.setBrush(QColor(255, 95, 110, int(120 * glitch_strength)))
        painter.drawRect(QRectF(cx - radius, bar1_y, radius * 2, bar_h))
        painter.setBrush(QColor(237, 242, 239, int(85 * glitch_strength)))
        painter.drawRect(QRectF(cx - radius, bar2_y, radius * 2, bar_h * 0.8))

    painter.restore()


def render_eye_pixmap(size: int = 64, state: str = "FOCUSED") -> QPixmap:
    """Render the eye badge to a transparent QPixmap."""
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
