# FocusWatcher

**FocusWatcher** ist ein KI-gestützter Fokus-Assistent für Windows. Du gibst ein Fokus-Ziel ein (z. B. *„Mathe lernen“*) – die App prüft aktive Fenster und Browser-Tabs per **Gemini 4 Hydrogen**, warnt dich bei Ablenkungen per **Edge-TTS** (`de-DE-KillianNeural`, 1,25×) und schließt ablenkende Tabs nach 10 Sekunden automatisch.

## Features
- **Keine Dauer-Screenshots:** Im Normalbetrieb werden nur Programmname, Fenstertitel und Browser-URL gelesen.
- **Zweistufiges „Passt zum Ziel“:** Bei Fehlalarmen kannst du optional einmalig einen In-Memory-Screenshot als Beweis an die KI senden.
- **Einzel-Tab-Schutz:** Browser schließen nur den aktiven Tab (`Ctrl+W`); bei nur 1 Tab oder Editoren (Word, VS Code) wird nur minimiert.
- **Permanentes grünes Auge oben in der Mitte:** Zeigt live Fokus, Prüfung (gelb) und 10s-Countdown (rot), Größe in den Einstellungen anpassbar.
- **Discord & Spotify standardmäßig ignoriert.**
- **Automatische GitHub-Updates:** Prüft beim Start auf neue Releases in `kusouu5-a11y/focuswatcher` und installiert sie auf Wunsch automatisch.

## Einrichtung
1. Lade die neueste `FocusWatcher-Windows.zip` aus den [GitHub Releases](https://github.com/kusouu5-a11y/focuswatcher/releases) herunter und entpacke den gesamten Ordner.
2. Starte `FocusWatcher.exe` (bei SmartScreen: *Weitere Informationen → Trotzdem ausführen*).
3. Trage unter **Einstellungen** deinen eigenen kostenlosen Gemini API-Key ein ([aistudio.google.com/apikey](https://aistudio.google.com/apikey)).

## Selbst bauen (Entwicklung)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe build.py
```

Alle Änderungen stehen transparent im [CHANGELOG.md](CHANGELOG.md).
