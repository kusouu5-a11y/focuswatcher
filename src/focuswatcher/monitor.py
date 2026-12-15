"""Focus monitoring state machine coordinating inspection, AI checks, TTS, and auto-close."""

from __future__ import annotations

import math
import os
import re
import time
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Callable, Optional

from PySide6.QtCore import QObject, QTimer, Signal

from focuswatcher.ai_judge import (
    AIJudgeError,
    JudgeResult,
    evaluate_screenshot_proof,
    evaluate_window,
)
from focuswatcher.config import AppConfig
from focuswatcher.goal_memory import GoalMemory
from focuswatcher.idle_detector import IdlePhoneWatcher, get_idle_seconds, has_active_media_audio
from focuswatcher.session_history import SessionHistory
from focuswatcher.tts_engine import TTSEngine
from focuswatcher.window_closer import CloseResult, close_target
from focuswatcher.window_inspector import WindowSnapshot, get_active_window


_SCOPE_LABELS: dict[str, str] = {
    "app": "Programm",
    "domain": "Domain",
    "path": "Bereich",
    "exact": "Seite",
}

_AI_BACKOFF_BASE_SECONDS = 5.0
_AI_BACKOFF_MAX_SECONDS = 60.0
KNOWN_DISTRACTION_GRACE_SECONDS = 1.0
_SECRET_GOAL_RE = re.compile(
    r"\b(?:nichts|nix|schlafen|pennen|prokrastinieren|gammeln|chillen|focuswatcher|zocken)\b"
)


def is_secret_goal(goal: str) -> bool:
    """Return True if the goal contains a playful meta/slacking Easter-egg keyword."""
    norm = " ".join((goal or "").lower().split())
    if not norm:
        return False
    return bool(_SECRET_GOAL_RE.search(norm)) or ("gar nichts" in norm) or ("pause machen" in norm)


class FocusMonitor(QObject):
    """State machine managing active focus sessions."""

    state_changed = Signal(str, str)
    window_updated = Signal(object)
    warning_started = Signal(object, object, int, bool)
    warning_tick = Signal(int, int)
    warning_ended = Signal(str)
    proof_checking_started = Signal()
    proof_rejected = Signal(str)
    proof_error = Signal(str)
    stats_updated = Signal(dict)
    log_entry = Signal(str, str)
    error_occurred = Signal(str)
    tts_error = Signal(str)
    session_completed = Signal(dict)
    phone_reminder_show = Signal()
    phone_reminder_hide = Signal()
    memory_updated = Signal(int)
    secret_goal_triggered = Signal(str)
    streak_milestone = Signal(int)
    _close_ready = Signal()

    def __init__(
        self,
        config: AppConfig,
        tts_engine: Optional[TTSEngine] = None,
        inspector: Callable[[], Optional[WindowSnapshot]] = get_active_window,
        evaluator: Callable[[AppConfig, str, WindowSnapshot], JudgeResult] = evaluate_window,
        proof_evaluator: Callable[[AppConfig, str, WindowSnapshot, bytes], JudgeResult] = evaluate_screenshot_proof,
        closer: Callable[[WindowSnapshot, list[str]], CloseResult] = close_target,
        idle_provider: Callable[[], float] = get_idle_seconds,
        audio_provider: Callable[[], bool] = has_active_media_audio,
        goal_memory: Optional[GoalMemory] = None,
        clock: Callable[[], float] = time.monotonic,
        parent: Optional[QObject] = None,
        session_history: Optional[SessionHistory] = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.tts = tts_engine or TTSEngine()
        self._inspector = inspector
        self._evaluator = evaluator
        self._proof_evaluator = proof_evaluator
        self._closer = closer
        self._idle_provider = idle_provider
        self._audio_provider = audio_provider
        self._goal_memory = goal_memory if goal_memory is not None else GoalMemory.load()
        if session_history is not None:
            self._session_history = session_history
        elif goal_memory is not None and goal_memory._path is None:
            self._session_history = SessionHistory(path=None)
        else:
            self._session_history = SessionHistory.load()
        self._clock = clock
        self._own_pid = os.getpid()

        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="FocusWatcher-Worker")
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)
        self._close_ready.connect(self._handle_close_result)

        self._running = False
        self._paused = False
        self._state = "IDLE"
        self._goal = ""
        self._session_token = 0

        self._target_minutes = 0
        self._target_seconds = 0
        self._session_started_wall = 0.0

        self._phone_watcher = IdlePhoneWatcher(clock=self._clock)
        self._audio_future: Optional[Future[bool]] = None
        self._audio_token = 0
        self._last_audio_active = False
        self._last_audio_poll_ts = -1e9

        self._session_whitelist: set[str] = set()
        self._proof_rejected: set[str] = set()

        self._candidate_fp: str = ""
        self._candidate_since: float = 0.0
        self._inspect_future: Optional[Future[Optional[WindowSnapshot]]] = None
        self._inspect_token = 0
        self._ai_future: Optional[Future[JudgeResult]] = None
        self._ai_target: Optional[WindowSnapshot] = None
        self._ai_token = 0
        self._proof_future: Optional[Future[JudgeResult]] = None
        self._proof_target: Optional[WindowSnapshot] = None
        self._proof_token = 0
        self._close_future: Optional[Future[CloseResult]] = None
        self._close_target: Optional[WindowSnapshot] = None
        self._close_token = 0

        self._ai_error_streak = 0
        self._ai_backoff_until = 0.0

        self._warning_target: Optional[WindowSnapshot] = None
        self._warning_result: Optional[JudgeResult] = None
        self._warning_remaining: int = 0
        self._warning_total: int = 0
        self._warning_deadline: float = 0.0
        self._last_warning_clock: float = 0.0

        self._focus_seconds: int = 0
        self._streak_seconds: int = 0
        self._streak_milestones: int = 0
        self._distractions_count: int = 0
        self._self_corrected_count: int = 0
        self._auto_closed_count: int = 0
        self._last_second_tick: float = 0.0

    @property
    def state(self) -> str:
        return self._state

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def is_paused(self) -> bool:
        return self._paused

    @property
    def goal_memory(self) -> GoalMemory:
        return self._goal_memory

    @property
    def session_history(self) -> SessionHistory:
        return self._session_history

    def notify_memory_changed(self) -> None:
        """Emit updated memory count and reset candidate debounce after external edits."""
        self._candidate_fp = ""
        self.memory_updated.emit(self._goal_memory.total_entries())

    def update_config(self, config: AppConfig) -> None:
        """Apply updated settings while preserving active session state."""
        self.config = config
        self._ai_error_streak = 0
        self._ai_backoff_until = 0.0
        if not config.voice_enabled:
            self.tts.stop()
        if not config.phone_reminder_enabled:
            self._reset_phone_watcher()
        if self._timer.isActive():
            self._timer.setInterval(self.config.poll_interval_ms)

    def start_session(self, goal: str, target_minutes: int = 0) -> bool:
        """Validate goal and API key and begin monitoring (optionally for a timed block)."""
        clean_goal = (goal or "").strip()
        if not clean_goal:
            self.error_occurred.emit("Bitte gib zuerst ein Fokus-Ziel ein (z.B. 'Mathe lernen').")
            return False
        if not (self.config.api_key or "").strip():
            self.error_occurred.emit(
                "Kein KI API-Key hinterlegt. Bitte in den Einstellungen einen API-Key eintragen."
            )
            return False

        self.stop_session(quiet=True)
        self._session_token += 1
        self._goal = clean_goal
        self.config.last_goal = clean_goal
        self.config.save()

        self._target_minutes = max(0, int(target_minutes))
        self._target_seconds = self._target_minutes * 60
        self._session_started_wall = time.time()

        self._running = True
        self._paused = False
        self._session_whitelist.clear()
        self._proof_rejected.clear()
        self._candidate_fp = ""
        self._candidate_since = 0.0
        self._ai_error_streak = 0
        self._ai_backoff_until = 0.0
        self._focus_seconds = 0
        self._streak_seconds = 0
        self._streak_milestones = 0
        self._distractions_count = 0
        self._self_corrected_count = 0
        self._auto_closed_count = 0
        self._last_second_tick = self._clock()
        self._reset_phone_watcher()

        detail = (
            f"Fokus aktiv ({self._target_minutes} Min): {self._goal}"
            if self._target_minutes > 0
            else f"Fokus aktiv: {self._goal}"
        )
        self._set_state("FOCUSED", detail)
        self._emit_stats()
        block_suffix = f" ({self._target_minutes} Min-Block)" if self._target_minutes > 0 else ""
        self.log_entry.emit("info", f"Fokus-Session gestartet{block_suffix}: „{self._goal}“")
        if is_secret_goal(self._goal):
            self.secret_goal_triggered.emit(self._goal)
        self._timer.start(self.config.poll_interval_ms)
        return True

    def stop_session(self, quiet: bool = False) -> None:
        """Stop monitoring and clear active warnings."""
        self._stop_session_internal(quiet=quiet, record_history=True)

    def _stop_session_internal(self, *, quiet: bool, record_history: bool) -> None:
        was_running = self._running
        had_activity = self._focus_seconds > 0 or self._distractions_count > 0
        prev_goal = self._goal
        prev_started = self._session_started_wall
        prev_focus = self._focus_seconds
        prev_dist = self._distractions_count
        prev_self = self._self_corrected_count
        prev_closed = self._auto_closed_count
        prev_target_min = self._target_minutes

        self._timer.stop()
        self._running = False
        self._paused = False
        self._session_token += 1
        self._invalidate_futures()
        self._reset_phone_watcher()
        self.tts.stop()

        if self._warning_target is not None:
            self._warning_target = None
            self._warning_result = None
            self._warning_remaining = 0
            self._warning_deadline = 0.0
            self.warning_ended.emit("stopped")

        self._target_minutes = 0
        self._target_seconds = 0
        self._set_state("IDLE", "Inaktiv – bereit für neues Ziel.")

        if was_running and record_history and prev_goal and had_activity:
            self._session_history.record(
                goal=prev_goal,
                started_at=prev_started,
                ended_at=time.time(),
                focus_seconds=prev_focus,
                distractions=prev_dist,
                self_corrected=prev_self,
                auto_closed=prev_closed,
                target_minutes=prev_target_min,
                completed=False,
            )

        if was_running and not quiet:
            self.log_entry.emit("info", "Fokus-Session beendet.")

    def toggle_pause(self) -> None:
        """Pause or resume active monitoring."""
        if not self._running:
            return
        self._paused = not self._paused
        self._session_token += 1
        self._invalidate_futures()
        if self._paused:
            self.tts.stop()
            self._reset_phone_watcher()
            if self._warning_target is not None:
                self._warning_target = None
                self._warning_result = None
                self._warning_remaining = 0
                self._warning_deadline = 0.0
                self.warning_ended.emit("paused")
            self._set_state("PAUSED", "Überwachung pausiert.")
            self.log_entry.emit("info", "Session pausiert.")
        else:
            self._candidate_fp = ""
            self._last_second_tick = self._clock()
            self._reset_phone_watcher()
            self._set_state("FOCUSED", f"Fokus fortgesetzt: {self._goal}")
            self.log_entry.emit("info", "Session fortgesetzt.")

    def _invalidate_futures(self) -> None:
        self._inspect_future = None
        self._ai_future = None
        self._ai_target = None
        self._proof_future = None
        self._proof_target = None
        self._close_future = None
        self._close_target = None
        self._audio_future = None

    @property
    def goal_memory_count(self) -> int:
        """Return total number of persistent learned judgments across all goals."""
        return self._goal_memory.total_entries()

    def clear_session_overrides(self, goal_override: str = "") -> int:
        """Clear session whitelist, rejected proof set, and learned verdicts for active or typed goal."""
        target_goal = (self._goal or "").strip() or (goal_override or "").strip()
        removed = self._goal_memory.clear_goal(target_goal) if target_goal else 0
        self._session_whitelist.clear()
        self._proof_rejected.clear()
        self._candidate_fp = ""
        self.memory_updated.emit(self._goal_memory.total_entries())
        if target_goal:
            self.log_entry.emit(
                "info",
                f"Ziel-Gedächtnis für „{target_goal}“ zurückgesetzt ({removed} gemerkte Urteile gelöscht).",
            )
        else:
            self.log_entry.emit("info", "Kein Ziel angegeben – nur Session-Ausnahmen geleert.")
        return removed

    def clear_all_goal_memory(self) -> int:
        """Clear all learned AI verdicts across all goals and persist immediately."""
        removed = self._goal_memory.clear_all()
        self._session_whitelist.clear()
        self._proof_rejected.clear()
        self._candidate_fp = ""
        self.memory_updated.emit(self._goal_memory.total_entries())
        self.log_entry.emit("info", f"Gesamtes KI-Gedächtnis geleert ({removed} Einträge entfernt).")
        return removed

    @property
    def warning_target(self) -> Optional[WindowSnapshot]:
        return self._warning_target

    def submit_screenshot_proof(self, jpeg_bytes: bytes) -> None:
        """Verify the currently warned window via a user-submitted screenshot proof."""
        target = self._warning_target
        if target is None or self._proof_future is not None or self._close_future is not None:
            return
        if target.fingerprint in self._proof_rejected:
            self.proof_rejected.emit("Screenshot-Beweis für diesen Tab bereits abgelehnt.")
            return
        if not jpeg_bytes:
            self.proof_error.emit("Screenshot konnte nicht aufgenommen werden.")
            return

        self.tts.stop()
        self._proof_target = target
        self._proof_token = self._session_token
        self.proof_checking_started.emit()
        self.log_entry.emit("info", f"Prüfe Screenshot-Beweis für {target.process_name}...")
        self._proof_future = self._executor.submit(
            self._proof_evaluator, self.config, self._goal, target, jpeg_bytes
        )

    def close_current_warning_now(self) -> None:
        """Asynchronously execute close/minimize on the currently warned target off the GUI thread."""
        target = self._warning_target
        if target is None or self._close_future is not None:
            return
        self.tts.stop()
        self._submit_auto_close(target)

    def on_phone_overlay_dismissed(self) -> None:
        """Sync IdlePhoneWatcher when the user dismisses the phone-ban overlay locally."""
        was_active = self._phone_watcher.is_active
        self._phone_watcher.reset()
        if was_active:
            self.phone_reminder_hide.emit()

    def shutdown(self) -> None:
        """Clean up timers, TTS, and thread pool on exit."""
        self.stop_session(quiet=True)
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _on_tts_error(self, err: str) -> None:
        self.tts_error.emit(err)
        self.log_entry.emit("error", err)

    def _advance_focus_clock(self) -> bool:
        """Advance focus timer and auto-complete if target_minutes is reached. Return True if completed."""
        now = self._clock()
        if self._state in ("FOCUSED", "DEBOUNCING", "CHECKING"):
            elapsed = max(0, int(now - self._last_second_tick))
            if elapsed >= 1:
                self._focus_seconds += elapsed
                self._streak_seconds += elapsed
                self._last_second_tick = now
                self._emit_stats()
                if self._streak_seconds // 3600 > self._streak_milestones:
                    self._streak_milestones = self._streak_seconds // 3600
                    mins = self._streak_milestones * 60
                    self.streak_milestone.emit(mins)
                    self.log_entry.emit("ok", f"{mins} Minuten Fokus-Streak ohne Ablenkung! ★")
                if self._target_seconds > 0 and self._focus_seconds >= self._target_seconds:
                    self._complete_session()
                    return True
        else:
            self._last_second_tick = now
        return False

    def _complete_session(self) -> None:
        summary = {
            "goal": self._goal,
            "focus_seconds": self._focus_seconds,
            "distractions": self._distractions_count,
            "self_corrected": self._self_corrected_count,
            "auto_closed": self._auto_closed_count,
            "target_minutes": self._target_minutes,
            "completed": True,
        }
        self._session_history.record(
            goal=self._goal,
            started_at=self._session_started_wall,
            ended_at=time.time(),
            focus_seconds=self._focus_seconds,
            distractions=self._distractions_count,
            self_corrected=self._self_corrected_count,
            auto_closed=self._auto_closed_count,
            target_minutes=self._target_minutes,
            completed=True,
        )
        self._stop_session_internal(quiet=True, record_history=False)
        self.log_entry.emit(
            "ok",
            f"Fokus-Block abgeschlossen ({summary['target_minutes']} Min): „{summary['goal']}“!",
        )
        if self.config.voice_enabled:
            self.tts.speak(
                f"Stark! Dein Fokus-Block für {summary['goal']} ist abgeschlossen.",
                voice=self.config.voice,
                volume_percent=self.config.voice_volume,
                rate=self.config.voice_rate,
                on_error=self._on_tts_error,
            )
        self.session_completed.emit(summary)

    def _on_tick(self) -> None:
        if not self._running or self._paused:
            return

        if self._advance_focus_clock():
            return

        # Check completed async close, proof, AI, and audio calls first.
        if self._close_future is not None and self._close_future.done():
            self._handle_close_result()
        if self._proof_future is not None and self._proof_future.done():
            self._handle_proof_result()
        if self._ai_future is not None and self._ai_future.done():
            self._handle_ai_result()
        if self._audio_future is not None and self._audio_future.done():
            try:
                if self._audio_token == self._session_token:
                    self._last_audio_active = bool(self._audio_future.result())
            except Exception:
                self._last_audio_active = False
            finally:
                self._audio_future = None

        now = self._clock()
        idle_seconds = self._idle_provider()
        if (
            self.config.phone_reminder_enabled
            and self._warning_target is None
            and idle_seconds >= 2.0
            and (now - self._last_audio_poll_ts) >= 2.0
            and self._audio_future is None
        ):
            self._last_audio_poll_ts = now
            self._audio_token = self._session_token
            self._audio_future = self._executor.submit(self._audio_provider)
        self.step_phone_idle(idle_seconds, self._last_audio_active)

        # Process completed inspection call (1s cadence) and immediately queue the next one.
        if self._inspect_future is not None:
            if self._inspect_future.done():
                token_ok = self._inspect_token == self._session_token
                try:
                    snapshot = self._inspect_future.result() if token_ok else None
                except Exception:
                    snapshot = None
                finally:
                    self._inspect_future = None
                if token_ok:
                    self._process_snapshot(snapshot, sync_step=False)
            else:
                if (
                    self._warning_target is not None
                    and self._proof_future is None
                    and self._close_future is None
                ):
                    self._tick_warning(sync_step=False)

        if self._running and not self._paused and self._inspect_future is None:
            self._inspect_token = self._session_token
            self._inspect_future = self._executor.submit(self._inspector)

    def step_with_snapshot(self, snapshot: Optional[WindowSnapshot]) -> None:
        """Synchronous helper for deterministic testing without waiting on thread pools."""
        if not self._running or self._paused:
            return
        if self._advance_focus_clock():
            return
        if self._close_future is not None and self._close_future.done():
            self._handle_close_result()
        if self._proof_future is not None and self._proof_future.done():
            self._handle_proof_result()
        if self._ai_future is not None and self._ai_future.done():
            self._handle_ai_result()
        self._process_snapshot(snapshot, sync_step=True)

    def step_phone_idle(self, idle_seconds: float, media_audio_active: bool) -> str:
        """Evaluate idle phone reminder state synchronously and emit overlay signals."""
        if not self._running or self._paused or self._warning_target is not None:
            if self._phone_watcher.is_active:
                self._phone_watcher.reset()
                self.phone_reminder_hide.emit()
                return "hide"
            return "keep_hidden"

        action = self._phone_watcher.evaluate(
            idle_seconds=idle_seconds,
            media_audio_active=media_audio_active,
            threshold_seconds=max(1, int(self.config.phone_reminder_minutes)) * 60,
            enabled=bool(self.config.phone_reminder_enabled),
        )
        if action == "show":
            self.phone_reminder_show.emit()
            self.log_entry.emit("info", "Inaktivität erkannt – Handy-weg Erinnerung angezeigt.")
        elif action == "hide":
            self.phone_reminder_hide.emit()
        return action

    def _reset_phone_watcher(self) -> None:
        was_active = self._phone_watcher.is_active
        self._phone_watcher.reset()
        self._audio_future = None
        self._last_audio_active = False
        self._last_audio_poll_ts = -1e9
        if was_active:
            self.phone_reminder_hide.emit()

    def _is_ignored_snapshot(self, snapshot: Optional[WindowSnapshot]) -> bool:
        if snapshot is None:
            return True
        if snapshot.pid == self._own_pid:
            return True
        allowed = {app.lower().strip() for app in self.config.always_allowed_apps}
        if snapshot.process_name.lower() in allowed:
            return True
        if not snapshot.window_title.strip() and not snapshot.url.strip():
            return True
        return False

    def _process_snapshot(self, snapshot: Optional[WindowSnapshot], *, sync_step: bool = False) -> None:
        if snapshot is not None and snapshot.pid != self._own_pid:
            self.window_updated.emit(snapshot)

        # If currently warning, tick down unless proof verification or async close is running or user switched away.
        if self._warning_target is not None:
            if self._proof_future is not None or self._close_future is not None:
                return
            if snapshot is not None and snapshot.pid == self._own_pid:
                self._tick_warning(sync_step=sync_step)
                return

            if snapshot is not None and (
                snapshot.hwnd != self._warning_target.hwnd
                or snapshot.fingerprint != self._warning_target.fingerprint
            ):
                self._self_corrected_count += 1
                self._emit_stats()
                self.log_entry.emit("ok", "Selbst korrigiert – du bist zurück im Fokus.")
                self._clear_warning("self_corrected")
            else:
                self._tick_warning(sync_step=sync_step)
                return

        if self._is_ignored_snapshot(snapshot):
            self._candidate_fp = ""
            if self._state != "FOCUSED":
                self._set_state("FOCUSED", f"Fokus aktiv: {self._goal}")
            return

        assert snapshot is not None
        fp = snapshot.fingerprint
        now = self._clock()

        if fp in self._session_whitelist:
            self._candidate_fp = fp
            self._set_state("FOCUSED", f"Erlaubt für Session: {snapshot.window_title or snapshot.process_name}")
            return

        if fp != self._candidate_fp:
            self._candidate_fp = fp
            self._candidate_since = now

        match = self._goal_memory.lookup(self._goal, snapshot, self.config.protected_editors)
        if match is not None:
            scope_label = _SCOPE_LABELS.get(match.scope, "Seite")
            if match.result.on_task:
                self._set_state("FOCUSED", f"Gemerkt ({scope_label}): {match.result.short_label}")
                return
            known_grace = min(KNOWN_DISTRACTION_GRACE_SECONDS, float(self.config.debounce_seconds))
            if now - self._candidate_since < known_grace:
                self._set_state("FOCUSED", f"Gemerkt ({scope_label}): {match.result.short_label}")
                return
            self.log_entry.emit(
                "warn",
                f"Gemerkt ({scope_label}) – Ablenkung ({match.result.short_label}): {match.result.reason}",
            )
            self._start_warning(snapshot, match.result)
            return

        if now - self._candidate_since < self.config.debounce_seconds:
            self._set_state("DEBOUNCING", f"Tab-Puffer läuft: {snapshot.window_title or snapshot.process_name}")
            return

        if self._ai_future is None:
            if now < self._ai_backoff_until:
                wait_sec = max(1, int(math.ceil(self._ai_backoff_until - now)))
                self._set_state("ERROR", f"KI-Pause nach Fehler – nächster Versuch in {wait_sec}s")
                return
            self._ai_target = snapshot
            self._ai_token = self._session_token
            self._set_state("CHECKING", f"KI prüft: {snapshot.window_title or snapshot.process_name}")
            self._ai_future = self._executor.submit(self._evaluator, self.config, self._goal, snapshot)

    def _handle_ai_result(self) -> None:
        future = self._ai_future
        target = self._ai_target
        token = self._ai_token
        self._ai_future = None
        self._ai_target = None
        if future is None or target is None or token != self._session_token:
            return

        try:
            result = future.result()
        except AIJudgeError as exc:
            self._record_ai_error(str(exc))
            return
        except Exception as exc:
            self._record_ai_error(f"Unerwarteter KI-Fehler: {exc}")
            return

        self._ai_error_streak = 0
        self._ai_backoff_until = 0.0

        match = self._goal_memory.remember(self._goal, target, result, self.config.protected_editors)
        self.memory_updated.emit(self._goal_memory.total_entries())
        scope_label = _SCOPE_LABELS.get(match.scope, "Seite")
        if result.on_task:
            self.log_entry.emit("ok", f"Passt zum Ziel ({result.short_label}, gemerkt: {scope_label}): {result.reason}")
            if target.fingerprint == self._candidate_fp:
                self._set_state("FOCUSED", f"Passt zum Ziel: {result.short_label}")
        else:
            self.log_entry.emit("warn", f"Ablenkung ({result.short_label}, gemerkt: {scope_label}): {result.reason}")
            if target.fingerprint == self._candidate_fp:
                self._start_warning(target, result)

    def _record_ai_error(self, msg: str) -> None:
        self._ai_error_streak += 1
        delay = min(
            _AI_BACKOFF_MAX_SECONDS,
            _AI_BACKOFF_BASE_SECONDS * (2 ** (self._ai_error_streak - 1)),
        )
        self._ai_backoff_until = self._clock() + delay
        self._set_state("ERROR", f"{msg} (Retry in {int(delay)}s)")
        self.error_occurred.emit(msg)
        self.log_entry.emit("error", f"{msg} – erneuter Versuch in {int(delay)}s.")

    def _start_warning(self, snapshot: WindowSnapshot, result: JudgeResult) -> None:
        self._reset_phone_watcher()
        self._streak_seconds = 0
        self._streak_milestones = 0
        self._distractions_count += 1
        self._warning_target = snapshot
        self._warning_result = result
        self._warning_total = max(5, int(self.config.countdown_seconds))
        self._warning_remaining = self._warning_total
        now = self._clock()
        self._warning_deadline = now + self._warning_total
        self._last_warning_clock = now
        self._emit_stats()

        self._set_state("WARNING", f"Ablenkung: {result.short_label} ({self._warning_remaining}s)")
        proof_allowed = snapshot.fingerprint not in self._proof_rejected
        self.warning_started.emit(snapshot, result, self._warning_total, proof_allowed)
        self.warning_tick.emit(self._warning_remaining, self._warning_total)
        if self.config.voice_enabled:
            self.tts.speak(
                result.voice_message,
                voice=self.config.voice,
                volume_percent=self.config.voice_volume,
                rate=self.config.voice_rate,
                on_error=self._on_tts_error,
            )

    def _handle_proof_result(self) -> None:
        future = self._proof_future
        target = self._proof_target
        token = self._proof_token
        self._proof_future = None
        self._proof_target = None
        if future is None or target is None or token != self._session_token:
            return

        now = self._clock()
        self._last_warning_clock = now
        self._warning_deadline = now + max(1, self._warning_remaining)

        try:
            result = future.result()
        except AIJudgeError as exc:
            msg = str(exc)
            self.log_entry.emit("error", msg)
            self.proof_error.emit(msg)
            return
        except Exception as exc:
            msg = f"Fehler bei Screenshot-Prüfung: {exc}"
            self.log_entry.emit("error", msg)
            self.proof_error.emit(msg)
            return

        if result.on_task:
            self._session_whitelist.add(target.fingerprint)
            self._goal_memory.remember(
                self._goal,
                target,
                result,
                self.config.protected_editors,
                scope_override="exact",
            )
            self.memory_updated.emit(self._goal_memory.total_entries())
            self.log_entry.emit("ok", f"Screenshot-Beweis akzeptiert ({result.short_label}): {result.reason}")
            self._clear_warning("proof_accepted")
            return

        self._proof_rejected.add(target.fingerprint)
        self.log_entry.emit("warn", f"Screenshot-Beweis abgelehnt: {result.reason}")
        self.proof_rejected.emit(result.reason)
        if self.config.voice_enabled and result.voice_message:
            self.tts.speak(
                result.voice_message,
                voice=self.config.voice,
                volume_percent=self.config.voice_volume,
                rate=self.config.voice_rate,
                on_error=self._on_tts_error,
            )

    def _tick_warning(self, *, sync_step: bool = False) -> None:
        if self._warning_target is None or self._close_future is not None:
            return

        now = self._clock()
        if sync_step and now <= self._last_warning_clock:
            self._warning_remaining -= 1
            self._warning_deadline = now + max(0, self._warning_remaining)
        else:
            self._last_warning_clock = now
            remaining_float = self._warning_deadline - now
            if remaining_float <= 0.05:
                self._warning_remaining = 0
            else:
                self._warning_remaining = max(
                    0,
                    min(self._warning_total, int(math.ceil(remaining_float - 0.05))),
                )

        if self._warning_remaining > 0:
            self.warning_tick.emit(self._warning_remaining, self._warning_total)
            label = self._warning_result.short_label if self._warning_result else "Ablenkung"
            self._set_state("WARNING", f"Ablenkung: {label} ({self._warning_remaining}s)")
            return

        target = self._warning_target
        if sync_step:
            self._execute_auto_close(target)
        else:
            self._submit_auto_close(target)

    def _emit_close_ready(self, _future: Future[CloseResult]) -> None:
        try:
            self._close_ready.emit()
        except RuntimeError:
            pass

    def _submit_auto_close(self, target: WindowSnapshot) -> None:
        if self._close_future is not None:
            return
        self._close_target = target
        self._close_token = self._session_token
        future = self._executor.submit(self._closer, target, list(self.config.protected_editors))
        self._close_future = future
        future.add_done_callback(self._emit_close_ready)

    def _handle_close_result(self) -> None:
        future = self._close_future
        token = self._close_token
        self._close_future = None
        self._close_target = None
        if future is None or not future.done() or token != self._session_token:
            return
        try:
            close_res = future.result()
        except Exception as exc:
            close_res = CloseResult("failed", f"Schließen fehlgeschlagen: {exc}")
        self._apply_close_result(close_res)

    def _execute_auto_close(self, target: WindowSnapshot) -> None:
        try:
            close_res = self._closer(target, self.config.protected_editors)
        except Exception as exc:
            close_res = CloseResult("failed", f"Schließen fehlgeschlagen: {exc}")
        self._apply_close_result(close_res)

    def _apply_close_result(self, close_res: CloseResult) -> None:
        if close_res.action in (
            "closed_tab",
            "minimized_last_tab",
            "minimized_protected",
            "minimized_window",
            "closed_window",
        ):
            self._auto_closed_count += 1
            self._emit_stats()
            self.log_entry.emit("warn", close_res.detail)
        elif close_res.action == "already_switched":
            self._self_corrected_count += 1
            self._emit_stats()
            self.log_entry.emit("ok", close_res.detail)
        else:
            self.log_entry.emit("error", close_res.detail)

        self._clear_warning(close_res.action)

    def _clear_warning(self, reason: str) -> None:
        self.tts.stop()
        self._warning_target = None
        self._warning_result = None
        self._warning_remaining = 0
        self._warning_deadline = 0.0
        self._proof_future = None
        self._proof_target = None
        self._close_future = None
        self._close_target = None
        self._candidate_fp = ""
        self.warning_ended.emit(reason)
        if self._running and not self._paused:
            self._set_state("FOCUSED", f"Fokus aktiv: {self._goal}")

    def _set_state(self, state: str, detail: str) -> None:
        self._state = state
        self.state_changed.emit(state, detail)

    def _emit_stats(self) -> None:
        remaining_seconds = (
            max(0, self._target_seconds - self._focus_seconds) if self._target_seconds > 0 else 0
        )
        self.stats_updated.emit(
            {
                "focus_seconds": self._focus_seconds,
                "distractions": self._distractions_count,
                "self_corrected": self._self_corrected_count,
                "auto_closed": self._auto_closed_count,
                "target_minutes": self._target_minutes,
                "target_seconds": self._target_seconds,
                "remaining_seconds": remaining_seconds,
            }
        )
