"""Persistent focus session history and daily summary statistics."""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from focuswatcher.config import atomic_write_json

MAX_HISTORY_RECORDS = 200


def get_default_history_path() -> Path:
    """Return the default per-user session history path in %APPDATA%."""
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / "FocusWatcher" / "session_history.json"


@dataclass(frozen=True)
class SessionRecord:
    """Summary of one completed or stopped focus session."""

    goal: str
    started_at: float
    ended_at: float
    focus_seconds: int
    distractions: int
    self_corrected: int
    auto_closed: int
    target_minutes: int = 0
    completed: bool = False

    @classmethod
    def from_dict(cls, raw: dict[str, object]) -> Optional["SessionRecord"]:
        goal = str(raw.get("goal") or "").strip()
        if not goal:
            return None
        return cls(
            goal=goal,
            started_at=float(raw.get("started_at", 0.0)),
            ended_at=float(raw.get("ended_at", 0.0)),
            focus_seconds=max(0, int(raw.get("focus_seconds", 0))),
            distractions=max(0, int(raw.get("distractions", 0))),
            self_corrected=max(0, int(raw.get("self_corrected", 0))),
            auto_closed=max(0, int(raw.get("auto_closed", 0))),
            target_minutes=max(0, int(raw.get("target_minutes", 0))),
            completed=bool(raw.get("completed", False)),
        )


class SessionHistory:
    """Atomic persistent store of recent focus sessions (capped at 200 entries)."""

    def __init__(self, path: Optional[Path] = None, records: Optional[list[SessionRecord]] = None) -> None:
        self._path = path
        self._records: list[SessionRecord] = list(records or [])[-MAX_HISTORY_RECORDS:]

    def __len__(self) -> int:
        return len(self._records)

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "SessionHistory":
        """Load SessionHistory from disk, returning empty history on missing/corrupt files."""
        target = path if path is not None else get_default_history_path()
        if not target.exists():
            return cls(path=target)
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls(path=target)
        if not isinstance(raw, dict):
            return cls(path=target)
        raw_records = raw.get("records", [])
        parsed: list[SessionRecord] = []
        if isinstance(raw_records, list):
            for item in raw_records:
                if isinstance(item, dict):
                    rec = SessionRecord.from_dict(item)
                    if rec is not None:
                        parsed.append(rec)
        return cls(path=target, records=parsed)

    def save(self) -> None:
        """Persist session history atomically if a file path is configured."""
        if self._path is None:
            return
        payload = {
            "version": 1,
            "records": [asdict(rec) for rec in self._records],
        }
        atomic_write_json(self._path, payload)

    def record(
        self,
        entry: Optional[SessionRecord] = None,
        *,
        goal: str = "",
        started_at: float = 0.0,
        ended_at: float = 0.0,
        focus_seconds: int = 0,
        distractions: int = 0,
        self_corrected: int = 0,
        auto_closed: int = 0,
        target_minutes: int = 0,
        completed: bool = False,
    ) -> SessionRecord:
        """Append one focus session record, enforce cap, and persist atomically."""
        if entry is None:
            now = ended_at if ended_at > 0 else time.time()
            sec = max(0, int(focus_seconds))
            start = started_at if started_at > 0 else max(0.0, now - sec)
            entry = SessionRecord(
                goal=(goal or "").strip() or "Fokus-Session",
                started_at=float(start),
                ended_at=float(now),
                focus_seconds=sec,
                distractions=max(0, int(distractions)),
                self_corrected=max(0, int(self_corrected)),
                auto_closed=max(0, int(auto_closed)),
                target_minutes=max(0, int(target_minutes)),
                completed=bool(completed),
            )
        self._records.append(entry)
        if len(self._records) > MAX_HISTORY_RECORDS:
            self._records = self._records[-MAX_HISTORY_RECORDS:]
        self.save()
        return entry

    def list_records(self, limit: Optional[int] = None) -> list[SessionRecord]:
        """Return stored session records ordered newest first."""
        ordered = list(reversed(self._records))
        if limit is not None and limit >= 0:
            return ordered[:limit]
        return ordered

    def today_summary(self, now_ts: Optional[float] = None) -> dict[str, object]:
        """Compute aggregate focus statistics for the current local calendar day."""
        ref_ts = now_ts if now_ts is not None else time.time()
        today = datetime.fromtimestamp(ref_ts).date()
        today_records: list[SessionRecord] = []
        for rec in self._records:
            stamp = rec.ended_at or rec.started_at
            if stamp <= 0:
                continue
            if datetime.fromtimestamp(stamp).date() == today:
                today_records.append(rec)

        total_focus = sum(r.focus_seconds for r in today_records)
        total_dist = sum(r.distractions for r in today_records)
        total_self = sum(r.self_corrected for r in today_records)
        total_closed = sum(r.auto_closed for r in today_records)

        if total_dist > 0:
            self_rate = round(min(1.0, total_self / total_dist), 3)
        elif total_focus > 0:
            self_rate = 1.0
        else:
            self_rate = 0.0

        if not today_records:
            focus_score = 0
        else:
            uncorrected = max(0, total_dist - total_self)
            penalty = total_closed * 10 + uncorrected * 5
            focus_score = max(0, min(100, 100 - penalty))

        return {
            "sessions": len(today_records),
            "focus_seconds": total_focus,
            "focus_minutes": total_focus // 60,
            "distractions": total_dist,
            "self_corrected": total_self,
            "auto_closed": total_closed,
            "self_correction_rate": self_rate,
            "focus_score": focus_score,
        }

    def recent_goals(self, limit: int = 12) -> list[str]:
        """Return unique recent focus goals ordered from most to least recent."""
        seen: set[str] = set()
        result: list[str] = []
        for rec in reversed(self._records):
            clean = " ".join(rec.goal.split()).strip()
            norm = clean.lower()
            if not norm or norm in seen:
                continue
            seen.add(norm)
            result.append(clean)
            if len(result) >= max(1, int(limit)):
                break
        return result

    def clear(self) -> int:
        """Delete all recorded sessions and return the number of removed records."""
        removed = len(self._records)
        self._records.clear()
        if removed:
            self.save()
        return removed
