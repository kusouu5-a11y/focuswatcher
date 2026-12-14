"""Cloud AI relevance evaluation and personalized German warning generator."""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass
from typing import Optional

import httpx

from focuswatcher.config import AppConfig
from focuswatcher.window_inspector import WindowSnapshot

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.MULTILINE)


class AIJudgeError(Exception):
    """Raised when the AI evaluation cannot be performed or parsed."""


@dataclass(frozen=True)
class JudgeResult:
    """Structured relevance verdict returned by the AI model."""

    on_task: bool
    short_label: str
    reason: str
    voice_message: str
    cache_scope: str = "exact"


_SYSTEM_PROMPT = """Du bist FocusWatcher, ein strenger aber fairer Fokus-Assistent auf Windows.
Bewerte anhand des Fokus-Ziels des Nutzers, ob das aktuell offene Fenster oder der Browser-Tab zum Ziel passt.

Regeln:
1. Beurteile den konkreten Inhalt (Titel und URL), nicht pauschal die App. Beispiel: Ein Mathe-Erklärvideo auf YouTube passt zu "Mathe lernen" (on_task: true). Gaming, Musik-Streams, Shorts oder Unterhaltung auf YouTube passen NICHT (on_task: false).
2. Leere neue Tabs ("Neuer Tab", "New Tab"), Systemdialoge oder mehrdeutige Lernwerkzeuge im Zweifel als on_task: true werten, um Fehlalarme zu vermeiden.
3. Antworte AUSSCHLIESSLICH als valides JSON-Objekt mit genau diesen Feldern:
   - "on_task": boolean (true oder false)
   - "short_label": string (kurzes deutsches Label, z.B. "YouTube-Unterhaltung" oder "Mathe-Skript")
   - "reason": string (1 kurzer deutscher Satz, warum es passt oder ablenkt)
   - "voice_message": string (leer "" wenn on_task true ist; wenn on_task false ist, ein konkreter, natürlicher gesprochener deutscher Satz von maximal 22 Wörtern, der genau nennt, was der Nutzer gerade macht, und ihn bittet, das Fenster/den Tab zu schließen und sich wieder auf sein Ziel zu fokussieren — z.B. "Bitte hör auf, YouTube-Videos zu schauen, schließ das Fenster und fokussier dich weiter auf Mathe lernen.")
   - "cache_scope": string, wie lange sich FocusWatcher das Urteil für dieses Fokus-Ziel merken darf:
     * "app" = nur für Desktop-Programme/Spiele, die als Ganzes zu diesem Ziel immer passen oder ablenken (z.B. Spiel wie Valorant/Minecraft/CS2/Steam -> false). NIEMALS für Browser oder Editoren!
     * "domain" = für Websites, deren gesamte Domain eindeutig Unterhaltung/Ablenkung oder Lernplattform ist (z.B. twitch.tv, netflix.com, tiktok.com, instagram.com, 9gag.com). NIEMALS für gemischte Plattformen wie youtube.com, google.com, reddit.com oder wikipedia.org!
     * "path" = für klare Ablenkungs-Bereiche auf gemischten Plattformen wie youtube.com/shorts oder youtube.com/feed.
     * "exact" = für einzelne konkrete Seiten oder Videos (z.B. ein konkretes YouTube-Video ?v=...), bei denen es vom Inhalt/Titel abhängt.
"""


_PROOF_SYSTEM_PROMPT = """Du bist FocusWatcher, ein strenger Beweis-Prüfer.
Der Nutzer behauptet, sein aktuell offenes Fenster bzw. der Browser-Tab passe doch zu seinem Fokus-Ziel, und hat einen Screenshot als Beweis gesendet.

Regeln:
1. Prüfe genau, was auf dem Screenshot sichtbar ist (Inhalt, Text, Video, Code, Aufgaben), nicht nur was der Nutzer behauptet.
2. Setze "on_task": true NUR, wenn der sichtbare Bildschirminhalt eindeutig zum Fokus-Ziel passt.
3. Wenn der Screenshot Unterhaltung, Gaming, Feeds, Chats ohne Lernbezug oder unklare Ablenkung zeigt, setze "on_task": false.
4. Antworte AUSSCHLIESSLICH als valides JSON-Objekt mit genau diesen Feldern:
   - "on_task": boolean
   - "short_label": string (kurzes deutsches Label)
   - "reason": string (1 präziser deutscher Satz basierend auf dem sichtbaren Screenshot)
   - "voice_message": string (leer "" wenn on_task true; wenn on_task false, max. 22 Wörter, natürliche deutsche Ansage, warum der Screenshot nicht zum Ziel passt und dass der Tab geschlossen werden soll)
"""


def _build_user_prompt(goal: str, snapshot: WindowSnapshot) -> str:
    url_line = snapshot.url if snapshot.url else "(keine URL / Desktop-Programm)"
    return (
        f"Fokus-Ziel: {goal.strip()}\n"
        f"Programm: {snapshot.process_name}\n"
        f"Fenstertitel: {snapshot.window_title or '(ohne Titel)'}\n"
        f"URL: {url_line}\n"
        f"Browser-Tab: {'Ja' if snapshot.is_browser else 'Nein'}"
    )


def _strip_json_fences(raw_text: str) -> str:
    cleaned = _FENCE_RE.sub("", raw_text.strip()).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        return cleaned[start : end + 1]
    return cleaned


def parse_judge_json(raw_text: str, goal: str, snapshot: WindowSnapshot) -> JudgeResult:
    """Parse and validate the model's JSON response into a JudgeResult."""
    cleaned = _strip_json_fences(raw_text)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise AIJudgeError(f"KI-Antwort war kein gültiges JSON: {exc}") from exc

    if not isinstance(data, dict) or "on_task" not in data:
        raise AIJudgeError("KI-Antwort enthält kein 'on_task'-Feld.")

    on_task = bool(data["on_task"])
    short_label = str(data.get("short_label") or snapshot.process_name).strip()
    reason = str(data.get("reason") or ("Passt zum Ziel." if on_task else "Lenkt vom Ziel ab.")).strip()
    voice_message = str(data.get("voice_message") or "").strip()
    raw_scope = str(data.get("cache_scope") or "exact").strip().lower()
    cache_scope = raw_scope if raw_scope in ("exact", "path", "domain", "app") else "exact"

    if not on_task and not voice_message:
        voice_message = (
            f"Bitte schließ {short_label} und fokussier dich wieder auf {goal.strip()}."
        )
    if on_task:
        voice_message = ""

    return JudgeResult(
        on_task=on_task,
        short_label=short_label,
        reason=reason,
        voice_message=voice_message,
        cache_scope=cache_scope,
    )


def _call_gemini(
    config: AppConfig,
    user_prompt: str,
    client: httpx.Client,
    system_prompt: str = _SYSTEM_PROMPT,
    jpeg_bytes: bytes | None = None,
) -> str:
    model = (config.model or "gemini-4-hydrogen").strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    generation_config: dict[str, object] = {
        "responseMimeType": "application/json",
        "temperature": 0.2,
    }
    if model.startswith("gemini-4"):
        generation_config["thinkingConfig"] = {"thinkingLevel": "low"}
    parts: list[dict[str, object]] = [{"text": user_prompt}]
    if jpeg_bytes:
        parts.append(
            {
                "inline_data": {
                    "mime_type": "image/jpeg",
                    "data": base64.b64encode(jpeg_bytes).decode("ascii"),
                }
            }
        )
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": generation_config,
    }
    headers = {
        "x-goog-api-key": config.api_key.strip(),
        "Content-Type": "application/json",
    }
    resp = client.post(url, json=payload, headers=headers, timeout=25.0)
    if resp.status_code in (401, 403):
        raise AIJudgeError("Gemini API-Key ungültig oder nicht berechtigt (401/403).")
    if resp.status_code == 429:
        raise AIJudgeError("Gemini Rate-Limit erreicht (429). Bitte kurz warten.")
    if resp.status_code >= 400:
        raise AIJudgeError(f"Gemini API Fehler ({resp.status_code}): {resp.text[:220]}")

    body = resp.json()
    try:
        return body["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AIJudgeError(f"Unerwartete Gemini-Antwortstruktur: {exc}") from exc


def _call_openai_compatible(
    config: AppConfig,
    user_prompt: str,
    client: httpx.Client,
    system_prompt: str = _SYSTEM_PROMPT,
    jpeg_bytes: bytes | None = None,
) -> str:
    base = (config.base_url or "https://api.openai.com/v1").strip().rstrip("/")
    url = f"{base}/chat/completions"
    model = (config.model or "gpt-4o-mini").strip()
    if jpeg_bytes:
        b64 = base64.b64encode(jpeg_bytes).decode("ascii")
        user_content: object = [
            {"type": "text", "text": user_prompt},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
        ]
    else:
        user_content = user_prompt
    payload = {
        "model": model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
    }
    headers = {
        "Authorization": f"Bearer {config.api_key.strip()}",
        "Content-Type": "application/json",
    }
    resp = client.post(url, json=payload, headers=headers, timeout=25.0)
    if resp.status_code in (401, 403):
        raise AIJudgeError("API-Key ungültig oder nicht berechtigt (401/403).")
    if resp.status_code == 429:
        raise AIJudgeError("KI Rate-Limit erreicht (429). Bitte kurz warten.")
    if resp.status_code >= 400:
        raise AIJudgeError(f"KI-API Fehler ({resp.status_code}): {resp.text[:220]}")

    body = resp.json()
    try:
        return body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AIJudgeError(f"Unerwartete OpenAI-Antwortstruktur: {exc}") from exc


def evaluate_window(
    config: AppConfig,
    goal: str,
    snapshot: WindowSnapshot,
    client: Optional[httpx.Client] = None,
) -> JudgeResult:
    """Evaluate whether the snapshot matches the user's focus goal using the configured AI."""
    if not config.api_key or not config.api_key.strip():
        raise AIJudgeError("Kein KI API-Key hinterlegt. Bitte unter Einstellungen eintragen.")
    if not goal or not goal.strip():
        raise AIJudgeError("Kein Fokus-Ziel angegeben.")

    user_prompt = _build_user_prompt(goal, snapshot)
    owns_client = client is None
    active_client = client or httpx.Client()
    try:
        if config.provider == "openai_compatible":
            raw = _call_openai_compatible(config, user_prompt, active_client)
        else:
            raw = _call_gemini(config, user_prompt, active_client)
    except httpx.HTTPError as exc:
        raise AIJudgeError(f"Netzwerkfehler bei KI-Anfrage: {exc}") from exc
    finally:
        if owns_client:
            active_client.close()

    return parse_judge_json(raw, goal, snapshot)


def evaluate_screenshot_proof(
    config: AppConfig,
    goal: str,
    snapshot: WindowSnapshot,
    jpeg_bytes: bytes,
    client: Optional[httpx.Client] = None,
) -> JudgeResult:
    """Evaluate a user-submitted screenshot proof against the focus goal."""
    if not config.api_key or not config.api_key.strip():
        raise AIJudgeError("Kein KI API-Key hinterlegt. Bitte unter Einstellungen eintragen.")
    if not goal or not goal.strip():
        raise AIJudgeError("Kein Fokus-Ziel angegeben.")
    if not jpeg_bytes:
        raise AIJudgeError("Screenshot konnte nicht erstellt werden.")

    user_prompt = _build_user_prompt(goal, snapshot)
    owns_client = client is None
    active_client = client or httpx.Client()
    try:
        if config.provider == "openai_compatible":
            raw = _call_openai_compatible(
                config,
                user_prompt,
                active_client,
                system_prompt=_PROOF_SYSTEM_PROMPT,
                jpeg_bytes=jpeg_bytes,
            )
        else:
            raw = _call_gemini(
                config,
                user_prompt,
                active_client,
                system_prompt=_PROOF_SYSTEM_PROMPT,
                jpeg_bytes=jpeg_bytes,
            )
    except httpx.HTTPError as exc:
        raise AIJudgeError(f"Netzwerkfehler bei Beweis-Prüfung: {exc}") from exc
    finally:
        if owns_client:
            active_client.close()

    return parse_judge_json(raw, goal, snapshot)


def test_connection(config: AppConfig) -> tuple[bool, str]:
    """Run a small test evaluation to validate the configured API key and model."""
    sample = WindowSnapshot(
        hwnd=1,
        pid=1,
        process_name="chrome.exe",
        window_title="Lineare Algebra Grundlagen - Skript",
        url="https://example.edu/mathe-skript",
        is_browser=True,
        tab_count=2,
        fingerprint="chrome.exe|url:example.edu/mathe-skript",
    )
    try:
        result = evaluate_window(config, "Mathe lernen", sample)
    except AIJudgeError as exc:
        return False, str(exc)
    return True, f"Verbindung OK ({result.short_label}: {'Passt' if result.on_task else 'Ablenkung'})."
