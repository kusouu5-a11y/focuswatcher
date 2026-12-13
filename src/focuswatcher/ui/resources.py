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
    del jitter_x, jitter_y, glitch_strength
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
    border_color.setAlpha(185 if not is_inactive else 110)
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

    eye_w = radius * 1.30

    if lid_open <= 0.04:
        left = QPointF(cx - eye_w * 0.5, cy)
        right = QPointF(cx + eye_w * 0.5, cy)
        sleep_path = QPainterPath(left)
        sleep_path.cubicTo(
            QPointF(cx - eye_w * 0.22, cy + radius * 0.24),
            QPointF(cx + eye_w * 0.22, cy + radius * 0.24),
            right,
        )
        lid_pen = QPen(QColor("#8C9A92"), max(1.7, size * 0.036), Qt.SolidLine, Qt.RoundCap)
        painter.setPen(lid_pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(sleep_path)
        return

    eye_h = radius * (0.05 + 0.72 * lid_open)
    eye_path = _build_eye_path(cx, cy, eye_w, eye_h)

    sclera_color = QColor("#EDF2EF") if not is_inactive else QColor("#CBD5CE")
    painter.setPen(QPen(QColor(237, 242, 239, 175), max(1.0, size * 0.022)))
    painter.setBrush(sclera_color)
    painter.drawPath(eye_path)

    # Clip iris and pupil cleanly inside animated eyelid contour.
    painter.save()
    painter.setClipPath(eye_path)

    iris_r = radius * 0.37
    iris_grad = QRadialGradient(QPointF(cx, cy), iris_r)
    iris_grad.setColorAt(0.0, accent.lighter(132))
    iris_grad.setColorAt(0.68, accent)
    iris_grad.setColorAt(1.0, accent.darker(155))
    painter.setPen(Qt.NoPen)
    painter.setBrush(iris_grad)
    painter.drawEllipse(QPointF(cx, cy), iris_r, iris_r)

    special_pupil = max(spinner_alpha, alert_alpha)
    pupil_r = iris_r * (0.46 + 0.16 * special_pupil)
    pupil_alpha = int(255 * (1.0 - 0.12 * spinner_alpha))
    painter.setBrush(QColor(9, 13, 11, pupil_alpha))
    painter.drawEllipse(QPointF(cx, cy), pupil_r, pupil_r)

    if special_pupil < 0.98:
        glint_r = max(1.2, iris_r * 0.22)
        glint_alpha = int(235 * (1.0 - special_pupil))
        painter.setBrush(QColor(255, 255, 255, glint_alpha))
        painter.drawEllipse(QPointF(cx - iris_r * 0.28, cy - iris_r * 0.28), glint_r, glint_r)

    # Dotted loading spinner inside the pupil while AI thinks.
    if spinner_alpha > 0.02:
        num_dots = 8
        orbit_r = pupil_r * 0.56
        for i in range(num_dots):
            theta = spinner_angle - (i * 2.0 * math.pi / num_dots)
            px = cx + orbit_r * math.cos(theta)
            py = cy + orbit_r * math.sin(theta)
            trail_factor = 1.0 - (i / num_dots) * 0.82
            dot_r = max(0.9, iris_r * (0.065 + 0.075 * trail_factor))
            dot_color = QColor("#FEF3C7")
            dot_color.setAlpha(int(255 * trail_factor * spinner_alpha))
            painter.setBrush(dot_color)
            painter.drawEllipse(QPointF(px, py), dot_r, dot_r)

    # Glowing red exclamation mark inside the pupil during WARNING.
    if alert_alpha > 0.02:
        glow_r = pupil_r * 0.88
        bang_glow = QRadialGradient(QPointF(cx, cy), glow_r)
        bang_glow.setColorAt(0.0, QColor(255, 92, 104, int((65 + 45 * pulse) * alert_alpha)))
        bang_glow.setColorAt(1.0, QColor(255, 92, 104, 0))
        painter.setBrush(bang_glow)
        painter.drawEllipse(QPointF(cx, cy), glow_r, glow_r)

        bang_color = QColor("#FF5C68").lighter(int(100 + 18 * pulse))
        bang_color.setAlpha(int(255 * alert_alpha))
        stem_pen = QPen(bang_color, max(1.9, pupil_r * 0.34), Qt.SolidLine, Qt.RoundCap)
        painter.setPen(stem_pen)
        painter.drawLine(
            QPointF(cx, cy - pupil_r * 0.54),
            QPointF(cx, cy + pupil_r * 0.08),
        )
        painter.setPen(Qt.NoPen)
        painter.setBrush(bang_color)
        dot_r = max(1.0, pupil_r * 0.18)
        painter.drawEllipse(QPointF(cx, cy + pupil_r * 0.45), dot_r, dot_r)

    painter.restore()


def paint_eye_glitched(
    painter: QPainter,
    canvas_rect: QRectF,
    badge_rect: QRectF,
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
    glitch_seed: int = 0,
    shockwave: float = 0.0,
    accent_override: Optional[QColor] = None,
) -> None:
    """Render the eye badge with crisp whole-badge shake, radar shockwave ring, and clean micro-echo."""
    del glitch_seed
    painter.setRenderHint(QPainter.Antialiasing, True)
    shifted_badge = badge_rect.translated(jitter_x, jitter_y)
    cx = shifted_badge.center().x()
    cy = shifted_badge.center().y()
    size = min(shifted_badge.width(), shifted_badge.height())
    base_radius = size * 0.43

    # Expanding red alarm shockwave ring radiating outside the badge.
    if state == "WARNING" and alert_alpha > 0.1:
        sw = max(0.0, min(1.0, float(shockwave)))
        ring_r = base_radius + sw * 10.5
        ring_alpha = int((1.0 - sw) ** 1.4 * 175 * alert_alpha)
        if ring_alpha > 4:
            sw_pen = QPen(QColor(248, 113, 113, ring_alpha), max(1.2, 2.4 * (1.0 - sw * 0.5)))
            painter.setPen(sw_pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(QPointF(cx, cy), ring_r, ring_r)

    # Subtle, ultra-clean whole-badge echo only on snappy twitch peaks (no torn pixels).
    if glitch_strength > 0.2:
        cw = max(1, int(round(canvas_rect.width())))
        ch = max(1, int(round(canvas_rect.height())))
        base_pix = QPixmap(cw, ch)
        base_pix.fill(Qt.transparent)
        buf_painter = QPainter(base_pix)
        try:
            local_rect = QRectF(
                shifted_badge.x() - canvas_rect.x(),
                shifted_badge.y() - canvas_rect.y(),
                shifted_badge.width(),
                shifted_badge.height(),
            )
            paint_eye_badge(
                buf_painter,
                local_rect,
                state=state,
                pulse=pulse,
                countdown_ratio=countdown_ratio,
                lid_open=lid_open,
                spinner_alpha=spinner_alpha,
                spinner_angle=spinner_angle,
                alert_alpha=alert_alpha,
                accent_override=accent_override,
            )
        finally:
            buf_painter.end()

        ox = canvas_rect.x()
        oy = canvas_rect.y()
        echo_dx = 1.9 * glitch_strength
        painter.save()
        painter.setOpacity(0.22 * glitch_strength)
        painter.drawPixmap(QPointF(ox - echo_dx, oy), base_pix)
        painter.drawPixmap(QPointF(ox + echo_dx, oy), base_pix)
        painter.restore()
        painter.drawPixmap(QPointF(ox, oy), base_pix)
        return

    paint_eye_badge(
        painter,
        shifted_badge,
        state=state,
        pulse=pulse,
        countdown_ratio=countdown_ratio,
        lid_open=lid_open,
        spinner_alpha=spinner_alpha,
        spinner_angle=spinner_angle,
        alert_alpha=alert_alpha,
        accent_override=accent_override,
    )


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
