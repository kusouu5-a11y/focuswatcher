"""Edge-TTS speech synthesis and interruptible Windows MP3 playback."""

from __future__ import annotations

import asyncio
import ctypes
import shutil
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Callable, Optional

import edge_tts

_TEMP_DIR = Path(tempfile.gettempdir()) / "FocusWatcher"


def _mci_send(command: str) -> tuple[int, str]:
    buf = ctypes.create_unicode_buffer(256)
    err = ctypes.windll.winmm.mciSendStringW(command, buf, 255, 0)
    return int(err), buf.value


def _play_mp3_file(mp3_path: Path, stop_event: threading.Event, volume_percent: int = 30) -> None:
    alias = f"fw_{uuid.uuid4().hex[:10]}"
    open_cmd = f'open "{mp3_path}" type mpegvideo alias {alias}'
    err, _ = _mci_send(open_cmd)
    if err != 0:
        raise RuntimeError(f"Windows MCI konnte MP3 nicht öffnen (Code {err}).")

    try:
        mci_vol = max(0, min(1000, int(volume_percent) * 10))
        _mci_send(f"setaudio {alias} volume to {mci_vol}")
        play_err, _ = _mci_send(f"play {alias}")
        if play_err != 0:
            raise RuntimeError(f"Windows MCI konnte MP3 nicht abspielen (Code {play_err}).")

        while not stop_event.is_set():
            status_err, mode = _mci_send(f"status {alias} mode")
            if status_err != 0 or mode.strip().lower() != "playing":
                break
            if stop_event.wait(0.05):
                break

        if stop_event.is_set():
            _mci_send(f"stop {alias}")
    finally:
        _mci_send(f"close {alias}")


async def _synthesize_mp3(text: str, voice: str, out_path: Path, rate: str = "+25%") -> None:
    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await communicate.save(str(out_path))


class TTSEngine:
    """Background Edge-TTS speaker that interrupts older utterances when a new one arrives."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_event: Optional[threading.Event] = None
        self._worker: Optional[threading.Thread] = None

    def speak(
        self,
        text: str,
        voice: str = "de-DE-KillianNeural",
        volume_percent: int = 30,
        rate: str = "+25%",
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        """Synthesize and speak German text asynchronously via Edge-TTS."""
        clean_text = (text or "").strip()
        if not clean_text:
            return

        stop_event = threading.Event()
        with self._lock:
            if self._stop_event is not None:
                self._stop_event.set()
            self._stop_event = stop_event
            worker = threading.Thread(
                target=self._run_utterance,
                args=(clean_text, voice, volume_percent, rate, stop_event, on_error),
                daemon=True,
                name="FocusWatcher-TTS",
            )
            self._worker = worker
            worker.start()

    def speak_blocking(
        self,
        text: str,
        voice: str = "de-DE-KillianNeural",
        volume_percent: int = 30,
        rate: str = "+25%",
    ) -> None:
        """Synchronously synthesize and play an utterance (used for tests)."""
        _TEMP_DIR.mkdir(parents=True, exist_ok=True)
        mp3_path = _TEMP_DIR / f"tts_{uuid.uuid4().hex}.mp3"
        try:
            asyncio.run(_synthesize_mp3(text, voice, mp3_path, rate=rate))
            _play_mp3_file(mp3_path, threading.Event(), volume_percent=volume_percent)
        finally:
            mp3_path.unlink(missing_ok=True)

    def _run_utterance(
        self,
        text: str,
        voice: str,
        volume_percent: int,
        rate: str,
        stop_event: threading.Event,
        on_error: Optional[Callable[[str], None]],
    ) -> None:
        _TEMP_DIR.mkdir(parents=True, exist_ok=True)
        mp3_path = _TEMP_DIR / f"tts_{uuid.uuid4().hex}.mp3"
        try:
            asyncio.run(_synthesize_mp3(text, voice, mp3_path, rate=rate))
            if not stop_event.is_set() and mp3_path.exists():
                _play_mp3_file(mp3_path, stop_event, volume_percent=volume_percent)
        except Exception as exc:
            if on_error and not stop_event.is_set():
                on_error(f"Edge-TTS Fehler: {exc}")
        finally:
            mp3_path.unlink(missing_ok=True)

    def stop(self) -> None:
        """Interrupt active speech playback immediately without blocking the caller."""
        with self._lock:
            if self._stop_event is not None:
                self._stop_event.set()
            self._stop_event = None
            self._worker = None

    @staticmethod
    def cleanup_temp_dir() -> None:
        """Remove leftover temp audio files on shutdown."""
        shutil.rmtree(_TEMP_DIR, ignore_errors=True)
