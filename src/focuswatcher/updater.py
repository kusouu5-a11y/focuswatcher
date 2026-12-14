"""GitHub release update checker and Windows self-updater for FocusWatcher."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urljoin, urlparse

import httpx

from focuswatcher import APP_VERSION
from focuswatcher.config import GITHUB_REPO

_VER_PART_RE = re.compile(r"\d+")
_SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")

TRUSTED_DOWNLOAD_HOSTS: frozenset[str] = frozenset({
    "github.com",
    "api.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
})

MAX_UPDATE_FILES = 5000
MAX_UPDATE_UNCOMPRESSED_BYTES = 600 * 1024 * 1024  # 600 MB
_MAX_REDIRECT_HOPS = 6


@dataclass(frozen=True)
class ReleaseInfo:
    """Metadata for a GitHub release."""

    tag_name: str
    version: str
    html_url: str
    download_url: str
    asset_name: str
    body: str = ""
    sha256_url: str = ""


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


def _select_sha256_asset(assets: list[dict], zip_asset_name: str) -> str:
    expected_name = f"{zip_asset_name}.sha256".lower() if zip_asset_name else "focuswatcher-windows.zip.sha256"
    fallback_url = ""
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or "").strip()
        if not name or not url:
            continue
        low = name.lower()
        if low == expected_name:
            return url
        if low.endswith(".sha256") and not fallback_url:
            fallback_url = url
    return fallback_url


def validate_trusted_https_url(url: str) -> str:
    """Ensure a download URL uses HTTPS and points only to trusted GitHub hosts."""
    cleaned = (url or "").strip()
    if not cleaned:
        raise RuntimeError("Leere Download-URL blockiert.")
    try:
        parsed = urlparse(cleaned)
    except ValueError as exc:
        raise RuntimeError(f"Ungültige Update-URL blockiert: {exc}") from exc

    if parsed.scheme.lower() != "https":
        raise RuntimeError("Unsicheres Protokoll im Update-Download blockiert (nur HTTPS erlaubt).")
    if parsed.username or parsed.password:
        raise RuntimeError("URL mit eingebetteten Zugangsdaten im Update-Download blockiert.")
    host = (parsed.hostname or "").lower()
    if host not in TRUSTED_DOWNLOAD_HOSTS:
        raise RuntimeError(f"Nicht vertrauenswürdiger Update-Host blockiert: {host or '<leer>'}")
    return cleaned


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
    sha256_url = _select_sha256_asset(assets, asset_name)
    release = ReleaseInfo(
        tag_name=tag_name,
        version=version,
        html_url=html_url,
        download_url=download_url,
        asset_name=asset_name,
        body=str(data.get("body") or "").strip(),
        sha256_url=sha256_url,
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


def compute_file_sha256(file_path: Path) -> str:
    """Compute the lowercase SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with file_path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest().lower()


def parse_sha256_text(text: str, expected_filename: str = "") -> str:
    """Extract and validate a 64-char SHA-256 hex digest from a .sha256 manifest."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    if not lines:
        raise RuntimeError("Leere SHA-256-Prüfsummendatei.")

    chosen = lines[0]
    if expected_filename and len(lines) > 1:
        target_name = Path(expected_filename).name.lower()
        for line in lines:
            if target_name in line.lower():
                chosen = line
                break

    token = chosen.split()[0].strip()
    if not _SHA256_HEX_RE.match(token):
        raise RuntimeError("Ungültiges SHA-256-Format in der Prüfsummendatei.")
    return token.lower()


def verify_file_sha256(file_path: Path, expected_sha256: str) -> None:
    """Verify file_path against expected_sha256, deleting the file on mismatch."""
    expected = (expected_sha256 or "").strip().lower()
    if not _SHA256_HEX_RE.match(expected):
        raise RuntimeError("Ungültiger erwarteter SHA-256-Hash.")
    actual = compute_file_sha256(file_path)
    if not hmac.compare_digest(actual, expected):
        file_path.unlink(missing_ok=True)
        raise RuntimeError("SHA-256-Prüfsumme des Updates stimmt nicht überein.")


def _fetch_trusted_bytes(
    client: httpx.Client,
    url: str,
    headers: dict[str, str],
    timeout: float,
) -> bytes:
    current_url = validate_trusted_https_url(url)
    for _ in range(_MAX_REDIRECT_HOPS + 1):
        resp = client.get(current_url, headers=headers, timeout=timeout, follow_redirects=False)
        if resp.status_code in (301, 302, 303, 307, 308):
            location = resp.headers.get("Location") or ""
            if not location:
                raise RuntimeError("Weiterleitung ohne Zieladresse im Update-Download.")
            current_url = validate_trusted_https_url(urljoin(current_url, location))
            continue
        if resp.status_code >= 400:
            raise RuntimeError(f"Download fehlgeschlagen (HTTP {resp.status_code}).")
        return resp.content
    raise RuntimeError("Zu viele Weiterleitungen beim Update-Download.")


def fetch_sha256_digest(
    sha256_url: str,
    expected_filename: str = "",
    client: Optional[httpx.Client] = None,
) -> str:
    """Download and parse a .sha256 asset from a trusted GitHub HTTPS URL."""
    owns_client = client is None
    active_client = client or httpx.Client()
    try:
        raw = _fetch_trusted_bytes(
            active_client,
            sha256_url,
            headers={"User-Agent": f"FocusWatcher/{APP_VERSION}"},
            timeout=20.0,
        )
        return parse_sha256_text(raw.decode("utf-8", errors="replace"), expected_filename=expected_filename)
    finally:
        if owns_client:
            active_client.close()


def _stream_trusted_download(
    client: httpx.Client,
    url: str,
    part_path: Path,
    headers: dict[str, str],
    progress_cb: Optional[Callable[[int], None]],
) -> None:
    current_url = validate_trusted_https_url(url)
    for _ in range(_MAX_REDIRECT_HOPS + 1):
        with client.stream(
            "GET",
            current_url,
            follow_redirects=False,
            timeout=60.0,
            headers=headers,
        ) as resp:
            if resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get("Location") or ""
                if not location:
                    raise RuntimeError("Weiterleitung ohne Zieladresse im Update-Download.")
                current_url = validate_trusted_https_url(urljoin(current_url, location))
                continue
            if resp.status_code >= 400:
                raise RuntimeError(f"Download fehlgeschlagen (HTTP {resp.status_code}).")
            total = int(resp.headers.get("Content-Length") or 0)
            received = 0
            last_pct = -1
            with part_path.open("wb") as fh:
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
            return
    raise RuntimeError("Zu viele Weiterleitungen beim Update-Download.")


def download_update_zip(
    download_url: str,
    dest_zip: Path,
    progress_cb: Optional[Callable[[int], None]] = None,
    client: Optional[httpx.Client] = None,
    sha256_url: str = "",
    expected_sha256: str = "",
) -> Path:
    """Stream the release ZIP from a trusted GitHub HTTPS URL and verify SHA-256 if provided."""
    validate_trusted_https_url(download_url)
    if sha256_url:
        validate_trusted_https_url(sha256_url)

    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    part_path = dest_zip.with_suffix(dest_zip.suffix + ".part")
    owns_client = client is None
    active_client = client or httpx.Client()
    headers = {"User-Agent": f"FocusWatcher/{APP_VERSION}"}
    try:
        _stream_trusted_download(active_client, download_url, part_path, headers, progress_cb)
        digest_to_check = (expected_sha256 or "").strip()
        if not digest_to_check and sha256_url:
            digest_to_check = fetch_sha256_digest(
                sha256_url, expected_filename=dest_zip.name, client=active_client
            )
        if digest_to_check:
            verify_file_sha256(part_path, digest_to_check)
        os.replace(part_path, dest_zip)
    except Exception:
        part_path.unlink(missing_ok=True)
        raise
    finally:
        if owns_client:
            active_client.close()
    return dest_zip


def extract_update_zip(zip_path: Path, extract_dir: Path) -> Path:
    """Safely extract update ZIP with path-traversal and zip-bomb guards."""
    shutil.rmtree(extract_dir, ignore_errors=True)
    extract_dir.mkdir(parents=True, exist_ok=True)
    base_resolved = extract_dir.resolve()

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > MAX_UPDATE_FILES:
                raise RuntimeError(
                    f"Update-Archiv überschreitet Dateianzahl-Limit ({len(infos)} > {MAX_UPDATE_FILES})."
                )

            declared_total = 0
            resolved_targets: list[tuple[zipfile.ZipInfo, Path]] = []
            for member in infos:
                mode = member.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise RuntimeError("Symbolischer Link im Update-Archiv blockiert.")
                target = (extract_dir / member.filename).resolve()
                if base_resolved != target and base_resolved not in target.parents:
                    raise RuntimeError("Unsicherer Pfad im Update-Archiv blockiert.")
                if member.file_size < 0:
                    raise RuntimeError("Ungültige Dateigröße im Update-Archiv.")
                declared_total += member.file_size
                if declared_total > MAX_UPDATE_UNCOMPRESSED_BYTES:
                    raise RuntimeError("Update-Archiv überschreitet maximales Entpackungslimit (600 MB).")
                resolved_targets.append((member, target))

            actual_total = 0
            for member, target in resolved_targets:
                if member.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member, "r") as src, target.open("wb") as dst:
                    while True:
                        chunk = src.read(65536)
                        if not chunk:
                            break
                        actual_total += len(chunk)
                        if actual_total > MAX_UPDATE_UNCOMPRESSED_BYTES:
                            raise RuntimeError(
                                "Update-Archiv überschreitet maximales Entpackungslimit (600 MB)."
                            )
                        dst.write(chunk)
    except Exception:
        shutil.rmtree(extract_dir, ignore_errors=True)
        raise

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
        '    Log "Relaunching FocusWatcher.exe"\n'
        '    Start-Process -FilePath $ExePath -WorkingDirectory $InstallDir\n'
        if relaunch
        else '    Log "Relaunch skipped (test mode)"\n'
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
        "try {\n"
        "  Set-Content -LiteralPath $LogPath -Value '=== FocusWatcher Update Start ===' -Encoding UTF8 -ErrorAction SilentlyContinue\n"
        '  Log "Waiting for PID $TargetPid"\n'
        "  Wait-Process -Id $TargetPid -Timeout 25 -ErrorAction SilentlyContinue\n"
        "  Start-Sleep -Milliseconds 700\n"
        "  $PayloadExe = Join-Path $PayloadDir 'FocusWatcher.exe'\n"
        "  if (-not (Test-Path -LiteralPath $PayloadExe)) {\n"
        '    Log "Payload FocusWatcher.exe missing; aborting update"\n'
        "    return\n"
        "  }\n"
        "  if (-not (Test-Path -LiteralPath $InstallDir)) {\n"
        "    New-Item -ItemType Directory -Path $InstallDir -Force -ErrorAction SilentlyContinue | Out-Null\n"
        "  }\n"
        "  $CopyOk = $true\n"
        "  $PayloadInternal = Join-Path $PayloadDir '_internal'\n"
        "  $InstallInternal = Join-Path $InstallDir '_internal'\n"
        "  if (Test-Path -LiteralPath $PayloadInternal) {\n"
        '    Log "Mirroring _internal via robocopy"\n'
        "    & robocopy $PayloadInternal $InstallInternal /MIR /R:8 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null\n"
        "    if ($LASTEXITCODE -ge 8) {\n"
        '      Log "Robocopy exited with $LASTEXITCODE"\n'
        "      $CopyOk = $false\n"
        "    }\n"
        "  }\n"
        "  Get-ChildItem -LiteralPath $PayloadDir -File | ForEach-Object {\n"
        "    $dest = Join-Path $InstallDir $_.Name\n"
        "    $copied = $false\n"
        "    for ($try = 1; $try -le 10; $try++) {\n"
        "      try {\n"
        "        Copy-Item -LiteralPath $_.FullName -Destination $dest -Force -ErrorAction Stop\n"
        "        $copied = $true\n"
        "        break\n"
        "      } catch {\n"
        "        if ($try -eq 10) {\n"
        '          Log "Failed copying $($_.Name): $($_.Exception.Message)"\n'
        "        } else {\n"
        "          Start-Sleep -Milliseconds 500\n"
        "        }\n"
        "      }\n"
        "    }\n"
        "    if (-not $copied) { $CopyOk = $false }\n"
        "  }\n"
        "  if (-not (Test-Path -LiteralPath $ExePath) -or ((Get-Item -LiteralPath $ExePath -ErrorAction SilentlyContinue).Length -le 0)) {\n"
        '    Log "Target FocusWatcher.exe validation failed after copy"\n'
        "    $CopyOk = $false\n"
        "  }\n"
        "  if ($CopyOk) {\n"
        f"{relaunch_block}"
        "    if (Test-Path -LiteralPath $ExtractRoot) {\n"
        "      Remove-Item -LiteralPath $ExtractRoot -Recurse -Force -ErrorAction SilentlyContinue\n"
        "    }\n"
        '    Log "Update finished"\n'
        "  } else {\n"
        '    Log "Update incomplete; keeping extracted payload for inspection"\n'
        "  }\n"
        "} finally {\n"
        "  if ($MyInvocation.MyCommand.Path -and (Test-Path -LiteralPath $MyInvocation.MyCommand.Path)) {\n"
        "    Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force -ErrorAction SilentlyContinue\n"
        "  }\n"
        "}\n"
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
