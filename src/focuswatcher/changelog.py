"""Transparent version changelog bundled with FocusWatcher."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ChangelogEntry:
    """Structured release notes for one FocusWatcher version."""

    version: str
    date: str
    title: str
    changes: tuple[str, ...]


CHANGELOG_ENTRIES: tuple[ChangelogEntry, ...] = (
    ChangelogEntry(
        version="1.6.1",
        date="2026-12-14",
        title="Einstellungs-Scrollschutz & Standard-Reset",
        changes=(
            "Scrollschutz in den Einstellungen: Das Mausrad verstellt beim Durchscrollen keine Sekunden-, Minuten-, Lautstärke-, Größen- oder Dropdown-Felder mehr, sondern scrollt sauber die Einstellungsseite.",
            "Button „Auf Standard zurücksetzen“ in den Einstellungen: Setzt nach Bestätigung alle Einstellungen sowie die Augen-Position auf die Standardwerte zurück – der gespeicherte KI API-Key bleibt erhalten.",
            "Einmaliger Update-Reset (Config v5): Beim ersten Start nach dem Update werden einmalig alle übrigen Einstellungen sauber auf Standard zurückgesetzt, während dein API-Key geschützt erhalten bleibt.",
        ),
    ),
    ChangelogEntry(
        version="1.6.0",
        date="2026-12-14",
        title="6 interaktive Augen-Easter-Eggs",
        changes=(
            "10× Klick-Abpraller (IDLE): Klickt man im Ruhezustand 10× auf das Auge, streckt es einen Cartoon-Arm samt riesiger Pistole (oben rechts) aus und feuert eine große Patrone – der Schuss prallt am Bildschirm-Glas ab, das Auge guckt kurz erschrocken/verwirrt, geht per Eigen-Treffer K.O. (×-Pupille + Sterne), schließt sich und beendet FocusWatcher.",
            "Maus-Verfolgung (Eye Tracking): Im aktiven Fokus folgt die grüne Pupille neugierig dem Mauszeiger in Augennähe.",
            "Schüttel-Schwindel: Schnelles Hin-und-Her-Ziehen des Auges verwandelt die Pupille für 1,5 Sekunden in eine drehende Schwindel-Spirale.",
            "Geheime Fokus-Ziele: Bei Zielen wie „nichts“, „schlafen“, „prokrastinieren“ oder „FocusWatcher“ rollt das Auge genervt nach oben.",
            "60-Minuten-Streak-Funkeln: Nach 60 Minuten Fokus ohne Ablenkung leuchtet das Auge golden mit rotierendem Stern als Pupille und Funken.",
            "Mitternachts-Müdigkeit: Zwischen 00:00 und 05:00 Uhr öffnet sich das Auge verschlafener mit halbgesenktem Lid (bei Ablenkungen sofort hellwach).",
        ),
    ),
    ChangelogEntry(
        version="1.5.0",
        date="2026-12-14",
        title="Stabilität, Multi-Monitor-UI, KI-Gedächtnis-Inspektor & Session-Verlauf",
        changes=(
            "Exakter 1-Sekunden-Countdown & stabiler Hintergrund-Monitor: Monotone Deadline-Steuerung, 4-Worker-Pool für unterbrechungsfreie 60fps-Animationen, exponentielles KI-Fehler-Backoff und saubere Future-Invalidierung bei Pause/Stopp.",
            "WASAPI-Audio & Fenster-Aktionen gehärtet: Korrekte COM-Initialisierung (MTA/RPC_E_CHANGED_MODE) verhindert fälschliche Handy-Overlay-Auslösungen bei Lernvideos; sichere Tab-Schließung prüft Vordergrund-HWND sowie Modifier-Tasten.",
            "Datenschutz & Sicherheit: API-Keys werden lokal per Windows DPAPI verschlüsselt gespeichert, URLs vor dem KI-Aufruf um Tokens/Passwörter bereinigt, und der Auto-Updater prüft HTTPS-Hosts, SHA-256-Prüfsummen sowie ZIP-Limits.",
            "Multi-Monitor & HiDPI-Feinschliff: Frei über alle Monitore verschiebbares Auge (mit Stromspar-Timer im Ruhezustand und kurzem mürrischem Seitenblick bei Linksklick im Ruhezustand), bildschirm-gebundene Countdown-Banner, vollflächiger Handy-Schleier über alle Bildschirme und Single-Instance-Fokus-Wiederherstellung.",
            "Neue Werkzeuge im Impeccable-Stil: KI-Gedächtnis-Inspektor zum Einsehen, Umkehren und Löschen einzelner Urteile, Session-Verlauf mit Tages-Fokusscore & Ziel-Autovervollständigung sowie optionale Ziel-Dauer (25/45/60/90 Min).",
        ),
    ),
    ChangelogEntry(
        version="1.4.0",
        date="2026-12-14",
        title="Smartes KI-Gedächtnis pro Fokus-Ziel",
        changes=(
            "Dauerhaftes KI-Gedächtnis pro Fokus-Ziel (goal_memory.json): Einmal bewertete Spiele, Websites und Videos werden über Sessions und Neustarts hinweg gemerkt, sodass die KI nicht immer wieder neu prüfen muss.",
            "Intelligente Reichweite mit Schutz für Lernplattformen: Spiele werden pro Programm (.exe), reine Unterhaltungsseiten (z. B. Twitch, TikTok, Netflix) pro Domain und YouTube Shorts pro Bereich gemerkt – gemischte Plattformen wie YouTube werden dagegen niemals pauschal gesperrt, sodass neue Mathe-Lernvideos weiterhin erkannt und erlaubt werden.",
            "Screenshot-Beweis überschreibt gemerkte Urteile für die jeweilige Seite; im Fokus-Tab („Ziel-Gedächtnis zurücksetzen“) und in den Einstellungen („Gesamtes KI-Gedächtnis leeren“) jederzeit löschbar.",
        ),
    ),
    ChangelogEntry(
        version="1.3.0",
        date="2026-12-14",
        title="Handy-weg Vollbild-Animation bei Inaktivität",
        changes=(
            "Neue Vollbild-Animation ohne Text (Clean-Stil: großes durchgestrichenes Handy-Symbol), die nach 3 Minuten ohne Maus-/Tastaturaktivität sanft eingeblendet wird und bei Bewegung sofort wieder ausblendet.",
            "Intelligenter Video-Schutz über Windows-Audio-Erkennung (WASAPI): Laufende Lernvideos (z. B. Browser, VLC) pausieren den Inaktivitäts-Timer inklusive Nachlaufzeit; Spotify und Discord werden bewusst ignoriert, damit Musik die Erinnerung nicht blockiert.",
            "Unter Einstellungen -> Handy-Erinnerung ein-/ausschaltbar, Zeit frei anpassbar (1–15 Minuten) und direkt per „Animation testen“ vorschau-bar.",
        ),
    ),
    ChangelogEntry(
        version="1.2.5",
        date="2026-12-13",
        title="Auto-Updater 100%-Absturz behoben",
        changes=(
            "Auto-Updater von cmd-Batch auf einen sauberen PowerShell-Updater umgestellt (wartet per Wait-Process zuverlässig aufs Programmende, unterstützt Leerzeichen & Umlaute und aktualisiert _internal + FocusWatcher.exe sicher ohne fremde Ordnerdateien zu löschen).",
            "100%-Crash nach dem Download behoben: Hintergrund-Threads (QThread) werden vor dem Beenden sauber abgewartet und der Entpack-Status live angezeigt.",
            "Schreibrechte im Programmordner werden vor dem Update-Start geprüft.",
        ),
    ),
    ChangelogEntry(
        version="1.2.4",
        date="2026-12-13",
        title="Sauberer Schockwellen-Alarm statt Glitch-Slices",
        changes=(
            "Chaotische Glitch-Slices entfernt: Stattdessen zuckt das ganze Auge knackig mit dezentem Echo, leuchtendem rotem Ausrufezeichen (!) und einem pulsierenden roten Alarm-Ring.",
        ),
    ),
    ChangelogEntry(
        version="1.2.3",
        date="2026-12-13",
        title="Gezieltes Blinzeln & optionale gelbe Prüf-Phase",
        changes=(
            "Zwischendurch-Blinzeln entfernt: Das Auge blinzelt jetzt nur noch beim Start, beim Beenden (vor dem langsamen Schließen) und wenn man direkt darauf klickt.",
            "Neue Einstellung unter Grünes Auge Overlay: „Gelbe Prüf-Phase am Auge anzeigen“ – deaktiviert bleibt das Auge durchgehend ruhig grün, während die KI trotzdem normal im Hintergrund prüft.",
        ),
    ),
    ChangelogEntry(
        version="1.2.2",
        date="2026-12-13",
        title="Ganzes Auge zuckt & glitcht intensiver",
        changes=(
            "Bei Ablenkungen (Rot) zuckt jetzt das komplette Auge inklusive Außenring und Countdown-Kreis mit deutlichem RGB-Split und horizontalen Glitch-Slices.",
        ),
    ),
    ChangelogEntry(
        version="1.2.1",
        date="2026-12-13",
        title="Rotes Ausrufezeichen-Auge mit Glitch & langsames Schließen",
        changes=(
            "Beim Beenden oder Pausieren schließt sich das Auge langsam (0,75 s) statt abrupt abzufallen.",
            "Bei einer Ablenkung (Rot) verwandelt sich die Pupille in ein rotes Ausrufezeichen (!) und das Auge zuckt und glitcht dezent.",
        ),
    ),
    ChangelogEntry(
        version="1.2.0",
        date="2026-12-13",
        title="Lebendige 60fps Augen-Animationen",
        changes=(
            "Beim Starten einer Fokus-Session öffnet sich das Auge langsam aus dem Ruhezustand und blinzelt einmal kurz.",
            "Während die KI nachdenkt (Tab-Prüfung, Puffer oder Screenshot-Beweis), verwandelt sich die Pupille in einen rotierenden Punkte-Ladekreis.",
            "Beim Pausieren oder Beenden schließt sich das Auge weich ins graue Ruhelid; im aktiven Fokus blinzelt es gelegentlich natürlich.",
        ),
    ),
    ChangelogEntry(
        version="1.1.2",
        date="2026-12-13",
        title="Graues Auge im Ruhezustand",
        changes=(
            "Auge oben in der Mitte sowie das System-Tray-Icon werden im inaktiven Zustand (IDLE/Pausiert) grau dargestellt und leuchten erst bei gestarteter Fokus-Session grün.",
        ),
    ),
    ChangelogEntry(
        version="1.1.1",
        date="2026-12-13",
        title="10-Sekunden Standard-Countdown",
        changes=(
            "Standard-Countdown für automatisches Schließen bzw. Minimieren von 30 auf 10 Sekunden verkürzt (weiterhin in den Einstellungen anpassbar).",
        ),
    ),
    ChangelogEntry(
        version="1.1.0",
        date="2026-12-13",
        title="Auto-Updater, In-App-Changelog & Screenshot-Beweis",
        changes=(
            "GitHub Auto-Updater (kusouu5-a11y/focuswatcher): Prüft beim Start automatisch auf neue Releases, lädt FocusWatcher-Windows.zip herunter, ersetzt die App-Dateien und startet neu (API-Key & Einstellungen bleiben erhalten).",
            "Transparenter In-App-Changelog direkt über die Versions-Pille oben links sowie unter Einstellungen -> Updates.",
            "Zweistufiges „Passt zum Ziel“: Statt Blind-Erlaubnis öffnet sich die Wahl zwischen KI-Screenshot-Beweis (einmaliges RAM-JPEG an Gemini 4 Hydrogen, nicht auf Platte gespeichert) und „Tab schließen“.",
            "Discord (Discord.exe) und Spotify (Spotify.exe) werden standardmäßig ignoriert.",
            "Browser-Tab-Erkennung repariert: Native UIA-Suche liest echte Tab-Anzahl und Adressleiste in Chrome/Edge aus, sodass wieder gezielt nur der aktive Tab (Ctrl+W) statt das ganze Fenster minimiert wird.",
            "Edge-TTS Standardstimme auf de-DE-KillianNeural umgestellt, Standardlautstärke auf 30 % (inkl. Lautstärke-Slider), Sprechtempo auf 1,25× (+25 %) und Schalter zum Ausschalten der Sprachausgabe.",
            "Snooze-Funktion entfernt, um Ablenkungs-Schlupflöcher zu schließen.",
        ),
    ),
    ChangelogEntry(
        version="1.0.1",
        date="2026-12-13",
        title="Gemini 4 Hydrogen, Impeccable Design & Zentrales Auge",
        changes=(
            "Standardmodell auf Gemini 4 Hydrogen (gemini-4-hydrogen) mit niedrigem Thinking-Level (thinkingLevel: low) für schnelle Tab-Prüfung umgestellt.",
            "Komplettes UI-Redesign nach Impeccable-Prinzipien: Warm-Obsidian-Farbpalette, 1px Hairlines, Segmented Switcher (Fokus | Einstellungen), einheitlicher Telemetry-Strip und schlanke 4px Countdown-Leiste.",
            "Permanentes grünes Auge von oben links nach oben in die Mitte verschoben, Standardgröße auf 72 px erhöht, Größe live per Slider (44–120 px) einstellbar und Aus-Schalter entfernt.",
        ),
    ),
    ChangelogEntry(
        version="1.0.0",
        date="2026-12-13",
        title="Erstveröffentlichung FocusWatcher",
        changes=(
            "Zielbasierte Echtzeit-Überwachung aktiver Windows-Fenster und Browser-Tabs (ohne Chrome-Erweiterung und ohne laufende Screenshots).",
            "Reine Cloud-KI-Bewertung ohne starren Offline-Keyword-Fallback; konkrete deutsche Warnansagen via Edge-TTS.",
            "6-Sekunden Tab-Wechsel-Puffer, Session-Cache und 30-Sekunden Auto-Close-Countdown mit Letzter-Tab-Schutz und Editor-Minimierung (Word, VS Code).",
            "Verpackt als portable Windows-.exe mit System-Tray, Live-Statistik und Kollegen-ZIP.",
        ),
    ),
)


def format_changelog_markdown() -> str:
    """Render CHANGELOG_ENTRIES as Markdown for CHANGELOG.md."""
    lines = ["# Changelog", "", "Alle Änderungen an **FocusWatcher** im Überblick:", ""]
    for entry in CHANGELOG_ENTRIES:
        lines.append(f"## v{entry.version} ({entry.date}) – {entry.title}")
        for item in entry.changes:
            lines.append(f"- {item}")
        lines.append("")
    return "\n".join(lines)
