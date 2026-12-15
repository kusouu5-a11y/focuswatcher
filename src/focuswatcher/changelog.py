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
        version="1.6.5",
        date="2026-12-15",
        title="Fehlerbehebung",
        changes=(
            "Fehler behoben.",
        ),
    ),
    ChangelogEntry(
        version="1.6.4",
        date="2026-12-15",
        title="Schnellere Warnung aus dem KI-Gedächtnis",
        changes=(
            "Bereits gemerkte Ablenkungen lösen jetzt nach 1 Sekunde direkt Alarm aus, ohne erneut den gelben Ladekreis anzuzeigen.",
            "Fehler behoben.",
        ),
    ),
    ChangelogEntry(
        version="1.6.3",
        date="2026-12-15",
        title="Free-Key Standardmodell & Option",
        changes=(
            "Neues Standardmodell „gemini-3.5-flash-lite“ für neue Nutzer (bestehende Einstellungen bleiben unverändert).",
            "Option „Bestes Modell für Free-Key“ in den Einstellungen hinzugefügt.",
        ),
    ),
    ChangelogEntry(
        version="1.6.2",
        date="2026-12-15",
        title="Genauere App-Erkennung & Changelog überarbeitet",
        changes=(
            "Mehrzweck-Apps (z. B. Editoren, IDEs und KI-Chats) werden jetzt nach Programm und Fenstertitel bewertet und gemerkt.",
            "Changelog gekürzt und übersichtlicher gestaltet.",
            "Fehler behoben.",
        ),
    ),
    ChangelogEntry(
        version="1.6.1",
        date="2026-12-14",
        title="Einstellungen verbessert",
        changes=(
            "Scrollen in den Einstellungen verstellt keine Werte mehr versehentlich.",
            "Button „Auf Standard zurücksetzen“ hinzugefügt (API-Key bleibt erhalten).",
            "Einmaliges Zurücksetzen der Einstellungen beim Update (API-Key bleibt erhalten).",
        ),
    ),
    ChangelogEntry(
        version="1.6.0",
        date="2026-12-14",
        title="Eastereggs",
        changes=(
            "Eastereggs hinzugefügt.",
        ),
    ),
    ChangelogEntry(
        version="1.5.0",
        date="2026-12-14",
        title="Verlauf, KI-Gedächtnis & Multi-Monitor",
        changes=(
            "KI-Gedächtnis-Ansicht zum Prüfen, Ändern und Löschen gespeicherter Urteile hinzugefügt.",
            "Session-Verlauf, Tagesübersicht, Ziel-Vorschläge und optionale Ziel-Dauer hinzugefügt.",
            "Verbesserte Multi-Monitor-Unterstützung und erhöhter Datenschutz für API-Keys und URLs.",
            "Fehler behoben.",
        ),
    ),
    ChangelogEntry(
        version="1.4.0",
        date="2026-12-14",
        title="KI-Gedächtnis pro Fokus-Ziel",
        changes=(
            "Bewertete Apps, Websites und Videos werden pro Ziel dauerhaft gemerkt.",
            "Lernplattformen wie YouTube werden nicht pauschal gesperrt, sodass passende Videos weiterhin erlaubt bleiben.",
            "Gespeicherte Urteile lassen sich jederzeit zurücksetzen.",
        ),
    ),
    ChangelogEntry(
        version="1.3.0",
        date="2026-12-14",
        title="Handy-Erinnerung bei Inaktivität",
        changes=(
            "Vollbild-Erinnerung bei längerer Inaktivität hinzugefügt.",
            "Pausiert automatisch bei laufenden Videos; Spotify und Discord werden ignoriert.",
            "Wartezeit (1–15 Min.) und Vorschau in den Einstellungen anpassbar.",
        ),
    ),
    ChangelogEntry(
        version="1.2.5",
        date="2026-12-13",
        title="Fehlerbehebung",
        changes=(
            "Fehler behoben.",
        ),
    ),
    ChangelogEntry(
        version="1.2.4",
        date="2026-12-13",
        title="Warn-Animation verfeinert",
        changes=(
            "Alarm-Animation am Auge ruhiger und sauberer gestaltet.",
        ),
    ),
    ChangelogEntry(
        version="1.2.3",
        date="2026-12-13",
        title="Blinzeln & optionale Prüf-Anzeige",
        changes=(
            "Auge blinzelt nur noch beim Starten, Beenden und per Klick.",
            "Option in den Einstellungen hinzugefügt, um die gelbe Prüf-Phase am Auge auszublenden.",
        ),
    ),
    ChangelogEntry(
        version="1.2.2",
        date="2026-12-13",
        title="Alarm-Animation verstärkt",
        changes=(
            "Warn-Animation wirkt jetzt auf das gesamte Auge inklusive Außenring.",
        ),
    ),
    ChangelogEntry(
        version="1.2.1",
        date="2026-12-13",
        title="Warn-Symbol & sanftes Schließen",
        changes=(
            "Auge schließt sich beim Pausieren und Beenden sanft.",
            "Bei Ablenkungen erscheint ein rotes Ausrufezeichen im Auge.",
        ),
    ),
    ChangelogEntry(
        version="1.2.0",
        date="2026-12-13",
        title="Augen-Animationen",
        changes=(
            "Flüssige Animationen beim Öffnen, Prüfen und Schließen des Auges hinzugefügt.",
        ),
    ),
    ChangelogEntry(
        version="1.1.2",
        date="2026-12-13",
        title="Inaktiver Zustand",
        changes=(
            "Auge und Tray-Symbol werden im Ruhezustand grau dargestellt.",
        ),
    ),
    ChangelogEntry(
        version="1.1.1",
        date="2026-12-13",
        title="Kürzerer Countdown",
        changes=(
            "Standard-Countdown von 30 auf 10 Sekunden verkürzt.",
        ),
    ),
    ChangelogEntry(
        version="1.1.0",
        date="2026-12-13",
        title="Auto-Updater, Changelog & Screenshot-Beweis",
        changes=(
            "Automatische Update-Suche und Installation hinzugefügt.",
            "Changelog direkt in der App einsehbar.",
            "„Passt zum Ziel“ mit optionalem Screenshot-Beweis hinzugefügt.",
            "Discord und Spotify werden standardmäßig ignoriert.",
            "Neue Standardstimme, Lautstärke-Regler, schnelleres Sprechtempo und Sprach-Schalter hinzugefügt.",
            "Snooze-Funktion entfernt.",
            "Fehler behoben.",
        ),
    ),
    ChangelogEntry(
        version="1.0.1",
        date="2026-12-13",
        title="Neues Design & zentrales Auge",
        changes=(
            "Neues KI-Standardmodell für schnellere Prüfungen.",
            "Überarbeitete Benutzeroberfläche.",
            "Auge oben mittig platziert und Größe in den Einstellungen anpassbar.",
        ),
    ),
    ChangelogEntry(
        version="1.0.0",
        date="2026-12-13",
        title="Erstveröffentlichung",
        changes=(
            "Echtzeit-Überwachung aktiver Fenster und Browser-Tabs anhand des gewählten Fokus-Ziels.",
            "KI-Bewertung mit deutschen Sprachhinweisen und automatischem Schließen oder Minimieren nach Countdown.",
            "Portable Windows-Anwendung mit System-Tray und Live-Statistik.",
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
