"""In-app transparent changelog dialog styled with Impeccable theme."""

from __future__ import annotations

import webbrowser
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from focuswatcher import APP_NAME, APP_VERSION
from focuswatcher.changelog import CHANGELOG_ENTRIES
from focuswatcher.config import GITHUB_REPO
from focuswatcher.ui.theme import (
    ACCENT_EMERALD,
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
from focuswatcher.updater import ReleaseInfo


class ChangelogDialog(QDialog):
    """Modal dialog showing transparent FocusWatcher version history."""

    def __init__(
        self,
        available_release: Optional[ReleaseInfo] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} – Changelog")
        self.setMinimumSize(620, 540)
        self.resize(660, 600)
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
        title = QLabel("Changelog & Versionsverlauf")
        title.setStyleSheet(f"font-size: 17px; font-weight: 700; color: {TEXT_PRIMARY};")
        header.addWidget(title)
        header.addStretch(1)

        cur_pill = QLabel(f"Installiert: v{APP_VERSION}")
        cur_pill.setStyleSheet(
            f"background-color: #122B22; color: {ACCENT_EMERALD}; "
            f"border: 1px solid #1F5C44; border-radius: 8px; "
            f"padding: 3px 10px; font-family: {FONT_MONO}; font-size: 12px; font-weight: 700;"
        )
        header.addWidget(cur_pill)
        root.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        body_widget = QWidget()
        body_layout = QVBoxLayout(body_widget)
        body_layout.setContentsMargins(0, 2, 8, 2)
        body_layout.setSpacing(12)

        if available_release is not None:
            body_layout.addWidget(self._build_remote_card(available_release))

        for idx, entry in enumerate(CHANGELOG_ENTRIES):
            body_layout.addWidget(self._build_entry_card(entry, is_current=(idx == 0)))

        body_layout.addStretch(1)
        scroll.setWidget(body_widget)
        root.addWidget(scroll, 1)

        footer = QHBoxLayout()
        gh_btn = QPushButton("Auf GitHub ansehen")
        gh_btn.clicked.connect(
            lambda: webbrowser.open(f"https://github.com/{GITHUB_REPO}/releases")
        )
        footer.addWidget(gh_btn)
        footer.addStretch(1)

        close_btn = QPushButton("Schließen")
        close_btn.setObjectName("PrimaryBtn")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        root.addLayout(footer)

    def _build_remote_card(self, release: ReleaseInfo) -> QFrame:
        card = QFrame()
        card.setObjectName("RemoteReleaseCard")
        card.setStyleSheet(
            "#RemoteReleaseCard { background-color: #122B22; border: 1px solid #1F5C44; border-radius: 11px; }"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(15, 12, 15, 12)
        layout.setSpacing(6)

        top = QLabel(f"NEUES GITHUB-RELEASE VERFÜGBAR: {release.tag_name}")
        top.setStyleSheet(
            f"color: {ACCENT_EMERALD}; font-size: 11px; font-weight: 700; letter-spacing: 0.8px;"
        )
        layout.addWidget(top)

        notes = QLabel(release.body or "Bereit zur automatischen Installation.")
        notes.setWordWrap(True)
        notes.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 13px;")
        layout.addWidget(notes)
        return card

    def _build_entry_card(self, entry, is_current: bool) -> QFrame:
        card = QFrame()
        card.setObjectName("ChangelogEntryCard")
        card.setStyleSheet(
            f"#ChangelogEntryCard {{ background-color: {BG_SURFACE}; border: 1px solid {BORDER_HAIRLINE}; border-radius: 11px; }}"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(15, 13, 15, 13)
        layout.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        ver_lbl = QLabel(f"v{entry.version}")
        ver_lbl.setStyleSheet(
            f"background-color: {BG_ELEVATED}; color: {ACCENT_EMERALD if is_current else TEXT_PRIMARY}; "
            f"border: 1px solid {BORDER_HAIRLINE}; border-radius: 7px; "
            f"padding: 2px 9px; font-family: {FONT_MONO}; font-size: 12px; font-weight: 700;"
        )
        top_row.addWidget(ver_lbl)

        title_lbl = QLabel(entry.title)
        title_lbl.setWordWrap(True)
        title_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 14px; font-weight: 700;")
        top_row.addWidget(title_lbl, 1)

        date_lbl = QLabel(entry.date)
        date_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-family: {FONT_MONO}; font-size: 11.5px;")
        top_row.addWidget(date_lbl)
        layout.addLayout(top_row)

        for change in entry.changes:
            row = QHBoxLayout()
            row.setSpacing(8)
            bullet = QLabel("·")
            bullet.setStyleSheet(f"color: {ACCENT_EMERALD}; font-weight: 700; font-size: 14px;")
            bullet.setFixedWidth(10)
            row.addWidget(bullet, 0, Qt.AlignTop)

            txt = QLabel(change)
            txt.setWordWrap(True)
            txt.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12.5px;")
            row.addWidget(txt, 1)
            layout.addLayout(row)

        return card
