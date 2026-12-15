"""Application entry point for FocusWatcher."""

from __future__ import annotations

import argparse
import ctypes
import sys
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from focuswatcher import APP_NAME, APP_VERSION
from focuswatcher.ai_judge import JudgeResult
from focuswatcher.config import AppConfig
from focuswatcher.goal_memory import GoalMemory
from focuswatcher.monitor import FocusMonitor
from focuswatcher.tts_engine import TTSEngine
from focuswatcher.ui.changelog_dialog import ChangelogDialog
from focuswatcher.ui.countdown_overlay import CountdownOverlay
from focuswatcher.ui.eye_overlay import EyeOverlayWindow
from focuswatcher.ui.history_dialog import HistoryDialog
from focuswatcher.ui.main_window import MainWindow, WM_FOCUSWATCHER_SHOW
from focuswatcher.ui.memory_dialog import GoalMemoryDialog
from focuswatcher.ui.phone_ban_overlay import PhoneBanOverlay, paint_phone_ban_frame
from focuswatcher.ui.resources import create_app_icon, paint_eye_badge, paint_eye_glitched, render_eye_pixmap
from focuswatcher.ui.ricochet_overlay import RicochetOverlay, paint_ricochet_frame
from focuswatcher.ui.theme import BG_CANVAS
from focuswatcher.window_inspector import WindowSnapshot

_ERROR_ALREADY_EXISTS = 183
_IPC_SERVER_NAME = "FocusWatcher_SingleInstance_IPC"


def create_single_instance_server(
    on_activate: Callable[[], None],
    server_name: str = _IPC_SERVER_NAME,
    parent=None,
) -> QLocalServer | None:
    """Listen on a local IPC socket so secondary launches wake the existing Qt window cleanly."""
    QLocalServer.removeServer(server_name)
    server = QLocalServer(parent)
    if not server.listen(server_name):
        return None

    def _on_new_connection() -> None:
        while server.hasPendingConnections():
            sock = server.nextPendingConnection()
            if sock is None:
                continue
            try:
                sock.waitForReadyRead(100)
                sock.readAll()
                sock.disconnectFromServer()
            except Exception:
                pass
            finally:
                sock.deleteLater()
        QTimer.singleShot(0, on_activate)

    server.newConnection.connect(_on_new_connection)
    return server


def notify_existing_instance(
    server_name: str = _IPC_SERVER_NAME,
    timeout_ms: int = 1000,
) -> bool:
    """Signal an already-running instance over local IPC to bring its window to front."""
    sock = QLocalSocket()
    try:
        sock.connectToServer(server_name)
        if not sock.waitForConnected(timeout_ms):
            return False
        sock.write(b"SHOW\n")
        sock.flush()
        sock.waitForBytesWritten(500)
        sock.disconnectFromServer()
        return True
    except Exception:
        return False
    finally:
        sock.abort()


def _acquire_single_instance_mutex() -> int | None:
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, "Local\\FocusWatcher_SingleInstance_Mutex")
    if kernel32.GetLastError() == _ERROR_ALREADY_EXISTS:
        if handle:
            kernel32.CloseHandle(handle)
        return None
    return int(handle)


def _bring_existing_instance_to_front(server_name: str = _IPC_SERVER_NAME) -> bool:
    """Focus an existing FocusWatcher instance cleanly without calling SW_SHOW on a Qt-hidden HWND."""
    if notify_existing_instance(server_name):
        return True
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        hwnd = int(user32.FindWindowW(None, f"{APP_NAME} v{APP_VERSION}") or 0)
        if not hwnd:
            found_hwnd = 0
            prefix = f"{APP_NAME} v"
            enum_proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

            def _enum_cb(cand_hwnd, _lparam):
                nonlocal found_hwnd
                length = user32.GetWindowTextLengthW(cand_hwnd)
                if length > 0:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(cand_hwnd, buf, length + 1)
                    if buf.value.startswith(prefix):
                        found_hwnd = int(cand_hwnd)
                        return False
                return True

            user32.EnumWindows(enum_proc_type(_enum_cb), 0)
            hwnd = found_hwnd

        if not hwnd:
            return False
        if user32.IsWindowVisible(hwnd):
            SW_RESTORE = 9
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, SW_RESTORE)
            user32.SetForegroundWindow(hwnd)
            return True
        return bool(user32.PostMessageW(hwnd, WM_FOCUSWATCHER_SHOW, 0, 0))
    except Exception:
        return False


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
    monitor_kwargs: dict[str, object] = {"tts_engine": tts, "goal_memory": GoalMemory(path=None)}
    try:
        from focuswatcher.session_history import SessionHistory

        monitor_kwargs["session_history"] = SessionHistory(path=None)
    except ImportError:
        pass
    monitor = FocusMonitor(cfg, **monitor_kwargs)
    eye = EyeOverlayWindow(
        cfg.eye_size, cfg.eye_x, cfg.eye_y, show_checking_yellow=cfg.show_checking_yellow
    )
    countdown = CountdownOverlay()
    phone_overlay = PhoneBanOverlay()
    ricochet_overlay = RicochetOverlay()
    window = MainWindow(
        cfg,
        monitor,
        eye,
        countdown,
        phone_overlay=phone_overlay,
        ricochet_overlay=ricochet_overlay,
        show_eye=False,
        check_updates_on_start=False,
    )
    window.close()
    monitor.shutdown()
    eye.close()
    countdown.close()
    phone_overlay.close()
    ricochet_overlay.close()
    app.quit()
    return 0


def _render_preview(out_dir: str) -> int:
    """Render visual PNG previews of all UI screens and states for design inspection."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    app = QApplication.instance() or QApplication(sys.argv)
    cfg = AppConfig(api_key="demo-key", last_goal="Mathe lernen", eye_size=72)
    tts = TTSEngine()
    monitor_kwargs: dict[str, object] = {"tts_engine": tts, "goal_memory": GoalMemory(path=None)}
    try:
        from focuswatcher.session_history import SessionHistory

        monitor_kwargs["session_history"] = SessionHistory(path=None)
    except ImportError:
        pass
    monitor = FocusMonitor(cfg, **monitor_kwargs)
    eye = EyeOverlayWindow(
        cfg.eye_size, cfg.eye_x, cfg.eye_y, show_checking_yellow=cfg.show_checking_yellow
    )
    countdown = CountdownOverlay()
    phone_overlay = PhoneBanOverlay()
    ricochet_overlay = RicochetOverlay()
    window = MainWindow(
        cfg,
        monitor,
        eye,
        countdown,
        phone_overlay=phone_overlay,
        ricochet_overlay=ricochet_overlay,
        show_eye=False,
        check_updates_on_start=False,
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

    demo_mem = GoalMemory(path=None)
    demo_mem.remember(
        "Mathe lernen",
        WindowSnapshot(
            hwnd=1,
            pid=1,
            process_name="chrome.exe",
            window_title="Kurvendiskussion - YouTube",
            url="https://youtube.com/watch?v=math123",
            is_browser=True,
            tab_count=2,
            fingerprint="chrome.exe|url:youtube.com/watch?v=math123",
        ),
        JudgeResult(True, "Mathe-Lernvideo", "Erklärt Kurvendiskussion.", "", cache_scope="exact"),
    )
    demo_mem.remember(
        "Mathe lernen",
        WindowSnapshot(
            hwnd=2,
            pid=2,
            process_name="Valorant.exe",
            window_title="VALORANT",
            url="",
            is_browser=False,
            tab_count=None,
            fingerprint="valorant.exe|title:valorant",
        ),
        JudgeResult(False, "Valorant", "Spiel lenkt vom Lernen ab.", "Schließ Valorant.", cache_scope="app"),
    )
    mem_dlg = GoalMemoryDialog(demo_mem, initial_goal="Mathe lernen")
    mem_dlg.show()
    app.processEvents()
    mem_dlg.grab().save(str(target_dir / "memory_dialog.png"))
    mem_dlg.close()

    demo_history = getattr(monitor, "session_history", None)
    if demo_history is not None and hasattr(demo_history, "record"):
        demo_history.record(
            goal="Mathe lernen",
            focus_seconds=1945,
            distractions=2,
            self_corrected=1,
            auto_closed=1,
            target_minutes=45,
            completed=False,
        )
        demo_history.record(
            goal="Steuererklärung machen",
            focus_seconds=1500,
            distractions=0,
            self_corrected=0,
            auto_closed=0,
            target_minutes=25,
            completed=True,
        )
    hist_dlg = HistoryDialog(demo_history)
    hist_dlg.show()
    app.processEvents()
    hist_dlg.grab().save(str(target_dir / "history_dialog.png"))
    hist_dlg.close()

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

    anim_sheet = QPixmap(760, 128)
    anim_sheet.fill(QColor(BG_CANVAS))
    anim_painter = QPainter(anim_sheet)
    try:
        frames = [
            ("IDLE", 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            ("IDLE", 0.78, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0),
            ("FOCUSED", 0.45, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            ("FOCUSED", 0.14, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            ("FOCUSED", 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            ("CHECKING", 1.0, 1.0, 0.8, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            ("WARNING", 1.0, 0.0, 0.0, 0.70, 1.0, 0.0, 0.0, 0.0, 0.25, 0.0),
            ("WARNING", 1.0, 0.0, 0.0, 0.55, 1.0, 3.2, -1.5, 0.75, 0.58, 0.0),
        ]
        for idx, (st, lid, sp_alpha, sp_angle, ratio, al_alpha, jx, jy, gl, sw, angry) in enumerate(frames):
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
                angry_amount=angry,
            )
    finally:
        anim_painter.end()
    anim_sheet.save(str(target_dir / "eye_animations.png"))

    ee_frames = [
        {"state": "IDLE", "lid": 0.85, "angry": 1.0},
        {"state": "IDLE", "lid": 1.0, "scared": 1.0, "lx": -0.25, "ly": 0.45},
        {"state": "IDLE", "lid": 0.92, "ko": 1.0, "sp": 0.6},
        {"state": "FOCUSED", "lid": 1.0, "lx": 0.85, "ly": 0.35},
        {"state": "FOCUSED", "lid": 1.0, "dizzy": 1.0, "da": 1.2},
        {"state": "FOCUSED", "lid": 1.0, "lx": 0.10, "ly": -1.20},
        {"state": "FOCUSED", "lid": 1.0, "star": 1.0, "sp": 0.4},
        {"state": "FOCUSED", "lid": 0.68, "sleepy": 0.58},
    ]
    ee_sheet = QPixmap(len(ee_frames) * 106 + 16, 124)
    ee_sheet.fill(QColor(BG_CANVAS))
    ee_painter = QPainter(ee_sheet)
    try:
        for idx, spec in enumerate(ee_frames):
            cell_rect = QRectF(8 + idx * 106, 10, 104, 104)
            badge_rect = QRectF(24 + idx * 106, 26, 72, 72)
            paint_eye_glitched(
                ee_painter,
                cell_rect,
                badge_rect,
                state=str(spec["state"]),
                pulse=0.65,
                lid_open=float(spec["lid"]),
                angry_amount=float(spec.get("angry", 0.0)),
                look_x=float(spec.get("lx", 0.0)),
                look_y=float(spec.get("ly", 0.0)),
                sleepy_amount=float(spec.get("sleepy", 0.0)),
                dizzy_amount=float(spec.get("dizzy", 0.0)),
                dizzy_angle=float(spec.get("da", 0.0)),
                star_alpha=float(spec.get("star", 0.0)),
                star_phase=float(spec.get("sp", 0.0)),
                scared_amount=float(spec.get("scared", 0.0)),
                ko_amount=float(spec.get("ko", 0.0)),
            )
    finally:
        ee_painter.end()
    ee_sheet.save(str(target_dir / "eye_easter_eggs.png"))

    for fname, t_rico, eye_spec in (
        ("ricochet_fire.png", 0.66, {"state": "IDLE", "lid": 0.85, "angry": 1.0}),
        ("ricochet_fullscreen.png", 1.22, {"state": "IDLE", "lid": 0.85, "angry": 1.0}),
        ("ricochet_rebound.png", 2.08, {"state": "IDLE", "lid": 1.0, "scared": 1.0, "ly": 0.45}),
        ("ricochet_ko.png", 2.95, {"state": "IDLE", "lid": 0.92, "ko": 1.0, "sp": 0.6}),
    ):
        fs_pix = QPixmap(960, 540)
        fs_pix.fill(QColor(BG_CANVAS))
        fs_painter = QPainter(fs_pix)
        try:
            eye_cell = QRectF(428, 4, 104, 104)
            eye_badge = QRectF(444, 20, 72, 72)
            paint_eye_glitched(
                fs_painter,
                eye_cell,
                eye_badge,
                state=str(eye_spec["state"]),
                pulse=0.65,
                lid_open=float(eye_spec["lid"]),
                angry_amount=float(eye_spec.get("angry", 0.0)),
                look_y=float(eye_spec.get("ly", 0.0)),
                scared_amount=float(eye_spec.get("scared", 0.0)),
                ko_amount=float(eye_spec.get("ko", 0.0)),
                star_phase=float(eye_spec.get("sp", 0.0)),
            )
            paint_ricochet_frame(fs_painter, QRectF(0, 0, 960, 540), QPointF(480.0, 56.0), t_rico)
        finally:
            fs_painter.end()
        fs_pix.save(str(target_dir / fname))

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
    ricochet_overlay.close()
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
        if _bring_existing_instance_to_front():
            return 0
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
    ricochet_overlay = RicochetOverlay()
    window = MainWindow(
        config,
        monitor,
        eye_overlay,
        countdown_overlay,
        phone_overlay=phone_overlay,
        ricochet_overlay=ricochet_overlay,
        show_eye=True,
        check_updates_on_start=True,
    )
    window.show()
    ipc_server = create_single_instance_server(window.bring_to_front, parent=app)

    def _cleanup() -> None:
        if ipc_server is not None:
            ipc_server.close()
        monitor.shutdown()
        TTSEngine.cleanup_temp_dir()
        ctypes.windll.kernel32.CloseHandle(mutex_handle)

    app.aboutToQuit.connect(_cleanup)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
