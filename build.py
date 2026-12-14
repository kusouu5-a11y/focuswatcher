"""Build script creating FocusWatcher.exe, LIESMICH.txt, and FocusWatcher-Windows.zip."""

from __future__ import annotations

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parent
SRC_DIR = ROOT / "src"
sys.path.insert(0, str(SRC_DIR))

from focuswatcher.ui.resources import save_app_ico  # noqa: E402

LIESMICH_TEXT = """FocusWatcher - Dein KI-Fokus-Assistent für Windows
==================================================

1. Starten
----------
- Entpacke den gesamten Ordner "FocusWatcher" (nicht nur die .exe einzeln herausziehen).
- Starte "FocusWatcher.exe" per Doppelklick.
- Falls Windows SmartScreen warnt ("Der Computer wurde durch Windows geschützt"):
  Klicke auf "Weitere Informationen" -> "Trotzdem ausführen".

2. Einmaliges KI-Setup (kostenlos möglich)
------------------------------------------
- Öffne in FocusWatcher den Tab "Einstellungen".
- Hole dir kostenlos einen Gemini API-Key unter:
  https://aistudio.google.com/apikey
- Füge deinen API-Key ein und klicke "Einstellungen speichern".
  (Standardmodell ist Gemini 4 Hydrogen: gemini-4-hydrogen. Jeder nutzt seinen eigenen Key; er wird lokal auf deinem PC gespeichert.)

3. Bedienung
------------
- Gib oben dein Fokus-Ziel ein (z.B. "Mathe lernen") und klicke "Fokus starten".
- Oben in der Mitte erscheint dauerhaft ein grünes Auge (Größe unter Einstellungen anpassbar):
  * Grün: Du bist im Fokus.
  * Gelb/Orange: Tab-Wechsel-Puffer oder KI prüft gerade.
  * Rot mit Ring: Ablenkung erkannt, 10s Countdown läuft.
  * Linksklick öffnet das Fenster, Ziehen verschiebt das Auge, Rechtsklick öffnet das Menü.
- Bei einer Ablenkung spricht die App per Edge-TTS genau aus, was du schließen sollst.
- Discord und Spotify werden standardmäßig ignoriert (unter Einstellungen -> Programm-Regeln anpassbar).
- Wenn ein Tab fälschlich gemeldet wird, klicke "Passt zum Ziel" -> "Screenshot-Beweis senden": Die KI prüft dann einmalig per Screenshot im Arbeitsspeicher, ob der Inhalt wirklich passt.
- Smartes Ziel-Gedächtnis: FocusWatcher merkt sich KI-Urteile pro Fokus-Ziel dauerhaft (z. B. Spiele pro .exe, reine Unterhaltungsseiten pro Domain, YouTube Shorts pro Bereich). Gemischte Plattformen wie YouTube werden nie pauschal blockiert, damit neue Lernvideos weiterhin erlaubt bleiben.
- Handy-weg Erinnerung: Nach 3 Minuten ohne Maus-/Tastatureingabe erscheint eine Vollbild-Animation mit durchgestrichenem Handy (pausiert automatisch bei laufenden Videos, ignoriert aber Spotify; unter Einstellungen von 1-15 Min anpassbar).
- Updates: FocusWatcher prüft beim Start automatisch GitHub (kusouu5-a11y/focuswatcher) auf neue Releases und installiert sie auf Wunsch automatisch (unter Einstellungen -> Updates anpassbar; dein API-Key bleibt erhalten).
- Schließt du das Tab/Fenster nicht innerhalb von 10 Sekunden, wird bei Browsern nur der aktive Tab (Ctrl+W) geschlossen. Ist nur noch 1 Tab offen oder arbeitest du in einem geschützten Editor (Word, VS Code), wird nur minimiert.
"""


def main() -> int:
    app = QApplication.instance() or QApplication([])
    ico_path = ROOT / "assets" / "focuswatcher.ico"
    save_app_ico(ico_path)
    app.quit()

    dist_dir = ROOT / "dist"
    build_dir = ROOT / "build"
    shutil.rmtree(dist_dir, ignore_errors=True)
    shutil.rmtree(build_dir, ignore_errors=True)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onedir",
        "--windowed",
        "--noconfirm",
        "--clean",
        "--name",
        "FocusWatcher",
        "--icon",
        str(ico_path),
        "--paths",
        str(SRC_DIR),
        "--hidden-import",
        "edge_tts",
        "--hidden-import",
        "uiautomation",
        "--hidden-import",
        "comtypes",
        "--hidden-import",
        "httpx",
        "--hidden-import",
        "certifi",
        "--hidden-import",
        "psutil",
        "--exclude-module",
        "tkinter",
        "--exclude-module",
        "matplotlib",
        "--exclude-module",
        "numpy",
        "--exclude-module",
        "scipy",
        "--exclude-module",
        "PIL",
        "--exclude-module",
        "PySide6.QtWebEngineCore",
        "--exclude-module",
        "PySide6.QtWebEngineWidgets",
        "--exclude-module",
        "PySide6.QtPdf",
        "--exclude-module",
        "PySide6.Qt3DCore",
        "--exclude-module",
        "PySide6.QtQuick",
        "--exclude-module",
        "PySide6.QtQml",
        str(SRC_DIR / "focuswatcher" / "main.py"),
    ]
    subprocess.run(cmd, cwd=str(ROOT), check=True)

    app_dir = dist_dir / "FocusWatcher"
    (app_dir / "LIESMICH.txt").write_text(LIESMICH_TEXT, encoding="utf-8")

    zip_path = dist_dir / "FocusWatcher-Windows.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(app_dir.rglob("*")):
            if file_path.is_file():
                arcname = Path("FocusWatcher") / file_path.relative_to(app_dir)
                zf.write(file_path, arcname=str(arcname))

    exe_path = app_dir / "FocusWatcher.exe"
    print(f"EXE built: {exe_path} ({exe_path.stat().st_size / (1024 * 1024):.1f} MB)")
    print(f"ZIP built: {zip_path} ({zip_path.stat().st_size / (1024 * 1024):.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
