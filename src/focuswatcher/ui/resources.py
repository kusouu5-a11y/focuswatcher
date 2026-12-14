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


def _build_eye_path(
    ecx: float,
    ecy: float,
    eye_w: float,
    eye_h: float,
    angry_amount: float = 0.0,
    sleepy_amount: float = 0.0,
) -> QPainterPath:
    a = max(0.0, min(1.0, float(angry_amount)))
    s = max(0.0, min(1.0, float(sleepy_amount)))
    corner_lift = eye_h * 0.24 * a
    corner_y = ecy - corner_lift
    top_ctrl_y = (ecy - eye_h) + eye_h * (0.88 * a + 0.62 * s)
    bot_ctrl_y = ecy + eye_h * (1.0 - 0.04 * a - 0.08 * s)

    left = QPointF(ecx - eye_w * 0.5, corner_y)
    right = QPointF(ecx + eye_w * 0.5, corner_y)
    path = QPainterPath(left)
    path.cubicTo(
        QPointF(ecx - eye_w * 0.22, top_ctrl_y),
        QPointF(ecx + eye_w * 0.22, top_ctrl_y),
        right,
    )
    path.cubicTo(
        QPointF(ecx + eye_w * 0.22, bot_ctrl_y),
        QPointF(ecx - eye_w * 0.22, bot_ctrl_y),
        left,
    )
    return path


def _build_star_path(cx: float, cy: float, outer_r: float, inner_r: float, points: int = 5, angle_offset: float = 0.0) -> QPainterPath:
    path = QPainterPath()
    total = points * 2
    for i in range(total):
        theta = -math.pi * 0.5 + angle_offset + (i * math.pi / points)
        r = outer_r if i % 2 == 0 else inner_r
        pt = QPointF(cx + r * math.cos(theta), cy + r * math.sin(theta))
        if i == 0:
            path.moveTo(pt)
        else:
            path.lineTo(pt)
    path.closeSubpath()
    return path


def _draw_sparkle(painter: QPainter, cx: float, cy: float, r: float, color: QColor) -> None:
    path = _build_star_path(cx, cy, r, r * 0.28, points=4)
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    painter.drawPath(path)


def _lerp_qcolor(c1: QColor, c2: QColor, t: float) -> QColor:
    f = max(0.0, min(1.0, float(t)))
    return QColor(
        int(round(c1.red() + (c2.red() - c1.red()) * f)),
        int(round(c1.green() + (c2.green() - c1.green()) * f)),
        int(round(c1.blue() + (c2.blue() - c1.blue()) * f)),
        int(round(c1.alpha() + (c2.alpha() - c1.alpha()) * f)),
    )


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
    angry_amount: float = 0.0,
    look_x: float = 0.0,
    look_y: float = 0.0,
    sleepy_amount: float = 0.0,
    dizzy_amount: float = 0.0,
    dizzy_angle: float = 0.0,
    star_alpha: float = 0.0,
    star_phase: float = 0.0,
    scared_amount: float = 0.0,
    ko_amount: float = 0.0,
) -> None:
    """Paint an animated botanical-emerald or state-colored eye badge."""
    del jitter_x, jitter_y, glitch_strength
    painter.setRenderHint(QPainter.Antialiasing, True)
    cx = rect.center().x()
    cy = rect.center().y()
    size = min(rect.width(), rect.height())
    radius = size * 0.43

    angry_a = max(0.0, min(1.0, float(angry_amount)))
    sleepy_a = max(0.0, min(1.0, float(sleepy_amount)))
    dizzy_a = max(0.0, min(1.0, float(dizzy_amount)))
    star_a = max(0.0, min(1.0, float(star_alpha)))
    scared_a = max(0.0, min(1.0, float(scared_amount)))
    ko_a = max(0.0, min(1.0, float(ko_amount)))

    base_accent = QColor(accent_override) if accent_override is not None else QColor(
        EYE_STATE_COLORS.get(state, EYE_STATE_COLORS["FOCUSED"])
    )
    accent = _lerp_qcolor(base_accent, QColor("#EF4444"), angry_a) if angry_a > 0.0 else base_accent
    if scared_a > 0.0:
        accent = _lerp_qcolor(accent, QColor("#F59E0B"), scared_a * 0.72)
    if ko_a > 0.0:
        accent = _lerp_qcolor(accent, QColor("#F87171"), ko_a * 0.75)
    if star_a > 0.0:
        accent = _lerp_qcolor(accent, QColor("#FBBF24"), star_a)

    is_inactive = state in ("PAUSED", "IDLE")
    effective_active = (not is_inactive) or angry_a > 0.05 or scared_a > 0.05 or ko_a > 0.05 or dizzy_a > 0.05
    if lid_open is None:
        lid_open = 0.0 if is_inactive else 1.0
    lid_open = max(0.0, min(1.0, float(lid_open)))
    spinner_alpha = max(0.0, min(1.0, float(spinner_alpha)))
    alert_alpha = max(0.0, min(1.0, float(alert_alpha)))

    # Subtle ambient halo (scaled gently by lid openness).
    halo_alpha = int((24 if not effective_active else 42 + 24 * lid_open) + pulse * (24 if effective_active else 6))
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
    border_color.setAlpha(185 if effective_active else 110)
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
    eye_path = _build_eye_path(cx, cy, eye_w, eye_h, angry_amount=angry_a, sleepy_amount=sleepy_a)

    sclera_boost = 1.0 if effective_active else angry_a
    sclera_color = _lerp_qcolor(QColor("#CBD5CE"), QColor("#EDF2EF"), sclera_boost)
    if scared_a > 0.05:
        sclera_color = _lerp_qcolor(sclera_color, QColor("#FEF9C3"), scared_a * 0.45)
    sclera_border = _lerp_qcolor(QColor(237, 242, 239, 175), QColor(248, 113, 113, 215), max(angry_a, ko_a * 0.8))
    if star_a > 0.05:
        sclera_border = _lerp_qcolor(sclera_border, QColor(251, 191, 36, 225), star_a)
    painter.setPen(QPen(sclera_border, max(1.0, size * 0.022)))
    painter.setBrush(sclera_color)
    painter.drawPath(eye_path)

    # Subtle curved furrowed brow crease just above center lid during angry glare.
    if angry_a > 0.05 and lid_open > 0.2:
        brow_w = eye_w * 0.36
        brow_path = QPainterPath(QPointF(cx - brow_w * 0.5, cy - eye_h * 0.58))
        brow_path.quadTo(
            QPointF(cx, cy - eye_h * 0.24),
            QPointF(cx + brow_w * 0.5, cy - eye_h * 0.58),
        )
        brow_pen = QPen(
            QColor(248, 113, 113, int(225 * angry_a)),
            max(1.3, size * 0.028),
            Qt.SolidLine,
            Qt.RoundCap,
        )
        painter.setPen(brow_pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(brow_path)

    # High worried eyebrows + blue cartoon sweat drop when startled/scared.
    if scared_a > 0.05 and lid_open > 0.2:
        sc_pen = QPen(
            QColor(253, 230, 138, int(220 * scared_a)),
            max(1.3, size * 0.026),
            Qt.SolidLine,
            Qt.RoundCap,
        )
        painter.setPen(sc_pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawLine(
            QPointF(cx - eye_w * 0.34, cy - eye_h * 0.72),
            QPointF(cx - eye_w * 0.10, cy - eye_h * 0.92),
        )
        painter.drawLine(
            QPointF(cx + eye_w * 0.10, cy - eye_h * 0.92),
            QPointF(cx + eye_w * 0.34, cy - eye_h * 0.72),
        )
        # Sweat drop upper-right temple
        sx = cx + radius * 0.62
        sy = cy - radius * 0.54
        drop_r = max(1.8, size * 0.042)
        drop = QPainterPath(QPointF(sx, sy - drop_r * 1.45))
        drop.quadTo(QPointF(sx + drop_r, sy + drop_r * 0.3), QPointF(sx, sy + drop_r))
        drop.quadTo(QPointF(sx - drop_r, sy + drop_r * 0.3), QPointF(sx, sy - drop_r * 1.45))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(96, 165, 250, int(235 * scared_a)))
        painter.drawPath(drop)

    # Clip iris and pupil cleanly inside animated eyelid contour.
    painter.save()
    painter.setClipPath(eye_path)

    dx = max(-1.35, min(1.35, float(look_x))) * eye_w * 0.14
    dy = max(-1.35, min(1.35, float(look_y))) * eye_h * 0.24
    iris_cx = cx + dx
    iris_cy = cy + eye_h * 0.10 * angry_a + dy
    iris_r = radius * (0.37 - 0.03 * angry_a - 0.04 * scared_a)

    iris_grad = QRadialGradient(QPointF(iris_cx, iris_cy), iris_r)
    iris_grad.setColorAt(0.0, accent.lighter(132))
    iris_grad.setColorAt(0.68, accent)
    iris_grad.setColorAt(1.0, accent.darker(155))
    painter.setPen(Qt.NoPen)
    painter.setBrush(iris_grad)
    painter.drawEllipse(QPointF(iris_cx, iris_cy), iris_r, iris_r)

    if ko_a > 0.35:
        # Cartoon KO '×' pupil
        painter.setBrush(QColor(9, 13, 11, int(215 * ko_a)))
        painter.drawEllipse(QPointF(iris_cx, iris_cy), iris_r * 0.56, iris_r * 0.56)
        arm = iris_r * 0.42
        x_pen = QPen(QColor(248, 113, 113, int(255 * ko_a)), max(1.8, iris_r * 0.24), Qt.SolidLine, Qt.RoundCap)
        painter.setPen(x_pen)
        painter.drawLine(QPointF(iris_cx - arm, iris_cy - arm), QPointF(iris_cx + arm, iris_cy + arm))
        painter.drawLine(QPointF(iris_cx - arm, iris_cy + arm), QPointF(iris_cx + arm, iris_cy - arm))
    elif dizzy_a > 0.25:
        # Rotating dizzy spiral pupil
        spiral_r = iris_r * 0.72
        spiral = QPainterPath()
        steps = 36
        max_theta = 3.2 * math.pi
        for i in range(steps + 1):
            frac = i / steps
            theta = dizzy_angle + frac * max_theta
            sr = frac * spiral_r
            pt = QPointF(iris_cx + sr * math.cos(theta), iris_cy + sr * math.sin(theta))
            if i == 0:
                spiral.moveTo(pt)
            else:
                spiral.lineTo(pt)
        sp_pen = QPen(QColor(9, 13, 11, int(245 * dizzy_a)), max(1.6, iris_r * 0.20), Qt.SolidLine, Qt.RoundCap)
        painter.setPen(sp_pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(spiral)
    elif star_a > 0.25:
        # Golden star pupil for 60-minute focus streak milestone
        star_p_r = iris_r * 0.64
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(9, 13, 11, int(235 * star_a)))
        painter.drawEllipse(QPointF(iris_cx, iris_cy), star_p_r * 0.92, star_p_r * 0.92)
        star_path = _build_star_path(
            iris_cx,
            iris_cy,
            star_p_r * 0.88,
            star_p_r * 0.40,
            points=5,
            angle_offset=0.22 * math.sin(star_phase * 2.0),
        )
        painter.setPen(QPen(QColor(180, 83, 9, int(210 * star_a)), max(0.8, size * 0.014)))
        painter.setBrush(QColor(253, 224, 71, int(255 * star_a)))
        painter.drawPath(star_path)
    else:
        special_pupil = max(spinner_alpha, alert_alpha)
        pupil_r = iris_r * (0.46 + 0.16 * special_pupil) * (1.0 - 0.66 * scared_a)
        pupil_alpha = int(255 * (1.0 - 0.12 * spinner_alpha))
        painter.setBrush(QColor(9, 13, 11, pupil_alpha))
        if angry_a > 0.02:
            slit_rx = pupil_r * (1.0 - 0.45 * angry_a)
            slit_ry = iris_r * (0.46 + 0.54 * angry_a)
            if angry_a >= 0.35:
                slit_path = QPainterPath(QPointF(iris_cx, iris_cy - slit_ry))
                slit_path.quadTo(
                    QPointF(iris_cx + slit_rx * 1.45, iris_cy),
                    QPointF(iris_cx, iris_cy + slit_ry),
                )
                slit_path.quadTo(
                    QPointF(iris_cx - slit_rx * 1.45, iris_cy),
                    QPointF(iris_cx, iris_cy - slit_ry),
                )
                painter.drawPath(slit_path)
            else:
                painter.drawEllipse(QPointF(iris_cx, iris_cy), slit_rx, slit_ry)
        else:
            painter.drawEllipse(QPointF(iris_cx, iris_cy), pupil_r, pupil_r)

        if special_pupil < 0.98 and angry_a < 0.85:
            glint_r = max(1.1, iris_r * 0.20)
            glint_alpha = int(235 * (1.0 - special_pupil) * (1.0 - angry_a))
            if glint_alpha > 4:
                painter.setBrush(QColor(255, 255, 255, glint_alpha))
                painter.drawEllipse(
                    QPointF(iris_cx - iris_r * 0.28, iris_cy - iris_r * 0.28),
                    glint_r,
                    glint_r,
                )

    # Dotted loading spinner inside the pupil while AI thinks.
    if spinner_alpha > 0.02:
        special_r = iris_r * 0.62
        num_dots = 8
        orbit_r = special_r * 0.56
        for i in range(num_dots):
            theta = spinner_angle - (i * 2.0 * math.pi / num_dots)
            px = iris_cx + orbit_r * math.cos(theta)
            py = iris_cy + orbit_r * math.sin(theta)
            trail_factor = 1.0 - (i / num_dots) * 0.82
            dot_r = max(0.9, iris_r * (0.065 + 0.075 * trail_factor))
            dot_color = QColor("#FEF3C7")
            dot_color.setAlpha(int(255 * trail_factor * spinner_alpha))
            painter.setBrush(dot_color)
            painter.drawEllipse(QPointF(px, py), dot_r, dot_r)

    # Glowing red exclamation mark inside the pupil during WARNING.
    if alert_alpha > 0.02:
        special_r = iris_r * 0.62
        glow_r = special_r * 0.88
        bang_glow = QRadialGradient(QPointF(iris_cx, iris_cy), glow_r)
        bang_glow.setColorAt(0.0, QColor(255, 92, 104, int((65 + 45 * pulse) * alert_alpha)))
        bang_glow.setColorAt(1.0, QColor(255, 92, 104, 0))
        painter.setBrush(bang_glow)
        painter.drawEllipse(QPointF(iris_cx, iris_cy), glow_r, glow_r)

        bang_color = QColor("#FF5C68").lighter(int(100 + 18 * pulse))
        bang_color.setAlpha(int(255 * alert_alpha))
        stem_pen = QPen(bang_color, max(1.9, special_r * 0.34), Qt.SolidLine, Qt.RoundCap)
        painter.setPen(stem_pen)
        painter.drawLine(
            QPointF(iris_cx, iris_cy - special_r * 0.54),
            QPointF(iris_cx, iris_cy + special_r * 0.08),
        )
        painter.setPen(Qt.NoPen)
        painter.setBrush(bang_color)
        dot_r = max(1.0, special_r * 0.18)
        painter.drawEllipse(QPointF(iris_cx, iris_cy + special_r * 0.45), dot_r, dot_r)

    painter.restore()

    # Sleepy upper lid shadow rim (after clip restore for clean finish).
    if sleepy_a > 0.05 and lid_open > 0.15:
        top_ctrl_y = (cy - eye_h) + eye_h * 0.62 * sleepy_a
        lid_line = QPainterPath(QPointF(cx - eye_w * 0.5, cy))
        lid_line.cubicTo(
            QPointF(cx - eye_w * 0.22, top_ctrl_y),
            QPointF(cx + eye_w * 0.22, top_ctrl_y),
            QPointF(cx + eye_w * 0.5, cy),
        )
        painter.setPen(QPen(QColor(148, 163, 184, int(190 * sleepy_a)), max(1.5, size * 0.028), Qt.SolidLine, Qt.RoundCap))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(lid_line)

    # Orbiting KO mini-stars above badge when knocked out.
    if ko_a > 0.1:
        for i in range(2):
            ang = star_phase * 4.5 + i * math.pi
            sx = cx + math.cos(ang) * (radius * 0.62)
            sy = cy - radius * 0.72 + math.sin(ang) * (radius * 0.16)
            _draw_sparkle(painter, sx, sy, max(2.8, size * 0.055), QColor(253, 224, 71, int(235 * ko_a)))

    # Golden rim sparkles for 60-min streak celebration.
    if star_a > 0.08:
        angles = (0.65, 2.35, 3.85, 5.45)
        for idx, base_ang in enumerate(angles):
            twinkle = 0.5 + 0.5 * math.sin(star_phase * 5.0 + idx * 1.7)
            r_dist = radius * (1.06 + 0.08 * twinkle)
            sx = cx + math.cos(base_ang) * r_dist
            sy = cy + math.sin(base_ang) * r_dist
            _draw_sparkle(
                painter,
                sx,
                sy,
                max(2.6, size * (0.045 + 0.032 * twinkle)),
                QColor(253, 224, 71, int(240 * star_a * (0.45 + 0.55 * twinkle))),
            )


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
    angry_amount: float = 0.0,
    look_x: float = 0.0,
    look_y: float = 0.0,
    sleepy_amount: float = 0.0,
    dizzy_amount: float = 0.0,
    dizzy_angle: float = 0.0,
    star_alpha: float = 0.0,
    star_phase: float = 0.0,
    scared_amount: float = 0.0,
    ko_amount: float = 0.0,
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
        dpr = 1.0
        device = painter.device()
        if device is not None:
            try:
                dpr = max(1.0, float(device.devicePixelRatioF()))
            except Exception:
                dpr = 1.0
        cw = max(1, int(round(canvas_rect.width() * dpr)))
        ch = max(1, int(round(canvas_rect.height() * dpr)))
        base_pix = QPixmap(cw, ch)
        base_pix.setDevicePixelRatio(dpr)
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
                angry_amount=angry_amount,
                look_x=look_x,
                look_y=look_y,
                sleepy_amount=sleepy_amount,
                dizzy_amount=dizzy_amount,
                dizzy_angle=dizzy_angle,
                star_alpha=star_alpha,
                star_phase=star_phase,
                scared_amount=scared_amount,
                ko_amount=ko_amount,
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
        angry_amount=angry_amount,
        look_x=look_x,
        look_y=look_y,
        sleepy_amount=sleepy_amount,
        dizzy_amount=dizzy_amount,
        dizzy_angle=dizzy_angle,
        star_alpha=star_alpha,
        star_phase=star_phase,
        scared_amount=scared_amount,
        ko_amount=ko_amount,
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
