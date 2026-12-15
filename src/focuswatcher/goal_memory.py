"""Persistent goal-scoped AI verdict memory with guardrails for mixed platforms."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from focuswatcher.ai_judge import JudgeResult
from focuswatcher.config import atomic_write_json
from focuswatcher.window_inspector import WindowSnapshot, normalize_url

MAX_ENTRIES_PER_GOAL = 500
MAX_GOALS = 30

MIXED_CONTENT_DOMAINS: set[str] = {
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
}

MIXED_CONTENT_APPS: set[str] = {
    "antigravity.exe",
    "cursor.exe",
    "windsurf.exe",
    "code.exe",
    "code - insiders.exe",
    "notion.exe",
    "chatgpt.exe",
    "claude.exe",
    "obsidian.exe",
    "onenote.exe",
    "winword.exe",
    "excel.exe",
    "powerpnt.exe",
    "acrobat.exe",
    "acrord32.exe",
    "sumatrapdf.exe",
    "foxitpdfreader.exe",
    "vlc.exe",
    "windowsterminal.exe",
    "powershell.exe",
    "pwsh.exe",
    "cmd.exe",
    "slack.exe",
    "teams.exe",
    "ms-teams.exe",
    "telegram.exe",
    "whatsapp.exe",
    "outlook.exe",
    "olk.exe",
    "thunderbird.exe",
    "figma.exe",
    "discord.exe",
}

DISTRACTION_PATH_PREFIXES: set[str] = {
    "youtube.com/shorts",
    "youtube.com/feed",
    "youtube.com/gaming",
    "instagram.com/reels",
    "facebook.com/reel",
}

VALID_SCOPES: tuple[str, ...] = ("exact", "path", "domain", "app")


def get_default_memory_path() -> Path:
    """Return the default per-user persistent goal memory path in %APPDATA%."""
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / "FocusWatcher" / "goal_memory.json"


def normalize_goal(goal: str) -> str:
    """Normalize a focus goal string for dictionary lookups."""
    return " ".join((goal or "").lower().split())


def extract_url_host_and_prefix(url: str) -> tuple[str, str]:
    """Extract normalized host and host/first_path_segment from a URL."""
    norm = normalize_url(url)
    if not norm:
        return "", ""
    no_query = norm.split("?", 1)[0].strip("/")
    if not no_query:
        return "", ""
    parts = [p for p in no_query.split("/") if p]
    if not parts:
        return "", ""
    host = parts[0].lower()
    host_prefix = f"{host}/{parts[1].lower()}" if len(parts) >= 2 else ""
    return host, host_prefix


def _is_mixed_domain(host: str) -> bool:
    if not host:
        return False
    return host in MIXED_CONTENT_DOMAINS or any(host.endswith("." + dom) for dom in MIXED_CONTENT_DOMAINS)


def _is_distraction_path(host_prefix: str) -> bool:
    if not host_prefix:
        return False
    return host_prefix in DISTRACTION_PATH_PREFIXES or any(
        host_prefix.endswith("." + prefix) for prefix in DISTRACTION_PATH_PREFIXES
    )


def resolve_cache_key(
    snapshot: WindowSnapshot,
    requested_scope: str,
    protected_editors: Iterable[str] = (),
    on_task: bool = False,
) -> tuple[str, str]:
    """Validate and resolve a safe persistent cache (scope, key) pair for a snapshot."""
    scope = (requested_scope or "exact").strip().lower()
    if scope not in VALID_SCOPES:
        scope = "exact"

    protected_lower = {app.strip().lower() for app in protected_editors if app and app.strip()}
    proc = (snapshot.process_name or "").strip().lower()

    if scope == "app":
        if (
            not on_task
            and not snapshot.is_browser
            and proc
            and proc not in protected_lower
            and proc not in MIXED_CONTENT_APPS
        ):
            return "app", f"app:{proc}"
        scope = "exact"

    if snapshot.is_browser:
        host, host_prefix = extract_url_host_and_prefix(snapshot.url)
        if scope == "domain":
            if host and not _is_mixed_domain(host):
                return "domain", f"domain:{host}"
            if _is_distraction_path(host_prefix):
                return "path", f"path:{host_prefix}"
            return "exact", f"exact:{snapshot.fingerprint}"

        if scope == "path":
            if host_prefix and (_is_distraction_path(host_prefix) or not _is_mixed_domain(host)):
                return "path", f"path:{host_prefix}"
            return "exact", f"exact:{snapshot.fingerprint}"
    elif scope in ("domain", "path"):
        return "exact", f"exact:{snapshot.fingerprint}"

    return "exact", f"exact:{snapshot.fingerprint}"


@dataclass(frozen=True)
class MemoryMatch:
    """Matched cached verdict along with its resolution scope and storage key."""

    result: JudgeResult
    scope: str
    key: str


@dataclass(frozen=True)
class MemoryEntryInfo:
    """Public metadata view of one learned GoalMemory entry for UI inspection and CRUD."""

    goal: str
    key: str
    scope: str
    on_task: bool
    short_label: str
    reason: str
    updated_at: float


class GoalMemory:
    """Persistent store mapping normalized focus goals to learned AI relevance verdicts."""

    def __init__(self, path: Optional[Path] = None, data: Optional[dict] = None) -> None:
        self._path = path
        self._goals: dict[str, dict[str, dict[str, object]]] = {}
        if isinstance(data, dict):
            raw_goals = data.get("goals", {})
            if isinstance(raw_goals, dict):
                for goal_key, entries in raw_goals.items():
                    if isinstance(goal_key, str) and isinstance(entries, dict):
                        cleaned = {
                            str(k): dict(v)
                            for k, v in entries.items()
                            if isinstance(v, dict)
                        }
                        if cleaned:
                            self._goals[goal_key] = cleaned

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "GoalMemory":
        """Load GoalMemory from disk, returning an empty memory on missing or corrupt files."""
        target = path if path is not None else get_default_memory_path()
        if not target.exists():
            return cls(path=target)
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls(path=target)
        if not isinstance(raw, dict):
            return cls(path=target)
        return cls(path=target, data=raw)

    def save(self) -> None:
        """Persist current memory atomically to disk if a file path is configured."""
        if self._path is None:
            return
        payload = {"version": 1, "goals": self._goals}
        atomic_write_json(self._path, payload)

    def total_entries(self) -> int:
        """Return total number of cached judgments across all goals."""
        return sum(len(entries) for entries in self._goals.values())

    def goal_entry_count(self, goal: str) -> int:
        """Return number of cached judgments for one focus goal."""
        norm = normalize_goal(goal)
        return len(self._goals.get(norm, {}))

    def list_goals(self) -> list[str]:
        """Return normalized goal names ordered by most recently updated."""
        ranked: list[tuple[float, str]] = []
        for goal_name, entries in self._goals.items():
            if not entries:
                continue
            latest = max((float(v.get("updated_at", 0.0)) for v in entries.values()), default=0.0)
            ranked.append((latest, goal_name))
        ranked.sort(key=lambda item: (-item[0], item[1]))
        return [goal_name for _, goal_name in ranked]

    def list_entries(self, goal: Optional[str] = None) -> list[MemoryEntryInfo]:
        """List stored memory entries across all goals or for one goal, newest first."""
        items: list[MemoryEntryInfo] = []
        if goal is not None:
            norm = normalize_goal(goal)
            goal_map = {norm: self._goals[norm]} if norm in self._goals else {}
        else:
            goal_map = self._goals

        for goal_name, entries in goal_map.items():
            for key, entry in entries.items():
                items.append(self._to_entry_info(goal_name, key, entry))

        items.sort(key=lambda item: (-item.updated_at, item.goal, item.short_label.lower()))
        return items

    def delete_entry(self, goal: str, key: str) -> bool:
        """Remove a single learned entry by goal and key; return True if removed."""
        norm = normalize_goal(goal)
        entries = self._goals.get(norm)
        if not entries or key not in entries:
            return False
        entries.pop(key, None)
        if not entries:
            self._goals.pop(norm, None)
        self.save()
        return True

    def toggle_entry(self, goal: str, key: str) -> Optional[MemoryEntryInfo]:
        """Flip an entry between on_task and distraction and persist immediately."""
        norm = normalize_goal(goal)
        entries = self._goals.get(norm)
        if not entries or key not in entries:
            return None
        entry = entries[key]
        new_on_task = not bool(entry.get("on_task", False))
        entry["on_task"] = new_on_task
        entry["updated_at"] = time.time()
        if new_on_task:
            entry["voice_message"] = ""
        elif not str(entry.get("voice_message", "")).strip():
            label = str(entry.get("short_label") or "dieses Fenster").strip()
            entry["voice_message"] = (
                f"Bitte schließ {label} und fokussier dich wieder auf {norm}."
            )
        self.save()
        return self._to_entry_info(norm, key, entry)

    @staticmethod
    def _to_entry_info(goal_name: str, key: str, entry: dict[str, object]) -> MemoryEntryInfo:
        return MemoryEntryInfo(
            goal=goal_name,
            key=key,
            scope=str(entry.get("scope", "exact")),
            on_task=bool(entry.get("on_task", False)),
            short_label=str(entry.get("short_label") or key),
            reason=str(entry.get("reason") or ""),
            updated_at=float(entry.get("updated_at", 0.0)),
        )

    def lookup(
        self,
        goal: str,
        snapshot: WindowSnapshot,
        protected_editors: Iterable[str] = (),
    ) -> Optional[MemoryMatch]:
        """Look up a previously learned verdict in strict specificity order."""
        norm_goal = normalize_goal(goal)
        entries = self._goals.get(norm_goal)
        if not entries:
            return None

        protected_lower = {app.strip().lower() for app in protected_editors if app and app.strip()}
        candidates: list[tuple[str, str]] = [("exact", f"exact:{snapshot.fingerprint}")]

        if snapshot.is_browser:
            host, host_prefix = extract_url_host_and_prefix(snapshot.url)
            if host_prefix and (_is_distraction_path(host_prefix) or not _is_mixed_domain(host)):
                candidates.append(("path", f"path:{host_prefix}"))
            if host and not _is_mixed_domain(host):
                candidates.append(("domain", f"domain:{host}"))
        else:
            proc = (snapshot.process_name or "").strip().lower()
            if proc and proc not in protected_lower and proc not in MIXED_CONTENT_APPS:
                candidates.append(("app", f"app:{proc}"))

        for scope, key in candidates:
            entry = entries.get(key)
            if entry is None:
                continue
            on_task = bool(entry.get("on_task", False))
            if scope == "app" and on_task:
                continue
            voice_msg = "" if on_task else str(entry.get("voice_message", ""))
            result = JudgeResult(
                on_task=on_task,
                short_label=str(entry.get("short_label", snapshot.process_name)),
                reason=str(entry.get("reason", "")),
                voice_message=voice_msg,
                cache_scope=str(entry.get("scope", scope)),
            )
            return MemoryMatch(result=result, scope=scope, key=key)
        return None

    def remember(
        self,
        goal: str,
        snapshot: WindowSnapshot,
        result: JudgeResult,
        protected_editors: Iterable[str] = (),
        scope_override: Optional[str] = None,
    ) -> MemoryMatch:
        """Store a verdict for future sessions under its safe resolved cache scope."""
        norm_goal = normalize_goal(goal)
        requested = scope_override if scope_override is not None else result.cache_scope
        effective_scope, key = resolve_cache_key(
            snapshot,
            requested,
            protected_editors,
            on_task=bool(result.on_task),
        )

        entries = self._goals.setdefault(norm_goal, {})
        entries[key] = {
            "scope": effective_scope,
            "on_task": bool(result.on_task),
            "short_label": result.short_label,
            "reason": result.reason,
            "voice_message": "" if result.on_task else result.voice_message,
            "updated_at": time.time(),
        }
        self._trim(norm_goal)
        self.save()
        stored_result = JudgeResult(
            on_task=bool(result.on_task),
            short_label=result.short_label,
            reason=result.reason,
            voice_message="" if result.on_task else result.voice_message,
            cache_scope=effective_scope,
        )
        return MemoryMatch(result=stored_result, scope=effective_scope, key=key)

    def clear_goal(self, goal: str) -> int:
        """Delete all learned verdicts for one focus goal and return removed count."""
        norm_goal = normalize_goal(goal)
        removed = len(self._goals.pop(norm_goal, {}))
        if removed:
            self.save()
        return removed

    def clear_all(self) -> int:
        """Delete all learned verdicts for all goals and return removed count."""
        removed = self.total_entries()
        self._goals.clear()
        if removed:
            self.save()
        return removed

    def _trim(self, active_goal: str) -> None:
        entries = self._goals.get(active_goal)
        if entries and len(entries) > MAX_ENTRIES_PER_GOAL:
            ordered = sorted(entries.items(), key=lambda item: float(item[1].get("updated_at", 0.0)))
            to_drop = len(entries) - MAX_ENTRIES_PER_GOAL
            for old_key, _ in ordered[:to_drop]:
                entries.pop(old_key, None)

        if len(self._goals) > MAX_GOALS:
            goal_recency = []
            for g, g_entries in self._goals.items():
                latest = max((float(v.get("updated_at", 0.0)) for v in g_entries.values()), default=0.0)
                goal_recency.append((latest, g))
            goal_recency.sort()
            for _, old_goal in goal_recency:
                if len(self._goals) <= MAX_GOALS:
                    break
                if old_goal != active_goal:
                    self._goals.pop(old_goal, None)
