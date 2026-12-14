"""Application entry point for FocusWatcher."""

from __future__ import annotations

import argparse
import ctypes
import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMessageBox

from focuswatcher import APP_NAME
from focuswatcher.config import AppConfig
from focuswatcher.goal_memory import GoalMemory
from focuswatcher.monitor import FocusMonitor
from focuswatcher.tts_engine import TTSEngine
from focuswatcher.ui.changelog_dialog import ChangelogDialog
from focuswatcher.ui.countdown_overlay import CountdownOverlay
from focuswatcher.ui.eye_overlay import EyeOverlayWindow
from focuswatcher.ui.main_window import MainWindow
from focuswatcher.ui.phone_ban_overlay import PhoneBanOverlay, paint_phone_ban_frame
from focuswatcher.ui.resources import create_app_icon, paint_eye_badge, paint_eye_glitched, render_eye_pixmap
from focuswatcher.ui.theme import BG_CANVAS

_ERROR_ALREADY_EXISTS = 183


def _acquire_single_instance_mutex() -> int | None:
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, "Local\\FocusWatcher_SingleInstance_Mutex")
    if kernel32.GetLastError() == _ERROR_ALREADY_EXISTS:
        if handle:
            kernel32.CloseHandle(handle)
        return None
    return int(handle)


def _run_smoke_test() -> int:
    import edge_tts  # noqa: F401
    import httpx  # noqa: F401
    import psutil  # noqa: F401
    import uiautomation  # noqa: F401

    app = QApplication.instance() or QApplication(sys.argv)
    pix = render_eye_pixmap(64, "FOCUSED")
    if pix.isNull():
        return 2

    cfg = AppConfig()
    tts = TTSEngine()
    monitor = FocusMonitor(cfg, tts_engine=tts, goal_memory=GoalMemory(path=None))
    eye = EyeOverlayWindow(
        cfg.eye_size, cfg.eye_x, cfg.eye_y, show_checking_yellow=cfg.show_checking_yellow
    )
    countdown = CountdownOverlay()
    phone_overlay = PhoneBanOverlay()
    window = MainWindow(
        cfg, monitor, eye, countdown, phone_overlay=phone_overlay, show_eye=False, check_updates_on_start=False
    )
    window.close()
    monitor.shutdown()
    eye.close()
    countdown.close()
    phone_overlay.close()
    app.quit()
    return 0


def _render_preview(out_dir: str) -> int:
    """Render visual PNG previews of all UI screens and states for design inspection."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    app = QApplication.instance() or QApplication(sys.argv)
    cfg = AppConfig(api_key="demo-key", last_goal="Mathe lernen", eye_size=72)
    tts = TTSEngine()
    monitor = FocusMonitor(cfg, tts_engine=tts, goal_memory=GoalMemory(path=None))
    eye = EyeOverlayWindow(
        cfg.eye_size, cfg.eye_x, cfg.eye_y, show_checking_yellow=cfg.show_checking_yellow
    )
    countdown = CountdownOverlay()
    phone_overlay = PhoneBanOverlay()
    window = MainWindow(
        cfg, monitor, eye, countdown, phone_overlay=phone_overlay, show_eye=False, check_updates_on_start=False
    )

    window._goal_input.setText("Mathe lernen")
    window._on_state_changed("FOCUSED", "Passt zum Ziel: Lineare Algebra Skript")
    window._process_chip.setText("chrome.exe")
    window._active_window_lbl.setText("Lineare Algebra II – Vorlesungsskript.pdf  ·  uni-mathe.de/skript")
    window._on_stats_updated(
        {"focus_seconds": 1945, "distractions": 2, "self_corrected": 1, "auto_closed": 1}
    )
    window._on_log_entry("ok", "Passt zum Ziel (Mathe-Skript): PDF behandelt Lineare Algebra.")
    window._on_log_entry("warn", "Aktiver Tab in chrome.exe geschlossen (YouTube-Shorts).")
    window._on_log_entry("info", "Fokus-Session gestartet: „Mathe lernen“")
    window.switch_tab(0)
    window.resize(740, 690)
    window.show()
    app.processEvents()
    window.grab().save(str(target_dir / "main_focus.png"))

    window.switch_tab(1)
    app.processEvents()
    window.grab().save(str(target_dir / "main_settings.png"))
    window.hide()

    dlg = ChangelogDialog()
    dlg.show()
    app.processEvents()
    dlg.grab().save(str(target_dir / "changelog_dialog.png"))
    dlg.close()

    countdown.show_warning(
        "chrome.exe  ·  Lustige Katzen-Compilation - YouTube",
        "Bitte hör auf, YouTube-Videos zu schauen, schließ den Tab und fokussier dich wieder auf Mathe lernen.",
        30,
    )
    countdown.update_countdown(24, 30)
    app.processEvents()
    countdown.grab().save(str(target_dir / "countdown_overlay.png"))
    countdown.open_proof_choice()
    app.processEvents()
    countdown.grab().save(str(target_dir / "countdown_proof_choice.png"))
    countdown.hide()

    eye_sheet = QPixmap(380, 112)
    eye_sheet.fill(QColor(BG_CANVAS))
    painter = QPainter(eye_sheet)
    try:
        for idx, (st, ratio) in enumerate(
            [("FOCUSED", 0.0), ("CHECKING", 0.0), ("WARNING", 0.72), ("PAUSED", 0.0)]
        ):
            paint_eye_badge(painter, QRectF(18 + idx * 88, 20, 72, 72), state=st, pulse=0.65, countdown_ratio=ratio)
    finally:
        painter.end()
    eye_sheet.save(str(target_dir / "eye_states.png"))

    anim_sheet = QPixmap(668, 128)
    anim_sheet.fill(QColor(BG_CANVAS))
    anim_painter = QPainter(anim_sheet)
    try:
        frames = [
            ("IDLE", 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            ("FOCUSED", 0.45, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            ("FOCUSED", 0.14, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            ("FOCUSED", 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            ("CHECKING", 1.0, 1.0, 0.8, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            ("WARNING", 1.0, 0.0, 0.0, 0.70, 1.0, 0.0, 0.0, 0.0, 0.25),
            ("WARNING", 1.0, 0.0, 0.0, 0.55, 1.0, 3.2, -1.5, 0.75, 0.58),
        ]
        for idx, (st, lid, sp_alpha, sp_angle, ratio, al_alpha, jx, jy, gl, sw) in enumerate(frames):
            cell_rect = QRectF(10 + idx * 92, 16, 92, 96)
            badge_rect = QRectF(20 + idx * 92, 28, 72, 72)
            paint_eye_glitched(
                anim_painter,
                cell_rect,
                badge_rect,
                state=st,
                pulse=0.65,
                countdown_ratio=ratio,
                lid_open=lid,
                spinner_alpha=sp_alpha,
                spinner_angle=sp_angle,
                alert_alpha=al_alpha,
                jitter_x=jx,
                jitter_y=jy,
                glitch_strength=gl,
                glitch_seed=77,
                shockwave=sw,
            )
    finally:
        anim_painter.end()
    anim_sheet.save(str(target_dir / "eye_animations.png"))

    phone_pix = QPixmap(800, 450)
    phone_pix.fill(QColor(BG_CANVAS))
    phone_painter = QPainter(phone_pix)
    try:
        paint_phone_ban_frame(phone_painter, QRectF(0, 0, 800, 450), t=1.25, overlay_alpha=1.0, overlay_scale=1.0)
    finally:
        phone_painter.end()
    phone_pix.save(str(target_dir / "phone_ban_overlay.png"))

    monitor.shutdown()
    eye.close()
    countdown.close()
    phone_overlay.close()
    window.close()
    app.quit()
    return 0


def main(argv: list[str] | None = None) -> int:
    """Launch FocusWatcher GUI, smoke test, or preview renderer."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--smoke-test", action="store_true")
    parser.add_argument("--render-preview", default="")
    args, _ = parser.parse_known_args(argv)

    if args.smoke_test:
        return _run_smoke_test()
    if args.render_preview:
        return _render_preview(args.render_preview)

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(create_app_icon("FOCUSED"))

    mutex_handle = _acquire_single_instance_mutex()
    if mutex_handle is None:
        QMessageBox.information(
            None,
            APP_NAME,
            "FocusWatcher läuft bereits. Schau nach dem grünen Auge oben in der Mitte oder im System-Tray.",
        )
        return 0

    config = AppConfig.load()
    tts = TTSEngine()
    monitor = FocusMonitor(config, tts_engine=tts)
    eye_overlay = EyeOverlayWindow(
        config.eye_size,
        config.eye_x,
        config.eye_y,
        show_checking_yellow=config.show_checking_yellow,
    )
    countdown_overlay = CountdownOverlay()
    phone_overlay = PhoneBanOverlay()
    window = MainWindow(
        config,
        monitor,
        eye_overlay,
        countdown_overlay,
        phone_overlay=phone_overlay,
        show_eye=True,
        check_updates_on_start=True,
    )
    window.show()

    def _cleanup() -> None:
        monitor.shutdown()
        TTSEngine.cleanup_temp_dir()
        ctypes.windll.kernel32.CloseHandle(mutex_handle)

    app.aboutToQuit.connect(_cleanup)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
