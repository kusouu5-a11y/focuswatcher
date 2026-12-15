"""Main application window, settings view, and system tray integration."""

from __future__ import annotations

import ctypes
import inspect
import os
import sys
import tempfile
import webbrowser
from ctypes import wintypes
from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QEvent, QObject, QStringListModel, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QCompleter,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from focuswatcher import APP_NAME, APP_VERSION
from focuswatcher.ai_judge import test_connection
from focuswatcher.config import (
    BEST_FREE_KEY_MODEL,
    DEFAULT_GEMINI_MODEL,
    GERMAN_VOICES,
    GITHUB_REPO,
    AppConfig,
)
from focuswatcher.monitor import FocusMonitor
from focuswatcher.screenshot import capture_window_jpeg
from focuswatcher.updater import (
    ReleaseInfo,
    UpdateCheckResult,
    can_write_install_dir,
    check_for_update,
    download_update_zip,
    extract_update_zip,
    launch_windows_self_update,
)
from focuswatcher.ui.changelog_dialog import ChangelogDialog
from focuswatcher.ui.countdown_overlay import CountdownOverlay
from focuswatcher.ui.eye_overlay import EyeOverlayWindow
from focuswatcher.ui.history_dialog import HistoryDialog
from focuswatcher.ui.memory_dialog import GoalMemoryDialog
from focuswatcher.ui.phone_ban_overlay import PhoneBanOverlay
from focuswatcher.ui.resources import create_app_icon, render_eye_pixmap
from focuswatcher.ui.ricochet_overlay import RicochetOverlay
from focuswatcher.ui.theme import (
    ACCENT_AMBER,
    ACCENT_DANGER,
    ACCENT_EMERALD,
    ACCENT_INFO,
    AMBER_BORDER,
    AMBER_SURFACE,
    AMBER_TEXT,
    BG_ELEVATED,
    BORDER_HAIRLINE,
    DANGER_BORDER,
    DANGER_SURFACE,
    FONT_MONO,
    SLATE_MOSS,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    build_stylesheet,
)

_STATE_BADGES: dict[str, tuple[str, str, str, str]] = {
    "IDLE": ("Inaktiv", BG_ELEVATED, BORDER_HAIRLINE, TEXT_SECONDARY),
    "FOCUSED": ("Im Fokus", "#122B22", "#1F5C44", ACCENT_EMERALD),
    "DEBOUNCING": ("Tab-Puffer", AMBER_SURFACE, AMBER_BORDER, ACCENT_AMBER),
    "CHECKING": ("KI prüft", AMBER_SURFACE, AMBER_BORDER, ACCENT_AMBER),
    "WARNING": ("Ablenkung", DANGER_SURFACE, DANGER_BORDER, ACCENT_DANGER),
    "PAUSED": ("Pausiert", BG_ELEVATED, BORDER_HAIRLINE, SLATE_MOSS),
    "ERROR": ("KI-Fehler", DANGER_SURFACE, DANGER_BORDER, "#FB923C"),
}

WM_FOCUSWATCHER_SHOW = 0x8000 + 0x417
_WM_SHOWWINDOW = 0x0018
_SW_HIDE = 0


class _ConnectionTestThread(QThread):
    finished_result = Signal(bool, str)

    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self._config = config

    def run(self) -> None:
        ok, msg = test_connection(self._config)
        self.finished_result.emit(ok, msg)


class _UpdateCheckThread(QThread):
    finished_check = Signal(object, bool)

    def __init__(self, manual: bool) -> None:
        super().__init__()
        self._manual = manual

    def run(self) -> None:
        res = check_for_update()
        self.finished_check.emit(res, self._manual)


class _UpdateDownloadThread(QThread):
    progress = Signal(int)
    status_text = Signal(str)
    finished_payload = Signal(str)
    failed = Signal(str)

    def __init__(self, release: ReleaseInfo) -> None:
        super().__init__()
        self._release = release

    def run(self) -> None:
        work_dir = Path(tempfile.gettempdir()) / "FocusWatcher_Update"
        zip_path = work_dir / (self._release.asset_name or "FocusWatcher-Windows.zip")
        extract_dir = work_dir / "extracted"
        try:
            download_update_zip(
                self._release.download_url,
                zip_path,
                progress_cb=self.progress.emit,
                sha256_url=getattr(self._release, "sha256_url", ""),
            )
            self.status_text.emit(f"Entpacke Update {self._release.tag_name}...")
            payload_dir = extract_update_zip(zip_path, extract_dir)
            zip_path.unlink(missing_ok=True)
            self.finished_payload.emit(str(payload_dir))
        except Exception as exc:
            self.failed.emit(str(exc))


class _IgnoreWheelFilter(QObject):
    """Ignores wheel events on settings inputs so scrolling the page never mutates values."""

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Wheel:
            event.ignore()
            return True
        return super().eventFilter(obj, event)


class MainWindow(QMainWindow):
    """Primary Impeccable control window for FocusWatcher."""

    _test_voice_error = Signal(str)

    def __init__(
        self,
        config: AppConfig,
        monitor: FocusMonitor,
        eye_overlay: EyeOverlayWindow,
        countdown_overlay: CountdownOverlay,
        phone_overlay: Optional[PhoneBanOverlay] = None,
        ricochet_overlay: Optional[RicochetOverlay] = None,
        show_eye: bool = True,
        check_updates_on_start: bool = True,
    ) -> None:
        super().__init__()
        self.config = config
        self.monitor = monitor
        self.eye_overlay = eye_overlay
        self.countdown_overlay = countdown_overlay
        self.phone_overlay = phone_overlay or PhoneBanOverlay()
        self.ricochet_overlay = ricochet_overlay or RicochetOverlay()
        self._quitting = False
        self._test_thread: Optional[_ConnectionTestThread] = None
        self._update_check_thread: Optional[_UpdateCheckThread] = None
        self._update_dl_thread: Optional[_UpdateDownloadThread] = None
        self._available_release: Optional[ReleaseInfo] = None
        self._pending_update_payload: Optional[str] = None
        self._active_target_minutes: int = 0
        self._save_feedback_seq: int = 0
        self._previous_custom_model: str = (
            config.model.strip()
            if config.provider != "openai_compatible"
            and config.model.strip() != BEST_FREE_KEY_MODEL
            else ""
        )

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.setMinimumSize(720, 680)
        self.resize(760, 720)
        self.setStyleSheet(build_stylesheet())

        icon = create_app_icon("IDLE")
        self._tray_icons = {
            st: create_app_icon(st)
            for st in ("IDLE", "FOCUSED", "DEBOUNCING", "CHECKING", "WARNING", "PAUSED", "ERROR")
        }
        self.setWindowIcon(self._tray_icons["FOCUSED"])

        root = QWidget()
        root.setObjectName("RootWidget")
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(22, 18, 22, 18)
        main_layout.setSpacing(14)

        main_layout.addLayout(self._build_header_bar())
        main_layout.addWidget(self._make_hairline())

        self._stack = QStackedWidget()
        main_layout.addWidget(self._stack, 1)

        self._stack.addWidget(self._build_focus_view())
        self._stack.addWidget(self._build_settings_view())

        self._setup_tray(icon)
        self._setup_shortcuts()
        self._wire_signals()
        self._refresh_header_subtitle()
        self._refresh_api_banner()
        self._refresh_goal_suggestions()
        self._refresh_today_summary()
        self._on_state_changed("IDLE", "Bereit für dein Fokus-Ziel.")

        if show_eye:
            self.eye_overlay.show()
        if check_updates_on_start and self.config.auto_check_updates:
            QTimer.singleShot(1200, lambda: self._start_update_check(manual=False))

    def _make_hairline(self) -> QFrame:
        line = QFrame()
        line.setObjectName("HairlineDivider")
        return line

    def _make_vertical_divider(self) -> QFrame:
        line = QFrame()
        line.setObjectName("VerticalDivider")
        return line

    def _build_header_bar(self) -> QHBoxLayout:
        header = QHBoxLayout()
        header.setSpacing(10)

        emblem = QLabel()
        emblem.setPixmap(render_eye_pixmap(30, "FOCUSED"))
        emblem.setFixedSize(30, 30)
        header.addWidget(emblem)

        title_col = QVBoxLayout()
        title_col.setSpacing(0)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_lbl = QLabel(APP_NAME)
        title_lbl.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {TEXT_PRIMARY};")
        ver_btn = QPushButton(f"v{APP_VERSION}")
        ver_btn.setToolTip("Changelog & Versionsverlauf öffnen")
        ver_btn.setCursor(Qt.PointingHandCursor)
        ver_btn.setStyleSheet(
            f"QPushButton {{ background-color: {BG_ELEVATED}; color: {ACCENT_EMERALD}; "
            f"border: 1px solid {BORDER_HAIRLINE}; border-radius: 7px; "
            f"padding: 2px 8px; min-height: 16px; font-family: {FONT_MONO}; font-size: 11px; font-weight: 700; }}"
            f"QPushButton:hover {{ border-color: {ACCENT_EMERALD}; }}"
        )
        ver_btn.clicked.connect(self._open_changelog)
        title_row.addWidget(title_lbl)
        title_row.addWidget(ver_btn)
        title_row.addStretch(1)
        title_col.addLayout(title_row)

        self._header_sub_lbl = QLabel(self._format_model_subtitle())
        self._header_sub_lbl.setStyleSheet(f"font-size: 11.5px; color: {TEXT_SECONDARY};")
        title_col.addWidget(self._header_sub_lbl)
        header.addLayout(title_col)

        header.addStretch(1)

        self._state_badge = QLabel("Inaktiv")
        header.addWidget(self._state_badge)

        nav_frame = QFrame()
        nav_frame.setObjectName("SegmentedSwitch")
        nav_layout = QHBoxLayout(nav_frame)
        nav_layout.setContentsMargins(3, 3, 3, 3)
        nav_layout.setSpacing(3)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)

        self._nav_focus_btn = QPushButton("Fokus")
        self._nav_focus_btn.setProperty("class", "NavSegment")
        self._nav_focus_btn.setCheckable(True)
        self._nav_focus_btn.setChecked(True)
        self._nav_focus_btn.clicked.connect(lambda: self.switch_tab(0))

        self._nav_settings_btn = QPushButton("Einstellungen")
        self._nav_settings_btn.setProperty("class", "NavSegment")
        self._nav_settings_btn.setCheckable(True)
        self._nav_settings_btn.clicked.connect(lambda: self.switch_tab(1))

        self._nav_group.addButton(self._nav_focus_btn, 0)
        self._nav_group.addButton(self._nav_settings_btn, 1)
        nav_layout.addWidget(self._nav_focus_btn)
        nav_layout.addWidget(self._nav_settings_btn)
        header.addWidget(nav_frame)

        return header

    def switch_tab(self, index: int) -> None:
        """Switch between Fokus (0) and Einstellungen (1) views."""
        self._stack.setCurrentIndex(index)
        self._nav_focus_btn.setChecked(index == 0)
        self._nav_settings_btn.setChecked(index == 1)

    def _build_focus_view(self) -> QWidget:
        view = QWidget()
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(16)

        # Conditional update banner (hidden unless a newer GitHub release is found).
        self._update_banner = QFrame()
        self._update_banner.setStyleSheet(
            "background-color: #122B22; border: 1px solid #1F5C44; border-radius: 10px;"
        )
        upd_layout = QHBoxLayout(self._update_banner)
        upd_layout.setContentsMargins(14, 10, 14, 10)
        upd_layout.setSpacing(8)
        self._update_banner_lbl = QLabel("")
        self._update_banner_lbl.setStyleSheet(
            f"color: {ACCENT_EMERALD}; font-weight: 600; font-size: 13px;"
        )
        self._update_banner_install_btn = QPushButton("Jetzt installieren")
        self._update_banner_install_btn.setObjectName("PrimaryBtn")
        self._update_banner_install_btn.clicked.connect(self._on_install_update)
        self._update_banner_github_btn = QPushButton("GitHub")
        self._update_banner_github_btn.clicked.connect(self._on_open_release_page)
        upd_layout.addWidget(self._update_banner_lbl, 1)
        upd_layout.addWidget(self._update_banner_install_btn)
        upd_layout.addWidget(self._update_banner_github_btn)
        self._update_banner.hide()
        layout.addWidget(self._update_banner)

        # Conditional setup banner if API key is missing.
        self._api_banner = QFrame()
        self._api_banner.setStyleSheet(
            f"background-color: {AMBER_SURFACE}; border: 1px solid {AMBER_BORDER}; border-radius: 10px;"
        )
        banner_layout = QHBoxLayout(self._api_banner)
        banner_layout.setContentsMargins(14, 10, 14, 10)
        banner_lbl = QLabel("Setup nötig: Hinterlege zuerst deinen Gemini API-Key in den Einstellungen.")
        banner_lbl.setStyleSheet(f"color: {AMBER_TEXT}; font-weight: 600; font-size: 13px;")
        banner_btn = QPushButton("API-Key eintragen")
        banner_btn.clicked.connect(lambda: self.switch_tab(1))
        banner_layout.addWidget(banner_lbl)
        banner_layout.addStretch(1)
        banner_layout.addWidget(banner_btn)
        layout.addWidget(self._api_banner)

        # Hero goal entry section (flat on canvas, no enclosing card clutter).
        goal_section = QVBoxLayout()
        goal_section.setSpacing(7)
        goal_overline = QLabel("FOKUS-ZIEL")
        goal_overline.setProperty("class", "Overline")
        goal_section.addWidget(goal_overline)

        input_row = QHBoxLayout()
        input_row.setSpacing(10)
        self._goal_input = QLineEdit()
        self._goal_input.setObjectName("GoalInput")
        self._goal_input.setPlaceholderText("z.B. Mathe lernen, Steuererklärung machen, Hausarbeit schreiben...")
        self._goal_input.setText(self.config.last_goal)
        self._goal_input.returnPressed.connect(self._on_start_or_stop)

        self._goal_completer_model = QStringListModel(self)
        self._goal_completer = QCompleter(self._goal_completer_model, self)
        self._goal_completer.setCaseSensitivity(Qt.CaseInsensitive)
        self._goal_completer.setFilterMode(Qt.MatchContains)
        self._goal_completer.setCompletionMode(QCompleter.PopupCompletion)
        self._goal_input.setCompleter(self._goal_completer)
        input_row.addWidget(self._goal_input, 1)

        self._duration_combo = QComboBox()
        self._duration_combo.setToolTip("Optionale Ziel-Dauer für diesen Fokus-Block")
        for label, mins in (("Offen", 0), ("25 Min", 25), ("45 Min", 45), ("60 Min", 60), ("90 Min", 90)):
            self._duration_combo.addItem(label, mins)
        self._duration_combo.setMinimumWidth(92)
        input_row.addWidget(self._duration_combo)

        self._start_btn = QPushButton("Fokus starten")
        self._start_btn.setObjectName("PrimaryBtn")
        self._start_btn.clicked.connect(self._on_start_or_stop)
        input_row.addWidget(self._start_btn)

        self._pause_btn = QPushButton("Pausieren")
        self._pause_btn.setEnabled(False)
        self._pause_btn.clicked.connect(self.monitor.toggle_pause)
        input_row.addWidget(self._pause_btn)
        goal_section.addLayout(input_row)
        layout.addLayout(goal_section)

        # Live Context Strip.
        context_panel = QFrame()
        context_panel.setProperty("class", "SurfacePanel")
        ctx_layout = QVBoxLayout(context_panel)
        ctx_layout.setContentsMargins(16, 13, 16, 13)
        ctx_layout.setSpacing(6)

        ctx_top = QHBoxLayout()
        ctx_overline = QLabel("AKTIVER KONTEXT")
        ctx_overline.setProperty("class", "Overline")
        ctx_top.addWidget(ctx_overline)
        ctx_top.addStretch(1)

        self._process_chip = QLabel("Kein Fenster")
        self._process_chip.setStyleSheet(
            f"background-color: {BG_ELEVATED}; color: {TEXT_SECONDARY}; "
            f"border: 1px solid {BORDER_HAIRLINE}; border-radius: 6px; "
            f"padding: 2px 8px; font-family: {FONT_MONO}; font-size: 11.5px;"
        )
        ctx_top.addWidget(self._process_chip)
        ctx_layout.addLayout(ctx_top)

        self._state_detail_lbl = QLabel("Bereit für dein Fokus-Ziel.")
        self._state_detail_lbl.setWordWrap(True)
        self._state_detail_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 14px; font-weight: 500;")
        ctx_layout.addWidget(self._state_detail_lbl)

        self._active_window_lbl = QLabel("Warte auf aktive Fokus-Session.")
        self._active_window_lbl.setWordWrap(True)
        self._active_window_lbl.setStyleSheet(
            f"color: {TEXT_SECONDARY}; font-family: {FONT_MONO}; font-size: 12px;"
        )
        ctx_layout.addWidget(self._active_window_lbl)
        layout.addWidget(context_panel)

        # Unified Telemetry Strip (no 4 identical metric boxes).
        telemetry = QFrame()
        telemetry.setProperty("class", "SurfacePanel")
        tel_layout = QHBoxLayout(telemetry)
        tel_layout.setContentsMargins(18, 12, 18, 12)
        tel_layout.setSpacing(16)

        self._stat_focus_val = self._add_telemetry_cell(
            tel_layout, "FOKUSZEIT", "00:00", ACCENT_EMERALD, hero=True
        )
        tel_layout.addWidget(self._make_vertical_divider())
        self._stat_dist_val = self._add_telemetry_cell(
            tel_layout, "ABLENKUNGEN", "0", ACCENT_AMBER
        )
        tel_layout.addWidget(self._make_vertical_divider())
        self._stat_self_val = self._add_telemetry_cell(
            tel_layout, "SELBST KORRIGIERT", "0", ACCENT_INFO
        )
        tel_layout.addWidget(self._make_vertical_divider())
        self._stat_close_val = self._add_telemetry_cell(
            tel_layout, "AUTO-GESCHLOSSEN", "0", ACCENT_DANGER
        )
        layout.addWidget(telemetry)

        # Activity feed.
        feed_header = QHBoxLayout()
        feed_header.setSpacing(6)
        feed_lbl = QLabel("AKTIVITÄTSPROTOKOLL")
        feed_lbl.setProperty("class", "Overline")
        feed_header.addWidget(feed_lbl)

        self._today_chip = QLabel("Heute: 0 Min · 0 Sessions")
        self._today_chip.setStyleSheet(
            f"background-color: {BG_ELEVATED}; color: {ACCENT_EMERALD}; "
            f"border: 1px solid {BORDER_HAIRLINE}; border-radius: 6px; "
            f"padding: 2px 8px; font-family: {FONT_MONO}; font-size: 11px; font-weight: 600;"
        )
        feed_header.addWidget(self._today_chip)
        feed_header.addStretch(1)

        history_btn = QPushButton("Verlauf")
        history_btn.setObjectName("GhostBtn")
        history_btn.clicked.connect(self._open_history_dialog)
        feed_header.addWidget(history_btn)

        memory_btn = QPushButton("KI-Gedächtnis")
        memory_btn.setObjectName("GhostBtn")
        memory_btn.clicked.connect(self._open_memory_dialog)
        feed_header.addWidget(memory_btn)

        reset_overrides_btn = QPushButton("Ziel-Gedächtnis zurücksetzen")
        reset_overrides_btn.setObjectName("GhostBtn")
        reset_overrides_btn.clicked.connect(self._on_clear_goal_overrides)
        feed_header.addWidget(reset_overrides_btn)
        layout.addLayout(feed_header)

        self._log_list = QListWidget()
        layout.addWidget(self._log_list, 1)

        return view

    def _add_telemetry_cell(
        self,
        parent_layout: QHBoxLayout,
        label: str,
        initial: str,
        color: str,
        hero: bool = False,
    ) -> QLabel:
        col = QVBoxLayout()
        col.setSpacing(3)
        lbl = QLabel(label)
        lbl.setProperty("class", "Overline")
        val = QLabel(initial)
        size_px = "23px" if hero else "19px"
        val.setStyleSheet(
            f"font-family: {FONT_MONO}; font-size: {size_px}; font-weight: 700; color: {color};"
        )
        col.addWidget(lbl)
        col.addWidget(val)
        parent_layout.addLayout(col, 1 if hero else 1)
        return val

    def _build_settings_view(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(2, 4, 8, 8)
        layout.setSpacing(18)

        # Section 1: AI Configuration.
        layout.addWidget(self._section_title("KI-KONFIGURATION"))
        ai_grid = QGridLayout()
        ai_grid.setHorizontalSpacing(14)
        ai_grid.setVerticalSpacing(10)
        ai_grid.setColumnStretch(1, 1)

        ai_grid.addWidget(self._field_label("KI-Anbieter"), 0, 0)
        self._provider_combo = QComboBox()
        self._provider_combo.addItem("Google Gemini (Empfohlen · Gemini 3.5 Flash-Lite)", "gemini")
        self._provider_combo.addItem("OpenAI-kompatibel (OpenAI / Groq / OpenRouter)", "openai_compatible")
        idx = 0 if self.config.provider != "openai_compatible" else 1
        self._provider_combo.setCurrentIndex(idx)
        self._provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        ai_grid.addWidget(self._provider_combo, 0, 1, 1, 2)

        ai_grid.addWidget(self._field_label("API-Key"), 1, 0)
        self._api_key_edit = QLineEdit(self.config.api_key)
        self._api_key_edit.setEchoMode(QLineEdit.Password)
        self._api_key_edit.setPlaceholderText("Deinen persönlichen API-Key einfügen...")
        ai_grid.addWidget(self._api_key_edit, 1, 1)

        self._toggle_key_btn = QPushButton("Zeigen")
        self._toggle_key_btn.setCheckable(True)
        self._toggle_key_btn.toggled.connect(self._on_toggle_key_visibility)
        ai_grid.addWidget(self._toggle_key_btn, 1, 2)

        ai_grid.addWidget(self._field_label("Modell"), 2, 0)
        self._model_edit = QLineEdit(self.config.model)
        ai_grid.addWidget(self._model_edit, 2, 1, 1, 2)

        self._best_free_model_check = QCheckBox(
            f"Bestes Modell für Free-Key ({BEST_FREE_KEY_MODEL})"
        )
        self._best_free_model_check.setToolTip(
            "Nutzt automatisch das empfohlene Modell für kostenlose Gemini API-Keys"
        )
        self._best_free_model_check.toggled.connect(self._on_best_free_model_toggled)
        ai_grid.addWidget(self._best_free_model_check, 3, 1, 1, 2)

        self._base_url_lbl = self._field_label("Base-URL")
        self._base_url_edit = QLineEdit(self.config.base_url)
        ai_grid.addWidget(self._base_url_lbl, 4, 0)
        ai_grid.addWidget(self._base_url_edit, 4, 1, 1, 2)

        key_hint = QLabel(
            "Kostenloser Gemini-Key: "
            f'<a style="color:{ACCENT_EMERALD}; text-decoration:none;" '
            'href="https://aistudio.google.com/apikey">aistudio.google.com/apikey</a>'
        )
        key_hint.setOpenExternalLinks(True)
        key_hint.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12.5px;")
        ai_grid.addWidget(key_hint, 5, 1)

        self._test_ai_btn = QPushButton("KI-Verbindung testen")
        self._test_ai_btn.clicked.connect(self._on_test_ai)
        ai_grid.addWidget(self._test_ai_btn, 5, 2)

        self._test_ai_status = QLabel("")
        self._test_ai_status.setWordWrap(True)
        self._test_ai_status.setStyleSheet("font-size: 12.5px;")
        ai_grid.addWidget(self._test_ai_status, 6, 1, 1, 2)
        layout.addLayout(ai_grid)

        layout.addWidget(self._make_hairline())

        # Section 2: Voice & Timings.
        layout.addWidget(self._section_title("SPRACHAUSGABE & TIMING"))
        beh_grid = QGridLayout()
        beh_grid.setHorizontalSpacing(14)
        beh_grid.setVerticalSpacing(10)
        beh_grid.setColumnStretch(1, 1)

        self._voice_enabled_check = QCheckBox("Sprachausgabe (Edge-TTS, 1,25×) aktivieren")
        self._voice_enabled_check.setChecked(self.config.voice_enabled)
        self._voice_enabled_check.toggled.connect(self._on_voice_enabled_toggled)
        beh_grid.addWidget(self._voice_enabled_check, 0, 0, 1, 3)

        beh_grid.addWidget(self._field_label("Edge-TTS Stimme"), 1, 0)
        self._voice_combo = QComboBox()
        for voice_id, label in GERMAN_VOICES:
            self._voice_combo.addItem(label, voice_id)
        v_idx = max(0, self._voice_combo.findData(self.config.voice))
        self._voice_combo.setCurrentIndex(v_idx)
        beh_grid.addWidget(self._voice_combo, 1, 1)

        self._test_voice_btn = QPushButton("Stimme testen")
        self._test_voice_btn.clicked.connect(self._on_test_voice)
        beh_grid.addWidget(self._test_voice_btn, 1, 2)

        beh_grid.addWidget(self._field_label("Lautstärke"), 2, 0)
        vol_row = QHBoxLayout()
        vol_row.setSpacing(10)
        self._volume_slider = QSlider(Qt.Horizontal)
        self._volume_slider.setRange(5, 100)
        self._volume_slider.setSingleStep(5)
        self._volume_slider.setPageStep(10)
        self._volume_slider.setValue(max(5, min(100, self.config.voice_volume)))
        self._volume_slider.valueChanged.connect(
            lambda v: self._volume_lbl.setText(f"{v} %")
        )
        self._volume_lbl = QLabel(f"{self._volume_slider.value()} %")
        self._volume_lbl.setStyleSheet(
            f"font-family: {FONT_MONO}; color: {TEXT_PRIMARY}; min-width: 46px;"
        )
        vol_row.addWidget(self._volume_slider, 1)
        vol_row.addWidget(self._volume_lbl)
        beh_grid.addLayout(vol_row, 2, 1)

        beh_grid.addWidget(self._field_label("Tab-Wechsel-Puffer (Sek.)"), 3, 0)
        self._debounce_spin = QSpinBox()
        self._debounce_spin.setButtonSymbols(QAbstractSpinBox.PlusMinus)
        self._debounce_spin.setRange(2, 60)
        self._debounce_spin.setValue(self.config.debounce_seconds)
        beh_grid.addWidget(self._debounce_spin, 3, 1)

        beh_grid.addWidget(self._field_label("Auto-Close Countdown (Sek.)"), 4, 0)
        self._countdown_spin = QSpinBox()
        self._countdown_spin.setButtonSymbols(QAbstractSpinBox.PlusMinus)
        self._countdown_spin.setRange(5, 300)
        self._countdown_spin.setValue(self.config.countdown_seconds)
        beh_grid.addWidget(self._countdown_spin, 4, 1)
        layout.addLayout(beh_grid)
        self._on_voice_enabled_toggled(self._voice_enabled_check.isChecked())

        layout.addWidget(self._make_hairline())

        # Section 3: Permanent Green Eye Overlay.
        layout.addWidget(self._section_title("GRÜNES AUGE OVERLAY (PERMANENT)"))
        eye_grid = QGridLayout()
        eye_grid.setHorizontalSpacing(14)
        eye_grid.setVerticalSpacing(10)
        eye_grid.setColumnStretch(1, 1)

        eye_grid.addWidget(self._field_label("Größe"), 0, 0)
        self._eye_size_slider = QSlider(Qt.Horizontal)
        self._eye_size_slider.setRange(44, 120)
        self._eye_size_slider.setSingleStep(2)
        self._eye_size_slider.setPageStep(8)
        self._eye_size_slider.setValue(max(44, min(120, self.config.eye_size)))
        self._eye_size_slider.valueChanged.connect(self._on_eye_size_changed)
        eye_grid.addWidget(self._eye_size_slider, 0, 1)

        self._eye_size_lbl = QLabel(f"{self._eye_size_slider.value()} px")
        self._eye_size_lbl.setStyleSheet(
            f"font-family: {FONT_MONO}; color: {TEXT_PRIMARY}; min-width: 54px;"
        )
        eye_grid.addWidget(self._eye_size_lbl, 0, 2)

        reset_eye_btn = QPushButton("Nach oben Mitte zurücksetzen")
        reset_eye_btn.clicked.connect(self.eye_overlay.reset_top_center)
        eye_grid.addWidget(reset_eye_btn, 0, 3)

        self._show_yellow_check = QCheckBox("Gelbe Prüf-Phase am Auge anzeigen (aus = bleibt grün)")
        self._show_yellow_check.setChecked(self.config.show_checking_yellow)
        self._show_yellow_check.toggled.connect(self.eye_overlay.set_show_checking_yellow)
        eye_grid.addWidget(self._show_yellow_check, 1, 0, 1, 4)
        layout.addLayout(eye_grid)

        layout.addWidget(self._make_hairline())

        # Section 3b: Fullscreen Phone Reminder on Idle.
        layout.addWidget(self._section_title("HANDY-ERINNERUNG (INAKTIVITÄT)"))
        phone_grid = QGridLayout()
        phone_grid.setHorizontalSpacing(14)
        phone_grid.setVerticalSpacing(10)
        phone_grid.setColumnStretch(1, 1)

        self._phone_reminder_check = QCheckBox(
            "Handy-weg Vollbild-Animation bei Inaktivität anzeigen (pausiert bei Videos)"
        )
        self._phone_reminder_check.setChecked(self.config.phone_reminder_enabled)
        self._phone_reminder_check.toggled.connect(self._on_phone_reminder_toggled)
        phone_grid.addWidget(self._phone_reminder_check, 0, 0, 1, 3)

        phone_grid.addWidget(self._field_label("Inaktivität bis Anzeige (Min.)"), 1, 0)
        self._phone_minutes_spin = QSpinBox()
        self._phone_minutes_spin.setButtonSymbols(QAbstractSpinBox.PlusMinus)
        self._phone_minutes_spin.setRange(1, 15)
        self._phone_minutes_spin.setValue(max(1, min(15, self.config.phone_reminder_minutes)))
        phone_grid.addWidget(self._phone_minutes_spin, 1, 1)

        test_phone_btn = QPushButton("Animation testen")
        test_phone_btn.clicked.connect(lambda: self.phone_overlay.show_animation(preview_grace_s=0.65))
        phone_grid.addWidget(test_phone_btn, 1, 2)
        layout.addLayout(phone_grid)
        self._on_phone_reminder_toggled(self._phone_reminder_check.isChecked())

        layout.addWidget(self._make_hairline())

        # Section 4: App Rules.
        layout.addWidget(self._section_title("PROGRAMM-REGELN"))
        lists_grid = QGridLayout()
        lists_grid.setHorizontalSpacing(14)
        lists_grid.setVerticalSpacing(6)

        lists_grid.addWidget(self._field_label("Immer erlaubte Programme (1 pro Zeile)"), 0, 0)
        lists_grid.addWidget(self._field_label("Geschützte Editoren (nur minimieren)"), 0, 1)

        self._allowed_edit = QPlainTextEdit("\n".join(self.config.always_allowed_apps))
        self._allowed_edit.setFixedHeight(96)
        lists_grid.addWidget(self._allowed_edit, 1, 0)

        self._protected_edit = QPlainTextEdit("\n".join(self.config.protected_editors))
        self._protected_edit.setFixedHeight(96)
        lists_grid.addWidget(self._protected_edit, 1, 1)
        layout.addLayout(lists_grid)

        memory_row = QHBoxLayout()
        memory_row.setSpacing(10)
        self._memory_count_lbl = QLabel(
            f"Gelernte KI-Urteile (alle Ziele): {self.monitor.goal_memory_count}"
        )
        self._memory_count_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12.5px;")
        manage_mem_btn = QPushButton("KI-Gedächtnis verwalten")
        manage_mem_btn.clicked.connect(self._open_memory_dialog)
        clear_mem_btn = QPushButton("Gesamtes KI-Gedächtnis leeren")
        clear_mem_btn.clicked.connect(self._on_clear_all_memory)
        memory_row.addWidget(self._memory_count_lbl, 1)
        memory_row.addWidget(manage_mem_btn)
        memory_row.addWidget(clear_mem_btn)
        layout.addLayout(memory_row)

        layout.addWidget(self._make_hairline())

        # Section 5: GitHub Updates.
        layout.addWidget(self._section_title("UPDATES"))
        upd_grid = QGridLayout()
        upd_grid.setHorizontalSpacing(14)
        upd_grid.setVerticalSpacing(8)
        upd_grid.setColumnStretch(0, 1)

        self._auto_update_check = QCheckBox("Beim Start automatisch nach Updates suchen")
        self._auto_update_check.setChecked(self.config.auto_check_updates)
        self._auto_update_check.toggled.connect(self._on_auto_update_toggled)
        upd_grid.addWidget(self._auto_update_check, 0, 0, 1, 3)

        self._auto_install_check = QCheckBox("Neue Versionen automatisch herunterladen & installieren")
        self._auto_install_check.setChecked(self.config.auto_install_updates)
        self._auto_install_check.setEnabled(self.config.auto_check_updates)
        upd_grid.addWidget(self._auto_install_check, 1, 0, 1, 3)

        repo_lbl = QLabel(
            f"Aktuelle Version: v{APP_VERSION} · GitHub: "
            f'<a style="color:{ACCENT_EMERALD}; text-decoration:none;" '
            f'href="https://github.com/{GITHUB_REPO}/releases">{GITHUB_REPO}</a>'
        )
        repo_lbl.setOpenExternalLinks(True)
        repo_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12.5px;")
        upd_grid.addWidget(repo_lbl, 2, 0)

        self._check_updates_btn = QPushButton("Nach Updates suchen")
        self._check_updates_btn.clicked.connect(lambda: self._start_update_check(manual=True))
        upd_grid.addWidget(self._check_updates_btn, 2, 1)

        changelog_btn = QPushButton("Changelog")
        changelog_btn.clicked.connect(self._open_changelog)
        upd_grid.addWidget(changelog_btn, 2, 2)

        self._settings_install_btn = QPushButton("Jetzt installieren")
        self._settings_install_btn.setObjectName("PrimaryBtn")
        self._settings_install_btn.hide()
        self._settings_install_btn.clicked.connect(self._on_install_update)
        upd_grid.addWidget(self._settings_install_btn, 3, 1, 1, 2)

        self._update_status_lbl = QLabel("")
        self._update_status_lbl.setWordWrap(True)
        self._update_status_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12.5px;")
        upd_grid.addWidget(self._update_status_lbl, 4, 0, 1, 3)
        layout.addLayout(upd_grid)

        save_row = QHBoxLayout()
        save_row.setSpacing(12)
        self._reset_settings_btn = QPushButton("Auf Standard zurücksetzen")
        self._reset_settings_btn.setToolTip(
            "Setzt alle Einstellungen außer deinem KI API-Key auf die Standardwerte zurück"
        )
        self._reset_settings_btn.clicked.connect(self._on_reset_settings)
        save_row.addWidget(self._reset_settings_btn)
        self._save_feedback_lbl = QLabel("")
        self._save_feedback_lbl.setStyleSheet(
            f"color: {ACCENT_EMERALD}; font-size: 12.5px; font-weight: 600;"
        )
        save_row.addWidget(self._save_feedback_lbl)
        save_row.addStretch(1)
        save_btn = QPushButton("Einstellungen speichern")
        save_btn.setObjectName("PrimaryBtn")
        save_btn.clicked.connect(self._on_save_settings)
        save_row.addWidget(save_btn)
        layout.addLayout(save_row)

        self._on_provider_changed()
        self._settings_wheel_filter = _IgnoreWheelFilter(container)
        for widget_cls in (QAbstractSpinBox, QComboBox, QSlider):
            for ctrl in container.findChildren(widget_cls):
                ctrl.setFocusPolicy(Qt.StrongFocus)
                ctrl.installEventFilter(self._settings_wheel_filter)
        scroll.setWidget(container)
        return scroll

    def _section_title(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setProperty("class", "Overline")
        return lbl

    def _field_label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setProperty("class", "FieldLabel")
        return lbl

    def _setup_tray(self, icon) -> None:
        self._tray = QSystemTrayIcon(icon, self)
        self._tray.setToolTip(APP_NAME)
        tray_menu = QMenu(self)

        open_act = tray_menu.addAction("Öffnen")
        open_act.triggered.connect(self.bring_to_front)

        self._tray_pause_act = tray_menu.addAction("Pausieren")
        self._tray_pause_act.triggered.connect(self.monitor.toggle_pause)

        tray_menu.addSeparator()
        quit_act = tray_menu.addAction("Beenden")
        quit_act.triggered.connect(self.quit_application)

        self._tray.setContextMenu(tray_menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.show()

    def _setup_shortcuts(self) -> None:
        pause_sc = QShortcut(QKeySequence("Ctrl+P"), self)
        pause_sc.activated.connect(self.monitor.toggle_pause)
        settings_sc = QShortcut(QKeySequence("Ctrl+,"), self)
        settings_sc.activated.connect(
            lambda: self.switch_tab(1 if self._stack.currentIndex() == 0 else 0)
        )

    def _wire_signals(self) -> None:
        self.monitor.state_changed.connect(self._on_state_changed)
        self.monitor.window_updated.connect(self._on_window_updated)
        self.monitor.warning_started.connect(self._on_warning_started)
        self.monitor.warning_tick.connect(self._on_warning_tick)
        self.monitor.warning_ended.connect(self._on_warning_ended)
        self.monitor.proof_checking_started.connect(self._on_proof_checking_started)
        self.monitor.proof_rejected.connect(self._on_proof_rejected)
        self.monitor.proof_error.connect(self._on_proof_error)
        self.monitor.stats_updated.connect(self._on_stats_updated)
        self.monitor.log_entry.connect(self._on_log_entry)
        self.monitor.error_occurred.connect(self._on_error_occurred)
        self.monitor.phone_reminder_show.connect(lambda: self.phone_overlay.show_animation(0.0))
        self.monitor.phone_reminder_hide.connect(self.phone_overlay.dismiss)
        self.monitor.memory_updated.connect(self._on_memory_updated)
        if hasattr(self.monitor, "tts_error"):
            self.monitor.tts_error.connect(self._on_tts_error)
        if hasattr(self.monitor, "session_completed"):
            self.monitor.session_completed.connect(self._on_session_completed)
        if hasattr(self.monitor, "secret_goal_triggered"):
            self.monitor.secret_goal_triggered.connect(lambda _g: self.eye_overlay.trigger_eye_roll())
        if hasattr(self.monitor, "streak_milestone"):
            self.monitor.streak_milestone.connect(lambda _m: self.eye_overlay.trigger_golden_streak())
        self._test_voice_error.connect(self._on_tts_error)

        self.eye_overlay.open_requested.connect(self.bring_to_front)
        self.eye_overlay.pause_toggled.connect(self.monitor.toggle_pause)
        self.eye_overlay.position_changed.connect(self._on_eye_moved)
        self.eye_overlay.quit_requested.connect(self.quit_application)
        if hasattr(self.eye_overlay, "ricochet_triggered"):
            self.eye_overlay.ricochet_triggered.connect(self._on_ricochet_triggered)
        self.ricochet_overlay.finished.connect(self.quit_application)

        if hasattr(self.phone_overlay, "dismissed") and hasattr(self.monitor, "on_phone_overlay_dismissed"):
            self.phone_overlay.dismissed.connect(self.monitor.on_phone_overlay_dismissed)

        self.countdown_overlay.proof_requested.connect(self._on_proof_requested)
        self.countdown_overlay.close_now_clicked.connect(self.monitor.close_current_warning_now)

    def _sync_best_free_model_ui(self) -> None:
        is_openai = self._provider_combo.currentData() == "openai_compatible"
        self._best_free_model_check.setVisible(not is_openai)
        is_best_free = (not is_openai) and (self._model_edit.text().strip() == BEST_FREE_KEY_MODEL)
        self._best_free_model_check.blockSignals(True)
        self._best_free_model_check.setChecked(is_best_free)
        self._best_free_model_check.blockSignals(False)
        self._model_edit.setEnabled(is_openai or not is_best_free)

    def _on_best_free_model_toggled(self, checked: bool) -> None:
        if self._provider_combo.currentData() == "openai_compatible":
            return
        if checked:
            current = self._model_edit.text().strip()
            if current and current != BEST_FREE_KEY_MODEL:
                self._previous_custom_model = current
            self._model_edit.setText(BEST_FREE_KEY_MODEL)
            self._model_edit.setEnabled(False)
        else:
            self._model_edit.setEnabled(True)
            if self._previous_custom_model and self._previous_custom_model != BEST_FREE_KEY_MODEL:
                self._model_edit.setText(self._previous_custom_model)

    def _on_provider_changed(self) -> None:
        is_openai = self._provider_combo.currentData() == "openai_compatible"
        self._base_url_lbl.setVisible(is_openai)
        self._base_url_edit.setVisible(is_openai)
        current_model = self._model_edit.text().strip()
        if not is_openai and current_model in ("gpt-4o-mini", "gemini-2.5-flash", ""):
            self._model_edit.setText(DEFAULT_GEMINI_MODEL)
        elif is_openai and current_model in (
            DEFAULT_GEMINI_MODEL,
            "gemini-4-hydrogen",
            "gemini-2.5-flash",
            "",
        ):
            self._model_edit.setText("gpt-4o-mini")
        self._sync_best_free_model_ui()

    def _on_toggle_key_visibility(self, checked: bool) -> None:
        self._api_key_edit.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        self._toggle_key_btn.setText("Verbergen" if checked else "Zeigen")

    def _on_voice_enabled_toggled(self, enabled: bool) -> None:
        self._voice_combo.setEnabled(enabled)
        self._volume_slider.setEnabled(enabled)
        self._test_voice_btn.setEnabled(enabled)

    def _on_auto_update_toggled(self, enabled: bool) -> None:
        self._auto_install_check.setEnabled(enabled)

    def _on_phone_reminder_toggled(self, enabled: bool) -> None:
        self._phone_minutes_spin.setEnabled(enabled)

    def _format_model_subtitle(self) -> str:
        model = (self.config.model or "").strip() or DEFAULT_GEMINI_MODEL
        if self.config.provider == "gemini" and model == "gemini-3.5-flash-lite":
            return "KI-Fokus-Assistent · Gemini 3.5 Flash-Lite"
        if self.config.provider == "gemini" and model == "gemini-4-hydrogen":
            return "KI-Fokus-Assistent · Gemini 4 Hydrogen"
        return f"KI-Fokus-Assistent · {model}"

    def _refresh_header_subtitle(self) -> None:
        if hasattr(self, "_header_sub_lbl"):
            self._header_sub_lbl.setText(self._format_model_subtitle())

    def _refresh_goal_suggestions(self) -> None:
        suggestions: list[str] = []
        seen: set[str] = set()

        def _add(goal: str) -> None:
            clean = (goal or "").strip()
            norm = " ".join(clean.lower().split())
            if clean and norm not in seen:
                seen.add(norm)
                suggestions.append(clean)

        history = getattr(self.monitor, "session_history", None)
        if history is not None and hasattr(history, "recent_goals"):
            for g in history.recent_goals():
                _add(g)
        goal_mem = getattr(self.monitor, "goal_memory", None)
        if goal_mem is not None and hasattr(goal_mem, "list_goals"):
            for g in goal_mem.list_goals():
                _add(g)
        _add(self.config.last_goal)
        self._goal_completer_model.setStringList(suggestions)

    def _refresh_today_summary(self) -> None:
        history = getattr(self.monitor, "session_history", None)
        summary = history.today_summary() if (history is not None and hasattr(history, "today_summary")) else {}
        summary = summary or {}
        secs = int(summary.get("focus_seconds", 0) or 0)
        mins = int(summary.get("focus_minutes", secs // 60) or 0)
        sessions = int(summary.get("sessions", 0) or 0)
        self._today_chip.setText(f"Heute: {mins} Min · {sessions} Sessions")

    def _on_memory_updated(self, count: int) -> None:
        self._memory_count_lbl.setText(f"Gelernte KI-Urteile (alle Ziele): {count}")
        self._refresh_goal_suggestions()

    def _on_clear_goal_overrides(self) -> None:
        typed_goal = self._goal_input.text().strip()
        try:
            sig = inspect.signature(self.monitor.clear_session_overrides)
            if "goal_override" in sig.parameters:
                self.monitor.clear_session_overrides(goal_override=typed_goal)
                return
        except (TypeError, ValueError):
            pass
        self.monitor.clear_session_overrides()

    def _on_memory_dialog_changed(self) -> None:
        if hasattr(self.monitor, "notify_memory_changed"):
            self.monitor.notify_memory_changed()
        else:
            self._on_memory_updated(self.monitor.goal_memory_count)

    def _open_memory_dialog(self) -> None:
        goal_mem = getattr(self.monitor, "goal_memory", None)
        if goal_mem is None:
            return
        dlg = GoalMemoryDialog(
            goal_memory=goal_mem,
            initial_goal=self._goal_input.text().strip(),
            on_changed=self._on_memory_dialog_changed,
            parent=self,
        )
        dlg.exec()

    def _open_history_dialog(self) -> None:
        history = getattr(self.monitor, "session_history", None)
        dlg = HistoryDialog(
            session_history=history,
            on_changed=lambda: (self._refresh_today_summary(), self._refresh_goal_suggestions()),
            parent=self,
        )
        dlg.exec()
        self._refresh_today_summary()

    def _on_tts_error(self, message: str) -> None:
        self._on_log_entry("error", message)

    def _on_session_completed(self, summary: dict) -> None:
        goal = str(summary.get("goal", "")).strip()
        mins = int(summary.get("target_minutes", 0) or 0)
        if goal and mins > 0:
            self._on_log_entry("ok", f"Fokus-Block abgeschlossen: „{goal}“ ({mins} Min erreicht).")
        self._refresh_today_summary()
        self._refresh_goal_suggestions()

    def _on_clear_all_memory(self) -> None:
        removed = self.monitor.clear_all_goal_memory()
        QMessageBox.information(
            self,
            APP_NAME,
            f"Gesamtes KI-Gedächtnis geleert ({removed} gespeicherte Urteile entfernt).",
        )

    def _on_eye_size_changed(self, value: int) -> None:
        self._eye_size_lbl.setText(f"{value} px")
        self.eye_overlay.set_eye_size(value)

    def _collect_config_from_form(self) -> AppConfig:
        allowed = [line.strip() for line in self._allowed_edit.toPlainText().splitlines() if line.strip()]
        protected = [line.strip() for line in self._protected_edit.toPlainText().splitlines() if line.strip()]
        provider = str(self._provider_combo.currentData())
        model = (
            BEST_FREE_KEY_MODEL
            if (provider == "gemini" and self._best_free_model_check.isChecked())
            else (self._model_edit.text().strip() or DEFAULT_GEMINI_MODEL)
        )
        return AppConfig(
            provider=provider,
            api_key=self._api_key_edit.text().strip(),
            model=model,
            base_url=self._base_url_edit.text().strip() or "https://api.openai.com/v1",
            voice=str(self._voice_combo.currentData()),
            voice_enabled=self._voice_enabled_check.isChecked(),
            voice_volume=self._volume_slider.value(),
            voice_rate=self.config.voice_rate,
            debounce_seconds=self._debounce_spin.value(),
            countdown_seconds=self._countdown_spin.value(),
            poll_interval_ms=self.config.poll_interval_ms,
            eye_size=self._eye_size_slider.value(),
            eye_x=-1 if self.eye_overlay.is_auto_centered else self.eye_overlay.x(),
            eye_y=self.eye_overlay.y(),
            show_checking_yellow=self._show_yellow_check.isChecked(),
            phone_reminder_enabled=self._phone_reminder_check.isChecked(),
            phone_reminder_minutes=self._phone_minutes_spin.value(),
            last_goal=self._goal_input.text().strip(),
            auto_check_updates=self._auto_update_check.isChecked(),
            auto_install_updates=self._auto_install_check.isChecked(),
            always_allowed_apps=allowed,
            protected_editors=protected,
        )

    def _apply_config_to_form(self, cfg: AppConfig) -> None:
        self._provider_combo.setCurrentIndex(0 if cfg.provider != "openai_compatible" else 1)
        self._on_provider_changed()
        self._api_key_edit.setText(cfg.api_key)
        self._model_edit.setText(cfg.model)
        self._previous_custom_model = (
            cfg.model.strip()
            if cfg.provider != "openai_compatible"
            and cfg.model.strip() != BEST_FREE_KEY_MODEL
            else ""
        )
        self._sync_best_free_model_ui()
        self._base_url_edit.setText(cfg.base_url)
        self._voice_enabled_check.setChecked(cfg.voice_enabled)
        self._on_voice_enabled_toggled(cfg.voice_enabled)
        self._voice_combo.setCurrentIndex(max(0, self._voice_combo.findData(cfg.voice)))
        self._volume_slider.setValue(max(5, min(100, cfg.voice_volume)))
        self._debounce_spin.setValue(cfg.debounce_seconds)
        self._countdown_spin.setValue(cfg.countdown_seconds)
        self._eye_size_slider.setValue(max(44, min(120, cfg.eye_size)))
        self._show_yellow_check.setChecked(cfg.show_checking_yellow)
        self._phone_reminder_check.setChecked(cfg.phone_reminder_enabled)
        self._on_phone_reminder_toggled(cfg.phone_reminder_enabled)
        self._phone_minutes_spin.setValue(max(1, min(15, cfg.phone_reminder_minutes)))
        self._allowed_edit.setPlainText("\n".join(cfg.always_allowed_apps))
        self._protected_edit.setPlainText("\n".join(cfg.protected_editors))
        self._auto_update_check.setChecked(cfg.auto_check_updates)
        self._on_auto_update_toggled(cfg.auto_check_updates)
        self._auto_install_check.setChecked(cfg.auto_install_updates)
        if not self.monitor.is_running:
            self._goal_input.setText(cfg.last_goal)

    def _on_save_settings(self) -> None:
        self.config = self._collect_config_from_form()
        self.config.save()
        self.monitor.update_config(self.config)
        self.eye_overlay.set_eye_size(self.config.eye_size)
        self.eye_overlay.set_show_checking_yellow(self.config.show_checking_yellow)
        self._refresh_header_subtitle()
        self._refresh_api_banner()
        self._on_log_entry("ok", "Einstellungen gespeichert.")
        self._save_feedback_seq += 1
        seq = self._save_feedback_seq
        self._save_feedback_lbl.setText("✓ Einstellungen gespeichert")
        QTimer.singleShot(
            3500,
            lambda: self._save_feedback_lbl.setText("") if self._save_feedback_seq == seq else None,
        )

    def _on_reset_settings(self) -> None:
        answer = QMessageBox.question(
            self,
            "Einstellungen zurücksetzen",
            "Alle Einstellungen auf Standardwerte zurücksetzen?\n\n"
            "Dein gespeicherter KI API-Key bleibt erhalten.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer == QMessageBox.Yes:
            self.reset_settings_to_defaults()

    def reset_settings_to_defaults(self) -> None:
        """Reset all settings to defaults while preserving only the user's API key."""
        preserved_key = self._api_key_edit.text().strip() or self.config.api_key
        fresh = AppConfig(api_key=preserved_key).reset_keeping_api_key()
        if self.monitor.is_running:
            fresh.last_goal = self._goal_input.text().strip()
        self.config = fresh
        self._apply_config_to_form(fresh)
        self.eye_overlay.set_eye_size(fresh.eye_size)
        self.eye_overlay.reset_top_center()
        self.eye_overlay.set_show_checking_yellow(fresh.show_checking_yellow)
        self.config.save()
        self.monitor.update_config(self.config)
        self._refresh_header_subtitle()
        self._refresh_api_banner()
        self._on_log_entry("info", "Einstellungen auf Standard zurückgesetzt (API-Key behalten).")
        self._save_feedback_seq += 1
        seq = self._save_feedback_seq
        self._save_feedback_lbl.setText("✓ Auf Standard zurückgesetzt (API-Key behalten)")
        QTimer.singleShot(
            3500,
            lambda: self._save_feedback_lbl.setText("") if self._save_feedback_seq == seq else None,
        )

    def _on_test_ai(self) -> None:
        candidate = self._collect_config_from_form()
        if not candidate.api_key:
            self._test_ai_status.setStyleSheet(f"color: {ACCENT_AMBER}; font-size: 12.5px;")
            self._test_ai_status.setText("Bitte zuerst einen API-Key eingeben.")
            return
        self._test_ai_btn.setEnabled(False)
        self._test_ai_status.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12.5px;")
        self._test_ai_status.setText("Teste KI-Verbindung...")
        self._test_thread = _ConnectionTestThread(candidate)
        self._test_thread.finished_result.connect(self._on_test_ai_done)
        self._test_thread.start()

    def _on_test_ai_done(self, ok: bool, msg: str) -> None:
        self._test_ai_btn.setEnabled(True)
        color = ACCENT_EMERALD if ok else ACCENT_DANGER
        self._test_ai_status.setStyleSheet(f"color: {color}; font-size: 12.5px;")
        self._test_ai_status.setText(msg)

    def _start_update_check(self, manual: bool) -> None:
        if self._update_check_thread is not None and self._update_check_thread.isRunning():
            return
        if self._update_dl_thread is not None and self._update_dl_thread.isRunning():
            return
        self._check_updates_btn.setEnabled(False)
        if manual:
            self._update_status_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12.5px;")
            self._update_status_lbl.setText("Prüfe GitHub auf neue Version...")
        self._update_check_thread = _UpdateCheckThread(manual=manual)
        self._update_check_thread.finished_check.connect(self._on_update_check_done)
        self._update_check_thread.start()

    def _on_update_check_done(self, result: UpdateCheckResult, manual: bool) -> None:
        self._check_updates_btn.setEnabled(True)
        if result.status == "update_available" and result.release is not None:
            self._available_release = result.release
            self._update_banner_lbl.setText(result.message)
            self._update_banner_install_btn.setEnabled(True)
            self._update_banner.show()
            self._settings_install_btn.setEnabled(True)
            self._settings_install_btn.show()
            self._update_status_lbl.setStyleSheet(f"color: {ACCENT_EMERALD}; font-size: 12.5px;")
            self._update_status_lbl.setText(result.message)
            self._on_log_entry("info", result.message)

            if (
                getattr(sys, "frozen", False)
                and result.release.download_url
                and self.config.auto_install_updates
                and not self.monitor.is_running
            ):
                self._start_update_download(result.release)
            return

        self._available_release = None
        self._update_banner.hide()
        self._settings_install_btn.hide()
        if manual or result.status == "up_to_date":
            color = ACCENT_EMERALD if result.status == "up_to_date" else (
                ACCENT_AMBER if result.status == "no_release" else ACCENT_DANGER
            )
            self._update_status_lbl.setStyleSheet(f"color: {color}; font-size: 12.5px;")
            self._update_status_lbl.setText(result.message)

    def _open_changelog(self) -> None:
        dlg = ChangelogDialog(available_release=self._available_release, parent=self)
        dlg.exec()

    def _on_open_release_page(self) -> None:
        url = (
            self._available_release.html_url
            if self._available_release
            else f"https://github.com/{GITHUB_REPO}/releases"
        )
        webbrowser.open(url)

    def _on_install_update(self) -> None:
        if self._pending_update_payload is not None:
            payload = self._pending_update_payload
            self._pending_update_payload = None
            self._apply_downloaded_update(payload)
            return
        release = self._available_release
        if release is None:
            return
        if not getattr(sys, "frozen", False) or not release.download_url:
            webbrowser.open(release.html_url)
            QMessageBox.information(
                self,
                APP_NAME,
                f"Release {release.tag_name} wurde im Browser geöffnet.",
            )
            return
        self._start_update_download(release)

    def _start_update_download(self, release: ReleaseInfo) -> None:
        if self._update_dl_thread is not None and self._update_dl_thread.isRunning():
            return
        self._update_banner_install_btn.setEnabled(False)
        self._settings_install_btn.setEnabled(False)
        self._check_updates_btn.setEnabled(False)
        self._update_banner.show()
        self._update_banner_lbl.setText(f"Update {release.tag_name} wird automatisch geladen...")
        self._update_status_lbl.setStyleSheet(f"color: {ACCENT_EMERALD}; font-size: 12.5px;")
        self._update_status_lbl.setText(f"Update {release.tag_name} wird geladen...")

        self._update_dl_thread = _UpdateDownloadThread(release)
        self._update_dl_thread.progress.connect(self._on_update_download_progress)
        self._update_dl_thread.status_text.connect(self._on_update_status_message)
        self._update_dl_thread.finished_payload.connect(self._on_update_download_done)
        self._update_dl_thread.failed.connect(self._on_update_download_failed)
        self._update_dl_thread.start()

    def _on_update_status_message(self, msg: str) -> None:
        self._update_banner_lbl.setText(msg)
        self._update_status_lbl.setText(msg)

    def _on_update_download_progress(self, pct: int) -> None:
        tag = self._available_release.tag_name if self._available_release else ""
        msg = f"Lade Update {tag}... {pct} %"
        self._update_banner_lbl.setText(msg)
        self._update_status_lbl.setText(msg)

    def _on_update_download_done(self, payload_dir_str: str) -> None:
        if self._update_dl_thread is not None and self._update_dl_thread.isRunning():
            self._update_dl_thread.wait(3000)

        install_dir = Path(sys.executable).resolve().parent
        if not can_write_install_dir(install_dir):
            self._on_update_download_failed(
                f"Keine Schreibrechte in {install_dir}. Bitte ZIP manuell von GitHub laden."
            )
            self._on_open_release_page()
            return

        if self.monitor.is_running:
            self._pending_update_payload = payload_dir_str
            msg = "Update bereit – wird nach Ende der Fokus-Session installiert."
            self._update_banner_lbl.setText(msg)
            self._update_banner_install_btn.setEnabled(True)
            self._update_banner.show()
            self._settings_install_btn.setEnabled(True)
            self._settings_install_btn.show()
            self._update_status_lbl.setStyleSheet(f"color: {ACCENT_EMERALD}; font-size: 12.5px;")
            self._update_status_lbl.setText(msg)
            self._on_log_entry("info", msg)
            return

        self._apply_downloaded_update(payload_dir_str)

    def _apply_downloaded_update(self, payload_dir_str: str) -> None:
        install_dir = Path(sys.executable).resolve().parent
        if not can_write_install_dir(install_dir):
            self._on_update_download_failed(
                f"Keine Schreibrechte in {install_dir}. Bitte ZIP manuell von GitHub laden."
            )
            self._on_open_release_page()
            return

        self._on_update_status_message("Installiere Update & starte neu...")
        QApplication.processEvents()
        try:
            launch_windows_self_update(Path(payload_dir_str), install_dir, os.getpid())
        except Exception as exc:
            self._on_update_download_failed(str(exc))
            return
        self.quit_application()

    def _on_update_download_failed(self, err_msg: str) -> None:
        self._update_banner_install_btn.setEnabled(True)
        self._settings_install_btn.setEnabled(True)
        self._check_updates_btn.setEnabled(True)
        msg = f"Update fehlgeschlagen: {err_msg}"
        self._update_banner_lbl.setText(msg)
        self._update_status_lbl.setStyleSheet(f"color: {ACCENT_DANGER}; font-size: 12.5px;")
        self._update_status_lbl.setText(msg)
        self._on_log_entry("error", msg)

    def _on_test_voice(self) -> None:
        if not self._voice_enabled_check.isChecked():
            return
        voice = str(self._voice_combo.currentData())
        volume = self._volume_slider.value()
        self.monitor.tts.speak(
            "FocusWatcher ist bereit. Bitte bleib fokussiert auf dein Ziel!",
            voice=voice,
            volume_percent=volume,
            rate=self.config.voice_rate,
            on_error=lambda err: self._test_voice_error.emit(err),
        )

    def _start_monitor_session(self, goal: str, target_minutes: int) -> bool:
        try:
            sig = inspect.signature(self.monitor.start_session)
            if "target_minutes" in sig.parameters:
                return bool(self.monitor.start_session(goal, target_minutes=target_minutes))
        except (TypeError, ValueError):
            pass
        return bool(self.monitor.start_session(goal))

    def _on_start_or_stop(self) -> None:
        if self.monitor.is_running:
            self.monitor.stop_session()
            return
        if self._api_key_edit.text().strip() != self.config.api_key:
            self.config = self._collect_config_from_form()
            self.config.save()
            self.monitor.update_config(self.config)
            self._refresh_api_banner()

        target_minutes = int(self._duration_combo.currentData() or 0)
        if self._start_monitor_session(self._goal_input.text(), target_minutes):
            self._active_target_minutes = target_minutes
            self._start_btn.setText("Beenden")
            self._start_btn.setObjectName("DangerBtn")
            self._start_btn.style().unpolish(self._start_btn)
            self._start_btn.style().polish(self._start_btn)
            self._pause_btn.setEnabled(True)
            self._goal_input.setEnabled(False)
            self._duration_combo.setEnabled(False)
            self._refresh_goal_suggestions()

    def _on_state_changed(self, state: str, detail: str) -> None:
        label, bg, border, fg = _STATE_BADGES.get(
            state, (state, BG_ELEVATED, BORDER_HAIRLINE, TEXT_SECONDARY)
        )
        self._state_badge.setText(f"● {label}")
        self._state_badge.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {border}; "
            "border-radius: 9px; padding: 4px 11px; font-size: 12px; font-weight: 700;"
        )
        self._state_detail_lbl.setText(detail)
        self.eye_overlay.set_status(state, detail)
        if state not in ("IDLE", "PAUSED"):
            self.ricochet_overlay.abort()
        tray_state = "FOCUSED" if (state in ("DEBOUNCING", "CHECKING") and not self.config.show_checking_yellow) else state
        if tray_state in self._tray_icons:
            self._tray.setIcon(self._tray_icons[tray_state])

        if state == "IDLE":
            self._active_target_minutes = 0
            self._start_btn.setText("Fokus starten")
            self._start_btn.setObjectName("PrimaryBtn")
            self._start_btn.style().unpolish(self._start_btn)
            self._start_btn.style().polish(self._start_btn)
            self._pause_btn.setEnabled(False)
            self._pause_btn.setText("Pausieren")
            self._tray_pause_act.setText("Pausieren")
            self._goal_input.setEnabled(True)
            self._duration_combo.setEnabled(True)
            self._refresh_today_summary()
            if self._pending_update_payload is not None and not self._quitting:
                payload = self._pending_update_payload
                self._pending_update_payload = None
                QTimer.singleShot(250, lambda p=payload: self._apply_downloaded_update(p))
        elif state == "PAUSED":
            self._pause_btn.setText("Fortsetzen")
            self._tray_pause_act.setText("Fortsetzen")
        elif self.monitor.is_running:
            self._pause_btn.setText("Pausieren")
            self._tray_pause_act.setText("Pausieren")

    def _on_window_updated(self, snapshot) -> None:
        self._process_chip.setText(snapshot.process_name)
        title = snapshot.window_title or "(ohne Titel)"
        extra = f"  ·  {snapshot.url}" if snapshot.url else ""
        self._active_window_lbl.setText(f"{title}{extra}")

    def _on_warning_started(
        self, snapshot, result, total_seconds: int, proof_allowed: bool = True
    ) -> None:
        target_text = f"{snapshot.process_name}  ·  {snapshot.window_title or snapshot.url}"
        top_offset = self.eye_overlay.y() + self.eye_overlay.height() + 14
        proc_lower = (snapshot.process_name or "").strip().lower()
        protected_lower = {p.strip().lower() for p in self.config.protected_editors if p.strip()}
        if snapshot.is_browser:
            close_label = "Tab schließen"
        elif proc_lower in protected_lower:
            close_label = "Fenster minimieren"
        else:
            close_label = "Fenster schließen"

        self.countdown_overlay.show_warning(
            target_text,
            result.voice_message,
            total_seconds,
            top_offset=top_offset,
            proof_allowed=proof_allowed,
            anchor_rect=self.eye_overlay.frameGeometry(),
            close_action_label=close_label,
        )

    def _on_proof_checking_started(self) -> None:
        self.countdown_overlay.set_proof_checking()
        self.eye_overlay.set_status("CHECKING", "KI prüft Screenshot-Beweis...")

    def _on_proof_rejected(self, reason: str) -> None:
        self.countdown_overlay.set_proof_rejected(reason)
        if self.monitor.state == "WARNING":
            self.eye_overlay.set_status("WARNING", reason)

    def _on_proof_error(self, error_msg: str) -> None:
        self.countdown_overlay.set_proof_error(error_msg)
        if self.monitor.state == "WARNING":
            self.eye_overlay.set_status("WARNING", error_msg)

    def _on_proof_requested(self) -> None:
        target = self.monitor.warning_target
        if target is None:
            return
        self.countdown_overlay.hide()
        QApplication.processEvents()
        jpeg_bytes = capture_window_jpeg(target.hwnd)
        self.countdown_overlay.show()
        self.monitor.submit_screenshot_proof(jpeg_bytes)

    def _on_warning_tick(self, remaining: int, total: int) -> None:
        self.countdown_overlay.update_countdown(remaining, total)
        self.eye_overlay.set_countdown(remaining, total)

    def _on_warning_ended(self, reason: str) -> None:
        del reason
        self.countdown_overlay.hide()

    def _on_stats_updated(self, stats: dict) -> None:
        secs = int(stats.get("focus_seconds", 0))
        mins, rem = divmod(secs, 60)
        hours, mins = divmod(mins, 60)
        time_str = f"{hours:02d}:{mins:02d}:{rem:02d}" if hours else f"{mins:02d}:{rem:02d}"
        target_mins = int(stats.get("target_minutes", self._active_target_minutes) or 0)
        if target_mins > 0:
            self._stat_focus_val.setText(f"{time_str} / {target_mins:02d}:00")
        else:
            self._stat_focus_val.setText(time_str)
        self._stat_dist_val.setText(str(stats.get("distractions", 0)))
        self._stat_self_val.setText(str(stats.get("self_corrected", 0)))
        self._stat_close_val.setText(str(stats.get("auto_closed", 0)))

    def _on_log_entry(self, level: str, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        glyph = {"ok": "●", "warn": "▲", "error": "✕"}.get(level, "·")
        item = QListWidgetItem(f"{stamp}   {glyph}   {message}")
        color_map = {
            "ok": QColor(ACCENT_EMERALD),
            "warn": QColor(ACCENT_AMBER),
            "error": QColor(ACCENT_DANGER),
            "info": QColor(TEXT_PRIMARY),
        }
        item.setForeground(color_map.get(level, QColor(TEXT_PRIMARY)))
        self._log_list.insertItem(0, item)
        while self._log_list.count() > 150:
            self._log_list.takeItem(self._log_list.count() - 1)

    def _on_error_occurred(self, message: str) -> None:
        if not self.monitor.is_running:
            QMessageBox.warning(self, APP_NAME, message)

    def _on_eye_moved(self, x: int, y: int) -> None:
        self.config.eye_x = x
        self.config.eye_y = y
        self.config.save()

    def _on_ricochet_triggered(self) -> None:
        eye_center = self.eye_overlay.frameGeometry().center()
        screen = self.eye_overlay.current_screen() if hasattr(self.eye_overlay, "current_screen") else None
        self.ricochet_overlay.play(eye_center, screen=screen)

    def _refresh_api_banner(self) -> None:
        self._api_banner.setVisible(not bool(self.config.api_key.strip()))

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.bring_to_front()

    def bring_to_front(self) -> None:
        """Show, restore, repaint, and activate the main window cleanly inside Qt."""
        if self.isMinimized():
            self.setWindowState((self.windowState() & ~Qt.WindowMinimized) | Qt.WindowActive)
        self.show()
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.repaint()
        if sys.platform == "win32":
            try:
                hwnd = int(self.winId())
                if hwnd:
                    ctypes.windll.user32.SetForegroundWindow(hwnd)
            except Exception:
                pass

    def nativeEvent(self, eventType, message):  # noqa: N802, N803
        if sys.platform == "win32" and bytes(eventType) in (
            b"windows_generic_MSG",
            b"windows_dispatcher_MSG",
        ):
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_FOCUSWATCHER_SHOW:
                    QTimer.singleShot(0, self.bring_to_front)
                    return True, 0
                if msg.message == _WM_SHOWWINDOW and int(msg.wParam) == 1 and self.isHidden():
                    QTimer.singleShot(0, self.bring_to_front)
            except Exception:
                pass
        return super().nativeEvent(eventType, message)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self._quitting and self._tray.isVisible():
            event.ignore()
            self.hide()
            if sys.platform == "win32":
                try:
                    hwnd = int(self.winId())
                    if hwnd and ctypes.windll.user32.IsWindowVisible(hwnd):
                        ctypes.windll.user32.ShowWindow(hwnd, _SW_HIDE)
                except Exception:
                    pass
            self._tray.showMessage(
                APP_NAME,
                "FocusWatcher läuft weiter im Hintergrund (grünes Auge oben in der Mitte).",
                QSystemTrayIcon.Information,
                2500,
            )
            return
        super().closeEvent(event)

    def quit_application(self) -> None:
        """Cleanly shut down monitor, background threads, overlays, tray, and exit."""
        self._quitting = True
        self.monitor.shutdown()
        for thread in (self._test_thread, self._update_check_thread, self._update_dl_thread):
            if thread is not None and thread.isRunning():
                thread.wait(3000)
        self.countdown_overlay.hide()
        self.phone_overlay.force_hide()
        self.ricochet_overlay.abort()
        self.eye_overlay.hide()
        self._tray.hide()
        QApplication.quit()
