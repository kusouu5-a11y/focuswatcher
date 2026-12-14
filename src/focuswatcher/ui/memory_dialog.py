"""Modal inspector dialog for viewing, toggling, and deleting learned GoalMemory entries."""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from focuswatcher import APP_NAME
from focuswatcher.goal_memory import GoalMemory, normalize_goal
from focuswatcher.ui.theme import (
    ACCENT_DANGER,
    ACCENT_EMERALD,
    BG_CANVAS,
    BG_ELEVATED,
    BG_SURFACE,
    BORDER_HAIRLINE,
    DANGER_BORDER,
    DANGER_SURFACE,
    FONT_MONO,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    build_stylesheet,
)

_SCOPE_LABELS: dict[str, str] = {
    "app": "Programm",
    "domain": "Domain",
    "path": "Bereich",
    "exact": "Seite",
}

_MAX_RENDERED_CARDS = 250


class GoalMemoryDialog(QDialog):
    """Impeccable modal dialog to inspect, toggle, and delete learned AI verdicts."""

    def __init__(
        self,
        goal_memory: GoalMemory,
        initial_goal: str = "",
        on_changed: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._goal_memory = goal_memory
        self._on_changed = on_changed
        self._initial_goal = normalize_goal(initial_goal)

        self.setWindowTitle(f"{APP_NAME} – KI-Gedächtnis")
        self.setMinimumSize(680, 520)
        self.resize(740, 600)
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
        title = QLabel("KI-Gedächtnis verwalten")
        title.setStyleSheet(f"font-size: 17px; font-weight: 700; color: {TEXT_PRIMARY};")
        header.addWidget(title)
        header.addStretch(1)

        self._count_pill = QLabel("0 Einträge")
        self._count_pill.setStyleSheet(
            f"background-color: #122B22; color: {ACCENT_EMERALD}; "
            f"border: 1px solid #1F5C44; border-radius: 8px; "
            f"padding: 3px 10px; font-family: {FONT_MONO}; font-size: 12px; font-weight: 700;"
        )
        header.addWidget(self._count_pill)
        root.addLayout(header)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(10)

        self._goal_combo = QComboBox()
        self._goal_combo.setMinimumWidth(210)
        self._goal_combo.currentIndexChanged.connect(self._refresh_entries)
        filter_row.addWidget(self._goal_combo)

        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Nach App, URL, Titel oder Grund filtern...")
        self._search_edit.textChanged.connect(self._refresh_entries)
        filter_row.addWidget(self._search_edit, 1)
        root.addLayout(filter_row)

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
        self._clear_btn = QPushButton("Alles leeren")
        self._clear_btn.setObjectName("DangerBtn")
        self._clear_btn.clicked.connect(self._on_clear_scope)
        footer.addWidget(self._clear_btn)
        footer.addStretch(1)

        close_btn = QPushButton("Schließen")
        close_btn.setObjectName("PrimaryBtn")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        root.addLayout(footer)

        self._reload_goals(select_initial=True)
        self._refresh_entries()

    def _reload_goals(self, select_initial: bool = False) -> None:
        current_goal = self._initial_goal if select_initial else str(self._goal_combo.currentData() or "")
        self._goal_combo.blockSignals(True)
        self._goal_combo.clear()
        self._goal_combo.addItem("Alle Ziele", "")
        goals = self._goal_memory.list_goals() if hasattr(self._goal_memory, "list_goals") else []
        selected_idx = 0
        for idx, goal in enumerate(goals, start=1):
            self._goal_combo.addItem(goal, goal)
            if current_goal and normalize_goal(goal) == normalize_goal(current_goal):
                selected_idx = idx
        self._goal_combo.setCurrentIndex(selected_idx)
        self._goal_combo.blockSignals(False)

    def _clear_cards(self) -> None:
        while self._body_layout.count():
            item = self._body_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _refresh_entries(self) -> None:
        self._clear_cards()
        selected_goal = str(self._goal_combo.currentData() or "")
        query = self._search_edit.text().strip().lower()

        if hasattr(self._goal_memory, "list_entries"):
            entries = self._goal_memory.list_entries(selected_goal or None)
        else:
            entries = []

        if query:
            filtered = []
            for entry in entries:
                haystack = " ".join(
                    [
                        str(getattr(entry, "goal", "")),
                        str(getattr(entry, "short_label", "")),
                        str(getattr(entry, "reason", "")),
                        str(getattr(entry, "key", "")),
                    ]
                ).lower()
                if query in haystack:
                    filtered.append(entry)
            entries = filtered

        total_count = len(entries)
        self._count_pill.setText(f"{total_count} {'Eintrag' if total_count == 1 else 'Einträge'}")
        self._clear_btn.setText("Dieses Ziel leeren" if selected_goal else "Alles leeren")
        self._clear_btn.setEnabled(total_count > 0 or bool(selected_goal and self._goal_memory.goal_entry_count(selected_goal) > 0))

        if not entries:
            empty = QLabel(
                "Noch keine passenden KI-Urteile gespeichert."
                if not query
                else "Keine Einträge für diesen Suchfilter gefunden."
            )
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 13px; padding: 36px 12px;")
            self._body_layout.addWidget(empty)
            self._body_layout.addStretch(1)
            return

        shown = entries[:_MAX_RENDERED_CARDS]
        for entry in shown:
            self._body_layout.addWidget(self._build_entry_card(entry, show_goal=(not selected_goal)))

        if total_count > _MAX_RENDERED_CARDS:
            hint = QLabel(
                f"Es werden die ersten {_MAX_RENDERED_CARDS} von {total_count} Einträgen angezeigt. "
                "Nutze Ziel- oder Suchfilter zum Eingrenzen."
            )
            hint.setWordWrap(True)
            hint.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px; padding: 6px 4px;")
            self._body_layout.addWidget(hint)

        self._body_layout.addStretch(1)

    def _build_entry_card(self, entry, show_goal: bool) -> QFrame:
        card = QFrame()
        card.setObjectName("MemoryEntryCard")
        card.setStyleSheet(
            f"#MemoryEntryCard {{ background-color: {BG_SURFACE}; border: 1px solid {BORDER_HAIRLINE}; border-radius: 10px; }}"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(13, 10, 13, 10)
        layout.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)

        on_task = bool(getattr(entry, "on_task", False))
        status_lbl = QLabel("Passt" if on_task else "Ablenkung")
        if on_task:
            status_lbl.setStyleSheet(
                f"background-color: #122B22; color: {ACCENT_EMERALD}; "
                "border: 1px solid #1F5C44; border-radius: 6px; "
                "padding: 2px 8px; font-size: 11px; font-weight: 700;"
            )
        else:
            status_lbl.setStyleSheet(
                f"background-color: {DANGER_SURFACE}; color: {ACCENT_DANGER}; "
                f"border: 1px solid {DANGER_BORDER}; border-radius: 6px; "
                "padding: 2px 8px; font-size: 11px; font-weight: 700;"
            )
        top.addWidget(status_lbl)

        scope_raw = str(getattr(entry, "scope", "exact"))
        scope_lbl = QLabel(_SCOPE_LABELS.get(scope_raw, scope_raw))
        scope_lbl.setStyleSheet(
            f"background-color: {BG_ELEVATED}; color: {TEXT_SECONDARY}; "
            f"border: 1px solid {BORDER_HAIRLINE}; border-radius: 6px; "
            f"padding: 2px 8px; font-family: {FONT_MONO}; font-size: 11px;"
        )
        top.addWidget(scope_lbl)

        title_text = str(getattr(entry, "short_label", "") or getattr(entry, "key", ""))
        title_lbl = QLabel(title_text)
        title_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 13.5px; font-weight: 600;")
        top.addWidget(title_lbl, 1)

        if show_goal:
            goal_lbl = QLabel(str(getattr(entry, "goal", "")))
            goal_lbl.setStyleSheet(
                f"background-color: {BG_ELEVATED}; color: {TEXT_MUTED}; "
                f"border: 1px solid {BORDER_HAIRLINE}; border-radius: 6px; "
                "padding: 2px 7px; font-size: 11px;"
            )
            top.addWidget(goal_lbl)

        toggle_btn = QPushButton("Umkehren")
        toggle_btn.setStyleSheet("padding: 4px 10px; min-height: 20px; font-size: 12px;")
        toggle_btn.clicked.connect(
            lambda _checked=False, g=str(entry.goal), k=str(entry.key): self._on_toggle_entry(g, k)
        )
        top.addWidget(toggle_btn)

        del_btn = QPushButton("Löschen")
        del_btn.setStyleSheet(
            f"QPushButton {{ background-color: {DANGER_SURFACE}; color: {ACCENT_DANGER}; "
            f"border: 1px solid {DANGER_BORDER}; padding: 4px 10px; min-height: 20px; font-size: 12px; }}"
            f"QPushButton:hover {{ border-color: {ACCENT_DANGER}; }}"
        )
        del_btn.clicked.connect(
            lambda _checked=False, g=str(entry.goal), k=str(entry.key): self._on_delete_entry(g, k)
        )
        top.addWidget(del_btn)
        layout.addLayout(top)

        reason = str(getattr(entry, "reason", "")).strip()
        if reason:
            reason_lbl = QLabel(reason)
            reason_lbl.setWordWrap(True)
            reason_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12.5px;")
            layout.addWidget(reason_lbl)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(8)
        raw_key = str(getattr(entry, "key", ""))
        display_key = raw_key if len(raw_key) <= 78 else raw_key[:75] + "..."
        key_lbl = QLabel(display_key)
        key_lbl.setToolTip(raw_key)
        key_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-family: {FONT_MONO}; font-size: 11px;")
        meta_row.addWidget(key_lbl, 1)

        updated_ts = float(getattr(entry, "updated_at", 0.0) or 0.0)
        if updated_ts > 0:
            stamp = datetime.fromtimestamp(updated_ts).strftime("%d.%m.%Y %H:%M")
            ts_lbl = QLabel(stamp)
            ts_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-family: {FONT_MONO}; font-size: 11px;")
            meta_row.addWidget(ts_lbl)
        layout.addLayout(meta_row)

        return card

    def _notify_changed(self) -> None:
        if self._on_changed is not None:
            self._on_changed()

    def _on_toggle_entry(self, goal: str, key: str) -> None:
        if hasattr(self._goal_memory, "toggle_entry"):
            self._goal_memory.toggle_entry(goal, key)
            self._notify_changed()
            self._refresh_entries()

    def _on_delete_entry(self, goal: str, key: str) -> None:
        if hasattr(self._goal_memory, "delete_entry"):
            self._goal_memory.delete_entry(goal, key)
            self._notify_changed()
            self._reload_goals(select_initial=False)
            self._refresh_entries()

    def _on_clear_scope(self) -> None:
        selected_goal = str(self._goal_combo.currentData() or "")
        prompt = (
            f"Alle gespeicherten Urteile für „{selected_goal}“ löschen?"
            if selected_goal
            else "Wirklich das gesamte KI-Gedächtnis für alle Ziele leeren?"
        )
        reply = QMessageBox.question(self, APP_NAME, prompt, QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply != QMessageBox.Yes:
            return
        if selected_goal:
            self._goal_memory.clear_goal(selected_goal)
        else:
            self._goal_memory.clear_all()
        self._notify_changed()
        self._reload_goals(select_initial=False)
        self._refresh_entries()
