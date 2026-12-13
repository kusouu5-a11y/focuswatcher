"""Permanent top-center green eye floating overlay widget."""

from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QGuiApplication, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QMenu, QWidget

from focuswatcher.ui.resources import paint_eye_badge


class EyeOverlayWindow(QWidget):
    """Frameless, non-focus-stealing green eye permanently anchored top-center."""

    open_requested = Signal()
    pause_toggled = Signal()
    position_changed = Signal(int, int)
    quit_requested = Signal()

    DEFAULT_SIZE = 72
    DEFAULT_Y = 12

    def __init__(
        self,
        size: int = DEFAULT_SIZE,
        x: int = -1,
        y: int = DEFAULT_Y,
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
        self.setToolTip("FocusWatcher – Linksklick öffnet Fenster, Rechtsklick für Menü")

        self._size = max(44, min(128, int(size)))
        self._auto_center = x < 0
        self._state = "IDLE"
        self._countdown_ratio = 0.0
        self._phase = 0.0
        self._drag_offset: Optional[QPoint] = None
        self._press_pos: Optional[QPoint] = None
        self._moved = False

        self.setFixedSize(self._size, self._size)
        initial_x = self.center_top_x(self._size) if self._auto_center else x
        self.set_clamped_position(initial_x, y)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(50)
        self._anim_timer.timeout.connect(self._advance_animation)
        self._anim_timer.start()

    @property
    def is_auto_centered(self) -> bool:
        return self._auto_center

    @staticmethod
    def center_top_x(size: int) -> int:
        """Compute horizontally centered X coordinate on the primary screen."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return 14
        geom = screen.availableGeometry()
        return geom.left() + (geom.width() - size) // 2

    def set_clamped_position(self, x: int, y: int) -> None:
        """Move the overlay while keeping it inside the primary screen."""
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            geom = screen.availableGeometry()
            x = max(geom.left() + 4, min(x, geom.right() - self._size - 4))
            y = max(geom.top() + 4, min(y, geom.bottom() - self._size - 4))
        self.move(x, y)

    def set_eye_size(self, size: int) -> None:
        """Resize the permanent eye while preserving top-center alignment or center point."""
        new_size = max(44, min(128, int(size)))
        if new_size == self._size:
            return
        old_center = self.frameGeometry().center()
        self._size = new_size
        self.setFixedSize(self._size, self._size)
        if self._auto_center:
            self.set_clamped_position(self.center_top_x(self._size), self.y())
        else:
            new_x = old_center.x() - self._size // 2
            new_y = old_center.y() - self._size // 2
            self.set_clamped_position(new_x, new_y)
        self.update()

    def reset_top_center(self) -> None:
        """Snap the green eye back to the default top-center position."""
        self._auto_center = True
        self.set_clamped_position(self.center_top_x(self._size), self.DEFAULT_Y)
        self.position_changed.emit(-1, self.DEFAULT_Y)

    def set_status(self, state: str, detail: str = "") -> None:
        """Update visual state and tooltip without stealing window focus."""
        self._state = state
        if state != "WARNING":
            self._countdown_ratio = 0.0
        tip = f"FocusWatcher ({state})"
        if detail:
            tip = f"{tip}: {detail}"
        self.setToolTip(tip)
        self.update()

    def set_countdown(self, remaining: int, total: int) -> None:
        """Update countdown ring progress during an active warning."""
        self._countdown_ratio = (remaining / total) if total > 0 else 0.0
        self.update()

    def _advance_animation(self) -> None:
        speed = 0.22 if self._state == "WARNING" else 0.09
        self._phase = (self._phase + speed) % (2.0 * math.pi)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        try:
            pulse = 0.5 + 0.5 * math.sin(self._phase)
            paint_eye_badge(
                painter,
                QRectF(2, 2, self.width() - 4, self.height() - 4),
                state=self._state,
                pulse=pulse,
                countdown_ratio=self._countdown_ratio,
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
