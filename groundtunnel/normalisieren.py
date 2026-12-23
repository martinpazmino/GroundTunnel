"""Uebernahme: eine bestaetigte Zuordnung auf alle Zeilen anwenden (docs/02 §6).

Jede Groesse in der Einheit des Woerterbuchs (Faktor nur aus dem Woerterbuch, GT6), jeder Wert mit seiner Zeile in der
Datei, jeder Zweifel als Markierung in der Spalte `_pruefung` (GT9): ausserhalb des Bereichs (Wert bleibt), nicht
lesbar oder unbekannte Kategorie (Wert leer, der Text der Datei steht in der Markierung), ohne Schluessel, Ring doppelt
oder ruecklaeufig. Nichts wird geloescht; nur ganz leere Zeilen werden gezaehlt und uebersprungen.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from . import zeit, zuordnung as zo
from .einlesen import Rohtabelle
from .werte import (datum_lesen, ganzzahl_lesen, ist_kilometrierung, ist_leer, punkt_als_tausender, kategorie_lesen, station_lesen, text_lesen, uhrzeit_lesen,
                    zahl_lesen, zeit_lesen)
from .woerterbuch import Groesse, Woerterbuch

BERICHT = "groundtunnel-eingabe/0.1"
# Reihenfolge je Thema (eine Regel fuer die Art der Daten, nicht fuer eine Datei): Groesse, eindeutig?
# Schluessel je Thema: (Groesse, eindeutig, vorwaerts). Eine Bohrung ist eindeutig, hat aber keine Reihenfolge.
REIHENFOLGE = {"trasse": ("station", True, True), "laengsschnitt": ("station", True, True),
               "tbm_sensoren": ("zeit", False, True), "ringbau": ("ring", True, True),
               "bohrungen": ("bohrung_id", True, False)}


@dataclass
class Ergebnis:
    thema: str
    daten: pd.DataFrame
    bericht: dict


def _roh(v: object) -> str:
    t = " ".join(str(v).split())
    return t if len(t) <= 40 else t[:39] + "…"


def ist_fehlwert(v: object, fehlwerte: tuple[str, ...]) -> bool:
    """Ist der Rohwert einer der Fehlwerte des Exports? Gleich als Text oder als Zahl (−1 = -1,0 = -1.00)."""
    if not fehlwerte or ist_leer(v):
        return False
    t = str(v).strip()
    if t in fehlwerte:
        return True
    zahl, _ = zahl_lesen(v)
    if zahl is None:
        return False
    for f in fehlwerte:
        fz, _ = zahl_lesen(f)
        if fz is not None and fz == zahl:
            return True
    return False


def _wert(g: Groesse, z: zo.Zuordnung, v: object, tag, w: Woerterbuch) -> tuple[object, str | None]:
    """(Wert in der Einheit des Woerterbuchs, Markierung). Ein Fehlwert des Exports wird leer, der Rohwert steht in der
    Markierung (GT37): sonst zoege −1 jeden Median."""
    if ist_fehlwert(v, z.fehlwerte):
        return None, f"fehlwert:{z.ziel}={_roh(v)}"
    if g.typ == "zahl":
        zahl, b = (station_lesen if g.id in zo.STATIONEN else zahl_lesen)(v)
        if zahl is None:
            return None, b and f"{b}:{z.ziel}={_roh(v)}"
        if not (g.id in zo.STATIONEN and ist_kilometrierung(v)):
            zahl *= w.faktor(g, z.einheit or g.einheit)
        if g.bereich and not g.bereich[0] <= zahl <= g.bereich[1]:
            return zahl, f"ausserhalb:{z.ziel}"
        return zahl, None
    if g.typ == "ganzzahl":
        n, b = ganzzahl_lesen(v)
        if n is None:
            return None, b and f"{b}:{z.ziel}={_roh(v)}"
        if g.bereich and not g.bereich[0] <= n <= g.bereich[1]:
            return n, f"ausserhalb:{z.ziel}"
        return n, None
    if g.typ == "zeit":
        d, b = zeit_lesen(v, tag)
        if b == "zeitzone":
            return d, f"zeitzone:{z.ziel}"
        return d, b and f"{b}:{z.ziel}={_roh(v)}"
    if g.typ == "datum":
        d, b = datum_lesen(v)
        return d, b and f"{b}:{z.ziel}={_roh(v)}"
    if g.typ == "kategorie":
        k, b = kategorie_lesen(v, g)
        return k, b and f"{b}:{z.ziel}={_roh(v)}"
    return text_lesen(v)


def anwenden(tabelle: Rohtabelle, thema: str, zuordnungen: list[zo.Zuordnung], w: Woerterbuch, *,
             erstellt: datetime | None = None) -> Ergebnis:
    befunde = zo.pruefen(tabelle, thema, zuordnungen, w)
    if befunde:
        raise zo.ZuordnungFehler(befunde)
    t = w.thema(thema)
    rang = {g.id: n for n, g in enumerate(w.groessen(thema))}
    zuordnungen = sorted(zuordnungen, key=lambda z: (rang[z.groesse], z.spalte))
    datum_z = next((z for z in zuordnungen if z.groesse == "datum"), None)
    zeilen: list[dict] = []
    hinweise: Counter = Counter()
    leer = 0
    for n, zeile in enumerate(tabelle.zeilen):
        roh = {z.ziel: (zeile[z.spalte] if z.spalte < len(zeile) else None) for z in zuordnungen}
        if all(ist_leer(v) for v in roh.values()):
            leer += 1
            continue
        marken: list[str] = []
        tag = None
        if datum_z is not None:
            tag, _ = datum_lesen(roh[datum_z.ziel])
        satz: dict = {"_zeile": tabelle.erste_datenzeile + n}
        for z in zuordnungen:
            wert, marke = _wert(w.groesse(z.groesse), z, roh[z.ziel], tag, w)
            satz[z.ziel] = wert
            if marke:
                marken.append(marke)
        # Ende vor Beginn mit Uhrzeiten allein: die Schicht geht ueber Mitternacht (22:00 - 06:00)
        if satz.get("zeit_von") and satz.get("zeit_bis") and satz["zeit_bis"] < satz["zeit_von"]:
            if uhrzeit_lesen(roh.get("zeit_bis")) is not None and satz["zeit_von"] - satz["zeit_bis"] < timedelta(1):
                satz["zeit_bis"] += timedelta(days=1)
                hinweise["ueber_mitternacht"] += 1
            else:
                marken.append("ende_vor_beginn")
        vorhanden = {z.groesse for z in zuordnungen if satz.get(z.ziel) is not None}   # auch Instanzen: schichtbasis[Sand]
        if not any(set(gruppe) <= vorhanden for gruppe in t.pflicht):
            marken.append("ohne_schluessel")
        satz["_pruefung"] = marken
        zeilen.append(satz)
    _reihenfolge(thema, zeilen)
    daten = _rahmen(zeilen, zuordnungen, w)
    for z in zuordnungen:
        if w.groesse(z.groesse).typ == "zahl" and (k := punkt_als_tausender(
                [r[z.spalte] for r in tabelle.zeilen if z.spalte < len(r)])):
            hinweise[f"punkt_als_tausender:{z.ziel}"] = k
    bericht = _bericht(tabelle, thema, zuordnungen, w, zeilen, leer, hinweise, daten, erstellt)
    return Ergebnis(thema, daten, bericht)


def _reihenfolge(thema: str, zeilen: list[dict]) -> None:
    """Der Schluessel eines Themas laeuft vorwaerts (Ring, Station, Zeit); doppelt oder ruecklaeufig wird markiert."""
    if thema not in REIHENFOLGE:
        return
    gid, eindeutig, vorwaerts = REIHENFOLGE[thema]
    vorher = None
    zaehlung = Counter(s[gid] for s in zeilen if s.get(gid) is not None)
    gleich = Counter(_inhalt(s) for s in zeilen) if not eindeutig else Counter()
    for s in zeilen:
        v = s.get(gid)
        if v is None:
            continue
        if eindeutig and zaehlung[v] > 1:
            s["_pruefung"].append(f"doppelt:{gid}")
        elif not eindeutig and zaehlung[v] > 1 and gleich[_inhalt(s)] > 1:
            s["_pruefung"].append("doppelt:datensatz")           # derselbe Datensatz mehrfach (GT30)
        if vorwaerts and vorher is not None and v < vorher:
            s["_pruefung"].append(f"ruecklaeufig:{gid}")
        vorher = v if vorher is None or v > vorher else vorher


def _inhalt(s: dict) -> tuple:
    """Die Werte eines Datensatzes ohne Zeilennummer und Markierungen (zum Erkennen doppelter Datensaetze)."""
    return tuple((k, repr(v)) for k, v in sorted(s.items()) if not k.startswith("_"))


def _rahmen(zeilen: list[dict], zuordnungen: list[zo.Zuordnung], w: Woerterbuch) -> pd.DataFrame:
    spalten = ["_zeile"] + [z.ziel for z in zuordnungen] + ["_pruefung"]
    df = pd.DataFrame([{**s, "_pruefung": "; ".join(s["_pruefung"])} for s in zeilen], columns=spalten)
    df["_zeile"] = df["_zeile"].astype("Int64")
    for z in zuordnungen:
        typ = w.groesse(z.groesse).typ
        if typ == "zahl":
            df[z.ziel] = pd.to_numeric(df[z.ziel], errors="raise").astype("float64")
        elif typ == "ganzzahl":
            df[z.ziel] = df[z.ziel].astype("Int64")
        elif typ == "zeit":
            df[z.ziel] = pd.to_datetime(df[z.ziel])
        elif typ in ("text", "kategorie"):
            df[z.ziel] = df[z.ziel].astype("string")
    df["_pruefung"] = df["_pruefung"].astype("string")
    return df


def _anzeige(v: object) -> str | None:
    if v is None:
        return None
    return v.isoformat(sep=" ") if isinstance(v, datetime) else f"{v:g}" if isinstance(v, float) else str(v)


def _bereich(df: pd.DataFrame, spalte: str) -> list | None:
    if spalte not in df or df[spalte].dropna().empty:
        return None
    a, b = df[spalte].dropna().min(), df[spalte].dropna().max()
    return [x.isoformat() if hasattr(x, "isoformat") else (x.item() if hasattr(x, "item") else x) for x in (a, b)]


def _bericht(tabelle: Rohtabelle, thema: str, zuordnungen: list[zo.Zuordnung], w: Woerterbuch, zeilen: list[dict],
             leer: int, hinweise: Counter, df: pd.DataFrame, erstellt: datetime | None) -> dict:
    markierungen: dict[str, dict[str, int]] = {}
    beispiele: dict[str, dict[str, list[dict]]] = {}
    for s in zeilen:
        for m in s["_pruefung"]:
            art, _, rest = m.partition(":")
            ziel, _, roh = rest.partition("=")
            ziel = ziel or "(Zeile)"
            markierungen.setdefault(art, {}).setdefault(ziel, 0)
            markierungen[art][ziel] += 1
            liste = beispiele.setdefault(art, {}).setdefault(ziel, [])
            if len(liste) < 3:
                liste.append({"zeile": s["_zeile"], "wert": roh if roh else _anzeige(s.get(ziel))})
    zugeordnet = {z.spalte for z in zuordnungen}
    kopf = {sp.index: sp for sp in tabelle.spalten}
    return {
        "bericht": BERICHT,
        "thema": thema,
        "datei": tabelle.datei,
        "sha256": tabelle.sha256,
        "blatt": tabelle.blatt,
        "kopfzeile": tabelle.kopfzeile,
        "einheitenzeile": tabelle.einheitenzeile,
        "erste_datenzeile": tabelle.erste_datenzeile,
        "woerterbuch": w.kennung,
        "erstellt": (erstellt or datetime.now(timezone.utc)).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "zeilen": {"gelesen": len(tabelle.zeilen), "uebernommen": len(zeilen), "leer": leer,
                   "markiert": sum(bool(s["_pruefung"]) for s in zeilen)},
        "zuordnung": [{"spalte": z.spalte + 1, "kopf": kopf[z.spalte].kopf, "groesse": z.groesse, "ziel": z.ziel,
                       "einheit_datei": z.einheit or w.groesse(z.groesse).einheit,
                       "einheit": w.groesse(z.groesse).einheit,
                       "faktor": w.faktor(z.groesse, z.einheit or w.groesse(z.groesse).einheit)
                       if w.groesse(z.groesse).typ == "zahl" else None}
                      for z in zuordnungen],
        "nicht_uebernommen": [{"spalte": sp.index + 1, "kopf": sp.kopf} for sp in tabelle.spalten
                              if sp.index not in zugeordnet],
        "markierungen": markierungen,
        "beispiele": beispiele,
        "hinweise": dict(hinweise),
        "bereich": {k: b for k in w.schluessel if (b := _bereich(df, k)) is not None},
    } | ({"zeit": zeit.qualitaet(df["zeit"])} if w.thema(thema).zeitbasis == "datensatz" and "zeit" in df else {})


_FORMEL = re.compile(r"^\s*(?:[=@]|[+-](?!\s*[\d.,]+\s*$))")


def csv_sicher(d: pd.DataFrame) -> pd.DataFrame:
    """Kopie fuer die CSV zum Ansehen: ein Text, den eine Tabellenkalkulation als Formel ausfuehren wuerde (= @ + -),
    bekommt ein Hochkomma davor (GT50). Zahlen, auch als Text, und die Parquet-Dateien bleiben unveraendert."""
    out = d.copy()
    for c in out.columns:
        if not pd.api.types.is_numeric_dtype(out[c]) and not pd.api.types.is_datetime64_any_dtype(out[c]):
            out[c] = out[c].map(lambda v: "'" + v if isinstance(v, str) and _FORMEL.match(v) and len(v) > 1 else v)
    return out


def schreiben(e: Ergebnis, ordner: Path | str, stamm: str) -> dict[str, Path]:
    """Parquet (fuer Ground ML), CSV (zum Ansehen) und Bericht (JSON) in den Ordner."""
    o = Path(ordner)
    o.mkdir(parents=True, exist_ok=True)
    pfade = {"parquet": o / f"{stamm}.parquet", "csv": o / f"{stamm}.csv", "bericht": o / f"{stamm}.bericht.json"}
    e.daten.to_parquet(pfade["parquet"], index=False)
    csv = e.daten.copy()
    for c in csv.columns:
        if csv[c].dtype == object:
            csv[c] = csv[c].map(lambda v: v.isoformat() if hasattr(v, "isoformat") else v)
    csv_sicher(csv).to_csv(pfade["csv"], index=False, encoding="utf-8")
    pfade["bericht"].write_text(json.dumps(e.bericht, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return pfade

