"""GitHub release update checker and Windows self-updater for FocusWatcher."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import httpx

from focuswatcher import APP_VERSION
from focuswatcher.config import GITHUB_REPO

_VER_PART_RE = re.compile(r"\d+")


@dataclass(frozen=True)
class ReleaseInfo:
    """Metadata for a GitHub release."""

    tag_name: str
    version: str
    html_url: str
    download_url: str
    asset_name: str
    body: str = ""


@dataclass(frozen=True)
class UpdateCheckResult:
    """Outcome of checking GitHub for a newer FocusWatcher release."""

    status: str  # "update_available" | "up_to_date" | "no_release" | "error"
    current_version: str
    release: Optional[ReleaseInfo] = None
    message: str = ""


def parse_version(version_str: str) -> tuple[int, ...]:
    """Parse a semantic version string such as 'v1.2.3' into a comparable integer tuple."""
    cleaned = (version_str or "").strip().lstrip("vV")
    if not cleaned:
        return (0,)
    nums = [int(m.group(0)) for m in _VER_PART_RE.finditer(cleaned.split("-")[0])]
    return tuple(nums) if nums else (0,)


def is_newer_version(latest: str, current: str) -> bool:
    """Return True if latest represents a strictly higher version than current."""
    a = list(parse_version(latest))
    b = list(parse_version(current))
    max_len = max(len(a), len(b))
    a.extend([0] * (max_len - len(a)))
    b.extend([0] * (max_len - len(b)))
    return tuple(a) > tuple(b)


def _select_windows_zip_asset(assets: list[dict]) -> tuple[str, str]:
    preferred: tuple[str, str] | None = None
    fallback: tuple[str, str] | None = None
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or "")
        if not name or not url or not name.lower().endswith(".zip"):
            continue
        if name.lower() == "focuswatcher-windows.zip":
            preferred = (name, url)
            break
        if fallback is None:
            fallback = (name, url)
    return preferred or fallback or ("", "")


def check_for_update(
    current_version: str = APP_VERSION,
    repo: str = GITHUB_REPO,
    client: Optional[httpx.Client] = None,
) -> UpdateCheckResult:
    """Query GitHub Releases for the latest FocusWatcher version."""
    api_url = f"https://api.github.com/repos/{repo}/releases/latest"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"FocusWatcher/{current_version}",
    }
    owns_client = client is None
    active_client = client or httpx.Client()
    try:
        resp = active_client.get(api_url, headers=headers, timeout=10.0, follow_redirects=True)
    except httpx.HTTPError as exc:
        return UpdateCheckResult(
            status="error",
            current_version=current_version,
            message=f"Update-Prüfung fehlgeschlagen (Netzwerk): {exc}",
        )
    finally:
        if owns_client:
            active_client.close()

    if resp.status_code == 404:
        return UpdateCheckResult(
            status="no_release",
            current_version=current_version,
            message="Noch kein öffentliches Release auf GitHub gefunden (Repo ggf. leer oder privat).",
        )
    if resp.status_code == 403:
        return UpdateCheckResult(
            status="error",
            current_version=current_version,
            message="GitHub API Rate-Limit erreicht (403). Bitte später erneut prüfen.",
        )
    if resp.status_code >= 400:
        return UpdateCheckResult(
            status="error",
            current_version=current_version,
            message=f"GitHub API Fehler ({resp.status_code}).",
        )

    try:
        data = resp.json()
    except ValueError as exc:
        return UpdateCheckResult(
            status="error",
            current_version=current_version,
            message=f"Ungültige GitHub-Antwort: {exc}",
        )

    tag_name = str(data.get("tag_name") or "").strip()
    if not tag_name:
        return UpdateCheckResult(
            status="no_release",
            current_version=current_version,
            message="Kein gültiges Release-Tag gefunden.",
        )

    version = tag_name.lstrip("vV")
    html_url = str(data.get("html_url") or f"https://github.com/{repo}/releases").strip()
    assets = data.get("assets") if isinstance(data.get("assets"), list) else []
    asset_name, download_url = _select_windows_zip_asset(assets)
    release = ReleaseInfo(
        tag_name=tag_name,
        version=version,
        html_url=html_url,
        download_url=download_url,
        asset_name=asset_name,
        body=str(data.get("body") or "").strip(),
    )

    if is_newer_version(tag_name, current_version):
        return UpdateCheckResult(
            status="update_available",
            current_version=current_version,
            release=release,
            message=f"Neue Version verfügbar: {tag_name} (aktuell v{current_version}).",
        )

    return UpdateCheckResult(
        status="up_to_date",
        current_version=current_version,
        release=release,
        message=f"Du nutzt bereits die neueste Version (v{current_version}).",
    )


def download_update_zip(
    download_url: str,
    dest_zip: Path,
    progress_cb: Optional[Callable[[int], None]] = None,
    client: Optional[httpx.Client] = None,
) -> Path:
    """Stream the release ZIP asset to dest_zip while reporting percentage progress."""
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    owns_client = client is None
    active_client = client or httpx.Client()
    try:
        with active_client.stream(
            "GET",
            download_url,
            follow_redirects=True,
            timeout=60.0,
            headers={"User-Agent": f"FocusWatcher/{APP_VERSION}"},
        ) as resp:
            if resp.status_code >= 400:
                raise RuntimeError(f"Download fehlgeschlagen (HTTP {resp.status_code}).")
            total = int(resp.headers.get("Content-Length") or 0)
            received = 0
            last_pct = -1
            with dest_zip.open("wb") as fh:
                for chunk in resp.iter_bytes(chunk_size=65536):
                    fh.write(chunk)
                    received += len(chunk)
                    if progress_cb and total > 0:
                        pct = min(100, int(received * 100 / total))
                        if pct != last_pct:
                            last_pct = pct
                            progress_cb(pct)
            if progress_cb:
                progress_cb(100)
    finally:
        if owns_client:
            active_client.close()
    return dest_zip


def extract_update_zip(zip_path: Path, extract_dir: Path) -> Path:
    """Safely extract update ZIP and return the folder containing FocusWatcher.exe."""
    shutil.rmtree(extract_dir, ignore_errors=True)
    extract_dir.mkdir(parents=True, exist_ok=True)
    base_resolved = extract_dir.resolve()

    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            target = (extract_dir / member.filename).resolve()
            if base_resolved != target and base_resolved not in target.parents:
                raise RuntimeError("Unsicherer Pfad im Update-Archiv blockiert.")
        zf.extractall(extract_dir)

    direct_exe = extract_dir / "FocusWatcher.exe"
    if direct_exe.is_file():
        return extract_dir

    nested_dir = extract_dir / "FocusWatcher"
    if (nested_dir / "FocusWatcher.exe").is_file():
        return nested_dir

    for candidate in extract_dir.rglob("FocusWatcher.exe"):
        if candidate.is_file():
            return candidate.parent

    raise RuntimeError("Update-Archiv enthält keine FocusWatcher.exe.")


def launch_windows_self_update(payload_dir: Path, install_dir: Path, pid: int) -> Path:
    """Spawn a detached Windows batch script to swap app files after exit and relaunch."""
    work_dir = Path(tempfile.gettempdir()) / "FocusWatcher_Update"
    work_dir.mkdir(parents=True, exist_ok=True)
    bat_path = work_dir / "apply_update.bat"
    exe_path = install_dir / "FocusWatcher.exe"
    extract_root = payload_dir.parent if payload_dir.name.lower() == "focuswatcher" else payload_dir

    script = (
        "@echo off\r\n"
        "setlocal\r\n"
        f'set "TARGET_PID={int(pid)}"\r\n'
        "for /L %%i in (1,1,30) do (\r\n"
        '  tasklist /FI "PID eq %TARGET_PID%" 2>nul | find "%TARGET_PID%" >nul\r\n'
        "  if errorlevel 1 goto copy_files\r\n"
        "  timeout /t 1 /nobreak >nul\r\n"
        ")\r\n"
        ":copy_files\r\n"
        f'robocopy "{payload_dir}" "{install_dir}" /E /IS /IT /R:5 /W:1 >nul\r\n'
        f'start "" "{exe_path}"\r\n'
        f'rmdir /S /Q "{extract_root}" 2>nul\r\n'
    )
    bat_path.write_text(script, encoding="utf-8")

    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(
        subprocess, "DETACHED_PROCESS", 0x00000008
    )
    subprocess.Popen(
        ["cmd.exe", "/c", str(bat_path)],
        creationflags=creation_flags,
        close_fds=True,
    )
    return bat_path
