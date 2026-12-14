"""Modal dialog displaying focus session history and daily focus score."""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from focuswatcher import APP_NAME
from focuswatcher.ui.theme import (
    ACCENT_AMBER,
    ACCENT_DANGER,
    ACCENT_EMERALD,
    ACCENT_INFO,
    BG_CANVAS,
    BG_ELEVATED,
    BG_SURFACE,
    BORDER_HAIRLINE,
    FONT_MONO,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    build_stylesheet,
)


def _format_duration(seconds: int) -> str:
    secs = max(0, int(seconds))
    mins, rem = divmod(secs, 60)
    hours, mins = divmod(mins, 60)
    if hours:
        return f"{hours:02d}:{mins:02d}:{rem:02d}"
    return f"{mins:02d}:{rem:02d}"


class HistoryDialog(QDialog):
    """Impeccable modal dialog for daily focus summary and recent session history."""

    def __init__(
        self,
        session_history: Optional[object],
        on_changed: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._history = session_history
        self._on_changed = on_changed

        self.setWindowTitle(f"{APP_NAME} – Session-Verlauf")
        self.setMinimumSize(640, 520)
        self.resize(700, 580)
        self.setStyleSheet(
            build_stylesheet()
            + f"""
            QDialog {{
                background-color: {BG_CANVAS};
                color: {TEXT_PRIMARY};
            }}
            QDialog QLabel {{
                border: none;
                background: transparent;
            }}
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        header = QHBoxLayout()
        title = QLabel("Session-Verlauf & Fokus-Bilanz")
        title.setStyleSheet(f"font-size: 17px; font-weight: 700; color: {TEXT_PRIMARY};")
        header.addWidget(title)
        header.addStretch(1)

        self._today_pill = QLabel("Heute: 0 Min · 0 Sessions")
        self._today_pill.setStyleSheet(
            f"background-color: #122B22; color: {ACCENT_EMERALD}; "
            f"border: 1px solid #1F5C44; border-radius: 8px; "
            f"padding: 3px 10px; font-family: {FONT_MONO}; font-size: 12px; font-weight: 700;"
        )
        header.addWidget(self._today_pill)
        root.addLayout(header)

        # Daily telemetry summary strip.
        summary_panel = QFrame()
        summary_panel.setProperty("class", "SurfacePanel")
        sum_layout = QHBoxLayout(summary_panel)
        sum_layout.setContentsMargins(16, 12, 16, 12)
        sum_layout.setSpacing(14)

        self._today_focus_lbl = self._add_metric_cell(sum_layout, "HEUTE FOKUS", "0 Min", ACCENT_EMERALD)
        sum_layout.addWidget(self._v_divider())
        self._today_sessions_lbl = self._add_metric_cell(sum_layout, "SESSIONS HEUTE", "0", ACCENT_INFO)
        sum_layout.addWidget(self._v_divider())
        self._today_rate_lbl = self._add_metric_cell(sum_layout, "SELBSTKORREKTUR", "100 %", ACCENT_AMBER)
        sum_layout.addWidget(self._v_divider())
        self._today_dist_lbl = self._add_metric_cell(sum_layout, "ABLENKUNGEN HEUTE", "0", ACCENT_DANGER)
        root.addWidget(summary_panel)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self._body_widget = QWidget()
        self._body_layout = QVBoxLayout(self._body_widget)
        self._body_layout.setContentsMargins(0, 2, 8, 2)
        self._body_layout.setSpacing(8)
        self._scroll.setWidget(self._body_widget)
        root.addWidget(self._scroll, 1)

        footer = QHBoxLayout()
        self._clear_btn = QPushButton("Verlauf leeren")
        self._clear_btn.setObjectName("DangerBtn")
        self._clear_btn.clicked.connect(self._on_clear_history)
        footer.addWidget(self._clear_btn)
        footer.addStretch(1)

        close_btn = QPushButton("Schließen")
        close_btn.setObjectName("PrimaryBtn")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        root.addLayout(footer)

        self._refresh()

    def _v_divider(self) -> QFrame:
        line = QFrame()
        line.setObjectName("VerticalDivider")
        return line

    def _add_metric_cell(self, parent_layout: QHBoxLayout, label: str, initial: str, color: str) -> QLabel:
        col = QVBoxLayout()
        col.setSpacing(2)
        lbl = QLabel(label)
        lbl.setProperty("class", "Overline")
        val = QLabel(initial)
        val.setStyleSheet(f"font-family: {FONT_MONO}; font-size: 18px; font-weight: 700; color: {color};")
        col.addWidget(lbl)
        col.addWidget(val)
        parent_layout.addLayout(col, 1)
        return val

    def _clear_cards(self) -> None:
        while self._body_layout.count():
            item = self._body_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _refresh(self) -> None:
        self._clear_cards()

        summary = (
            self._history.today_summary()
            if self._history is not None and hasattr(self._history, "today_summary")
            else {}
        ) or {}
        today_secs = int(summary.get("focus_seconds", 0) or 0)
        today_mins = int(summary.get("focus_minutes", today_secs // 60) or 0)
        today_sessions = int(summary.get("sessions", 0) or 0)
        today_dist = int(summary.get("distractions", 0) or 0)
        today_self = int(summary.get("self_corrected", 0) or 0)
        rate = 100 if today_dist <= 0 else int(round((today_self / today_dist) * 100))

        self._today_pill.setText(f"Heute: {today_mins} Min · {today_sessions} Sessions")
        self._today_focus_lbl.setText(f"{today_mins} Min")
        self._today_sessions_lbl.setText(str(today_sessions))
        self._today_rate_lbl.setText(f"{rate} %")
        self._today_dist_lbl.setText(str(today_dist))

        records = (
            self._history.list_records()
            if self._history is not None and hasattr(self._history, "list_records")
            else []
        )
        self._clear_btn.setEnabled(bool(records))

        if not records:
            empty = QLabel("Noch keine abgeschlossenen Fokus-Sessions aufgezeichnet.")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 13px; padding: 36px 12px;")
            self._body_layout.addWidget(empty)
            self._body_layout.addStretch(1)
            return

        for rec in records[:100]:
            self._body_layout.addWidget(self._build_record_card(rec))
        self._body_layout.addStretch(1)

    def _build_record_card(self, rec) -> QFrame:
        card = QFrame()
        card.setObjectName("HistoryRecordCard")
        card.setStyleSheet(
            f"#HistoryRecordCard {{ background-color: {BG_SURFACE}; border: 1px solid {BORDER_HAIRLINE}; border-radius: 10px; }}"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 11, 14, 11)
        layout.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)

        goal_lbl = QLabel(str(getattr(rec, "goal", "") or "(Ohne Titel)"))
        goal_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 14px; font-weight: 700;")
        top.addWidget(goal_lbl, 1)

        target_mins = int(getattr(rec, "target_minutes", 0) or 0)
        completed = bool(getattr(rec, "completed", False))
        if target_mins > 0:
            badge_text = f"Ziel {target_mins} Min ✓" if completed else f"Ziel {target_mins} Min"
            badge_fg = ACCENT_EMERALD if completed else TEXT_SECONDARY
            badge_bg = "#122B22" if completed else BG_ELEVATED
            badge_border = "#1F5C44" if completed else BORDER_HAIRLINE
            target_badge = QLabel(badge_text)
            target_badge.setStyleSheet(
                f"background-color: {badge_bg}; color: {badge_fg}; "
                f"border: 1px solid {badge_border}; border-radius: 6px; "
                "padding: 2px 8px; font-size: 11px; font-weight: 600;"
            )
            top.addWidget(target_badge)

        focus_secs = int(getattr(rec, "focus_seconds", 0) or 0)
        dur_lbl = QLabel(_format_duration(focus_secs))
        dur_lbl.setStyleSheet(
            f"background-color: {BG_ELEVATED}; color: {ACCENT_EMERALD}; "
            f"border: 1px solid {BORDER_HAIRLINE}; border-radius: 6px; "
            f"padding: 2px 9px; font-family: {FONT_MONO}; font-size: 12px; font-weight: 700;"
        )
        top.addWidget(dur_lbl)
        layout.addLayout(top)

        bottom = QHBoxLayout()
        bottom.setSpacing(12)

        started_ts = float(getattr(rec, "started_at", 0.0) or getattr(rec, "ended_at", 0.0) or 0.0)
        stamp = datetime.fromtimestamp(started_ts).strftime("%d.%m.%Y · %H:%M") if started_ts > 0 else "–"
        date_lbl = QLabel(stamp)
        date_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-family: {FONT_MONO}; font-size: 11.5px;")
        bottom.addWidget(date_lbl)
        bottom.addStretch(1)

        dist = int(getattr(rec, "distractions", 0) or 0)
        self_corr = int(getattr(rec, "self_corrected", 0) or 0)
        auto_closed = int(getattr(rec, "auto_closed", 0) or 0)
        stats_lbl = QLabel(
            f"Ablenkungen: {dist}  ·  Selbst korrigiert: {self_corr}  ·  Auto-geschlossen: {auto_closed}"
        )
        stats_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        bottom.addWidget(stats_lbl)
        layout.addLayout(bottom)

        return card

    def _on_clear_history(self) -> None:
        if self._history is None or not hasattr(self._history, "clear"):
            return
        reply = QMessageBox.question(
            self,
            APP_NAME,
            "Wirklich den gesamten Session-Verlauf löschen?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        self._history.clear()
        if self._on_changed is not None:
            self._on_changed()
        self._refresh()
