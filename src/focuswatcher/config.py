"""Persistent user configuration for FocusWatcher."""

from __future__ import annotations

import base64
import ctypes
import json
import os
import tempfile
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

GITHUB_REPO = "kusouu5-a11y/focuswatcher"

_DPAPI_PREFIX = "dpapi:"
_CRYPTPROTECT_UI_FORBIDDEN = 0x01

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


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def _dpapi_protect(raw_bytes: bytes) -> bytes:
    """Encrypt bytes using the current Windows user's DPAPI key."""
    if not raw_bytes:
        return b""
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL

    buf = (ctypes.c_ubyte * len(raw_bytes)).from_buffer_copy(raw_bytes)
    in_blob = _DATA_BLOB(len(raw_bytes), buf)
    out_blob = _DATA_BLOB()
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "FocusWatcher API Key",
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise OSError("CryptProtectData failed")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(encrypted_bytes: bytes) -> bytes:
    """Decrypt bytes previously protected with Windows DPAPI."""
    if not encrypted_bytes:
        return b""
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL

    buf = (ctypes.c_ubyte * len(encrypted_bytes)).from_buffer_copy(encrypted_bytes)
    in_blob = _DATA_BLOB(len(encrypted_bytes), buf)
    out_blob = _DATA_BLOB()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise OSError("CryptUnprotectData failed")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def protect_api_key(plain_key: str) -> str:
    """Protect an API key with Windows DPAPI for local storage."""
    clean = (plain_key or "").strip()
    if not clean:
        return ""
    if clean.startswith(_DPAPI_PREFIX):
        return clean
    if os.name != "nt":
        return clean
    try:
        blob = _dpapi_protect(clean.encode("utf-8"))
        return _DPAPI_PREFIX + base64.b64encode(blob).decode("ascii")
    except Exception:
        return clean


def unprotect_api_key(stored_key: str) -> str:
    """Decrypt a DPAPI-protected API key, or pass through legacy plaintext."""
    raw = (stored_key or "").strip()
    if not raw:
        return ""
    if not raw.startswith(_DPAPI_PREFIX):
        return raw
    if os.name != "nt":
        return ""
    try:
        blob = base64.b64decode(raw[len(_DPAPI_PREFIX) :].encode("ascii"), validate=True)
        return _dpapi_unprotect(blob).decode("utf-8").strip()
    except Exception:
        return ""


def atomic_write_json(path: Path, payload: object) -> None:
    """Atomically write JSON to disk using a same-directory temp file and os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, indent=2, ensure_ascii=False)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(serialized)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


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
    config_version: int = 4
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
        raw_version = int(raw.get("config_version", 1))
        countdown_val = max(5, min(300, int(raw.get("countdown_seconds", defaults.countdown_seconds))))
        if raw_version < 2:
            existing_lower = {item.lower() for item in allowed}
            for extra in ("Discord.exe", "Spotify.exe"):
                if extra.lower() not in existing_lower:
                    allowed.append(extra)
                    existing_lower.add(extra.lower())
        if raw_version < 3 and countdown_val == 30:
            countdown_val = defaults.countdown_seconds

        protected = raw.get("protected_editors")
        provider = str(raw.get("provider", defaults.provider))
        model = str(raw.get("model", defaults.model))
        eye_x = int(raw.get("eye_x", defaults.eye_x))
        eye_y = int(raw.get("eye_y", defaults.eye_y))
        voice = str(raw.get("voice", defaults.voice))
        raw_rate = str(raw.get("voice_rate", defaults.voice_rate)).strip()
        voice_rate = raw_rate or defaults.voice_rate

        if raw_version < 4:
            if provider == "gemini" and model == "gemini-2.5-flash":
                model = defaults.model
            if eye_x == 14 and eye_y == 14:
                eye_x = -1
                eye_y = 12
            if voice in ("de-DE-KatjaNeural", "de-DE-SeraphinaMultilingualNeural"):
                voice = defaults.voice
            if not raw_rate or raw_rate == "+50%":
                voice_rate = defaults.voice_rate

        config_version = max(raw_version, 4)

        raw_api_key = str(raw.get("api_key", defaults.api_key))
        needs_key_migration = bool(raw_api_key.strip()) and not raw_api_key.strip().startswith(_DPAPI_PREFIX)
        plain_api_key = unprotect_api_key(raw_api_key)

        cfg = cls(
            provider=provider,
            api_key=plain_api_key,
            model=model,
            base_url=str(raw.get("base_url", defaults.base_url)),
            voice=voice,
            voice_enabled=bool(raw.get("voice_enabled", defaults.voice_enabled)),
            voice_volume=max(5, min(100, int(raw.get("voice_volume", defaults.voice_volume)))),
            voice_rate=voice_rate,
            debounce_seconds=max(2, min(60, int(raw.get("debounce_seconds", defaults.debounce_seconds)))),
            countdown_seconds=countdown_val,
            poll_interval_ms=max(500, min(5000, int(raw.get("poll_interval_ms", defaults.poll_interval_ms)))),
            eye_size=max(44, min(120, int(raw.get("eye_size", defaults.eye_size)))),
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

        if needs_key_migration and os.name == "nt":
            try:
                cfg.save(target)
            except OSError:
                pass
        return cfg

    def save(self, path: Optional[Path] = None) -> Path:
        """Persist configuration atomically as JSON and return the written path."""
        target = path or get_default_config_path()
        payload = asdict(self)
        payload["api_key"] = protect_api_key(self.api_key)
        atomic_write_json(target, payload)
        return target
