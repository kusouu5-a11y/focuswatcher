"""Unit and state-machine tests for FocusWatcher."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

import httpx
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from focuswatcher import APP_VERSION  # noqa: E402
from focuswatcher.ai_judge import (  # noqa: E402
    AIJudgeError,
    JudgeResult,
    evaluate_screenshot_proof,
    evaluate_window,
    parse_judge_json,
)
from focuswatcher.changelog import CHANGELOG_ENTRIES, format_changelog_markdown  # noqa: E402
from focuswatcher.config import AppConfig, CURRENT_CONFIG_VERSION  # noqa: E402
from focuswatcher.goal_memory import GoalMemory  # noqa: E402
from focuswatcher.idle_detector import IdlePhoneWatcher  # noqa: E402
from focuswatcher.monitor import FocusMonitor  # noqa: E402
from focuswatcher.tts_engine import TTSEngine  # noqa: E402
from focuswatcher.ui.changelog_dialog import ChangelogDialog  # noqa: E402
from focuswatcher.ui.eye_overlay import EyeOverlayWindow  # noqa: E402
from focuswatcher.ui.phone_ban_overlay import paint_phone_ban_frame  # noqa: E402
from focuswatcher.ui.resources import EYE_STATE_COLORS  # noqa: E402
from focuswatcher.updater import (  # noqa: E402
    can_write_install_dir,
    check_for_update,
    extract_update_zip,
    is_newer_version,
    launch_windows_self_update,
    parse_version,
)
from focuswatcher.window_closer import CloseResult, close_target  # noqa: E402
from focuswatcher.window_inspector import (  # noqa: E402
    WindowSnapshot,
    build_fingerprint,
    get_active_window,
    normalize_title,
)


class _DummyTTS:
    def __init__(self) -> None:
        self.spoken: list[tuple[str, str]] = []
        self.stop_calls = 0

    def speak(
        self,
        text: str,
        voice: str = "de-DE-KillianNeural",
        volume_percent: int = 30,
        rate: str = "+25%",
        on_error=None,
    ) -> None:
        del volume_percent, rate, on_error
        self.spoken.append((text, voice))

    def stop(self) -> None:
        self.stop_calls += 1


class _FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FocusWatcherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_config_roundtrip_and_no_hardcoded_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg = AppConfig()
            self.assertEqual(cfg.api_key, "")
            self.assertEqual(cfg.model, "gemini-3.5-flash-lite")
            self.assertEqual(cfg.voice, "de-DE-KillianNeural")
            self.assertTrue(cfg.voice_enabled)
            self.assertEqual(cfg.voice_volume, 30)
            self.assertEqual(cfg.voice_rate, "+25%")
            self.assertTrue(cfg.auto_check_updates)
            self.assertTrue(cfg.auto_install_updates)
            self.assertTrue(cfg.show_checking_yellow)
            self.assertEqual(cfg.countdown_seconds, 10)
            self.assertEqual(cfg.eye_size, 72)
            self.assertEqual(cfg.eye_x, -1)
            self.assertIn("Discord.exe", cfg.always_allowed_apps)
            self.assertIn("Spotify.exe", cfg.always_allowed_apps)
            cfg.api_key = "test-secret"
            cfg.voice_enabled = False
            cfg.voice_volume = 45
            cfg.auto_check_updates = False
            cfg.auto_install_updates = False
            cfg.show_checking_yellow = False
            cfg.debounce_seconds = 8
            cfg.countdown_seconds = 30
            cfg.eye_size = 88
            cfg.save(cfg_path)

            loaded = AppConfig.load(cfg_path)
            self.assertEqual(loaded.api_key, "test-secret")
            self.assertEqual(loaded.model, "gemini-3.5-flash-lite")
            self.assertFalse(loaded.voice_enabled)
            self.assertEqual(loaded.voice_volume, 45)
            self.assertEqual(loaded.voice_rate, "+25%")
            self.assertFalse(loaded.auto_check_updates)
            self.assertFalse(loaded.auto_install_updates)
            self.assertFalse(loaded.show_checking_yellow)
            self.assertEqual(loaded.eye_size, 88)
            self.assertEqual(loaded.debounce_seconds, 8)
            self.assertEqual(loaded.countdown_seconds, 30)

            legacy_path = Path(tmp) / "legacy.json"
            legacy_path.write_text(
                json.dumps(
                    {
                        "provider": "gemini",
                        "model": "gemini-2.5-flash",
                        "voice": "de-DE-KatjaNeural",
                        "api_key": "k",
                        "countdown_seconds": 30,
                        "eye_x": 14,
                        "eye_y": 14,
                        "always_allowed_apps": ["explorer.exe"],
                    }
                ),
                encoding="utf-8",
            )
            migrated = AppConfig.load(legacy_path)
            self.assertEqual(migrated.model, "gemini-3.5-flash-lite")
            self.assertEqual(migrated.voice, "de-DE-KillianNeural")
            self.assertEqual(migrated.countdown_seconds, 10)
            self.assertEqual(migrated.eye_x, -1)
            self.assertEqual(migrated.eye_y, 12)
            self.assertIn("Discord.exe", migrated.always_allowed_apps)
            self.assertIn("Spotify.exe", migrated.always_allowed_apps)

    def test_ai_judge_requires_key_and_parses_fenced_json(self) -> None:
        snap = WindowSnapshot(
            hwnd=10,
            pid=999999,
            process_name="chrome.exe",
            window_title="(3) Funny Cats - YouTube",
            url="https://www.youtube.com/watch?v=abc123",
            is_browser=True,
            tab_count=3,
            fingerprint="chrome.exe|url:youtube.com/watch?v=abc123",
        )
        with self.assertRaises(AIJudgeError):
            evaluate_window(AppConfig(api_key=""), "Mathe lernen", snap)

        fenced = (
            '```json\n'
            '{"on_task": false, "short_label": "YouTube-Video", '
            '"reason": "Katzenvideo hat nichts mit Mathe zu tun.", '
            '"voice_message": "Bitte hör auf YouTube-Videos zu schauen, schließ das Fenster und fokussier dich weiter auf Mathe lernen."}\n'
            '```'
        )
        parsed = parse_judge_json(fenced, "Mathe lernen", snap)
        self.assertFalse(parsed.on_task)
        self.assertIn("YouTube-Videos", parsed.voice_message)

        def _mock_gemini_handler(request: httpx.Request) -> httpx.Response:
            self.assertIn("x-goog-api-key", request.headers)
            self.assertIn("gemini-3.5-flash-lite:generateContent", str(request.url))
            req_body = json.loads(request.content.decode("utf-8"))
            self.assertNotIn("thinkingConfig", req_body["generationConfig"])
            payload = {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "on_task": False,
                                            "short_label": "YouTube-Unterhaltung",
                                            "reason": "Ablenkendes Video.",
                                            "voice_message": "Bitte hör auf, YouTube zu schauen, und lern weiter Mathe.",
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            }
            return httpx.Response(200, json=payload)

        client = httpx.Client(transport=httpx.MockTransport(_mock_gemini_handler))
        res = evaluate_window(AppConfig(provider="gemini", api_key="key-123"), "Mathe lernen", snap, client=client)
        self.assertFalse(res.on_task)
        self.assertEqual(res.short_label, "YouTube-Unterhaltung")

        def _mock_hydrogen_handler(request: httpx.Request) -> httpx.Response:
            self.assertIn("gemini-4-hydrogen:generateContent", str(request.url))
            req_body = json.loads(request.content.decode("utf-8"))
            self.assertEqual(
                req_body["generationConfig"]["thinkingConfig"]["thinkingLevel"],
                "low",
            )
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "on_task": False,
                                                "short_label": "YouTube-Unterhaltung",
                                                "reason": "Ablenkendes Video.",
                                                "voice_message": "Bitte hör auf.",
                                            }
                                        )
                                    }
                                ]
                            }
                        }
                    ]
                },
            )

        res_h = evaluate_window(
            AppConfig(provider="gemini", api_key="key-123", model="gemini-4-hydrogen"),
            "Mathe lernen",
            snap,
            client=httpx.Client(transport=httpx.MockTransport(_mock_hydrogen_handler)),
        )
        self.assertFalse(res_h.on_task)

        def _mock_openai_handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.headers.get("Authorization"), "Bearer key-oai")
            payload = {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "on_task": True,
                                    "short_label": "Mathe-Skript",
                                    "reason": "Passt zu Mathe.",
                                    "voice_message": "",
                                }
                            )
                        }
                    }
                ]
            }
            return httpx.Response(200, json=payload)

        oai_client = httpx.Client(transport=httpx.MockTransport(_mock_openai_handler))
        res2 = evaluate_window(
            AppConfig(provider="openai_compatible", api_key="key-oai", model="gpt-4o-mini"),
            "Mathe lernen",
            snap,
            client=oai_client,
        )
        self.assertTrue(res2.on_task)
        self.assertEqual(res2.voice_message, "")

    def test_window_inspector_normalization_and_live_snapshot(self) -> None:
        self.assertEqual(normalize_title("(5)   YouTube  -  Video "), "YouTube - Video")
        fp1 = build_fingerprint("chrome.exe", "Video A", "https://www.youtube.com/watch?v=111", True)
        fp2 = build_fingerprint("chrome.exe", "Video B", "https://www.youtube.com/watch?v=222", True)
        self.assertNotEqual(fp1, fp2)
        self.assertIn("v=111", fp1)

        snap = get_active_window()
        if snap is not None:
            self.assertTrue(snap.process_name)

    def test_window_closer_variants(self) -> None:
        yt_snap = WindowSnapshot(
            hwnd=101,
            pid=2222,
            process_name="chrome.exe",
            window_title="Video - YouTube",
            url="https://youtube.com/watch?v=1",
            is_browser=True,
            tab_count=3,
            fingerprint="chrome.exe|url:youtube.com/watch?v=1",
        )
        other_snap = WindowSnapshot(
            hwnd=101,
            pid=2222,
            process_name="chrome.exe",
            window_title="Mathe PDF",
            url="https://uni.de/mathe.pdf",
            is_browser=True,
            tab_count=3,
            fingerprint="chrome.exe|url:uni.de/mathe.pdf",
        )

        # Switched away -> cancel close.
        r1 = close_target(yt_snap, ["Code.exe"], inspector=lambda: other_snap)
        self.assertEqual(r1.action, "already_switched")

        # Multi-tab browser -> Ctrl+W only.
        ctrl_w_calls: list[bool] = []
        r2 = close_target(
            yt_snap,
            ["Code.exe"],
            inspector=lambda: yt_snap,
            ctrl_w_sender=lambda: (ctrl_w_calls.append(True) or True),
        )
        self.assertEqual(r2.action, "closed_tab")
        self.assertEqual(len(ctrl_w_calls), 1)

        # Unknown/zero tab count on a browser -> still close single tab, never minimize whole browser.
        for bad_count in (None, 0, 5):
            snap_variant = WindowSnapshot(**{**yt_snap.__dict__, "tab_count": bad_count})
            ctrl_w_calls.clear()
            r_tab = close_target(
                snap_variant,
                ["Code.exe"],
                inspector=lambda s=snap_variant: s,
                ctrl_w_sender=lambda: (ctrl_w_calls.append(True) or True),
            )
            self.assertEqual(r_tab.action, "closed_tab")
            self.assertEqual(len(ctrl_w_calls), 1)

        # Last tab (strictly == 1) -> minimize instead of closing Chrome.
        last_tab_snap = WindowSnapshot(**{**yt_snap.__dict__, "tab_count": 1})
        minimized: list[int] = []
        r3 = close_target(
            last_tab_snap,
            ["Code.exe"],
            inspector=lambda: last_tab_snap,
            window_minimizer=minimized.append,
        )
        self.assertEqual(r3.action, "minimized_last_tab")
        self.assertEqual(minimized, [101])

        # Protected editor -> minimize instead of WM_CLOSE.
        code_snap = WindowSnapshot(
            hwnd=202,
            pid=3333,
            process_name="Code.exe",
            window_title="main.py - VS Code",
            url="",
            is_browser=False,
            tab_count=None,
            fingerprint="code.exe|title:main.py - vs code",
        )
        minimized.clear()
        r4 = close_target(
            code_snap,
            ["Code.exe"],
            inspector=lambda: code_snap,
            window_minimizer=minimized.append,
        )
        self.assertEqual(r4.action, "minimized_protected")
        self.assertEqual(minimized, [202])

        # Regular app -> WM_CLOSE.
        discord_snap = WindowSnapshot(
            hwnd=303,
            pid=4444,
            process_name="Discord.exe",
            window_title="Discord",
            url="",
            is_browser=False,
            tab_count=None,
            fingerprint="discord.exe|title:discord",
        )
        closed_hwnds: list[int] = []
        r5 = close_target(
            discord_snap,
            ["Code.exe"],
            inspector=lambda: discord_snap,
            window_closer=closed_hwnds.append,
        )
        self.assertEqual(r5.action, "closed_window")
        self.assertEqual(closed_hwnds, [303])

    def test_monitor_debounce_cache_self_correct_and_autoclose(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "cfg.json"
            cfg = AppConfig(api_key="key", debounce_seconds=6, countdown_seconds=5)
            cfg.save = lambda path=cfg_path: AppConfig.save(cfg, path)  # type: ignore[method-assign]

            clock = _FakeClock()
            tts = _DummyTTS()
            ai_calls: list[str] = []
            close_calls: list[WindowSnapshot] = []

            def fake_eval(_cfg, _goal, snap: WindowSnapshot) -> JudgeResult:
                ai_calls.append(snap.fingerprint)
                return JudgeResult(
                    on_task=False,
                    short_label="YouTube-Shorts",
                    reason="Shorts lenken ab.",
                    voice_message="Bitte hör auf YouTube zu schauen, schließ das Fenster und lern Mathe.",
                )

            def fake_close(snap: WindowSnapshot, _protected: list[str]) -> CloseResult:
                close_calls.append(snap)
                return CloseResult("closed_tab", "Tab geschlossen.")

            monitor = FocusMonitor(
                cfg,
                tts_engine=tts,  # type: ignore[arg-type]
                evaluator=fake_eval,
                closer=fake_close,
                goal_memory=GoalMemory(path=None),
                clock=clock,
            )
            monitor._timer.stop()
            self.assertTrue(monitor.start_session("Mathe lernen"))
            monitor._timer.stop()

            bad_snap = WindowSnapshot(
                hwnd=500,
                pid=999998,
                process_name="chrome.exe",
                window_title="Gaming Video - YouTube",
                url="https://youtube.com/watch?v=999",
                is_browser=True,
                tab_count=4,
                fingerprint="chrome.exe|url:youtube.com/watch?v=999",
            )
            good_snap = WindowSnapshot(
                hwnd=501,
                pid=999997,
                process_name="chrome.exe",
                window_title="Integralrechnung PDF",
                url="https://uni.de/integral.pdf",
                is_browser=True,
                tab_count=4,
                fingerprint="chrome.exe|url:uni.de/integral.pdf",
            )

            # Quick glance < 6s should NOT call AI.
            monitor.step_with_snapshot(bad_snap)
            self.assertEqual(monitor.state, "DEBOUNCING")
            clock.advance(4)
            monitor.step_with_snapshot(bad_snap)
            self.assertEqual(len(ai_calls), 0)

            # Switch away before debounce finishes -> resets candidate.
            monitor.step_with_snapshot(good_snap)
            clock.advance(2)
            monitor.step_with_snapshot(bad_snap)
            self.assertEqual(monitor.state, "DEBOUNCING")

            # Stay >= 6s -> AI triggers.
            clock.advance(6)
            monitor.step_with_snapshot(bad_snap)
            self.assertIsNotNone(monitor._ai_future)
            monitor._ai_future.result(timeout=2)
            monitor.step_with_snapshot(bad_snap)
            self.assertEqual(monitor.state, "WARNING")
            self.assertEqual(len(ai_calls), 1)
            self.assertEqual(len(tts.spoken), 1)

            # User switches back to good_snap -> self corrected (new unseen tab enters DEBOUNCING)!
            monitor.step_with_snapshot(good_snap)
            self.assertEqual(monitor.state, "DEBOUNCING")
            self.assertEqual(monitor._self_corrected_count, 1)

            # Returning to cached bad_snap after debounce re-warns WITHOUT another AI call.
            clock.advance(1)
            monitor.step_with_snapshot(bad_snap)
            clock.advance(6)
            monitor.step_with_snapshot(bad_snap)
            self.assertEqual(len(ai_calls), 1)
            self.assertEqual(monitor.state, "WARNING")

            # Countdown 5 -> 0 triggers closer.
            for _ in range(5):
                monitor.step_with_snapshot(bad_snap)
            self.assertEqual(len(close_calls), 1)
            self.assertEqual(monitor._auto_closed_count, 1)
            monitor.shutdown()

    def test_real_edge_tts_synthesis_and_playback(self) -> None:
        tts = TTSEngine()
        tts.speak_blocking(
            "FocusWatcher Test erfolgreich.",
            voice="de-DE-KillianNeural",
            volume_percent=30,
            rate="+25%",
        )
        TTSEngine.cleanup_temp_dir()

    def test_monitor_skips_tts_when_voice_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "cfg.json"
            cfg = AppConfig(api_key="key", voice_enabled=False, debounce_seconds=2, countdown_seconds=5)
            cfg.save = lambda path=cfg_path: AppConfig.save(cfg, path)  # type: ignore[method-assign]

            clock = _FakeClock()
            tts = _DummyTTS()
            monitor = FocusMonitor(
                cfg,
                tts_engine=tts,  # type: ignore[arg-type]
                evaluator=lambda _c, _g, _s: JudgeResult(
                    on_task=False,
                    short_label="YouTube",
                    reason="Ablenkung",
                    voice_message="Bitte schließen.",
                ),
                goal_memory=GoalMemory(path=None),
                clock=clock,
            )
            self.assertTrue(monitor.start_session("Mathe lernen"))
            monitor._timer.stop()

            snap = WindowSnapshot(
                hwnd=801,
                pid=999981,
                process_name="chrome.exe",
                window_title="YouTube",
                url="https://youtube.com/watch?v=1",
                is_browser=True,
                tab_count=2,
                fingerprint="chrome.exe|url:youtube.com/watch?v=1",
            )
            monitor.step_with_snapshot(snap)
            clock.advance(3)
            monitor.step_with_snapshot(snap)
            monitor._ai_future.result(timeout=2)
            monitor.step_with_snapshot(snap)
            self.assertEqual(monitor.state, "WARNING")
            self.assertEqual(len(tts.spoken), 0)
            monitor.shutdown()

    def test_updater_version_check_and_zip_extraction(self) -> None:
        self.assertEqual(parse_version("v1.2.3"), (1, 2, 3))
        self.assertTrue(is_newer_version("v1.1.0", "1.0.0"))
        self.assertTrue(is_newer_version("1.0.10", "1.0.2"))
        self.assertFalse(is_newer_version("v1.0.0", "1.0.0"))

        def _mock_newer(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "tag_name": "v1.2.0",
                    "html_url": "https://github.com/kusouu5-a11y/focuswatcher/releases/tag/v1.2.0",
                    "assets": [
                        {
                            "name": "FocusWatcher-Windows.zip",
                            "browser_download_url": "https://example.invalid/FocusWatcher-Windows.zip",
                        }
                    ],
                },
            )

        res_new = check_for_update(
            current_version="1.0.0",
            client=httpx.Client(transport=httpx.MockTransport(_mock_newer)),
        )
        self.assertEqual(res_new.status, "update_available")
        self.assertIsNotNone(res_new.release)
        self.assertEqual(res_new.release.download_url, "https://example.invalid/FocusWatcher-Windows.zip")

        res_same = check_for_update(
            current_version="1.2.0",
            client=httpx.Client(transport=httpx.MockTransport(_mock_newer)),
        )
        self.assertEqual(res_same.status, "up_to_date")

        res_404 = check_for_update(
            current_version="1.0.0",
            client=httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(404))),
        )
        self.assertEqual(res_404.status, "no_release")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            valid_zip = tmp_path / "valid.zip"
            with zipfile.ZipFile(valid_zip, "w") as zf:
                zf.writestr("FocusWatcher/FocusWatcher.exe", b"exe")
            payload = extract_update_zip(valid_zip, tmp_path / "out_ok")
            self.assertTrue((payload / "FocusWatcher.exe").is_file())

            bad_zip = tmp_path / "bad.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("FocusWatcher/README.txt", b"no exe")
            with self.assertRaises(RuntimeError):
                extract_update_zip(bad_zip, tmp_path / "out_bad")

    def test_version_and_changelog_entries(self) -> None:
        self.assertEqual(APP_VERSION, "1.6.5")
        self.assertEqual(EYE_STATE_COLORS["IDLE"], EYE_STATE_COLORS["PAUSED"])
        self.assertNotEqual(EYE_STATE_COLORS["IDLE"], EYE_STATE_COLORS["FOCUSED"])
        versions = [entry.version for entry in CHANGELOG_ENTRIES]
        self.assertEqual(versions[0], "1.6.5")
        self.assertIn("1.6.4", versions)
        self.assertIn("1.6.3", versions)
        self.assertIn("1.6.2", versions)
        self.assertIn("1.6.1", versions)
        self.assertIn("1.6.0", versions)
        self.assertIn("1.5.0", versions)
        self.assertIn("1.4.0", versions)
        self.assertIn("1.3.0", versions)
        self.assertIn("1.2.5", versions)
        self.assertIn("1.2.4", versions)
        self.assertIn("1.2.3", versions)
        self.assertIn("1.2.2", versions)
        self.assertIn("1.2.1", versions)
        self.assertIn("1.2.0", versions)
        self.assertIn("1.1.2", versions)
        self.assertIn("1.1.1", versions)
        self.assertIn("1.1.0", versions)
        self.assertIn("1.0.1", versions)
        self.assertIn("1.0.0", versions)
        md = format_changelog_markdown()
        self.assertIn("v1.2.3", md)
        dlg = ChangelogDialog()
        dlg.close()

    def test_eye_overlay_wake_blink_loader_and_sleep_animations(self) -> None:
        eye = EyeOverlayWindow(size=72, x=-1, y=12)
        eye._anim_timer.stop()
        self.assertEqual(eye._lid_open, 0.0)

        # Wake up -> opens smoothly and performs a blink around 0.75s-0.85s.
        eye.set_status("FOCUSED", "Mathe lernen")
        min_during_blink = 1.0
        for step_idx in range(30):
            eye.step_animation(0.04)
            if 16 <= step_idx <= 24:
                min_during_blink = min(min_during_blink, eye._lid_open)
        self.assertLess(min_during_blink, 0.4)
        self.assertGreater(eye._lid_open, 0.95)

        # Steady FOCUSED for 12s -> NO automatic idle blink anymore.
        min_steady = 1.0
        for _ in range(240):
            eye.step_animation(0.05)
            min_steady = min(min_steady, eye._lid_open)
        self.assertGreater(min_steady, 0.98)

        # Clicking the eye triggers a single blink.
        eye.trigger_blink()
        min_click_blink = 1.0
        for _ in range(8):
            eye.step_animation(0.04)
            min_click_blink = min(min_click_blink, eye._lid_open)
        self.assertLess(min_click_blink, 0.35)
        self.assertGreater(eye._lid_open, 0.95)

        # AI checking -> dotted loading spinner activates when show_checking_yellow=True.
        eye.set_status("CHECKING", "KI prüft...")
        angle_before = eye._spinner_angle
        for _ in range(15):
            eye.step_animation(0.05)
        self.assertGreater(eye._spinner_alpha, 0.85)
        self.assertNotEqual(eye._spinner_angle, angle_before)

        # Disabling yellow phase keeps eye visually green without spinner.
        eye.set_show_checking_yellow(False)
        for _ in range(20):
            eye.step_animation(0.05)
        self.assertLess(eye._spinner_alpha, 0.05)
        self.assertEqual(eye._effective_visual_state(), "FOCUSED")

        # WARNING -> red '!' pupil activates with crisp twitch + shockwave ring.
        eye.set_status("WARNING", "Ablenkung!")
        max_glitch = 0.0
        max_jitter = 0.0
        for _ in range(30):
            eye.step_animation(0.05)
            max_glitch = max(max_glitch, eye._glitch_strength)
            max_jitter = max(max_jitter, abs(eye._jitter_x))
        self.assertGreater(eye._alert_alpha, 0.85)
        self.assertGreater(max_glitch, 0.40)
        self.assertGreaterEqual(max_jitter, 1.5)
        self.assertGreater(eye._shockwave_phase, 0.0)

        # Back to IDLE -> blinks briefly (~0.1s) then closes slowly (~0.97s total).
        eye.set_status("IDLE", "Inaktiv")
        min_end_blink = 1.0
        for _ in range(5):
            eye.step_animation(0.04)  # 0.20s
            min_end_blink = min(min_end_blink, eye._lid_open)
        self.assertLess(min_end_blink, 0.35)
        for _ in range(8):
            eye.step_animation(0.05)  # 0.60s total
        self.assertGreater(eye._lid_open, 0.15)
        for _ in range(12):
            eye.step_animation(0.05)  # 1.20s total
        self.assertLess(eye._lid_open, 0.02)
        eye.close()

    def test_windows_self_update_script_replaces_files_safely(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "FocusWatcher Übung"
            install_dir = base / "install"
            payload_dir = base / "extracted" / "FocusWatcher"
            (install_dir / "_internal").mkdir(parents=True, exist_ok=True)
            (payload_dir / "_internal").mkdir(parents=True, exist_ok=True)

            self.assertTrue(can_write_install_dir(install_dir))

            (install_dir / "FocusWatcher.exe").write_bytes(b"old-1.1.0")
            (install_dir / "_internal" / "old.dll").write_bytes(b"stale")
            (install_dir / "wichtige_notiz.txt").write_text("keep me", encoding="utf-8")

            (payload_dir / "FocusWatcher.exe").write_bytes(b"new-1.2.5")
            (payload_dir / "LIESMICH.txt").write_text("v1.2.5", encoding="utf-8")
            (payload_dir / "_internal" / "new.dll").write_bytes(b"fresh")

            dummy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.8)"])
            launch_windows_self_update(payload_dir, install_dir, dummy.pid, relaunch=False)

            deadline = time.monotonic() + 12.0
            updated = False
            while time.monotonic() < deadline:
                if (install_dir / "FocusWatcher.exe").read_bytes() == b"new-1.2.5" and not (
                    base / "extracted"
                ).exists():
                    updated = True
                    break
                time.sleep(0.15)

            dummy.wait(timeout=5)
            self.assertTrue(updated, "PowerShell self-updater did not swap FocusWatcher.exe in time")
            self.assertTrue((install_dir / "_internal" / "new.dll").is_file())
            self.assertFalse((install_dir / "_internal" / "old.dll").exists())
            self.assertEqual((install_dir / "wichtige_notiz.txt").read_text(encoding="utf-8"), "keep me")

    def test_evaluate_screenshot_proof_multimodal_payload(self) -> None:
        snap = WindowSnapshot(
            hwnd=12,
            pid=999999,
            process_name="chrome.exe",
            window_title="Moodle Kurs",
            url="https://moodle.uni.de/course",
            is_browser=True,
            tab_count=3,
            fingerprint="chrome.exe|url:moodle.uni.de/course",
        )

        def _mock_proof_ok(request: httpx.Request) -> httpx.Response:
            self.assertIn("gemini-3.5-flash-lite:generateContent", str(request.url))
            body = json.loads(request.content.decode("utf-8"))
            self.assertNotIn("thinkingConfig", body["generationConfig"])
            parts = body["contents"][0]["parts"]
            self.assertEqual(parts[1]["inline_data"]["mime_type"], "image/jpeg")
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "on_task": True,
                                                "short_label": "Mathe-Aufgabenblatt",
                                                "reason": "Auf dem Screenshot sind Mathe-Übungen sichtbar.",
                                                "voice_message": "",
                                            }
                                        )
                                    }
                                ]
                            }
                        }
                    ]
                },
            )

        res_ok = evaluate_screenshot_proof(
            AppConfig(provider="gemini", api_key="k"),
            "Mathe lernen",
            snap,
            b"\xff\xd8\xff\xe0fake-jpeg",
            client=httpx.Client(transport=httpx.MockTransport(_mock_proof_ok)),
        )
        self.assertTrue(res_ok.on_task)

        def _mock_proof_reject(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "on_task": False,
                                                "short_label": "Gaming-Stream",
                                                "reason": "Im Screenshot läuft ein Gaming-Stream statt Mathe.",
                                                "voice_message": "Das ist ein Gaming-Stream, schließ den Tab und lern weiter Mathe.",
                                            }
                                        )
                                    }
                                ]
                            }
                        }
                    ]
                },
            )

        res_no = evaluate_screenshot_proof(
            AppConfig(provider="gemini", api_key="k"),
            "Mathe lernen",
            snap,
            b"\xff\xd8\xff\xe0fake-jpeg",
            client=httpx.Client(transport=httpx.MockTransport(_mock_proof_reject)),
        )
        self.assertFalse(res_no.on_task)
        self.assertIn("Gaming-Stream", res_no.voice_message)

    def test_monitor_screenshot_proof_accept_and_reject(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "cfg.json"
            cfg = AppConfig(api_key="key", debounce_seconds=2, countdown_seconds=5)
            cfg.save = lambda path=cfg_path: AppConfig.save(cfg, path)  # type: ignore[method-assign]

            clock = _FakeClock()
            tts = _DummyTTS()
            close_calls: list[WindowSnapshot] = []
            proof_verdict = {"ok": True}

            def fake_eval(_cfg, _goal, _snap: WindowSnapshot) -> JudgeResult:
                return JudgeResult(
                    on_task=False,
                    short_label="Unklare Seite",
                    reason="Könnte ablenken.",
                    voice_message="Bitte prüfe das Fenster.",
                )

            def fake_proof(_cfg, _goal, _snap: WindowSnapshot, _jpg: bytes) -> JudgeResult:
                if proof_verdict["ok"]:
                    return JudgeResult(
                        on_task=True,
                        short_label="Mathe-PDF",
                        reason="Mathe-Übung klar sichtbar.",
                        voice_message="",
                    )
                return JudgeResult(
                    on_task=False,
                    short_label="Katzenvideo",
                    reason="Screenshot zeigt Unterhaltung.",
                    voice_message="Screenshot zeigt keine Mathe-Aufgabe, schließ den Tab.",
                )

            def fake_close(snap: WindowSnapshot, _protected: list[str]) -> CloseResult:
                close_calls.append(snap)
                return CloseResult("closed_tab", "Tab geschlossen.")

            monitor = FocusMonitor(
                cfg,
                tts_engine=tts,  # type: ignore[arg-type]
                evaluator=fake_eval,
                proof_evaluator=fake_proof,
                closer=fake_close,
                goal_memory=GoalMemory(path=None),
                clock=clock,
            )
            self.assertTrue(monitor.start_session("Mathe lernen"))
            monitor._timer.stop()

            snap1 = WindowSnapshot(
                hwnd=701,
                pid=999991,
                process_name="chrome.exe",
                window_title="Moodle PDF",
                url="https://uni.de/doc",
                is_browser=True,
                tab_count=3,
                fingerprint="chrome.exe|url:uni.de/doc",
            )
            monitor.step_with_snapshot(snap1)
            clock.advance(3)
            monitor.step_with_snapshot(snap1)
            monitor._ai_future.result(timeout=2)
            monitor.step_with_snapshot(snap1)
            self.assertEqual(monitor.state, "WARNING")

            # Submit accepted screenshot proof.
            monitor.submit_screenshot_proof(b"fake-jpg")
            self.assertIsNotNone(monitor._proof_future)
            # Countdown pauses while proof is pending.
            rem_before = monitor._warning_remaining
            monitor.step_with_snapshot(snap1)
            self.assertEqual(monitor._warning_remaining, rem_before)

            monitor._proof_future.result(timeout=2)
            monitor.step_with_snapshot(snap1)
            self.assertEqual(monitor.state, "FOCUSED")
            self.assertIn(snap1.fingerprint, monitor._session_whitelist)

            # Now test rejected screenshot proof on another tab.
            proof_verdict["ok"] = False
            snap2 = WindowSnapshot(
                hwnd=702,
                pid=999992,
                process_name="chrome.exe",
                window_title="Video",
                url="https://youtube.com/watch?v=xyz",
                is_browser=True,
                tab_count=3,
                fingerprint="chrome.exe|url:youtube.com/watch?v=xyz",
            )
            monitor.step_with_snapshot(snap2)
            clock.advance(3)
            monitor.step_with_snapshot(snap2)
            monitor._ai_future.result(timeout=2)
            monitor.step_with_snapshot(snap2)
            self.assertEqual(monitor.state, "WARNING")

            monitor.submit_screenshot_proof(b"fake-jpg")
            monitor._proof_future.result(timeout=2)
            monitor.step_with_snapshot(snap2)
            self.assertEqual(monitor.state, "WARNING")
            self.assertIn(snap2.fingerprint, monitor._proof_rejected)
            self.assertTrue(any("keine Mathe-Aufgabe" in msg for msg, _ in tts.spoken))

            for _ in range(5):
                monitor.step_with_snapshot(snap2)
            self.assertEqual(len(close_calls), 1)
            monitor.shutdown()

    def test_config_phone_reminder_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "cfg.json"
            cfg = AppConfig(phone_reminder_enabled=False, phone_reminder_minutes=4)
            cfg.save(cfg_path)
            loaded = AppConfig.load(cfg_path)
            self.assertFalse(loaded.phone_reminder_enabled)
            self.assertEqual(loaded.phone_reminder_minutes, 4)

            # Clamps out-of-range values safely.
            cfg_path.write_text(
                json.dumps({"config_version": CURRENT_CONFIG_VERSION, "phone_reminder_minutes": 99}),
                encoding="utf-8",
            )
            clamped = AppConfig.load(cfg_path)
            self.assertTrue(clamped.phone_reminder_enabled)
            self.assertEqual(clamped.phone_reminder_minutes, 15)

    def test_idle_phone_watcher_and_monitor_integration(self) -> None:
        clock = _FakeClock()
        watcher = IdlePhoneWatcher(clock=clock, media_grace_seconds=8.0)

        # Below threshold -> hidden
        clock.advance(100)
        self.assertEqual(watcher.evaluate(100.0, False, 180, True), "keep_hidden")

        # Video audio playing while user isn't touching mouse -> suppress and reset anchor
        clock.advance(90)
        self.assertEqual(watcher.evaluate(190.0, True, 180, True), "keep_hidden")
        # Within 8s grace after video stops -> still suppressed
        clock.advance(5)
        self.assertEqual(watcher.evaluate(195.0, False, 180, True), "keep_hidden")
        # Even after grace expires, user gets a fresh full 180s countdown after video ended
        clock.advance(10)
        self.assertEqual(watcher.evaluate(205.0, False, 180, True), "keep_hidden")
        clock.advance(171)
        self.assertEqual(watcher.evaluate(376.0, False, 180, True), "show")
        self.assertTrue(watcher.is_active)

        # Input resumes -> hide
        self.assertEqual(watcher.evaluate(0.3, False, 180, True), "hide")
        self.assertFalse(watcher.is_active)

        # Monitor integration: hides when disabled, warning starts, or session stops
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "cfg.json"
            cfg = AppConfig(api_key="key", phone_reminder_enabled=True, phone_reminder_minutes=1)
            cfg.save = lambda path=cfg_path: AppConfig.save(cfg, path)  # type: ignore[method-assign]
            mon_clock = _FakeClock()
            tts = _DummyTTS()
            monitor = FocusMonitor(
                cfg,
                tts_engine=tts,  # type: ignore[arg-type]
                evaluator=lambda _c, _g, _s: JudgeResult(False, "YouTube", "Ablenkung", "Schließ den Tab."),
                closer=lambda _s, _p: CloseResult("closed_tab", "ok"),
                goal_memory=GoalMemory(path=None),
                clock=mon_clock,
            )
            monitor._timer.stop()

            shown: list[bool] = []
            hidden: list[bool] = []
            monitor.phone_reminder_show.connect(lambda: shown.append(True))
            monitor.phone_reminder_hide.connect(lambda: hidden.append(True))

            self.assertTrue(monitor.start_session("Mathe lernen"))
            monitor._timer.stop()

            mon_clock.advance(61)
            self.assertEqual(monitor.step_phone_idle(61.0, False), "show")
            self.assertEqual(len(shown), 1)

            # Stopping session hides active phone overlay
            monitor.stop_session()
            self.assertEqual(len(hidden), 1)
            monitor.shutdown()

    def test_phone_ban_frame_renders_cleanly(self) -> None:
        _app = QApplication.instance() or QApplication([])
        for ts in (0.20, 0.65, 1.05, 2.00):
            pix = QPixmap(640, 360)
            pix.fill(QColor(0, 0, 0, 0))
            painter = QPainter(pix)
            try:
                paint_phone_ban_frame(painter, QRectF(0, 0, 640, 360), t=ts)
            finally:
                painter.end()
            img = pix.toImage()
            self.assertEqual(img.width(), 640)
            self.assertGreater(img.pixelColor(320, 180).alpha(), 0)

    def test_goal_memory_scopes_guardrails_and_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mem_path = Path(tmp) / "goal_memory.json"
            mem = GoalMemory.load(mem_path)

            # 1) Game stored with scope="app" applies across changing match window titles and restarts.
            game_lobby = WindowSnapshot(
                hwnd=1,
                pid=10,
                process_name="Valorant.exe",
                window_title="VALORANT - Lobby",
                url="",
                is_browser=False,
                tab_count=None,
                fingerprint="valorant.exe|title:valorant - lobby",
            )
            game_match = WindowSnapshot(
                hwnd=1,
                pid=10,
                process_name="Valorant.exe",
                window_title="VALORANT - Ascent 5:3",
                url="",
                is_browser=False,
                tab_count=None,
                fingerprint="valorant.exe|title:valorant - ascent 5:3",
            )
            m_game = mem.remember(
                "Mathe lernen",
                game_lobby,
                JudgeResult(False, "Valorant", "Spiel lenkt ab.", "Schließ Valorant.", cache_scope="app"),
                ["Code.exe"],
            )
            self.assertEqual(m_game.scope, "app")

            reloaded = GoalMemory.load(mem_path)
            hit_game = reloaded.lookup("  mathe   lernen ", game_match, ["Code.exe"])
            self.assertIsNotNone(hit_game)
            assert hit_game is not None
            self.assertEqual(hit_game.scope, "app")
            self.assertFalse(hit_game.result.on_task)

            # Different goal must NOT inherit the block.
            self.assertIsNone(reloaded.lookup("Pause machen", game_match, ["Code.exe"]))

            # 2) Guardrail: protected editors (VS Code) and mixed platforms (YouTube) must NEVER be blocked globally.
            vscode = WindowSnapshot(
                hwnd=2,
                pid=20,
                process_name="Code.exe",
                window_title="random.py",
                url="",
                is_browser=False,
                tab_count=None,
                fingerprint="code.exe|title:random.py",
            )
            m_vs = mem.remember(
                "Mathe lernen",
                vscode,
                JudgeResult(False, "VS Code", "Code", "Schließen.", cache_scope="app"),
                ["Code.exe"],
            )
            self.assertEqual(m_vs.scope, "exact")

            yt_gaming = WindowSnapshot(
                hwnd=3,
                pid=30,
                process_name="chrome.exe",
                window_title="Minecraft Let's Play - YouTube",
                url="https://youtube.com/watch?v=game1",
                is_browser=True,
                tab_count=2,
                fingerprint="chrome.exe|url:youtube.com/watch?v=game1",
            )
            yt_math = WindowSnapshot(
                hwnd=3,
                pid=30,
                process_name="chrome.exe",
                window_title="Kurvendiskussion einfach erklärt - YouTube",
                url="https://youtube.com/watch?v=math1",
                is_browser=True,
                tab_count=2,
                fingerprint="chrome.exe|url:youtube.com/watch?v=math1",
            )
            # Even if AI mistakenly requested domain scope on youtube.com, guardrail forces exact!
            m_yt = mem.remember(
                "Mathe lernen",
                yt_gaming,
                JudgeResult(False, "Gaming-Video", "Gaming lenkt ab.", "Schließ YouTube.", cache_scope="domain"),
                ["Code.exe"],
            )
            self.assertEqual(m_yt.scope, "exact")
            self.assertIsNotNone(mem.lookup("Mathe lernen", yt_gaming, ["Code.exe"]))
            self.assertIsNone(mem.lookup("Mathe lernen", yt_math, ["Code.exe"]))

            # 3) YouTube Shorts remembered per path prefix catches any Shorts URL without touching math videos.
            yt_short1 = WindowSnapshot(
                hwnd=3,
                pid=30,
                process_name="chrome.exe",
                window_title="Funny Short - YouTube",
                url="https://www.youtube.com/shorts/aaa111",
                is_browser=True,
                tab_count=2,
                fingerprint="chrome.exe|url:youtube.com/shorts/aaa111",
            )
            yt_short2 = WindowSnapshot(
                hwnd=3,
                pid=30,
                process_name="chrome.exe",
                window_title="Another Short - YouTube",
                url="https://www.youtube.com/shorts/bbb222",
                is_browser=True,
                tab_count=2,
                fingerprint="chrome.exe|url:youtube.com/shorts/bbb222",
            )
            m_short = mem.remember(
                "Mathe lernen",
                yt_short1,
                JudgeResult(False, "YouTube Shorts", "Shorts lenken ab.", "Schließ Shorts.", cache_scope="path"),
                ["Code.exe"],
            )
            self.assertEqual(m_short.scope, "path")
            self.assertIsNotNone(mem.lookup("Mathe lernen", yt_short2, ["Code.exe"]))
            self.assertIsNone(mem.lookup("Mathe lernen", yt_math, ["Code.exe"]))

            # 4) Non-mixed domain (twitch.tv) remembered across all subpages; clear_goal removes it.
            twitch_a = WindowSnapshot(
                hwnd=4,
                pid=40,
                process_name="chrome.exe",
                window_title="Stream A - Twitch",
                url="https://www.twitch.tv/streamA",
                is_browser=True,
                tab_count=2,
                fingerprint="chrome.exe|url:twitch.tv/streama",
            )
            twitch_b = WindowSnapshot(
                hwnd=4,
                pid=40,
                process_name="chrome.exe",
                window_title="Stream B - Twitch",
                url="https://www.twitch.tv/streamB",
                is_browser=True,
                tab_count=2,
                fingerprint="chrome.exe|url:twitch.tv/streamb",
            )
            m_tw = mem.remember(
                "Mathe lernen",
                twitch_a,
                JudgeResult(False, "Twitch", "Stream lenkt ab.", "Schließ Twitch.", cache_scope="domain"),
                ["Code.exe"],
            )
            self.assertEqual(m_tw.scope, "domain")
            self.assertIsNotNone(mem.lookup("Mathe lernen", twitch_b, ["Code.exe"]))
            self.assertGreater(mem.clear_goal("Mathe lernen"), 0)
            self.assertIsNone(mem.lookup("Mathe lernen", twitch_b, ["Code.exe"]))

    def test_monitor_uses_persistent_goal_memory_without_repeat_ai_calls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "cfg.json"
            mem_path = Path(tmp) / "goal_memory.json"
            cfg = AppConfig(api_key="key", debounce_seconds=2, countdown_seconds=5)
            cfg.save = lambda path=cfg_path: AppConfig.save(cfg, path)  # type: ignore[method-assign]

            ai_calls: list[str] = []
            clock1 = _FakeClock()

            def fake_eval(_c, _g, snap: WindowSnapshot) -> JudgeResult:
                ai_calls.append(snap.fingerprint)
                return JudgeResult(False, "Valorant", "Spiel lenkt ab.", "Schließ Valorant.", cache_scope="app")

            mon1 = FocusMonitor(
                cfg,
                tts_engine=_DummyTTS(),  # type: ignore[arg-type]
                evaluator=fake_eval,
                closer=lambda _s, _p: CloseResult("closed_window", "ok"),
                goal_memory=GoalMemory.load(mem_path),
                clock=clock1,
            )
            self.assertTrue(mon1.start_session("Mathe lernen"))
            mon1._timer.stop()

            val1 = WindowSnapshot(
                hwnd=910,
                pid=999910,
                process_name="Valorant.exe",
                window_title="VALORANT - Lobby",
                url="",
                is_browser=False,
                tab_count=None,
                fingerprint="valorant.exe|title:valorant - lobby",
            )
            mon1.step_with_snapshot(val1)
            clock1.advance(2.5)
            mon1.step_with_snapshot(val1)
            mon1._ai_future.result(timeout=2)
            mon1.step_with_snapshot(val1)
            self.assertEqual(mon1.state, "WARNING")
            self.assertEqual(len(ai_calls), 1)
            mon1.shutdown()

            # Simulate fresh app restart loading GoalMemory from disk, even with different window title.
            clock2 = _FakeClock()
            mon2 = FocusMonitor(
                cfg,
                tts_engine=_DummyTTS(),  # type: ignore[arg-type]
                evaluator=fake_eval,
                closer=lambda _s, _p: CloseResult("closed_window", "ok"),
                goal_memory=GoalMemory.load(mem_path),
                clock=clock2,
            )
            self.assertTrue(mon2.start_session("Mathe lernen"))
            mon2._timer.stop()

            val2 = WindowSnapshot(
                hwnd=911,
                pid=999911,
                process_name="Valorant.exe",
                window_title="VALORANT - Match 2",
                url="",
                is_browser=False,
                tab_count=None,
                fingerprint="valorant.exe|title:valorant - match 2",
            )
            mon2.step_with_snapshot(val2)
            clock2.advance(2.5)
            mon2.step_with_snapshot(val2)
            self.assertEqual(mon2.state, "WARNING")
            self.assertEqual(len(ai_calls), 1)
            mon2.shutdown()


if __name__ == "__main__":
    unittest.main()
