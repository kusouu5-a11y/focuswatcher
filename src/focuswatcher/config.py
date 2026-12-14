"""Persistent user configuration for FocusWatcher."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

GITHUB_REPO = "kusouu5-a11y/focuswatcher"

GERMAN_VOICES: list[tuple[str, str]] = [
    ("de-DE-KillianNeural", "Killian (Männlich, Empfohlen)"),
    ("de-DE-SeraphinaMultilingualNeural", "Seraphina Multilingual (Weiblich, natürlich)"),
    ("de-DE-FlorianMultilingualNeural", "Florian Multilingual (Männlich, natürlich)"),
    ("de-DE-KatjaNeural", "Katja (Weiblich, klassisch)"),
    ("de-DE-ConradNeural", "Conrad (Männlich, ruhig)"),
    ("de-DE-AmalaNeural", "Amala (Weiblich, klar)"),
]

DEFAULT_ALLOWED_APPS: list[str] = [
    "explorer.exe",
    "SearchHost.exe",
    "ShellExperienceHost.exe",
    "StartMenuExperienceHost.exe",
    "LockApp.exe",
    "Taskmgr.exe",
    "FocusWatcher.exe",
    "ApplicationFrameHost.exe",
    "ScreenClippingHost.exe",
    "Discord.exe",
    "Spotify.exe",
]

DEFAULT_PROTECTED_EDITORS: list[str] = [
    "Code.exe",
    "WINWORD.EXE",
    "EXCEL.EXE",
    "POWERPNT.EXE",
    "notepad++.exe",
    "notepad.exe",
    "Obsidian.exe",
    "pycharm64.exe",
    "idea64.exe",
    "devenv.exe",
    "ONENOTE.EXE",
]


def get_default_config_path() -> Path:
    """Return the default per-user config file path in %APPDATA%."""
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / "FocusWatcher" / "config.json"


@dataclass
class AppConfig:
    """Application settings persisted locally per Windows user."""

    provider: str = "gemini"
    api_key: str = ""
    model: str = "gemini-4-hydrogen"
    base_url: str = "https://api.openai.com/v1"
    voice: str = "de-DE-KillianNeural"
    voice_enabled: bool = True
    voice_volume: int = 30
    voice_rate: str = "+25%"
    debounce_seconds: int = 6
    countdown_seconds: int = 10
    poll_interval_ms: int = 1000
    eye_size: int = 72
    eye_x: int = -1
    eye_y: int = 12
    show_checking_yellow: bool = True
    phone_reminder_enabled: bool = True
    phone_reminder_minutes: int = 3
    last_goal: str = ""
    auto_check_updates: bool = True
    auto_install_updates: bool = True
    config_version: int = 3
    always_allowed_apps: list[str] = field(default_factory=lambda: list(DEFAULT_ALLOWED_APPS))
    protected_editors: list[str] = field(default_factory=lambda: list(DEFAULT_PROTECTED_EDITORS))

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "AppConfig":
        """Load configuration from disk, returning defaults if missing or invalid."""
        target = path or get_default_config_path()
        if not target.exists():
            return cls()
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()
        if not isinstance(raw, dict):
            return cls()

        defaults = cls()
        raw_allowed = raw.get("always_allowed_apps")
        allowed = [str(x) for x in raw_allowed] if isinstance(raw_allowed, list) else list(DEFAULT_ALLOWED_APPS)
        config_version = int(raw.get("config_version", 1))
        countdown_val = max(5, min(300, int(raw.get("countdown_seconds", defaults.countdown_seconds))))
        if config_version < 2:
            existing_lower = {item.lower() for item in allowed}
            for extra in ("Discord.exe", "Spotify.exe"):
                if extra.lower() not in existing_lower:
                    allowed.append(extra)
                    existing_lower.add(extra.lower())
        if config_version < 3 and countdown_val == 30:
            countdown_val = defaults.countdown_seconds
        config_version = max(config_version, 3)
        protected = raw.get("protected_editors")
        provider = str(raw.get("provider", defaults.provider))
        model = str(raw.get("model", defaults.model))
        if provider == "gemini" and model == "gemini-2.5-flash":
            model = defaults.model
        eye_x = int(raw.get("eye_x", defaults.eye_x))
        eye_y = int(raw.get("eye_y", defaults.eye_y))
        if eye_x == 14 and eye_y == 14:
            eye_x = -1
            eye_y = 12
        voice = str(raw.get("voice", defaults.voice))
        if voice in ("de-DE-KatjaNeural", "de-DE-SeraphinaMultilingualNeural"):
            voice = defaults.voice
        raw_rate = str(raw.get("voice_rate", defaults.voice_rate)).strip()
        voice_rate = defaults.voice_rate if (not raw_rate or raw_rate == "+50%") else raw_rate
        return cls(
            provider=provider,
            api_key=str(raw.get("api_key", defaults.api_key)),
            model=model,
            base_url=str(raw.get("base_url", defaults.base_url)),
            voice=voice,
            voice_enabled=bool(raw.get("voice_enabled", defaults.voice_enabled)),
            voice_volume=max(5, min(100, int(raw.get("voice_volume", defaults.voice_volume)))),
            voice_rate=voice_rate,
            debounce_seconds=max(2, min(60, int(raw.get("debounce_seconds", defaults.debounce_seconds)))),
            countdown_seconds=countdown_val,
            poll_interval_ms=max(500, min(5000, int(raw.get("poll_interval_ms", defaults.poll_interval_ms)))),
            eye_size=max(44, min(128, int(raw.get("eye_size", defaults.eye_size)))),
            eye_x=eye_x,
            eye_y=eye_y,
            show_checking_yellow=bool(raw.get("show_checking_yellow", defaults.show_checking_yellow)),
            phone_reminder_enabled=bool(raw.get("phone_reminder_enabled", defaults.phone_reminder_enabled)),
            phone_reminder_minutes=max(1, min(15, int(raw.get("phone_reminder_minutes", defaults.phone_reminder_minutes)))),
            last_goal=str(raw.get("last_goal", defaults.last_goal)),
            auto_check_updates=bool(raw.get("auto_check_updates", defaults.auto_check_updates)),
            auto_install_updates=bool(raw.get("auto_install_updates", defaults.auto_install_updates)),
            config_version=config_version,
            always_allowed_apps=allowed,
            protected_editors=[str(x) for x in protected] if isinstance(protected, list) else list(DEFAULT_PROTECTED_EDITORS),
        )

    def save(self, path: Optional[Path] = None) -> Path:
        """Persist configuration as JSON and return the written path."""
        target = path or get_default_config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
        return target
