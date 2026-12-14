"""Non-focus-stealing countdown warning banner with two-step screenshot proof."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from focuswatcher.ui.theme import (
    ACCENT_AMBER,
    ACCENT_DANGER,
    ACCENT_EMERALD,
    DANGER_BORDER,
    DANGER_HOVER,
    DANGER_SURFACE,
    DANGER_TEXT,
    FONT_MONO,
    FONT_UI,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)


class CountdownOverlay(QWidget):
    """Floating Impeccable card shown near the eye during the auto-close countdown."""

    proof_requested = Signal()
    close_now_clicked = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._last_top_offset = 98
        self._last_anchor_rect: Optional[QRect] = None
        self._close_action_label = "Tab schließen"
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFixedWidth(470)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)

        self._card = QFrame()
        self._card.setObjectName("CountdownCard")
        self._card.setStyleSheet(
            f"""
            #CountdownCard {{
                background-color: rgba(19, 25, 22, 248);
                border: 1px solid {DANGER_BORDER};
                border-radius: 14px;
            }}
            QLabel {{
                color: {TEXT_PRIMARY};
                font-family: {FONT_UI};
            }}
            QProgressBar {{
                background-color: #241415;
                border: none;
                border-radius: 2px;
            }}
            QProgressBar::chunk {{
                background-color: {ACCENT_DANGER};
                border-radius: 2px;
            }}
            QPushButton {{
                border-radius: 8px;
                padding: 7px 12px;
                min-height: 22px;
                font-size: 12.5px;
                font-weight: 600;
                font-family: {FONT_UI};
            }}
            QPushButton:disabled {{
                color: {TEXT_MUTED};
                background-color: #161C19;
                border: 1px solid #242F29;
            }}
            """
        )

        outer_card_layout = QVBoxLayout(self._card)
        outer_card_layout.setContentsMargins(18, 14, 18, 16)
        outer_card_layout.setSpacing(10)

        self._progress = QProgressBar()
        self._progress.setFixedHeight(4)
        self._progress.setTextVisible(False)
        outer_card_layout.addWidget(self._progress)

        body = QVBoxLayout()
        body.setContentsMargins(0, 2, 0, 0)
        body.setSpacing(10)

        header_row = QHBoxLayout()
        header_row.setSpacing(8)

        dot = QLabel("●")
        dot.setStyleSheet(f"color: {ACCENT_DANGER}; font-size: 10px;")
        header_row.addWidget(dot)

        self._title_lbl = QLabel("ABLENKUNG ERKANNT")
        self._title_lbl.setStyleSheet(
            f"font-size: 10.5px; font-weight: 700; letter-spacing: 1px; color: {ACCENT_DANGER};"
        )
        header_row.addWidget(self._title_lbl)
        header_row.addStretch(1)

        self._timer_pill = QLabel("10s")
        self._timer_pill.setStyleSheet(
            f"background-color: {DANGER_SURFACE}; color: {DANGER_TEXT}; "
            f"border: 1px solid {DANGER_BORDER}; border-radius: 8px; "
            f"padding: 3px 10px; font-family: {FONT_MONO}; font-size: 13px; font-weight: 700;"
        )
        header_row.addWidget(self._timer_pill)
        body.addLayout(header_row)

        self._target_lbl = QLabel("")
        self._target_lbl.setWordWrap(True)
        self._target_lbl.setStyleSheet(
            f"font-size: 12px; font-family: {FONT_MONO}; color: {TEXT_SECONDARY};"
        )
        body.addWidget(self._target_lbl)

        self._message_lbl = QLabel("")
        self._message_lbl.setWordWrap(True)
        self._message_lbl.setStyleSheet(f"font-size: 14px; font-weight: 500; color: {TEXT_PRIMARY};")
        body.addWidget(self._message_lbl)

        self._proof_status_lbl = QLabel("")
        self._proof_status_lbl.setWordWrap(True)
        self._proof_status_lbl.hide()
        body.addWidget(self._proof_status_lbl)

        self._action_stack = QStackedWidget()
        self._action_stack.setStyleSheet("background: transparent;")

        # Page 0: Default warning buttons ("Passt zum Ziel" | "Jetzt schließen").
        default_page = QWidget()
        default_row = QHBoxLayout(default_page)
        default_row.setContentsMargins(0, 0, 0, 0)
        default_row.setSpacing(8)

        self._fits_btn = QPushButton("Passt zum Ziel")
        self._fits_btn.setStyleSheet(
            "QPushButton { background-color: #122B22; color: #6EE7B7; border: 1px solid #1F5C44; }"
            "QPushButton:hover { background-color: #17382C; border-color: #34D399; }"
        )
        self._fits_btn.clicked.connect(self.open_proof_choice)
        default_row.addWidget(self._fits_btn)

        self._close_btn = QPushButton("Jetzt schließen")
        self._close_btn.setStyleSheet(
            f"QPushButton {{ background-color: {DANGER_SURFACE}; color: {DANGER_TEXT}; border: 1px solid {DANGER_BORDER}; }}"
            f"QPushButton:hover {{ background-color: {DANGER_HOVER}; border-color: {ACCENT_DANGER}; }}"
        )
        self._close_btn.clicked.connect(self.close_now_clicked.emit)
        default_row.addWidget(self._close_btn)
        self._action_stack.addWidget(default_page)

        # Page 1: Two-step choice ("Screenshot-Beweis senden" | "Tab schließen").
        choice_page = QWidget()
        choice_row = QHBoxLayout(choice_page)
        choice_row.setContentsMargins(0, 0, 0, 0)
        choice_row.setSpacing(8)

        self._send_proof_btn = QPushButton("Screenshot-Beweis senden")
        self._send_proof_btn.setStyleSheet(
            "QPushButton { background-color: #122B22; color: #6EE7B7; border: 1px solid #1F5C44; }"
            "QPushButton:hover { background-color: #17382C; border-color: #34D399; }"
        )
        self._send_proof_btn.clicked.connect(self.proof_requested.emit)
        choice_row.addWidget(self._send_proof_btn)

        self._choice_close_btn = QPushButton("Tab schließen")
        self._choice_close_btn.setStyleSheet(
            f"QPushButton {{ background-color: {DANGER_SURFACE}; color: {DANGER_TEXT}; border: 1px solid {DANGER_BORDER}; }}"
            f"QPushButton:hover {{ background-color: {DANGER_HOVER}; border-color: {ACCENT_DANGER}; }}"
        )
        self._choice_close_btn.clicked.connect(self.close_now_clicked.emit)
        choice_row.addWidget(self._choice_close_btn)
        self._action_stack.addWidget(choice_page)

        body.addWidget(self._action_stack)
        outer_card_layout.addLayout(body)
        root_layout.addWidget(self._card)

    def set_close_action_label(self, label: str) -> None:
        """Update close action CTA wording to match target type (tab, window, or minimize)."""
        clean = (label or "Tab schließen").strip()
        self._close_action_label = clean
        self._choice_close_btn.setText(clean)
        if "minimier" in clean.lower():
            self._close_btn.setText("Jetzt minimieren")
        elif "fenster" in clean.lower():
            self._close_btn.setText("Fenster schließen")
        else:
            self._close_btn.setText("Jetzt schließen")

    def show_warning(
        self,
        target_label: str,
        message: str,
        total_seconds: int,
        top_offset: int = 98,
        proof_allowed: bool = True,
        anchor_rect: Optional[QRect] = None,
        close_action_label: Optional[str] = None,
    ) -> None:
        """Populate and display the countdown banner clamped to the eye's monitor without stealing focus."""
        self._last_top_offset = top_offset
        self._last_anchor_rect = QRect(anchor_rect) if anchor_rect is not None else None
        if close_action_label is not None:
            self.set_close_action_label(close_action_label)
        else:
            self.set_close_action_label("Tab schließen")

        self._target_lbl.setText(target_label)
        self._message_lbl.setText(message)
        self._progress.setMaximum(max(1, total_seconds))
        self._progress.setValue(max(1, total_seconds))
        self._timer_pill.setText(f"{total_seconds}s")

        self._action_stack.setCurrentIndex(0)
        self._send_proof_btn.setEnabled(True)
        self._choice_close_btn.setEnabled(True)
        self._close_btn.setEnabled(True)
        if proof_allowed:
            self._fits_btn.setEnabled(True)
            self._fits_btn.setText("Passt zum Ziel")
            self._proof_status_lbl.hide()
            self._proof_status_lbl.setText("")
        else:
            self._fits_btn.setEnabled(False)
            self._fits_btn.setText("Beweis abgelehnt")
            self._proof_status_lbl.setStyleSheet(f"font-size: 12.5px; color: {ACCENT_DANGER};")
            self._proof_status_lbl.setText("Screenshot-Beweis für diesen Tab bereits abgelehnt.")
            self._proof_status_lbl.show()

        self.adjustSize()
        self._position_top_center(top_offset, self._last_anchor_rect)
        self.show()

    def open_proof_choice(self) -> None:
        """Switch card to the two-step screenshot proof vs. close choice."""
        self._proof_status_lbl.setStyleSheet(f"font-size: 12.5px; color: {ACCENT_EMERALD};")
        if "minimier" in self._close_action_label.lower():
            action_hint = "minimiere das Fenster"
        elif "fenster" in self._close_action_label.lower():
            action_hint = "schließ das Fenster"
        else:
            action_hint = "schließ den Tab"
        self._proof_status_lbl.setText(
            f"Sende einen Screenshot-Beweis zur KI-Prüfung oder {action_hint}."
        )
        self._proof_status_lbl.show()
        self._send_proof_btn.setEnabled(True)
        self._choice_close_btn.setEnabled(True)
        self._action_stack.setCurrentIndex(1)
        self.adjustSize()
        self._position_top_center(self._last_top_offset, self._last_anchor_rect)

    def set_proof_checking(self) -> None:
        """Indicate AI screenshot verification is in flight."""
        self._action_stack.setCurrentIndex(1)
        self._send_proof_btn.setEnabled(False)
        self._choice_close_btn.setEnabled(False)
        self._proof_status_lbl.setStyleSheet(f"font-size: 12.5px; color: {ACCENT_AMBER};")
        self._proof_status_lbl.setText("KI prüft Screenshot-Beweis (Countdown kurz pausiert)...")
        self._proof_status_lbl.show()
        self.adjustSize()
        self._position_top_center(self._last_top_offset, self._last_anchor_rect)

    def set_proof_rejected(self, reason: str) -> None:
        """Display AI rejection reason and allow only closing the tab."""
        self._action_stack.setCurrentIndex(0)
        self._fits_btn.setEnabled(False)
        self._fits_btn.setText("Beweis abgelehnt")
        self._close_btn.setEnabled(True)
        self._proof_status_lbl.setStyleSheet(f"font-size: 12.5px; color: {ACCENT_DANGER};")
        self._proof_status_lbl.setText(f"Abgelehnt: {reason}")
        self._proof_status_lbl.show()
        self.adjustSize()
        self._position_top_center(self._last_top_offset, self._last_anchor_rect)

    def set_proof_error(self, error_msg: str) -> None:
        """Display transient error and allow retrying screenshot proof or closing."""
        self._action_stack.setCurrentIndex(1)
        self._send_proof_btn.setEnabled(True)
        self._choice_close_btn.setEnabled(True)
        self._proof_status_lbl.setStyleSheet(f"font-size: 12.5px; color: {ACCENT_AMBER};")
        self._proof_status_lbl.setText(error_msg)
        self._proof_status_lbl.show()
        self.adjustSize()
        self._position_top_center(self._last_top_offset, self._last_anchor_rect)

    def update_countdown(self, remaining: int, total: int) -> None:
        """Update remaining seconds and progress bar."""
        self._timer_pill.setText(f"{remaining}s")
        self._progress.setMaximum(max(1, total))
        self._progress.setValue(max(0, remaining))

    def _position_top_center(
        self, top_offset: int = 98, anchor_rect: Optional[QRect] = None
    ) -> None:
        screen = None
        if anchor_rect is not None:
            screen = QGuiApplication.screenAt(anchor_rect.center())
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geom = screen.availableGeometry()
        pad = 8
        card_w = self.width()
        card_h = max(1, self.height())

        if anchor_rect is not None:
            desired_x = anchor_rect.center().x() - card_w // 2
        else:
            desired_x = geom.left() + (geom.width() - card_w) // 2
        max_x = max(geom.left() + pad, geom.left() + geom.width() - card_w - pad)
        x = max(geom.left() + pad, min(desired_x, max_x))

        max_y = max(geom.top() + pad, geom.top() + geom.height() - card_h - pad)
        if anchor_rect is not None:
            below_y = anchor_rect.bottom() + 14
            if below_y <= max_y:
                y = below_y
            else:
                above_y = anchor_rect.top() - card_h - 14
                y = max(geom.top() + pad, min(above_y, max_y))
        else:
            y = max(geom.top() + pad, min(geom.top() + max(14, top_offset), max_y))
        self.move(x, y)
