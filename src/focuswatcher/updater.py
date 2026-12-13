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


def can_write_install_dir(install_dir: Path) -> bool:
    """Return True if the installation directory is writable by the current user."""
    probe = install_dir / f".fw_write_test_{os.getpid()}"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _ps_escape(value: Path) -> str:
    return str(value).replace("'", "''")


def launch_windows_self_update(
    payload_dir: Path,
    install_dir: Path,
    pid: int,
    relaunch: bool = True,
) -> Path:
    """Spawn a hidden PowerShell updater that waits for exit, swaps files safely, and relaunches."""
    work_dir = Path(tempfile.gettempdir()) / "FocusWatcher_Update"
    work_dir.mkdir(parents=True, exist_ok=True)
    ps1_path = work_dir / "apply_update.ps1"
    log_path = work_dir / "update.log"
    exe_path = install_dir / "FocusWatcher.exe"
    extract_root = payload_dir.parent if payload_dir.name.lower() == "focuswatcher" else payload_dir

    relaunch_block = (
        'Log "Relaunching FocusWatcher.exe"\n'
        'Start-Process -FilePath $ExePath -WorkingDirectory $InstallDir\n'
        if relaunch
        else 'Log "Relaunch skipped (test mode)"\n'
    )

    script = (
        "$ErrorActionPreference = 'Continue'\n"
        f"$TargetPid = {int(pid)}\n"
        f"$PayloadDir = '{_ps_escape(payload_dir)}'\n"
        f"$InstallDir = '{_ps_escape(install_dir)}'\n"
        f"$ExePath = '{_ps_escape(exe_path)}'\n"
        f"$ExtractRoot = '{_ps_escape(extract_root)}'\n"
        f"$LogPath = '{_ps_escape(log_path)}'\n"
        "function Log($msg) {\n"
        "  $ts = Get-Date -Format 'HH:mm:ss'\n"
        '  Add-Content -LiteralPath $LogPath -Value "[$ts] $msg" -Encoding UTF8 -ErrorAction SilentlyContinue\n'
        "}\n"
        "Set-Content -LiteralPath $LogPath -Value '=== FocusWatcher Update Start ===' -Encoding UTF8 -ErrorAction SilentlyContinue\n"
        'Log "Waiting for PID $TargetPid"\n'
        "Wait-Process -Id $TargetPid -Timeout 25 -ErrorAction SilentlyContinue\n"
        "Start-Sleep -Milliseconds 700\n"
        "$PayloadInternal = Join-Path $PayloadDir '_internal'\n"
        "$InstallInternal = Join-Path $InstallDir '_internal'\n"
        "if (Test-Path -LiteralPath $PayloadInternal) {\n"
        '  Log "Mirroring _internal via robocopy"\n'
        "  & robocopy $PayloadInternal $InstallInternal /MIR /R:8 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null\n"
        "  if ($LASTEXITCODE -ge 8) {\n"
        '    Log "Robocopy exited with $LASTEXITCODE"\n'
        "  }\n"
        "}\n"
        "Get-ChildItem -LiteralPath $PayloadDir -File | ForEach-Object {\n"
        "  $dest = Join-Path $InstallDir $_.Name\n"
        "  for ($try = 1; $try -le 10; $try++) {\n"
        "    try {\n"
        "      Copy-Item -LiteralPath $_.FullName -Destination $dest -Force -ErrorAction Stop\n"
        "      break\n"
        "    } catch {\n"
        "      if ($try -eq 10) {\n"
        '        Log "Failed copying $($_.Name): $($_.Exception.Message)"\n'
        "      } else {\n"
        "        Start-Sleep -Milliseconds 500\n"
        "      }\n"
        "    }\n"
        "  }\n"
        "}\n"
        f"{relaunch_block}"
        "if (Test-Path -LiteralPath $ExtractRoot) {\n"
        "  Remove-Item -LiteralPath $ExtractRoot -Recurse -Force -ErrorAction SilentlyContinue\n"
        "}\n"
        'Log "Update finished"\n'
    )
    # Write UTF-8 with BOM so Windows PowerShell 5.1 parses German umlauts cleanly.
    ps1_path.write_text(script, encoding="utf-8-sig")

    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    subprocess.Popen(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            str(ps1_path),
        ],
        cwd=str(work_dir),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creation_flags,
        close_fds=True,
    )
    return ps1_path
