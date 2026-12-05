"""Eine Eingabedatei lesen: Excel (xlsx, xlsm) oder Text (csv, txt), ohne zu deuten (docs/02 §3).

Gesucht werden das Blatt, die Kopfzeile (Kopfzeilen mit Projektangaben darueber werden uebersprungen) und die Einheit
jeder Spalte: im Kopf ('Vorschubkraft [kN]', '(bar)', 'in bar') oder in einer eigenen Einheitenzeile unter dem Kopf.
Gedeutet wird erst in der Zuordnung (zuordnung.py) und beim Normalisieren (normalisieren.py).
"""
from __future__ import annotations

import csv
from collections import Counter
import hashlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from .werte import ist_leer, zahl_lesen, zeit_lesen
from .woerterbuch import Woerterbuch

ENDUNGEN_EXCEL = {".xlsx", ".xlsm"}
ENDUNGEN_TEXT = {".csv", ".txt"}
SUCHZEILEN = 40          # so weit wird nach der Kopfzeile gesucht
BEISPIELE = 5


class EinlesenFehler(ValueError):
    """Die Datei laesst sich nicht als Tabelle lesen."""


@dataclass
class Spalte:
    index: int
    kopf: str                    # Kopf wie in der Datei
    name: str                    # Kopf ohne Einheit
    einheit: str | None          # Einheit aus dem Kopf oder der Einheitenzeile, wie geschrieben
    beispiele: list[str] = field(default_factory=list)


@dataclass
class Rohtabelle:
    datei: str
    sha256: str
    blaetter: list[str]
    blatt: str | None
    kopfzeile: int               # Zeile des Kopfs in der Datei (ab 1)
    einheitenzeile: int | None
    erste_datenzeile: int
    spalten: list[Spalte]
    zeilen: list[list[object]]   # Werte der Datenzeilen, je Spalte; Excel: Zahl/Zeit wie gespeichert, Text: str

    def werte(self, index: int) -> list[object]:
        return [z[index] if index < len(z) else None for z in self.zeilen]


def sha256_bytes(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()


_KLAMMER = re.compile(r"^(.*?)\s*[\[(]\s*([^\[\]()]{1,15}?)\s*[\])]\s*$")
_IN = re.compile(r"^(.*\S)\s+in\s+(\S{1,12})$", re.I)


def kopf_teilen(kopf: str, w: Woerterbuch) -> tuple[str, str | None]:
    """'Vorschubkraft [kN]' -> ('Vorschubkraft', 'kN'); 'Druck in bar' -> ('Druck', 'bar') nur mit bekannter Einheit."""
    k = " ".join(str(kopf).split())
    m = _KLAMMER.match(k)
    if m and m.group(1):
        return m.group(1).strip(), m.group(2).strip()
    m = _IN.match(k)
    if m and w.einheit_erkennen(m.group(2)) is not None:
        return m.group(1).strip(), m.group(2)
    return k, None


def _ist_text(v: object) -> bool:
    if ist_leer(v) or not isinstance(v, str):
        return False
    return zahl_lesen(v)[0] is None and zeit_lesen(v)[0] is None


def kopfzeile_finden(zeilen: list[list[object]]) -> int:
    """Index der Kopfzeile: die erste Zeile, die fast so breit ist wie die Tabelle und fast nur Text traegt."""
    oben = zeilen[:SUCHZEILEN]
    breite = max((sum(not ist_leer(v) for v in z) for z in oben), default=0)
    if breite == 0:
        raise EinlesenFehler("keine Werte in den ersten Zeilen")
    for i, z in enumerate(oben):
        gefuellt = [v for v in z if not ist_leer(v)]
        if len(gefuellt) >= max(2, 0.6 * breite) and sum(map(_ist_text, gefuellt)) >= 0.7 * len(gefuellt):
            return i
    raise EinlesenFehler("keine Kopfzeile gefunden (eine Zeile mit den Namen der Spalten)")


def _ist_einheitenzeile(z: list[object], w: Woerterbuch) -> bool:
    gefuellt = [v for v in z if not ist_leer(v)]
    if not gefuellt or any(not isinstance(v, str) for v in gefuellt):
        return False
    einheiten = [v for v in gefuellt if w.einheit_erkennen(str(v).strip("[]() ")) is not None]
    return len(einheiten) >= max(1, 0.5 * len(gefuellt))


def tabelle_bauen(zeilen: list[list[object]], w: Woerterbuch, *, datei: str, sha256: str, blaetter: list[str],
                  blatt: str | None, kopfzeile: int | None = None) -> Rohtabelle:
    """Kopf, Einheiten und Datenzeilen aus den rohen Zeilen eines Blatts; kopfzeile (ab 1) ueberschreibt die Suche."""
    if not zeilen:
        raise EinlesenFehler("leere Tabelle")
    k = kopfzeile - 1 if kopfzeile else kopfzeile_finden(zeilen)
    if not 0 <= k < len(zeilen):
        raise EinlesenFehler(f"Kopfzeile {kopfzeile} liegt nicht in der Tabelle")
    kopf = zeilen[k]
    einheiten = zeilen[k + 1] if k + 1 < len(zeilen) and _ist_einheitenzeile(zeilen[k + 1], w) else None
    start = k + (2 if einheiten else 1)
    daten = zeilen[start:]
    breite = max([len(kopf)] + [len(z) for z in daten[:200]])
    spalten = []
    for i in range(breite):
        roh = kopf[i] if i < len(kopf) else None
        if ist_leer(roh):
            if all(ist_leer(z[i] if i < len(z) else None) for z in daten):
                continue  # leere Spalte ohne Kopf: nichts zu lesen
            roh = f"Spalte {i + 1}"
        name, einheit = kopf_teilen(str(roh), w)
        if einheit is None and einheiten is not None and i < len(einheiten) and not ist_leer(einheiten[i]):
            einheit = str(einheiten[i]).strip().strip("[]()").strip()
        beispiele = []
        for z in daten:
            v = z[i] if i < len(z) else None
            if not ist_leer(v):
                beispiele.append(_als_text(v))
                if len(beispiele) == BEISPIELE:
                    break
        spalten.append(Spalte(i, str(roh).strip(), name, einheit, beispiele))
    while daten and all(ist_leer(v) for v in daten[-1]):
        daten.pop()
    return Rohtabelle(datei, sha256, blaetter, blatt, k + 1, k + 2 if einheiten else None, start + 1, spalten,
                      [list(z) for z in daten])


def _als_text(v: object) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if hasattr(v, "isoformat"):
        return v.isoformat(sep=" ") if hasattr(v, "hour") and hasattr(v, "year") else v.isoformat()
    return str(v)


def _excel(daten: bytes) -> dict[str, list[list[object]]]:
    from openpyxl import load_workbook
    try:
        mappe = load_workbook(io.BytesIO(daten), read_only=True, data_only=True)
    except Exception as e:  # openpyxl wirft je nach Schaden verschiedene Fehler
        raise EinlesenFehler(f"Excel-Datei nicht lesbar: {e}") from e
    try:
        return {ws.title: [list(z) for z in ws.iter_rows(values_only=True)] for ws in mappe.worksheets}
    finally:
        mappe.close()


def _kodierung_versuchen(daten: bytes, kodierung: str) -> str | None:
    try:
        return daten.decode(kodierung)
    except UnicodeDecodeError:
        return None


def _dekodieren(daten: bytes) -> str:
    """UTF-8 (mit BOM), sonst Windows-1252 (deutsche Exporte), zuletzt Latin-1 (liest jedes Byte)."""
    for kodierung in ("utf-8-sig", "cp1252"):
        text = _kodierung_versuchen(daten, kodierung)
        if text is not None:
            return text
    return daten.decode("latin-1")


TRENNER = (";", "\t", ",", "|")          # bei Gleichstand in dieser Reihenfolge (deutsches Excel: ;)


def trenner_waehlen(text: str) -> str:
    """Das Trennzeichen, mit dem die ersten Zeilen gleich viele Felder haben (mindestens zwei).

    Zaehlen allein reicht nicht: in '40,00;12,5' stehen mehr Kommas (Dezimalkomma) als Semikolons.
    """
    zeilen = [z for z in text.splitlines()[:SUCHZEILEN] if z.strip()]
    if not zeilen:
        raise EinlesenFehler("leere Datei")
    beste = None
    for rang, t in enumerate(TRENNER):
        felder = [len(r) for r in csv.reader(io.StringIO("\n".join(zeilen)), delimiter=t)]
        haeufig, anzahl = Counter(felder).most_common(1)[0]
        if haeufig < 2:
            continue
        guete = (anzahl / len(felder), haeufig, -rang)
        if beste is None or guete > beste[0]:
            beste = (guete, t)
    if beste is None:
        raise EinlesenFehler("kein Trennzeichen gefunden (; , Tab |)")
    return beste[1]


def _text(daten: bytes) -> list[list[object]]:
    text = _dekodieren(daten)
    return [list(z) for z in csv.reader(io.StringIO(text), delimiter=trenner_waehlen(text))]


def _kopf_oder_none(zeilen: list[list[object]]) -> int | None:
    try:
        return kopfzeile_finden(zeilen)
    except EinlesenFehler:
        return None


def blatt_waehlen(blaetter: dict[str, list[list[object]]]) -> str:
    """Das Blatt mit einer Kopfzeile und den meisten Zeilen darunter (ein Deckblatt 'Info' wird uebergangen)."""
    beste, zeilen = None, -1
    for name, z in blaetter.items():
        if not any(not ist_leer(v) for r in z[:SUCHZEILEN] for v in r):
            continue
        k = _kopf_oder_none(z)
        if k is not None and len(z) - k > zeilen:
            beste, zeilen = name, len(z) - k
    if beste is None:
        raise EinlesenFehler("kein Blatt mit einer Kopfzeile (eine Zeile mit den Namen der Spalten)")
    return beste


def lesen(daten: bytes, name: str, w: Woerterbuch, *, blatt: str | None = None,
          kopfzeile: int | None = None) -> Rohtabelle:
    """Liest eine Datei (Inhalt + Name fuer die Endung). Bei Excel das genannte Blatt, sonst das erste mit Werten."""
    endung = Path(name).suffix.lower()
    sha = sha256_bytes(daten)
    if endung in ENDUNGEN_EXCEL:
        blaetter = _excel(daten)
        namen = list(blaetter)
        if blatt is not None:
            if blatt not in blaetter:
                raise EinlesenFehler(f"Blatt {blatt!r} gibt es nicht ({', '.join(namen)})")
            wahl = blatt
        else:
            wahl = blatt_waehlen(blaetter)
        return tabelle_bauen(blaetter[wahl], w, datei=name, sha256=sha, blaetter=namen, blatt=wahl,
                             kopfzeile=kopfzeile)
    if endung in ENDUNGEN_TEXT:
        return tabelle_bauen(_text(daten), w, datei=name, sha256=sha, blaetter=[], blatt=None, kopfzeile=kopfzeile)
    if endung == ".xls":
        raise EinlesenFehler("altes Excel-Format .xls: bitte als .xlsx oder .csv speichern")
    raise EinlesenFehler(f"Format {endung or '(ohne Endung)'} wird nicht gelesen (xlsx, xlsm, csv, txt)")


def datei_lesen(pfad: Path | str, w: Woerterbuch, **kw) -> Rohtabelle:
    p = Path(pfad)
    return lesen(p.read_bytes(), p.name, w, **kw)
