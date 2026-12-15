"""Inspect the foreground Windows application and browser tabs via Win32 + UIA."""

from __future__ import annotations

import ctypes
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import parse_qs, urlencode, urlparse

import psutil
import uiautomation as auto

BROWSER_PROCESSES: set[str] = {
    "chrome.exe",
    "msedge.exe",
    "brave.exe",
    "opera.exe",
    "vivaldi.exe",
    "firefox.exe",
    "arc.exe",
}

_ADDRESS_BAR_NAMES: tuple[str, ...] = (
    "adress- und suchleiste",
    "address and search bar",
    "suche oder adresse eingeben",
    "search or enter address",
    "mit google suchen oder adresse eingeben",
    "search with google or enter address",
    "adressleiste",
    "address bar",
    "url",
)

_LEADING_COUNT_RE = re.compile(r"^\s*(?:(?:\(\d+\)|\[\d+\]|[●•▪◦*])\s*)+")
_URL_LIKE_RE = re.compile(r"^(?:https?://)?[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/.*)?$", re.IGNORECASE)

_SAFE_QUERY_PARAMS: tuple[str, ...] = ("v", "list", "q", "search_query", "id", "p", "article")
_MIXED_OR_SPA_DOMAINS: frozenset[str] = frozenset({
    "youtube.com",
    "youtu.be",
    "google.com",
    "google.de",
    "bing.com",
    "duckduckgo.com",
    "wikipedia.org",
    "reddit.com",
    "github.com",
    "gitlab.com",
    "stackoverflow.com",
    "chatgpt.com",
    "openai.com",
    "claude.ai",
    "gemini.google.com",
    "notion.so",
    "docs.google.com",
    "drive.google.com",
    "onedrive.live.com",
    "office.com",
    "microsoftonline.com",
    "canva.com",
    "discord.com",
    "perplexity.ai",
    "poe.com",
    "figma.com",
    "miro.com",
    "teams.microsoft.com",
    "slack.com",
    "web.whatsapp.com",
    "mail.google.com",
    "outlook.live.com",
    "outlook.office.com",
    "linear.app",
    "trello.com",
    "asana.com",
})
_BARE_SPA_PATHS: frozenset[str] = frozenset({
    "gemini.google.com/app",
    "claude.ai/new",
    "discord.com/app",
    "discord.com/channels/@me",
})


@dataclass(frozen=True)
class WindowSnapshot:
    """Snapshot of the currently active desktop window or browser tab."""

    hwnd: int
    pid: int
    process_name: str
    window_title: str
    url: str
    is_browser: bool
    tab_count: Optional[int]
    fingerprint: str


def normalize_title(title: str) -> str:
    """Strip dynamic notification counters and collapse whitespace."""
    cleaned = _LEADING_COUNT_RE.sub("", title or "")
    return " ".join(cleaned.split()).strip()


def normalize_url(url: str) -> str:
    """Normalize a browser URL while preserving safe content query params and stripping tokens."""
    raw = (url or "").strip()
    if not raw:
        return ""
    candidate = raw if "://" in raw else f"https://{raw}"
    try:
        parsed = urlparse(candidate)
    except ValueError:
        return raw.lower()

    netloc = (parsed.netloc or "").lower()
    if "@" in netloc:
        netloc = netloc.rsplit("@", 1)[-1]
    host = netloc.removeprefix("www.")
    path = (parsed.path or "").rstrip("/")

    query_part = ""
    if parsed.query:
        params = parse_qs(parsed.query, keep_blank_values=False)
        lower_params = {k.lower(): v for k, v in params.items()}
        kept_pairs: list[tuple[str, str]] = []
        for key in _SAFE_QUERY_PARAMS:
            vals = lower_params.get(key)
            if not vals:
                continue
            val = " ".join(vals[0].split()) if key in ("q", "search_query") else vals[0].strip()
            if val:
                kept_pairs.append((key, val))
        if kept_pairs:
            query_part = f"?{urlencode(kept_pairs)}"

    return f"{host}{path}{query_part}".strip("/")


def _is_bare_mixed_or_spa_url(norm_url: str) -> bool:
    if not norm_url or "?" in norm_url:
        return False
    lowered = norm_url.lower()
    if lowered in _BARE_SPA_PATHS:
        return True
    if "/" in lowered:
        return False
    return lowered in _MIXED_OR_SPA_DOMAINS or any(
        lowered.endswith("." + dom) for dom in _MIXED_OR_SPA_DOMAINS
    )


def build_fingerprint(process_name: str, title: str, url: str, is_browser: bool) -> str:
    """Build a stable session identifier for the current app/tab."""
    proc = (process_name or "").lower().strip()
    norm_title = normalize_title(title).lower()
    if is_browser:
        norm_url = normalize_url(url)
        if norm_url:
            if _is_bare_mixed_or_spa_url(norm_url) and norm_title:
                return f"{proc}|url:{norm_url}|title:{norm_title}"
            return f"{proc}|url:{norm_url}"
    return f"{proc}|title:{norm_title}"


def _read_window_text(hwnd: int) -> str:
    user32 = ctypes.windll.user32
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def _read_window_pid(hwnd: int) -> int:
    pid = ctypes.c_ulong(0)
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def _extract_edit_value(control: auto.Control) -> str:
    try:
        pattern = control.GetValuePattern()
        if pattern:
            return (pattern.Value or "").strip()
    except Exception:
        return ""
    return ""


def _looks_like_url(value: str) -> bool:
    if not value or " " in value:
        return False
    return bool(_URL_LIKE_RE.match(value)) or value.startswith(("http://", "https://", "chrome://", "edge://"))


def _count_tab_items(control: auto.Control, depth: int = 0) -> int:
    """Count TabItemControl descendants inside a TabControl (supports tab groups)."""
    if depth > 3:
        return 0
    total = 0
    try:
        children = control.GetChildren()
    except Exception:
        return 0
    for child in children:
        try:
            ctype = child.ControlType
        except Exception:
            continue
        if ctype == auto.ControlType.TabItemControl:
            total += 1
        elif depth < 3:
            total += _count_tab_items(child, depth + 1)
    return total


def inspect_browser_uia(hwnd: int) -> tuple[str, Optional[int]]:
    """Read the active browser URL and tab count using native UI Automation queries."""
    url = ""
    tab_count: Optional[int] = None
    try:
        with auto.UIAutomationInitializerInThread():
            root = auto.ControlFromHandle(hwnd)
            if root is None:
                return "", None

            tc = root.TabControl(searchDepth=14)
            if tc.Exists(0.15, 0.02):
                found_tabs = _count_tab_items(tc, depth=0)
                if found_tabs > 0:
                    tab_count = found_tabs

            for idx in (1, 2, 3):
                ed = root.EditControl(searchDepth=14, foundIndex=idx)
                if not ed.Exists(0.12, 0.02):
                    break
                try:
                    cname = (ed.Name or "").strip().lower()
                except Exception:
                    cname = ""
                val = _extract_edit_value(ed)
                if val and (any(hint in cname for hint in _ADDRESS_BAR_NAMES) or _looks_like_url(val)):
                    url = val
                    break
    except Exception:
        return url, tab_count

    return url, tab_count


def get_active_window() -> Optional[WindowSnapshot]:
    """Capture a snapshot of the foreground window (safe to run in worker threads)."""
    user32 = ctypes.windll.user32
    hwnd = int(user32.GetForegroundWindow())
    if not hwnd:
        return None

    pid = _read_window_pid(hwnd)
    if pid <= 0:
        return None

    try:
        process_name = psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return None

    title = _read_window_text(hwnd)
    is_browser = process_name.lower() in BROWSER_PROCESSES
    url = ""
    tab_count: Optional[int] = None
    if is_browser:
        url, tab_count = inspect_browser_uia(hwnd)

    fingerprint = build_fingerprint(process_name, title, url, is_browser)
    return WindowSnapshot(
        hwnd=hwnd,
        pid=pid,
        process_name=process_name,
        window_title=title,
        url=url,
        is_browser=is_browser,
        tab_count=tab_count,
        fingerprint=fingerprint,
    )
