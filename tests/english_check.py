"""Detects German in the codebase (identifiers, comments, string literals, file names).

Policy: docs/conventions.md. The heuristic is intentionally simple: a word counts as German when it
contains an umlaut or ss-ligature, or is in GERMAN_WORDS (words that are not English homographs).
Lines carrying the marker ``german-ok`` are skipped (deliberate German test data / language data).

Run ``python tests/english_check.py`` for the per-module inventory (the test requires it to be
empty).
"""
# ruff: noqa: SIM905

from __future__ import annotations

import ast
import io
import re
import tokenize
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCAN_DIRS = ("custom_components", "tests", "tools", "scripts")
SUFFIXES = {".py", ".js", ".mjs"}
SKIP_PARTS = {"vendor", "__pycache__", "node_modules", "translations", "fixtures"}
SKIP_FILES = {"english_check.py"}  # holds the word list itself
MARKER = "german-ok"

_UMLAUT = re.compile("[äöüÄÖÜß]")
_WORD = re.compile(r"[A-Za-zÄÖÜäöüß]+")
_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")

GERMAN_WORDS = frozenset(
    """
    aber abend abends abgabe  absender abspielen aenderung aenderungen aendern aktion aktiv
    alle alles andere anderer anfrage angelegt anlegen anruf anrufe anzeige anzeigen antwort
    antworten arbeit auch aufgabe aufgaben aufruf aufrufe aufrufer auf aus bei beispiel beitrag
    beleg beschreibung bestaetigen bestaetigt bestaetigung betreff bild bitte bleibt dann daten
    dauer dein deine deinen denn der des dessen diese diesem diesen dieser dieses doch
    dubletten dublette doppelt durch eigene eigenen eine einem einen einer eines eintrag eintraege
    eintragen eingetragen ende entfernen entscheidung erinnerung erinnerungen erledigt ergebnis
    erst erste ersten erwaehnt etwas fakten fehler fehlt feld felder fertig fragen frage frei
    freitag fuer gefunden gelesen geloescht genau gerade gesperrt gespeichert gestern gleich
    grund haben hast heute hier hinweis hinweise hoch holen immer inhalt jede jeden jetzt
    kalender kann kaputt kein keine keinen konto konten kurz laeuft lauf lesen letzte letzter
    liste loeschen machen mehr merken mit mittwoch modell montag morgen musik nachricht nachts
    naechster naechste nein neu neue neuen neues nicht nichts noch notiz nur oder oeffnung
    ohne ordner passt pruefen pruefer pruefung quelle raum regel regeln roh rueckgaengig
    sagen samstag satz schon schreiben sehr sekunden selbst serie sicherheit sind soll sollen
    sonntag sonst spaeter stunde stunden suche suchen termin termine titel ueber uhr uhrzeit
    und unter verarbeitet verlauf verworfen viele vom von vor vorfilter vorher vorschlag
    waehlen wann warten weg weil weiter wenn werden wie wieder wird wochenende wort woerter
    zahlen zeile zeit zeiten ziel zum zur zurueck zusammen zwei zwischen
    absatz abschnitt aktualisieren anmeldung ansicht antworte auswahl bearbeiten beenden
    benutzer berechnen bereits besser bestehende dienstag donnerstag einstellungen entfernt
    erfolgreich fenster gesamt gruppe helligkeit jahr jahre kein koennen lautstaerke leer
    lieber monat muss muessen naechsten nutzer oben ordnung rueckmeldung schluessel schritt
    sondern sprache starten tage tagen unten verbindung versuch verwenden vorhanden
    wecker wetter woche wochen worte zeigen zuerst zustand zuvor
    """.split()
)


def is_german(word: str) -> bool:
    return bool(_UMLAUT.search(word)) or word.lower() in GERMAN_WORDS


def german_words(text: str) -> list[str]:
    return [w for w in _WORD.findall(text) if is_german(w)]


def ident_german(name: str) -> bool:
    if is_german(name):
        return True
    return any(is_german(p) for part in name.split("_") for p in _CAMEL.split(part) if p)


def _py_scan(text: str) -> dict[str, set | int]:
    lines = text.splitlines()
    skip = {i + 1 for i, line in enumerate(lines) if MARKER in line}
    idents: set[str] = set()
    comments = strings = 0
    try:
        docs = {
            n.body[0].lineno
            for n in ast.walk(ast.parse(text))
            if isinstance(n, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
            and n.body
            and isinstance(n.body[0], ast.Expr)
            and isinstance(getattr(n.body[0], "value", None), ast.Constant)
            and isinstance(n.body[0].value.value, str)
        }
    except SyntaxError:
        docs = set()
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.start[0] in skip:
            continue
        if tok.type == tokenize.COMMENT:
            if german_words(tok.string):
                comments += 1
        elif tok.type == tokenize.NAME:
            if ident_german(tok.string):
                idents.add(tok.string)
        elif tok.type in (tokenize.STRING, tokenize.FSTRING_MIDDLE) and german_words(tok.string):
            if tok.start[0] in docs:
                comments += 1
            else:
                strings += 1
    return {"idents": idents, "comments": comments, "strings": strings}


_JS_TOKEN = re.compile(
    r"""(?P<lc>//[^\n]*)|(?P<bc>/\*.*?\*/)|(?P<str>'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`)"""
    r"""|(?P<re>(?<![\w)\]])/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*)|(?P<id>[A-Za-z_$][\w$]*)""",
    re.S,
)


def _js_scan(text: str) -> dict[str, set | int]:
    idents: set[str] = set()
    comments = strings = 0
    for m in _JS_TOKEN.finditer(text):
        line_start = text.rfind("\n", 0, m.start()) + 1
        line_end = text.find("\n", m.end())
        if MARKER in text[line_start : line_end if line_end >= 0 else len(text)]:
            continue
        kind = m.lastgroup
        if kind in ("lc", "bc"):
            comments += bool(german_words(m.group()))
        elif kind == "str":
            strings += bool(german_words(m.group()))
        elif kind == "id" and ident_german(m.group()):
            idents.add(m.group())
    return {"idents": idents, "comments": comments, "strings": strings}


def files() -> list[Path]:
    out = []
    for d in SCAN_DIRS:
        for p in sorted((ROOT / d).rglob("*")):
            wanted = p.suffix in SUFFIXES and not SKIP_PARTS & set(p.parts)
            if p.is_file() and wanted and p.name not in SKIP_FILES:
                out.append(p)
    return out


def scan() -> dict[str, dict]:
    """Per file: German identifiers (distinct), comment/docstring lines, string literals, name."""
    result: dict[str, dict] = {}
    for p in files():
        text = p.read_text(encoding="utf-8")
        r = _py_scan(text) if p.suffix == ".py" else _js_scan(text)
        name_hit = ident_german(p.stem.replace("-", "_").replace(".", "_"))
        if r["idents"] or r["comments"] or r["strings"] or name_hit:
            result[str(p.relative_to(ROOT))] = {
                "idents": sorted(r["idents"]),
                "comments": r["comments"],
                "strings": r["strings"],
                "filename": name_hit,
            }
    for d in SCAN_DIRS:  # file names of every other file type (fixtures, data)
        for p in sorted((ROOT / d).rglob("*")):
            rel = str(p.relative_to(ROOT))
            other = p.is_file() and rel not in result and p.suffix not in SUFFIXES
            skip = {"vendor", "__pycache__"} & set(p.parts)
            if other and not skip and ident_german(p.stem.replace("-", "_")):
                result[rel] = {"idents": [], "comments": 0, "strings": 0, "filename": True}
    return result


def report() -> None:
    found = scan()
    by_module: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0, 0])
    for path, r in found.items():
        parts = Path(path).parts
        if parts[0] == "custom_components":
            key = "/".join(parts[2:4] if len(parts) > 4 else parts[2:3])
        else:
            key = parts[0]
        row = by_module[key]
        row[0] += len(r["idents"])
        row[1] += r["comments"]
        row[2] += r["strings"]
        row[3] += r["filename"]
        row[4] += 1
    print(f"{'module':40} idents comments strings filenames files")
    for key, row in sorted(by_module.items()):
        print(f"{key:40} {row[0]:6} {row[1]:8} {row[2]:7} {row[3]:9} {row[4]:5}")
    print("TOTAL", [sum(r[i] for r in by_module.values()) for i in range(5)])


if __name__ == "__main__":
    report()
