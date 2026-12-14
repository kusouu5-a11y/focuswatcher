"""Fullscreen no-text 'Handy weg' animated overlay for idle periods."""

from __future__ import annotations

import math
import time
from typing import Optional

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QCursor,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPaintEvent,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from focuswatcher.idle_detector import get_idle_seconds


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _seg(t: float, t0: float, t1: float) -> float:
    if t1 <= t0:
        return 1.0 if t >= t1 else 0.0
    return _clamp01((t - t0) / (t1 - t0))


def _ease_out_cubic(t: float) -> float:
    x = _clamp01(t)
    return 1.0 - (1.0 - x) ** 3


def _ease_in_out_cubic(t: float) -> float:
    x = _clamp01(t)
    return 4.0 * x * x * x if x < 0.5 else 1.0 - ((-2.0 * x + 2.0) ** 3) / 2.0


def _ease_out_expo(t: float) -> float:
    x = _clamp01(t)
    return 1.0 if x >= 1.0 else 1.0 - (2.0 ** (-10.0 * x))


def _ease_out_back(t: float) -> float:
    x = _clamp01(t)
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * ((x - 1.0) ** 3) + c1 * ((x - 1.0) ** 2)


def _draw_shockwave(
    painter: QPainter,
    cx: float,
    cy: float,
    base_r: float,
    progress: float,
    alpha_peak: float,
    scale_unit: float,
) -> None:
    if progress <= 0.0 or progress >= 1.0:
        return
    eased = _ease_out_cubic(progress)
    radius = _lerp(base_r * 0.96, base_r * 1.92, eased)
    alpha = (1.0 - eased) * alpha_peak
    if alpha <= 0.005:
        return

    pen = QPen(QColor(248, 113, 113, int(round(alpha * 255))))
    pen.setWidthF(_lerp(4.0, 1.2, eased) * scale_unit)
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawEllipse(QPointF(cx, cy), radius, radius)


def paint_phone_ban_frame(
    painter: QPainter,
    rect: QRectF,
    t: float,
    overlay_alpha: float = 1.0,
    overlay_scale: float = 1.0,
) -> None:
    """Paint one frame of the Clean, text-free phone-ban fullscreen animation."""
    if overlay_alpha <= 0.005 or rect.width() <= 0 or rect.height() <= 0:
        return

    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setOpacity(_clamp01(overlay_alpha))

    # Translucent dark warm-obsidian fullscreen veil (Clean style).
    veil_alpha = _ease_out_cubic(_seg(t, 0.0, 0.35)) * 0.86
    painter.fillRect(rect, QColor(13, 17, 15, int(round(veil_alpha * 255))))

    cx = rect.center().x()
    cy = rect.center().y()

    # Scale cleanly to desktop fullscreen while keeping aspect proportional to 84px preview ring.
    ring_r = max(84.0, min(168.0, min(rect.width(), rect.height()) * 0.165))
    s = ring_r / 84.0

    # Group transform during dismiss fade-out.
    painter.save()
    painter.translate(cx, cy)
    painter.scale(overlay_scale, overlay_scale)

    pop_t = _ease_out_back(_seg(t, 0.08, 0.46))
    buzz_env = math.sin(math.pi * _seg(t, 0.26, 0.60))
    buzz_offset = buzz_env * math.sin(t * 36.0) * (2.8 * s)
    buzz_tilt_deg = math.degrees(buzz_env * math.sin(t * 36.0) * 0.045)

    ring_t = _ease_in_out_cubic(_seg(t, 0.48, 0.82))
    slash_t = _ease_out_expo(_seg(t, 0.80, 1.00))

    impact_age = max(0.0, t - 0.95)
    impact_env = math.exp(-impact_age * 11.0) if t >= 0.95 else 0.0
    impact_amp = 3.2 * s
    impact_x = impact_env * math.sin(impact_age * 72.0) * impact_amp
    impact_y = impact_env * math.cos(impact_age * 58.0) * (impact_amp * 0.55)

    idle_breath = 1.0 + 0.014 * math.sin((t - 1.35) * 2.4) if t > 1.35 else 1.0
    emblem_scale = pop_t * idle_breath
    if emblem_scale <= 0.01:
        painter.restore()
        painter.restore()
        return

    # Impact & calm periodic shockwaves.
    if t >= 0.95:
        _draw_shockwave(painter, 0.0, 0.0, ring_r, (t - 0.95) / 0.72, 0.44, s)
        if t > 1.8:
            cycle = ((t - 1.8) % 2.4) / 1.15
            if cycle <= 1.0:
                _draw_shockwave(painter, 0.0, 0.0, ring_r, cycle, 0.16, s)

    # Soft crimson ambient halo behind emblem.
    halo_alpha = _clamp01(_seg(t, 0.25, 0.95)) * 0.20
    if halo_alpha > 0.005:
        halo_r = ring_r * 1.85
        halo = QRadialGradient(QPointF(0.0, 0.0), halo_r)
        halo.setColorAt(0.0, QColor(239, 68, 68, int(round(halo_alpha * 255))))
        halo.setColorAt(0.6, QColor(239, 68, 68, int(round(halo_alpha * 0.35 * 255))))
        halo.setColorAt(1.0, QColor(239, 68, 68, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(0.0, 0.0), halo_r, halo_r)

    painter.translate(impact_x, impact_y)
    painter.scale(emblem_scale, emblem_scale)

    # --- Smartphone vector ---
    painter.save()
    painter.translate(buzz_offset, 0.0)
    painter.rotate(buzz_tilt_deg)

    dim_factor = _clamp01(_seg(t, 0.92, 1.12))
    phone_w = 58.0 * s
    phone_h = 104.0 * s
    phone_x = -phone_w * 0.5
    phone_y = -phone_h * 0.5
    phone_rect = QRectF(phone_x, phone_y, phone_w, phone_h)

    if dim_factor < 1.0:
        glow_alpha = int(round(28 * (1.0 - dim_factor)))
        if glow_alpha > 0:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(52, 211, 153, glow_alpha))
            painter.drawRoundedRect(
                phone_rect.adjusted(-4.5 * s, -4.5 * s, 4.5 * s, 4.5 * s),
                14.0 * s,
                14.0 * s,
            )

    rim_pen = QPen(QColor("#33413A") if dim_factor > 0.5 else QColor("#44584E"))
    rim_pen.setWidthF(2.4 * s)
    painter.setPen(rim_pen)
    painter.setBrush(QColor("#18201C"))
    painter.drawRoundedRect(phone_rect, 11.0 * s, 11.0 * s)

    # Inner screen.
    scr_x = phone_x + 5.5 * s
    scr_y = phone_y + 10.0 * s
    scr_w = phone_w - 11.0 * s
    scr_h = phone_h - 21.0 * s
    scr_rect = QRectF(scr_x, scr_y, scr_w, scr_h)
    bright = 1.0 - dim_factor * 0.78
    scr_grad = QLinearGradient(scr_x, scr_y, scr_x, scr_y + scr_h)
    scr_grad.setColorAt(0.0, QColor(34, 54, 45, int(round(0.95 * bright * 255))))
    scr_grad.setColorAt(1.0, QColor(17, 25, 21, int(round(0.98 * bright * 255))))
    painter.setPen(Qt.NoPen)
    painter.setBrush(scr_grad)
    painter.drawRoundedRect(scr_rect, 6.0 * s, 6.0 * s)

    # Screen details fade behind strike-through on impact.
    content_alpha = max(0.18, 1.0 - dim_factor * 0.85)
    painter.save()
    painter.setOpacity(_clamp01(overlay_alpha) * content_alpha)

    # Speaker pill.
    painter.setBrush(QColor("#324039"))
    painter.drawRoundedRect(QRectF(-9.0 * s, phone_y + 4.0 * s, 18.0 * s, 2.8 * s), 1.4 * s, 1.4 * s)

    # Notification bubble 1.
    painter.setBrush(QColor("#2E473B"))
    painter.drawRoundedRect(QRectF(scr_x + 5.0 * s, scr_y + 12.0 * s, scr_w - 12.0 * s, 11.0 * s), 3.5 * s, 3.5 * s)

    # Pulsing red notification dot.
    if dim_factor < 0.85:
        dot_pulse = 0.65 + 0.35 * math.sin(t * 10.0)
        dot_alpha = int(round(dot_pulse * (1.0 - dim_factor) * 255))
        painter.setBrush(QColor(248, 113, 113, max(0, min(255, dot_alpha))))
        painter.drawEllipse(QPointF(scr_x + scr_w - 9.0 * s, scr_y + 17.5 * s), 3.4 * s, 3.4 * s)

    # Notification bubbles 2 & 3.
    painter.setBrush(QColor("#263930"))
    painter.drawRoundedRect(QRectF(scr_x + 9.0 * s, scr_y + 28.0 * s, scr_w - 14.0 * s, 10.0 * s), 3.5 * s, 3.5 * s)
    painter.setBrush(QColor("#213129"))
    painter.drawRoundedRect(QRectF(scr_x + 5.0 * s, scr_y + 43.0 * s, scr_w - 17.0 * s, 10.0 * s), 3.5 * s, 3.5 * s)

    # Home indicator bar.
    painter.setBrush(QColor("#485950"))
    painter.drawRoundedRect(QRectF(-10.0 * s, phone_y + phone_h - 6.5 * s, 20.0 * s, 2.8 * s), 1.4 * s, 1.4 * s)

    painter.restore()
    painter.restore()

    # --- Red prohibition circle ---
    if ring_t > 0.002:
        arc_rect = QRectF(-ring_r, -ring_r, ring_r * 2.0, ring_r * 2.0)
        start_deg16 = 135 * 16  # 10:30 position
        span_deg16 = -int(round(360.0 * ring_t * 16.0))  # Clockwise sweep

        painter.setBrush(Qt.NoBrush)

        ko_pen = QPen(QColor(13, 17, 15, 192))
        ko_pen.setWidthF(16.0 * s)
        ko_pen.setCapStyle(Qt.RoundCap)
        painter.setPen(ko_pen)
        painter.drawArc(arc_rect, start_deg16, span_deg16)

        ring_pen = QPen(QColor("#EF4444"))
        ring_pen.setWidthF(10.5 * s)
        ring_pen.setCapStyle(Qt.RoundCap)
        painter.setPen(ring_pen)
        painter.drawArc(arc_rect, start_deg16, span_deg16)

        hi_pen = QPen(QColor(252, 165, 165, 108))
        hi_pen.setWidthF(2.5 * s)
        hi_pen.setCapStyle(Qt.RoundCap)
        painter.setPen(hi_pen)
        painter.drawArc(arc_rect, start_deg16, span_deg16)

    # --- Diagonal crimson strike-through slash ---
    if slash_t > 0.002:
        diag_len = ring_r * 0.94 * math.cos(math.pi * 0.25)
        x1 = -diag_len
        y1 = -diag_len
        x2 = _lerp(x1, diag_len, slash_t)
        y2 = _lerp(y1, diag_len, slash_t)
        p1 = QPointF(x1, y1)
        p2 = QPointF(x2, y2)

        ko_slash = QPen(QColor("#0D110F"))
        ko_slash.setWidthF(18.0 * s)
        ko_slash.setCapStyle(Qt.FlatCap)
        painter.setPen(ko_slash)
        painter.drawLine(p1, p2)

        main_slash = QPen(QColor("#F87171"))
        main_slash.setWidthF(10.5 * s)
        main_slash.setCapStyle(Qt.RoundCap)
        painter.setPen(main_slash)
        painter.drawLine(p1, p2)

        core_slash = QPen(QColor(254, 202, 202, 115))
        core_slash.setWidthF(2.5 * s)
        core_slash.setCapStyle(Qt.RoundCap)
        painter.setPen(core_slash)
        painter.drawLine(p1, p2)

    painter.restore()
    painter.restore()


class _SecondaryVeilWidget(QWidget):
    """Translucent click-through dark veil covering secondary monitors in sync with PhoneBanOverlay."""

    def __init__(self, controller: "PhoneBanOverlay") -> None:
        super().__init__(None)
        self._controller = controller
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
            | Qt.WindowTransparentForInput
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        t, overlay_alpha = self._controller._current_veil_params()
        if overlay_alpha <= 0.005:
            return
        veil_alpha = _ease_out_cubic(_seg(t, 0.0, 0.35)) * 0.86 * _clamp01(overlay_alpha)
        if veil_alpha <= 0.002:
            return
        painter = QPainter(self)
        try:
            painter.fillRect(self.rect(), QColor(13, 17, 15, int(round(veil_alpha * 255))))
        finally:
            painter.end()


class PhoneBanOverlay(QWidget):
    """Click-through fullscreen animated overlay dismissing on mouse/key activity."""

    dismissed = Signal()
    DISMISS_DURATION = 0.28

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
            | Qt.WindowTransparentForInput
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

        self._mode = "hidden"  # hidden | playing | dismissing
        self._start_ts = 0.0
        self._dismiss_ts = 0.0
        self._frozen_t = 0.0
        self._grace_until = 0.0
        self._start_cursor = QPoint()
        self._veils: list[_SecondaryVeilWidget] = []

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._on_anim_tick)

    def _current_veil_params(self) -> tuple[float, float]:
        now = time.monotonic()
        if self._mode == "playing":
            return max(0.0, now - self._start_ts), 1.0
        if self._mode == "dismissing":
            d = _clamp01((now - self._dismiss_ts) / self.DISMISS_DURATION)
            return self._frozen_t, 1.0 - _ease_out_cubic(d)
        return 0.0, 0.0

    def _clear_veils(self) -> None:
        for veil in self._veils:
            veil.hide()
            veil.close()
        self._veils.clear()

    def show_animation(self, preview_grace_s: float = 0.0) -> None:
        """Show the fullscreen phone-ban animation on primary screen plus dark veils on secondary screens."""
        self._clear_veils()
        primary = QGuiApplication.primaryScreen()
        if primary is not None:
            self.setGeometry(primary.geometry())
        for screen in QGuiApplication.screens():
            if primary is not None and screen == primary:
                continue
            veil = _SecondaryVeilWidget(self)
            veil.setGeometry(screen.geometry())
            veil.show()
            veil.raise_()
            self._veils.append(veil)

        now = time.monotonic()
        self._mode = "playing"
        self._start_ts = now
        self._grace_until = now + max(0.0, float(preview_grace_s))
        self._start_cursor = QCursor.pos()
        self.show()
        self.raise_()
        if not self._anim_timer.isActive():
            self._anim_timer.start()
        self.update()

    def dismiss(self) -> None:
        """Smoothly fade out and hide the overlay."""
        if self._mode != "playing":
            return
        now = time.monotonic()
        self._frozen_t = max(0.0, now - self._start_ts)
        self._dismiss_ts = now
        self._mode = "dismissing"
        if not self._anim_timer.isActive():
            self._anim_timer.start()
        self.dismissed.emit()

    def force_hide(self) -> None:
        """Immediately hide without fade-out (used on shutdown)."""
        self._anim_timer.stop()
        self._mode = "hidden"
        self._clear_veils()
        self.hide()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self._clear_veils()
        super().closeEvent(event)

    def _on_anim_tick(self) -> None:
        now = time.monotonic()
        if self._mode == "playing":
            if now >= self._grace_until:
                delta = QCursor.pos() - self._start_cursor
                if (abs(delta.x()) + abs(delta.y())) >= 6 or get_idle_seconds() < 0.8:
                    self.dismiss()
                    return
            self.update()
            for veil in self._veils:
                veil.update()
        elif self._mode == "dismissing":
            if (now - self._dismiss_ts) >= self.DISMISS_DURATION:
                self._anim_timer.stop()
                self._mode = "hidden"
                self._clear_veils()
                self.hide()
            else:
                self.update()
                for veil in self._veils:
                    veil.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        if self._mode == "hidden":
            return
        now = time.monotonic()
        painter = QPainter(self)
        try:
            rect = QRectF(self.rect())
            if self._mode == "playing":
                paint_phone_ban_frame(painter, rect, max(0.0, now - self._start_ts), 1.0, 1.0)
            elif self._mode == "dismissing":
                d = _clamp01((now - self._dismiss_ts) / self.DISMISS_DURATION)
                eased = _ease_out_cubic(d)
                paint_phone_ban_frame(
                    painter,
                    rect,
                    self._frozen_t,
                    overlay_alpha=1.0 - eased,
                    overlay_scale=_lerp(1.0, 0.94, eased),
                )
        finally:
            painter.end()
