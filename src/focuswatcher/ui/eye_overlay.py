"""Permanent top-center animated green eye floating overlay widget."""

from __future__ import annotations

import math
import random
import time
from typing import Optional

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QGuiApplication, QMouseEvent, QPainter, QPaintEvent, QScreen
from PySide6.QtWidgets import QMenu, QWidget

from focuswatcher.ui.resources import EYE_STATE_COLORS, paint_eye_glitched


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * max(0.0, min(1.0, t))


def _lerp_color(cur: QColor, target: QColor, t: float) -> QColor:
    return QColor(
        int(round(_lerp(cur.red(), target.red(), t))),
        int(round(_lerp(cur.green(), target.green(), t))),
        int(round(_lerp(cur.blue(), target.blue(), t))),
    )


def _ease_out_cubic(x: float) -> float:
    clamped = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - clamped) ** 3


def _ease_in_out_cubic(x: float) -> float:
    c = max(0.0, min(1.0, x))
    return 4 * c * c * c if c < 0.5 else 1 - ((-2 * c + 2) ** 3) / 2


class EyeOverlayWindow(QWidget):
    """Frameless, non-focus-stealing animated eye permanently anchored top-center."""

    open_requested = Signal()
    pause_toggled = Signal()
    position_changed = Signal(int, int)
    quit_requested = Signal()

    DEFAULT_SIZE = 72
    DEFAULT_Y = 4
    GLITCH_PAD = 12
    SLEEP_DURATION = 0.75

    def __init__(
        self,
        size: int = DEFAULT_SIZE,
        x: int = -1,
        y: int = DEFAULT_Y,
        show_checking_yellow: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setToolTip("FocusWatcher – Linksklick öffnet Fenster & blinzelt, Rechtsklick für Menü")

        self._size = max(44, min(120, int(size)))
        self._auto_center = x < 0
        self._show_checking_yellow = bool(show_checking_yellow)
        self._state = "IDLE"
        self._countdown_ratio = 0.0
        self._phase = 0.0

        # Smooth 60fps animation state.
        self._lid_open = 0.0
        self._current_color = QColor(EYE_STATE_COLORS["IDLE"])
        self._spinner_alpha = 0.0
        self._spinner_angle = 0.0
        self._alert_alpha = 0.0
        self._jitter_x = 0.0
        self._jitter_y = 0.0
        self._glitch_strength = 0.0
        self._glitch_seed = 1
        self._shockwave_phase = 0.0
        self._glitch_cooldown = 0.25
        self._glitch_burst_left = 0.0
        self._rng = random.Random(42)

        self._wake_elapsed: Optional[float] = None
        self._sleep_elapsed: Optional[float] = None
        self._sleep_start_lid = 0.0
        self._blink_elapsed: Optional[float] = None
        self._angry_peek_start: Optional[float] = None
        self._angry_peek_elapsed: Optional[float] = None
        self._angry_amount: float = 0.0
        self._last_tick = time.monotonic()

        self._drag_offset: Optional[QPoint] = None
        self._press_pos: Optional[QPoint] = None
        self._moved = False

        dim = self._widget_dim()
        self.setFixedSize(dim, dim)
        initial_x = self.center_top_x(self._size) if self._auto_center else x
        self.set_clamped_position(initial_x, y)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(100)
        self._anim_timer.timeout.connect(self._advance_animation)
        self._sync_timer_interval()
        self._anim_timer.start()

        app = QGuiApplication.instance()
        if app is not None and hasattr(app, "screenRemoved"):
            app.screenRemoved.connect(self._on_screen_removed)

    def _widget_dim(self) -> int:
        return self._size + 2 * self.GLITCH_PAD

    @property
    def is_auto_centered(self) -> bool:
        return self._auto_center

    def _effective_visual_state(self) -> str:
        if self._state in ("DEBOUNCING", "CHECKING") and not self._show_checking_yellow:
            return "FOCUSED"
        return self._state

    def set_show_checking_yellow(self, enabled: bool) -> None:
        """Toggle whether the eye displays the yellow checking/spinner phase visually."""
        self._show_checking_yellow = bool(enabled)
        self._sync_timer_interval()
        self.update()

    def trigger_blink(self) -> None:
        """Trigger a quick single blink when clicked (while active and open)."""
        if (
            self._state not in ("IDLE", "PAUSED")
            and self._wake_elapsed is None
            and self._sleep_elapsed is None
            and self._lid_open > 0.3
        ):
            self._blink_elapsed = 0.0
            self._sync_timer_interval()

    def trigger_angry_peek(self) -> None:
        """Open briefly into an irritated glare when clicked while IDLE or PAUSED."""
        if self._state in ("IDLE", "PAUSED"):
            self._sleep_elapsed = None
            self._angry_peek_start = time.monotonic()
            self._angry_peek_elapsed = 0.0
            self._last_tick = self._angry_peek_start
            self._sync_timer_interval()
            self.update()

    @staticmethod
    def _screen_for_point(point: QPoint) -> Optional[QScreen]:
        screen = QGuiApplication.screenAt(point)
        if screen is not None:
            return screen
        screens = QGuiApplication.screens()
        if not screens:
            return QGuiApplication.primaryScreen()
        best_screen: Optional[QScreen] = None
        best_dist: Optional[int] = None
        for cand in screens:
            geom = cand.availableGeometry()
            cx = max(geom.left(), min(point.x(), geom.left() + geom.width() - 1))
            cy = max(geom.top(), min(point.y(), geom.top() + geom.height() - 1))
            dist = abs(point.x() - cx) + abs(point.y() - cy)
            if best_dist is None or dist < best_dist:
                best_dist = dist
                best_screen = cand
        return best_screen or QGuiApplication.primaryScreen()

    def current_screen(self) -> Optional[QScreen]:
        """Return the screen currently hosting this eye overlay."""
        center = self.frameGeometry().center()
        return QGuiApplication.screenAt(center) or self.screen() or QGuiApplication.primaryScreen()

    def _on_screen_removed(self, _screen: Optional[QScreen] = None) -> None:
        if self._auto_center:
            self.set_clamped_position(self.center_top_x(self._size), self.y())
        else:
            self.set_clamped_position(self.x(), self.y())

    @classmethod
    def center_top_x(cls, size: int) -> int:
        """Compute horizontally centered X coordinate on the primary screen."""
        widget_dim = size + 2 * cls.GLITCH_PAD
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return 14
        geom = screen.availableGeometry()
        return geom.left() + (geom.width() - widget_dim) // 2

    def set_clamped_position(self, x: int, y: int) -> None:
        """Move the overlay while keeping it inside the target monitor's available geometry."""
        dim = self._widget_dim()
        center = QPoint(x + dim // 2, y + dim // 2)
        screen = self._screen_for_point(center)
        if screen is not None:
            geom = screen.availableGeometry()
            max_x = max(geom.left(), geom.left() + geom.width() - dim)
            max_y = max(geom.top(), geom.top() + geom.height() - dim)
            x = max(geom.left(), min(x, max_x))
            y = max(geom.top(), min(y, max_y))
        self.move(x, y)

    def set_eye_size(self, size: int) -> None:
        """Resize the permanent eye while preserving top-center alignment or center point."""
        new_size = max(44, min(120, int(size)))
        if new_size == self._size:
            return
        old_center = self.frameGeometry().center()
        self._size = new_size
        dim = self._widget_dim()
        self.setFixedSize(dim, dim)
        if self._auto_center:
            self.set_clamped_position(self.center_top_x(self._size), self.y())
        else:
            new_x = old_center.x() - dim // 2
            new_y = old_center.y() - dim // 2
            self.set_clamped_position(new_x, new_y)
        self.update()

    def reset_top_center(self) -> None:
        """Snap the green eye back to the default top-center position."""
        self._auto_center = True
        self.set_clamped_position(self.center_top_x(self._size), self.DEFAULT_Y)
        self.position_changed.emit(-1, self.DEFAULT_Y)

    def set_status(self, state: str, detail: str = "") -> None:
        """Update visual state and trigger opening/closing/alert animations."""
        prev_state = self._state
        self._state = state
        if state != "WARNING":
            self._countdown_ratio = 0.0

        was_inactive = prev_state in ("IDLE", "PAUSED")
        is_active = state not in ("IDLE", "PAUSED")
        if was_inactive and is_active:
            self._wake_elapsed = 0.0
            self._sleep_elapsed = None
            self._blink_elapsed = None
            self._angry_peek_start = None
            self._angry_peek_elapsed = None
            self._angry_amount = 0.0
        elif not was_inactive and not is_active:
            self._wake_elapsed = None
            self._blink_elapsed = None
            self._angry_peek_start = None
            self._angry_peek_elapsed = None
            self._angry_amount = 0.0
            self._sleep_start_lid = self._lid_open
            self._sleep_elapsed = 0.0

        if state == "WARNING" and prev_state != "WARNING":
            self._glitch_cooldown = 0.20
            self._glitch_burst_left = 0.12
            self._shockwave_phase = 0.0

        tip = f"FocusWatcher ({state})"
        if detail:
            tip = f"{tip}: {detail}"
        self.setToolTip(tip)
        self._sync_timer_interval()
        self.update()

    def _is_settled_inactive(self) -> bool:
        vis_state = self._effective_visual_state()
        if vis_state not in ("IDLE", "PAUSED"):
            return False
        if self._sleep_elapsed is not None or self._wake_elapsed is not None or self._blink_elapsed is not None or self._angry_peek_elapsed is not None:
            return False
        if self._lid_open > 0.001 or self._angry_amount > 0.001 or self._spinner_alpha > 0.001 or self._alert_alpha > 0.001:
            return False
        if abs(self._jitter_x) > 0.01 or abs(self._jitter_y) > 0.01 or self._glitch_strength > 0.001:
            return False
        target = EYE_STATE_COLORS.get(vis_state, EYE_STATE_COLORS["IDLE"])
        if (
            abs(self._current_color.red() - target.red()) > 1
            or abs(self._current_color.green() - target.green()) > 1
            or abs(self._current_color.blue() - target.blue()) > 1
        ):
            return False
        return True

    def _sync_timer_interval(self) -> None:
        desired = 100 if self._is_settled_inactive() else 16
        if self._anim_timer.interval() != desired:
            self._anim_timer.setInterval(desired)

    def set_countdown(self, remaining: int, total: int) -> None:
        """Update countdown ring progress during an active warning."""
        self._countdown_ratio = (remaining / total) if total > 0 else 0.0
        self.update()

    def step_animation(self, dt: float) -> None:
        """Advance animation timelines by dt seconds (also used in deterministic tests)."""
        dt = max(0.001, min(0.1, dt))
        vis_state = self._effective_visual_state()
        pulse_speed = 4.6 if vis_state == "WARNING" else 1.8
        self._phase = (self._phase + pulse_speed * dt) % (2.0 * math.pi)

        is_inactive = vis_state in ("IDLE", "PAUSED")
        target_color = EYE_STATE_COLORS.get(vis_state, EYE_STATE_COLORS["FOCUSED"])
        color_speed = 3.5 if is_inactive else 8.0
        self._current_color = _lerp_color(self._current_color, target_color, min(1.0, dt * color_speed))

        # Dotted pupil spinner active while AI thinks (if yellow phase is enabled).
        target_spinner = 1.0 if vis_state in ("CHECKING", "DEBOUNCING") else 0.0
        self._spinner_alpha = _lerp(self._spinner_alpha, target_spinner, min(1.0, dt * 8.0))
        if self._spinner_alpha > 0.01:
            self._spinner_angle = (self._spinner_angle + 5.2 * dt) % (2.0 * math.pi)

        # Red '!' pupil + snappy whole-badge twitch & radar shockwave ring during WARNING.
        target_alert = 1.0 if vis_state == "WARNING" else 0.0
        self._alert_alpha = _lerp(self._alert_alpha, target_alert, min(1.0, dt * 10.0))
        if vis_state == "WARNING":
            self._shockwave_phase = (self._shockwave_phase + dt / 0.85) % 1.0
            if self._glitch_burst_left > 0.0:
                self._glitch_burst_left = max(0.0, self._glitch_burst_left - dt)
                self._jitter_x = self._rng.uniform(-3.8, 3.8)
                self._jitter_y = self._rng.uniform(-2.0, 2.0)
                self._glitch_strength = self._rng.uniform(0.45, 0.85)
            else:
                self._glitch_cooldown -= dt
                self._jitter_x = _lerp(self._jitter_x, self._rng.uniform(-0.5, 0.5), min(1.0, dt * 18.0))
                self._jitter_y = _lerp(self._jitter_y, self._rng.uniform(-0.3, 0.3), min(1.0, dt * 18.0))
                self._glitch_strength = _lerp(self._glitch_strength, 0.0, min(1.0, dt * 20.0))
                if self._glitch_cooldown <= 0.0:
                    self._glitch_burst_left = self._rng.uniform(0.08, 0.13)
                    self._glitch_cooldown = self._rng.uniform(0.32, 0.60)
        else:
            self._shockwave_phase = 0.0
            if self._angry_peek_elapsed is None:
                self._jitter_x = _lerp(self._jitter_x, 0.0, min(1.0, dt * 18.0))
                self._jitter_y = _lerp(self._jitter_y, 0.0, min(1.0, dt * 18.0))
            self._glitch_strength = _lerp(self._glitch_strength, 0.0, min(1.0, dt * 18.0))

        # Eyelid timeline: blink + slow close at end, wake open + blink at start, click-blink only in between.
        if is_inactive:
            if self._angry_peek_elapsed is not None:
                a = self._angry_peek_elapsed + dt
                self._angry_peek_elapsed = a
                if a < 0.22:
                    p = _ease_out_cubic(a / 0.22)
                    self._lid_open = _lerp(0.0, 0.78, p)
                    self._angry_amount = p
                    self._jitter_x = self._rng.uniform(-1.1, 1.1) * (1.0 - 0.4 * p)
                    self._jitter_y = self._rng.uniform(-0.6, 0.6) * (1.0 - 0.4 * p)
                elif a < 0.92:
                    self._lid_open = 0.78
                    self._angry_amount = 1.0
                    self._jitter_x = _lerp(self._jitter_x, 0.0, min(1.0, dt * 16.0))
                    self._jitter_y = _lerp(self._jitter_y, 0.0, min(1.0, dt * 16.0))
                elif a < 1.35:
                    p = _ease_in_out_cubic((a - 0.92) / 0.43)
                    self._lid_open = _lerp(0.78, 0.0, p)
                    self._angry_amount = _lerp(1.0, 0.0, p)
                    self._jitter_x = 0.0
                    self._jitter_y = 0.0
                else:
                    self._lid_open = 0.0
                    self._angry_amount = 0.0
                    self._jitter_x = 0.0
                    self._jitter_y = 0.0
                    self._angry_peek_elapsed = None
                    self._angry_peek_start = None
            elif self._sleep_elapsed is not None:
                self._angry_amount = 0.0
                s = self._sleep_elapsed + dt
                self._sleep_elapsed = s
                if s < 0.10:
                    self._lid_open = _lerp(self._sleep_start_lid, 0.06, s / 0.10)
                elif s < 0.22:
                    self._lid_open = _lerp(0.06, self._sleep_start_lid, (s - 0.10) / 0.12)
                elif s < 0.22 + self.SLEEP_DURATION:
                    p = (s - 0.22) / self.SLEEP_DURATION
                    self._lid_open = _lerp(
                        self._sleep_start_lid,
                        0.0,
                        _ease_in_out_cubic(p),
                    )
                else:
                    self._lid_open = 0.0
                    self._sleep_elapsed = None
            else:
                self._lid_open = 0.0
                self._angry_amount = 0.0
        elif self._wake_elapsed is not None:
            self._angry_amount = 0.0
            t = self._wake_elapsed + dt
            self._wake_elapsed = t
            if t < 0.55:
                self._lid_open = _ease_out_cubic(t / 0.55)
            elif t < 0.70:
                self._lid_open = 1.0
            elif t < 0.81:
                p = (t - 0.70) / 0.11
                self._lid_open = _lerp(1.0, 0.05, p)
            elif t < 0.95:
                p = (t - 0.81) / 0.14
                self._lid_open = _lerp(0.05, 1.0, p)
            else:
                self._lid_open = 1.0
                self._wake_elapsed = None
        elif self._blink_elapsed is not None:
            b = self._blink_elapsed + dt
            self._blink_elapsed = b
            if b < 0.10:
                self._lid_open = _lerp(1.0, 0.06, b / 0.10)
            elif b < 0.22:
                self._lid_open = _lerp(0.06, 1.0, (b - 0.10) / 0.12)
            else:
                self._lid_open = 1.0
                self._blink_elapsed = None
        else:
            self._lid_open = _lerp(self._lid_open, 1.0, min(1.0, dt * 10.0))

        self._sync_timer_interval()

    def _advance_animation(self) -> None:
        now = time.monotonic()
        dt = now - self._last_tick
        self._last_tick = now
        self.step_animation(dt)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        try:
            pulse = 0.5 + 0.5 * math.sin(self._phase)
            pad = self.GLITCH_PAD
            badge_rect = QRectF(pad + 2, pad + 2, self._size - 4, self._size - 4)
            vis_state = self._effective_visual_state()
            paint_eye_glitched(
                painter,
                QRectF(0, 0, self.width(), self.height()),
                badge_rect,
                state=vis_state,
                pulse=pulse,
                countdown_ratio=self._countdown_ratio,
                lid_open=self._lid_open,
                spinner_alpha=self._spinner_alpha,
                spinner_angle=self._spinner_angle,
                alert_alpha=self._alert_alpha,
                jitter_x=self._jitter_x,
                jitter_y=self._jitter_y,
                glitch_strength=self._glitch_strength,
                glitch_seed=self._glitch_seed,
                shockwave=self._shockwave_phase,
                accent_override=self._current_color,
                angry_amount=self._angry_amount,
            )
        finally:
            painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            global_pt = event.globalPosition().toPoint()
            self._press_pos = global_pt
            self._drag_offset = global_pt - self.frameGeometry().topLeft()
            self._moved = False
            event.accept()
        elif event.button() == Qt.RightButton:
            self._show_context_menu(event.globalPosition().toPoint())
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            global_pt = event.globalPosition().toPoint()
            if self._press_pos is not None and (global_pt - self._press_pos).manhattanLength() > 4:
                self._moved = True
                self._auto_center = False
            target = global_pt - self._drag_offset
            self.set_clamped_position(target.x(), target.y())
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            was_moved = self._moved
            self._drag_offset = None
            self._press_pos = None
            self._moved = False
            if was_moved:
                self.position_changed.emit(self.x(), self.y())
            else:
                if self._state in ("IDLE", "PAUSED"):
                    self.trigger_angry_peek()
                else:
                    self.trigger_blink()
                self.open_requested.emit()
            event.accept()

    def _show_context_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            """
            QMenu {
                background-color: #131916;
                color: #EDF2EF;
                border: 1px solid #242F29;
                border-radius: 8px;
                padding: 5px;
                font-family: 'Segoe UI Variable Text', 'Segoe UI';
                font-size: 13px;
            }
            QMenu::item {
                padding: 7px 16px;
                border-radius: 5px;
            }
            QMenu::item:selected {
                background-color: #212B26;
                color: #34D399;
            }
            QMenu::item:disabled {
                color: #6E7E75;
            }
            QMenu::separator {
                height: 1px;
                background: #242F29;
                margin: 4px 8px;
            }
            """
        )
        open_act = QAction("FocusWatcher öffnen", menu)
        open_act.triggered.connect(self.open_requested.emit)
        menu.addAction(open_act)

        pause_label = "Fortsetzen" if self._state == "PAUSED" else "Pausieren"
        pause_act = QAction(pause_label, menu)
        pause_act.setEnabled(self._state != "IDLE")
        pause_act.triggered.connect(self.pause_toggled.emit)
        menu.addAction(pause_act)

        reset_act = QAction("Nach oben Mitte zurücksetzen", menu)
        reset_act.triggered.connect(self.reset_top_center)
        menu.addAction(reset_act)

        menu.addSeparator()
        quit_act = QAction("Beenden", menu)
        quit_act.triggered.connect(self.quit_requested.emit)
        menu.addAction(quit_act)

        menu.exec(global_pos)
