"""Grosse Exporte im Stapel einlesen (GT33): CSV oder ZIP mit CSV → Parquet in Teilen, ohne die Seite.

Datenlogger liefern Wochen oder Monate mit Millionen Zeilen. Die Datei wird in Bloecken gelesen und jeder Block mit
derselben Normalisierung wie auf der Seite uebernommen (Einheiten, Kategorien, Bereiche, Markierungen; GT9); so bleibt
der Speicher begrenzt und das Ergebnis gleich. Mehrere Dateien eines Exports (z. B. ein ZIP) werden in der Reihenfolge
ihrer Namen gelesen und muessen denselben Kopf haben. Die Zuordnung kommt aus einem gespeicherten Zuordnungsprofil
(`zuordnung/<thema>/<signatur>.json`) oder aus dem Vorschlag.

Grenze: doppelte und ruecklaeufige Schluessel werden je Block markiert; an der Grenze zweier Bloecke bleibt ein Paar
unmarkiert. Der Abschnitt `zeit` des Berichts rechnet ueber alle Bloecke.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from collections import Counter
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import normalisieren as nz, zeit
from .einlesen import ENDUNGEN_TEXT, EinlesenFehler, Rohtabelle, lesen, trenner_waehlen
from .woerterbuch import Woerterbuch
from .zuordnung import Zuordnung, vorschlagen

BERICHT = "groundtunnel-stapel/0.1"
BLOCK = 200_000
KOPF_BYTES = 256 * 1024


class _Hash(io.RawIOBase):
    """Liest aus einem Strom und rechnet dabei sha256 und die Zahl der Bytes."""

    def __init__(self, roh):
        self.roh, self.sha, self.bytes = roh, hashlib.sha256(), 0

    def readable(self) -> bool:
        return True

    def readinto(self, puffer) -> int:
        daten = self.roh.read(len(puffer))
        n = len(daten)
        puffer[:n] = daten
        self.sha.update(daten)
        self.bytes += n
        return n


def quellen(pfade: list[Path | str]) -> Iterator[tuple[str, callable]]:
    """(Name, oeffnen) je Textdatei; ein ZIP gibt seine CSV/TXT in der Reihenfolge der Namen."""
    for p in map(Path, pfade):
        if p.suffix.lower() == ".zip":
            with zipfile.ZipFile(p) as z:
                namen = sorted(n for n in z.namelist() if Path(n).suffix.lower() in ENDUNGEN_TEXT
                               and not Path(n).name.startswith("."))
            for n in namen:
                yield f"{p.name}/{n}", (lambda p=p, n=n: _zip_oeffnen(p, n))
        elif p.suffix.lower() in ENDUNGEN_TEXT:
            yield p.name, (lambda p=p: open(p, "rb"))
        else:
            raise EinlesenFehler(f"{p.name}: im Stapel nur CSV/TXT oder ein ZIP davon")


def _zip_oeffnen(p: Path, name: str):
    z = zipfile.ZipFile(p)
    f = z.open(name)
    schliessen = f.close

    def zu():
        schliessen()
        z.close()
    f.close = zu
    return f


def _kodierung(kopf: bytes) -> str:
    try:
        kopf.decode("utf-8-sig")
        return "utf-8-sig"
    except UnicodeDecodeError as e:
        if e.start > len(kopf) - 4:                   # ein Zeichen am Ende abgeschnitten
            return "utf-8-sig"
        return "cp1252"


def bloecke(name: str, oeffnen, w: Woerterbuch, *, block: int = BLOCK) -> Iterator[tuple[Rohtabelle, _Hash]]:
    """Rohtabellen von hoechstens `block` Datenzeilen; Kopf, Einheitenzeile und Trennzeichen aus dem Anfang."""
    with oeffnen() as f:
        kopf = f.read(KOPF_BYTES)
    kodierung = _kodierung(kopf)
    text = kopf.decode(kodierung, errors="replace")
    text = text[: text.rfind("\n") + 1] if "\n" in text else text
    probe = lesen(text.encode("utf-8"), Path(name).name, w)
    trenner = trenner_waehlen(text)
    with oeffnen() as f:
        h = _Hash(f)
        strom = io.TextIOWrapper(io.BufferedReader(h, 1 << 20), encoding=kodierung, errors="replace", newline="")
        leser = csv.reader(strom, delimiter=trenner)
        for _ in range(probe.erste_datenzeile - 1):
            next(leser, None)
        erste = probe.erste_datenzeile
        teil: list[list[object]] = []
        for zeile in leser:
            teil.append(zeile)
            if len(teil) >= block:
                yield _tabelle(probe, name, teil, erste), h
                erste += len(teil)
                teil = []
        if teil:
            yield _tabelle(probe, name, teil, erste), h
        strom.detach()
    yield None, h                                  # zuletzt: sha256 der ganzen Datei


def _tabelle(probe: Rohtabelle, name: str, zeilen: list[list[object]], erste: int) -> Rohtabelle:
    return Rohtabelle(datei=name, sha256="", blaetter=[], blatt=None, kopfzeile=probe.kopfzeile,
                      einheitenzeile=probe.einheitenzeile, erste_datenzeile=erste, spalten=probe.spalten,
                      zeilen=zeilen)


def zuordnung_aus_profil(profil: Path | str | None, tabelle: Rohtabelle, thema: str,
                         w: Woerterbuch) -> list[Zuordnung]:
    if profil is None:
        return [Zuordnung(v.spalte, v.groesse, v.einheit, v.instanz) for v in vorschlagen(tabelle, thema, w)
                if v.groesse]
    d = json.loads(Path(profil).read_text(encoding="utf-8"))
    if d.get("thema") != thema:
        raise ValueError(f"Profil fuer {d.get('thema')}, nicht fuer {thema}")
    koepfe = [s.kopf for s in tabelle.spalten]
    if d.get("koepfe") and d["koepfe"] != koepfe:
        raise ValueError("Profil passt nicht zum Kopf der Datei")
    return [Zuordnung(z["spalte"], z["groesse"], z.get("einheit"), z.get("instanz"), tuple(z.get("fehlwerte") or ()))
            for z in d["zuordnung"]]


def einlesen(pfade: list[Path | str], thema: str, ziel: Path | str, w: Woerterbuch, *,
             profil: Path | str | None = None, block: int = BLOCK, luecke_s: float = zeit.LUECKE_S,
             erstellt: datetime | None = None) -> dict:
    """Liest alle Quellen in Bloecken, schreibt `teil-00001.parquet` … und `bericht.json` in den Zielordner."""
    o = Path(ziel)
    o.mkdir(parents=True, exist_ok=True)
    if any(o.glob("teil-*.parquet")):
        raise ValueError(f"{o} enthaelt schon Teile: einen leeren Zielordner angeben")
    zs: list[Zuordnung] | None = None
    koepfe: list[str] | None = None
    nr = 0
    quell_bericht: list[dict] = []
    markierungen: dict[str, Counter] = {}
    hinweise: Counter = Counter()
    gelesen = uebernommen = leer = markiert = 0
    zeiten: list[pd.Series] = []
    for name, oeffnen in quellen(pfade):
        zeilen_datei = 0
        for tab, h in bloecke(name, oeffnen, w, block=block):
            if tab is None:
                quell_bericht.append({"datei": name, "sha256": h.sha.hexdigest(), "bytes": h.bytes,
                                      "zeilen": zeilen_datei})
                continue
            k = [s.kopf for s in tab.spalten]
            if zs is None:
                zs, koepfe = zuordnung_aus_profil(profil, tab, thema, w), k
            elif k != koepfe:
                raise ValueError(f"{name}: anderer Kopf als die erste Datei")
            e = nz.anwenden(tab, thema, zs, w, erstellt=erstellt)
            nr += 1
            e.daten.assign(_quelle=name).to_parquet(o / f"teil-{nr:05d}.parquet", index=False)
            b = e.bericht
            gelesen += b["zeilen"]["gelesen"]
            uebernommen += b["zeilen"]["uebernommen"]
            leer += b["zeilen"]["leer"]
            markiert += b["zeilen"]["markiert"]
            zeilen_datei += b["zeilen"]["gelesen"]
            for art, ziele in b["markierungen"].items():
                markierungen.setdefault(art, Counter()).update(ziele)
            hinweise.update(b["hinweise"])
            if "zeit" in e.daten:
                zeiten.append(e.daten["zeit"])
    if zs is None:
        raise EinlesenFehler("keine Datenzeilen in den Quellen")
    bericht = {
        "bericht": BERICHT, "thema": thema, "woerterbuch": w.kennung,
        "erstellt": (erstellt or datetime.now(timezone.utc)).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "quellen": quell_bericht, "teile": nr, "block": block, "profil": str(profil) if profil else None,
        "zuordnung": [{"spalte": z.spalte + 1, "kopf": koepfe[z.spalte], "groesse": z.groesse, "ziel": z.ziel,
                       "einheit_datei": z.einheit} for z in zs],
        "zeilen": {"gelesen": gelesen, "uebernommen": uebernommen, "leer": leer, "markiert": markiert},
        "markierungen": {a: dict(c) for a, c in markierungen.items()},
        "hinweise": dict(hinweise),
        "grenze": "doppelt/ruecklaeufig je Block markiert; an Blockgrenzen nicht",
    }
    if zeiten and w.thema(thema).zeitbasis == "datensatz":
        bericht["zeit"] = zeit.qualitaet(pd.concat(zeiten, ignore_index=True), luecke_s=luecke_s)
    (o / "bericht.json").write_text(json.dumps(bericht, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return bericht


def lesen_teile(ordner: Path | str, spalten: list[str] | None = None) -> pd.DataFrame:
    """Alle Teile eines Stapels als ein DataFrame (fuer kleine Exporte und Tests)."""
    return pd.concat([pd.read_parquet(p, columns=spalten) for p in sorted(Path(ordner).glob("teil-*.parquet"))],
                     ignore_index=True)
