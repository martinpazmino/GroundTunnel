"""Ablauf eines Projekts im Arbeitsplatz: Laengsschnitt aus PDF uebernehmen, auswerten, Modell schreiben (docs/06, 07).

Ordner im Arbeitsplatz: auswertung/ (Ringtabelle, Fenster, Bohrungen als Parquet und CSV, Bericht) und modell/
(IFC und Vorschau). Jeder Lauf rechnet alles aus den uebernommenen Eingaben neu (R4 der Datenanforderung: ein
Befehl von den Eingaben bis zu den Tabellen); nichts wird von Hand in den Ergebnissen geaendert.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import re

from . import __version__
from . import auswertung as aw
from . import bohrungen as bh
from . import laengsschnitt as lsm
from . import laengsschnitt_pdf as lp
from . import lageplan as lpl
from .laengsschnitt_flaechen import Flaechenschnitt, farbe_von
from . import modell as md
from . import normalisieren as nz
from . import projekt as pj
from . import stuetzdruck as stz
from . import zuordnung as zo
from .arbeitsplatz import Arbeitsplatz
from . import einlesen as el
from .einlesen import Rohtabelle, Spalte, sha256_bytes

DATEIEN = {
    "ringtabelle.parquet": "application/vnd.apache.parquet", "ringtabelle.csv": "text/csv; charset=utf-8",
    "fenster.parquet": "application/vnd.apache.parquet", "fenster.csv": "text/csv; charset=utf-8",
    "bohrungen.csv": "text/csv; charset=utf-8", "sondierungen.csv": "text/csv; charset=utf-8",
    "bericht.json": "application/json",
    "modell.ifc": "application/x-step", "vorschau.json": "application/json",
}


def _jetzt() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _json(pfad: Path, daten) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    tmp = pfad.with_suffix(pfad.suffix + ".tmp")
    tmp.write_text(json.dumps(daten, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    os.replace(tmp, pfad)


# --- Laengsschnitt aus PDF ------------------------------------------------------------------------------------------
def pdf_analyse(ap: Arbeitsplatz, id: str, seite: int = 0) -> tuple[lp.Analyse, bytes]:
    daten, meta = ap.eingabe("laengsschnitt", id)
    if meta["endung"] != ".pdf":
        raise lp.PdfFehler("keine PDF-Datei")
    return lp.analysieren(daten, seite), daten


def _durchmesser(p: pj.Projekt) -> list[float]:
    """Durchmesser, die im Laengsschnitt als Firste–Sohle gezeichnet sein koennen: Ausbruch, Ring aussen, Ring innen."""
    return [float(v) for k in ("ausbruchdurchmesser", "ring_aussendurchmesser", "ring_innendurchmesser")
            if (v := p.werte.get(k))]


def pdf_ansicht(ap: Arbeitsplatz, id: str, seite: int = 0) -> dict:
    """Analyse mit Vorschlaegen (Durchmesser aus dem Projekt); zwischengespeichert je Seite, die farbigen Flaechen
    als Raster daneben (fuer das Uebernehmen)."""
    cache = ap.zwischenablage("laengsschnitt", id, f"analyse-{seite}.json")
    p = pj.laden(ap.wurzel, ap.w)
    d = _durchmesser(p)
    if cache.is_file():
        gespeichert = json.loads(cache.read_text(encoding="utf-8"))
        if gespeichert.get("_durchmesser") == d and gespeichert.get("_version") == __version__:
            return gespeichert
    analyse, _ = pdf_analyse(ap, id, seite)
    raster = ap.zwischenablage("laengsschnitt", id, f"flaechen-{seite}.npz")
    if analyse.flaechen is not None:
        raster.write_bytes(analyse.flaechen.speichern())
    else:
        raster.unlink(missing_ok=True)
    ansicht = analyse.als_dict(d)
    ansicht["_durchmesser"] = d
    ansicht["_version"] = __version__              # eine neue Version liest das PDF neu
    _json(cache, ansicht)
    return ansicht


# --- Farbige Flaechen und Bohrungen aus dem Laengsschnitt -----------------------------------------------------------
def flaechen_uebernehmen(ap: Arbeitsplatz, id: str, seite: int, namen: dict[str, str] | None = None,
                         ignorieren: list[str] | None = None) -> dict:
    """Die farbigen Flaechen einer Seite als Boden uebernehmen, mit den bestaetigten Namen je Farbe (GT18).
    Eine Farbe ohne Namen behaelt den Legendennamen oder bleibt als mehrdeutig/ohne Legende markiert; eine Farbe in
    `ignorieren` ist keine Schicht (Tuebbing, Symbol): ihre Zellen bekommen die naechste Schichtfarbe."""
    raster = ap.zwischenablage("laengsschnitt", id, f"flaechen-{seite}.npz")
    if not raster.is_file():
        pdf_ansicht(ap, id, seite)
    if not raster.is_file():
        raise lp.PdfFehler("auf dieser Seite keine farbigen Flächen im Plot")
    fs = Flaechenschnitt.laden(raster.read_bytes())
    namen = {f: str(n).strip() for f, n in (namen or {}).items() if n is not None and str(n).strip()}
    ignorieren = sorted(set(ignorieren or []))
    fremd = sorted((set(namen) | set(ignorieren)) - set(fs.farben))
    if fremd:
        raise lp.PdfFehler(f"Farben nicht auf der Seite: {', '.join(fremd)}")
    if set(fs.farben) <= set(ignorieren):
        raise lp.PdfFehler("alle Farben ignoriert: keine Schicht übrig")
    fs.benennung = {f: n for f, n in namen.items() if f not in ignorieren}
    fs.ignoriert = ignorieren
    meta = ap.eingabe_meta("laengsschnitt", id)
    fs.quelle = fs.quelle | {"datei": meta["name"], "id": id, "seite": seite + 1, "uebernommen": _jetzt()}
    ap.zwischenablage("laengsschnitt", id, "boden.npz").write_bytes(fs.speichern())
    offen = fs.offen()
    return {"quelle": fs.quelle, "namen": fs.namen, "farben": fs.als_dict()["farben"], "hinweise": fs.hinweise,
            "offen": offen, "ignoriert": fs.ignoriert}


def flaechen_verwerfen(ap: Arbeitsplatz, id: str) -> None:
    ap.zwischenablage("laengsschnitt", id, "boden.npz").unlink(missing_ok=True)


def _markieren(e: nz.Ergebnis, i: int, art: str, ziel: str, roh: str) -> None:
    """Eine Markierung nachtragen (Spalte _pruefung und Bericht), z. B. eine unsichere Station."""
    alt = e.daten.at[i, "_pruefung"]
    marke = f"{art}:{ziel}={roh}"
    e.daten.at[i, "_pruefung"] = f"{alt}; {marke}" if isinstance(alt, str) and alt else marke
    m = e.bericht.setdefault("markierungen", {}).setdefault(art, {})
    m[ziel] = m.get(ziel, 0) + 1
    liste = e.bericht.setdefault("beispiele", {}).setdefault(art, {}).setdefault(ziel, [])
    if len(liste) < 3:
        liste.append({"zeile": int(e.daten.at[i, "_zeile"]), "wert": roh})
    if not (isinstance(alt, str) and alt):
        e.bericht["zeilen"]["markiert"] += 1


def bohrungen_uebernehmen(ap: Arbeitsplatz, id: str, seite: int, auswahl: list[str] | None = None) -> dict:
    """Beschriftete Aufschluesse des Laengsschnitts als Thema bohrungen (Kennung und Station). Jede Station ist mit
    ihrer Unsicherheit markiert (Mitte der Beschriftung, nicht die Bohrsaeule); Versatz, Ansatzhoehe und Aufschlussart
    kommen aus dem Gutachten oder dem Lageplan, nie aus dem Kuerzel."""
    ansicht = pdf_ansicht(ap, id, seite)
    liste = ansicht.get("bohrungen") or []
    if auswahl is not None:
        fehlt = sorted(set(auswahl) - {b["bohrung_id"] for b in liste})
        if fehlt:
            raise lp.PdfFehler(f"nicht im Längsschnitt: {', '.join(fehlt)}")
        liste = [b for b in liste if b["bohrung_id"] in set(auswahl)]
    if not liste:
        raise lp.PdfFehler("keine Bohrung gewählt")
    meta = ap.eingabe_meta("laengsschnitt", id)
    t = Rohtabelle(meta["name"], id, [], None, 1, None, 2,
                   [Spalte(0, "bohrung_id", "bohrung_id", None, []), Spalte(1, "station", "station", "m", [])],
                   [[b["bohrung_id"], float(b["station"])] for b in liste])
    e = nz.anwenden(t, "bohrungen", [zo.Zuordnung(0, "bohrung_id"), zo.Zuordnung(1, "station", "m")], ap.w)
    for i, b in enumerate(liste):
        _markieren(e, i, "unsicher", "station", f"±{b['unsicherheit']:g} m (Mitte der Beschriftung im Längsschnitt)")
        if b.get("hinweis"):
            _markieren(e, i, "mehrfach", "station", b["hinweis"])
    e.bericht["quelle_pdf"] = {"art": "pdf-beschriftung", "datei": meta["name"], "id": id, "seite": seite + 1}
    ap.ergebnis_speichern("bohrungen", id, e)
    return e.bericht


def pdf_bild(ap: Arbeitsplatz, id: str, seite: int = 0, thema: str = "laengsschnitt") -> tuple[bytes, float]:
    cache = ap.zwischenablage(thema, id, f"seite-{seite}.png")
    zoom_datei = ap.zwischenablage(thema, id, f"seite-{seite}.zoom")
    if cache.is_file() and zoom_datei.is_file():
        return cache.read_bytes(), float(zoom_datei.read_text())
    daten, _ = ap.eingabe(thema, id)
    png, zoom = lp.seite_png(daten, seite)
    cache.write_bytes(png)
    zoom_datei.write_text(str(zoom))
    return png, zoom


def _rohtabelle(df: pd.DataFrame, datei: str, sha: str) -> Rohtabelle:
    spalten = [Spalte(i, c, c, "m" if c != "station" else "m", []) for i, c in enumerate(df.columns)]
    zeilen = [[None if pd.isna(v) else float(v) for v in z] for z in df.itertuples(index=False)]
    return Rohtabelle(datei, sha, [], None, 1, None, 2, spalten, zeilen)


def pdf_uebernehmen(ap: Arbeitsplatz, id: str, seite: int, rollen: dict, unterste: str | None = None,
                    kalibrierung: dict | None = None) -> dict:
    """Bestaetigte Rollen → Laengsschnitt → dieselbe Normalisierung wie eine Tabelle (Ergebnis des Themas)."""
    analyse, _ = pdf_analyse(ap, id, seite)
    station = hoehe = None
    if kalibrierung:
        if kalibrierung.get("station"):
            station = lp.manuell(kalibrierung["station"], "Station")
        if kalibrierung.get("hoehe"):
            hoehe = lp.manuell(kalibrierung["hoehe"], "Höhe")
    ls = lp.uebernehmen(analyse, rollen, station, hoehe, unterste)
    df = lsm.als_tabelle(ls)
    meta = ap.eingabe_meta("laengsschnitt", id)
    t = _rohtabelle(df, meta["name"], id)
    zuordnungen = []
    for sp in t.spalten:
        if sp.kopf == "station":
            zuordnungen.append(zo.Zuordnung(sp.index, "station", "m"))
        elif sp.kopf.startswith("schichtbasis["):
            zuordnungen.append(zo.Zuordnung(sp.index, "schichtbasis", "m", sp.kopf[13:-1]))
        else:
            zuordnungen.append(zo.Zuordnung(sp.index, sp.kopf, "m"))
    e = nz.anwenden(t, "laengsschnitt", zuordnungen, ap.w)
    e.bericht["quelle_pdf"] = ls.quelle | {"art": "pdf", "datei": meta["name"]}
    if ls.schichten and ls.schichten[-1].basis is None:
        e.bericht["quelle_pdf"]["unterste"] = ls.schichten[-1].name
    ap.ergebnis_speichern("laengsschnitt", id, e)
    return e.bericht


# --- Lageplan als PDF (Thema bohrungen) ---------------------------------------------------------------------------
def _laengsschnitt_bereich(ap: Arbeitsplatz) -> tuple[float, float] | None:
    """Stationsbereich des zuletzt uebernommenen Laengsschnitts (fuer den Vorschlag der Stationsreihe)."""
    e = ap.ergebnisse("laengsschnitt")
    if not e:
        return None
    st = pd.read_parquet(e[-1][2], columns=["station"])["station"].dropna()
    return (float(st.min()), float(st.max())) if len(st) else None


def lageplan_ansicht(ap: Arbeitsplatz, id: str, seite: int = 0) -> dict:
    """Stationsreihen, Achse und Aufschluesse eines Lageplans (docs/06 §2.5); zwischengespeichert je Seite."""
    daten, meta = ap.eingabe("bohrungen", id)
    if meta["endung"] != ".pdf":
        raise lp.PdfFehler("keine PDF-Datei")
    bereich = _laengsschnitt_bereich(ap)
    cache = ap.zwischenablage("bohrungen", id, f"lageplan-{seite}.json")
    if cache.is_file():
        gespeichert = json.loads(cache.read_text(encoding="utf-8"))
        if gespeichert.get("_version") == __version__ and gespeichert.get("_bereich") == (list(bereich) if bereich else None):
            return gespeichert
    ansicht = lpl.analysieren(daten, seite, bereich).als_dict()
    ansicht["laengsschnitt_bereich"] = list(bereich) if bereich else None
    ansicht["_bereich"] = list(bereich) if bereich else None
    ansicht["_version"] = __version__
    _json(cache, ansicht)
    return ansicht


def lageplan_uebernehmen(ap: Arbeitsplatz, id: str, seite: int, reihe: str, auswahl: list[str] | None = None) -> dict:
    """Die gewaehlten Aufschluesse einer Stationsreihe als Thema bohrungen (Kennung, Station, Versatz). Jede Station
    ist mit ihrer Unsicherheit markiert; "entfallen", weit neben der Achse und fortgeschriebene Stationen ebenso.
    Ohne Auswahl: alle ausser den entfallenen und den weit neben der Achse."""
    ansicht = lageplan_ansicht(ap, id, seite)
    if reihe not in ansicht["bohrungen"]:
        raise lp.PdfFehler(f"keine Stationsreihe {reihe} im Plan")
    liste = ansicht["bohrungen"][reihe]
    if auswahl is not None:
        fehlt = sorted(set(auswahl) - {b["bohrung_id"] for b in liste})
        if fehlt:
            raise lp.PdfFehler(f"nicht im Lageplan: {', '.join(fehlt)}")
        liste = [b for b in liste if b["bohrung_id"] in set(auswahl)]
    else:
        liste = [b for b in liste if not b["entfallen"] and not b["weit"]]
    if not liste:
        raise lp.PdfFehler("keine Bohrung gewählt")
    r = next(x for x in ansicht["reihen"] if x["id"] == reihe)
    meta = ap.eingabe_meta("bohrungen", id)
    t = Rohtabelle(meta["name"], id, [], None, 1, None, 2,
                   [Spalte(0, "bohrung_id", "bohrung_id", None, []), Spalte(1, "station", "station", "m", []),
                    Spalte(2, "versatz", "versatz", "m", [])],
                   [[b["bohrung_id"], float(b["station"]), float(b["versatz"])] for b in liste])
    e = nz.anwenden(t, "bohrungen", [zo.Zuordnung(0, "bohrung_id"), zo.Zuordnung(1, "station", "m"),
                                     zo.Zuordnung(2, "versatz", "m")], ap.w)
    for i, b in enumerate(liste):
        _markieren(e, i, "unsicher", "station", f"±{b['unsicherheit']:g} m (Symbol im Lageplan, {b['symbol']})")
        if b["entfallen"]:
            _markieren(e, i, "entfallen", "bohrung_id", "im Lageplan als entfallen bezeichnet")
        if b.get("hinweis"):
            _markieren(e, i, "hinweis", "station", b["hinweis"])
    e.bericht["quelle_pdf"] = {"art": "lageplan", "datei": meta["name"], "id": id, "seite": seite + 1,
                               "reihe": reihe, "ebene": r["ebene"], "massstab_m_je_pt": r["massstab_m_je_pt"],
                               "abweichung_m": r["abweichung_m"]}
    ap.ergebnis_speichern("bohrungen", id, e)
    return e.bericht


# --- Paket aus Ground Model: Themen uebernehmen (docs/04 §4, GT23) --------------------------------------------------
PAKET_THEMEN = ("bohrungen", "bohrprofile", "sondierungen")


def _herkunft(basis: Path, manifest: dict) -> dict:
    """herkunft.json des Pakets (Pruefstand je Kennung, Ruecklink); fehlt sie, gilt nichts als geprueft."""
    f = next((f for f in manifest.get("files", []) if f.get("type") == "Herkunft"), None)
    if f is None or not (basis / f["path"]).is_file():
        return {}
    try:
        return json.loads((basis / f["path"]).read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"hinweise": ["herkunft.json ist kein JSON"]}


def _epsg(text: object) -> str | None:
    m = re.search(r"(?:EPSG\s*:?\s*)?\b(\d{4,6})\b", str(text or ""))
    return f"EPSG:{m.group(1)}" if m else None


def paket_themen_uebernehmen(ap: Arbeitsplatz, pruefung: dict) -> dict:
    """Die Tabellen eines gueltigen Pakets (files mit thema) als Eingaben ihrer Themen: Spalten nach der Kennung der
    Groesse, in der Einheit des Woerterbuchs, ohne Zuordnung von Hand. Markiert, was die Herkunft als ungeprueft
    nennt; Koordinaten in einem anderen EPSG als dem des Projekts werden nicht uebernommen. Fruehere Pakete desselben
    Projekts aus derselben App ersetzt das neue (mit allem, was aus ihnen uebernommen war)."""
    manifest = pruefung["manifest"]
    basis = ap.wurzel / "baugrundmodell" / pruefung["id"] / pruefung["ordner"]
    herkunft = _herkunft(basis, manifest)
    projekt_crs = _epsg(pj.laden(ap.wurzel, ap.w).wert("koordinatensystem"))
    paket_crs = manifest.get("crs")
    ohne_koordinaten = bool(projekt_crs and paket_crs and projekt_crs != paket_crs)
    quelle = {"paket": pruefung["id"], "von": manifest.get("from"), "projekt": manifest.get("project"),
              "ruecklink": herkunft.get("ruecklink") or "", "crs": paket_crs}
    ersetzt = ersetzte_pakete(ap, pruefung)
    ungeprueft = {k for gruppe in ("bohrungen", "sondierungen")
                  for k, h in (herkunft.get(gruppe) or {}).items() if not h.get("geprueft")}
    out: dict = {"themen": {}, "ersetzt": ersetzt, "hinweise": list((herkunft.get("uebersicht") or {}).get("hinweise", []))}
    if ohne_koordinaten:
        out["hinweise"].append(f"Koordinaten des Pakets in {paket_crs}, das Projekt in {projekt_crs}: Rechts- und "
                               "Hochwert nicht übernommen (Lage aus Lageplan oder Längsschnitt)")
    ohne_crs = ""
    if not paket_crs or not projekt_crs:                       # nicht vergleichbar: uebernommen, aber nicht still (GT50)
        fehlt = " und ".join(["das Paket"] * (not paket_crs) + ["das Projekt"] * (not projekt_crs))
        ohne_crs = (f"Koordinatensystem nicht verglichen ({fehlt} nennt keines): Rechts- und Hochwert ungeprüft "
                    "übernommen")
    grenzwerte = {k: h["zensiert"] for k, h in (herkunft.get("sondierungen") or {}).items() if h.get("zensiert")}
    if grenzwerte:
        out["hinweise"].append(f"{sum(grenzwerte.values())} Schlagzahlen sind Untergrenzen (im Gutachten z. B. „>50“), keine "
                               f"Messwerte: {', '.join(f'{k} ({n})' for k, n in sorted(grenzwerte.items()))}")
    for f in manifest.get("files", []):
        thema = f.get("thema")
        if thema not in PAKET_THEMEN:
            continue
        daten = (basis / f["path"]).read_bytes()
        name = f"Ground Model {manifest.get('project')} · {Path(f['path']).name}"
        id = ap.eingabe_speichern(thema, name + ("" if name.endswith(".csv") else ".csv"), daten)
        t = el.lesen(daten, name, ap.w)
        eigene = {g.id: g for g in ap.w.groessen(thema)}
        weg = {"rechtswert", "hochwert"} if ohne_koordinaten else set()
        zuordnungen = [zo.Zuordnung(s.index, s.name, eigene[s.name].einheit or None) for s in t.spalten
                       if s.name in eigene and s.name not in weg]
        e = nz.anwenden(t, thema, zuordnungen, ap.w)
        for i, kennung in enumerate(e.daten["bohrung_id"].astype("string")):
            if kennung in ungeprueft:
                _markieren(e, i, "ungeprueft", "bohrung_id", "in Ground Model nicht geprüft")
        e.bericht["quelle_paket"] = quelle
        if ohne_crs and "rechtswert" in e.daten.columns and e.daten["rechtswert"].notna().any():
            out["hinweise"].append(ohne_crs)
            ohne_crs = ""
        ap.ergebnis_speichern(thema, id, e)
        out["themen"][thema] = {"id": id, "zeilen": e.bericht["zeilen"], "markierungen": e.bericht.get("markierungen", {})}
    # erst jetzt die frueheren Pakete weg (scheitert die Uebernahme, bleibt das alte); eine Eingabe gleichen Inhalts
    # traegt schon das neue Paket in ihrem Bericht und bleibt
    for alt in ersetzt:
        paket_entfernen(ap, alt)
    pruefung["themen"] = out
    _json(ap.wurzel / "baugrundmodell" / pruefung["id"] / "pruefung.json", pruefung)
    return out


def ersetzte_pakete(ap: Arbeitsplatz, pruefung: dict) -> list[str]:
    """Fruehere Pakete desselben Projekts aus derselben App (das neue ersetzt sie)."""
    m = pruefung.get("manifest") or {}
    out = []
    ordner = ap.wurzel / "baugrundmodell"
    for p in sorted(ordner.glob("*/pruefung.json")) if ordner.is_dir() else []:
        alt = json.loads(p.read_text(encoding="utf-8"))
        am = alt.get("manifest") or {}
        if alt["id"] != pruefung["id"] and am.get("from") == m.get("from") and am.get("project") == m.get("project"):
            out.append(alt["id"])
    return out


def paket_entfernen(ap: Arbeitsplatz, id: str) -> list[tuple[str, str]]:
    """Ein Paket mit den Eingaben, die aus ihm uebernommen sind (eine Datei entfernt alles, was aus ihr kommt)."""
    weg = []
    for thema in PAKET_THEMEN:
        for eid, bericht, _ in ap.ergebnisse(thema):
            if (bericht.get("quelle_paket") or {}).get("paket") == id:
                ap.entfernen(thema, eid)
                weg.append((thema, eid))
    ap.paket_entfernen(id)
    return weg


# --- Auswertung und Modell ------------------------------------------------------------------------------------------
def auswerten(ap: Arbeitsplatz) -> dict:
    """Ringtabelle, Fenster und Bohrungen rechnen und schreiben; danach das Modell."""
    p = pj.laden(ap.wurzel, ap.w)
    fehlend = pj.vollstaendig(p, ap.w)
    if "Ausbruchdurchmesser" in fehlend:
        raise ValueError("im Projekt fehlt der Ausbruchdurchmesser")
    d = aw.daten_laden(ap)
    a = aw.auswerten(p, d)
    _stillstaende(ap, a)
    o = ap.wurzel / "auswertung"
    o.mkdir(parents=True, exist_ok=True)
    for name, df in (("ringtabelle", a.ringe), ("fenster", a.fenster)):
        df.to_parquet(o / f"{name}.parquet", index=False)
        nz.csv_sicher(df).to_csv(o / f"{name}.csv", index=False, encoding="utf-8")
    nz.csv_sicher(a.bohrungen).to_csv(o / "bohrungen.csv", index=False, encoding="utf-8")
    nz.csv_sicher(a.sondierungen).to_csv(o / "sondierungen.csv", index=False, encoding="utf-8")
    bericht = a.bericht | {"woerterbuch": ap.w.kennung, "erstellt": _jetzt(), "projekt_fehlt": fehlend,
                           "eingaben": eingaben_stand(ap)}
    koerper, info = md.koerper(a, p, a.bohr, a.sond)
    m = ap.wurzel / "modell"
    m.mkdir(parents=True, exist_ok=True)
    md.ifc_schreiben(koerper, info, p, m / "modell.ifc", bericht)
    _json(m / "vorschau.json", md.vorschau(koerper, info))
    bericht["modell"] = {"koerper": len(koerper), "bezug_station": info["bezug_station"], "breite": info["breite"],
                         "ringe": info["ringe"]}
    _json(o / "bericht.json", bericht)
    _json(o / "ansicht.json", ansicht(a, p))
    return bericht


def _stillstaende(ap: Arbeitsplatz, a: aw.Auswertung) -> None:
    """Stillstaende je Ring aus Schichtberichten, Vortriebsberichten und Ereignissen an die Ringtabelle (GT40, GT42)."""
    from . import ereignisse as er, paket_ml as pm, stillstaende as st

    def alle(thema: str) -> pd.DataFrame | None:
        teile = [pd.read_parquet(pq) for _id, _b, pq in ap.ergebnisse(thema)]
        return pd.concat(teile, ignore_index=True) if teile else None
    # je Datei ein Bericht: ohne bericht_beginn/bericht_ende deckt sie die Spanne ihrer Meldungen (GT46)
    ev_teile = [pd.read_parquet(pq).assign(_datei=i) for i, _b, pq in ap.ergebnisse("ereignisse")]
    ev = pd.concat(ev_teile, ignore_index=True) if ev_teile else None
    rb = alle("ringbau")
    if rb is not None and "dauer_stillstand" not in rb:
        rb = None                                           # Ringprotokoll ohne Stillstandszeit: keine Quelle
    sb = pm.schichtberichte(ap)
    if sb is None and ev is None and rb is None:
        return
    a.ringe, hinweise, zusammen = st.je_ring(a.ringe, sb, ev, er.profil_laden(ap.wurzel), rb)
    a.bericht.setdefault("hinweise", []).extend(hinweise)
    a.bericht["stillstaende"] = zusammen


def datei(ap: Arbeitsplatz, name: str) -> Path:
    if name not in DATEIEN:
        raise FileNotFoundError(name)
    ordner = "modell" if name in ("modell.ifc", "vorschau.json") else "auswertung"
    p = ap.wurzel / ordner / name
    if not p.is_file():
        raise FileNotFoundError(name)
    return p


def eingaben_stand(ap: Arbeitsplatz) -> str:
    """Kennung dessen, woraus die Auswertung rechnet: uebernommene Eingaben, Flaechen, Stuetzdruck, Projekt,
    Woerterbuch. Aendert sie sich nach dem Lauf, ist die Auswertung veraltet (GT50)."""
    teile = [ap.w.kennung, __version__]
    for t in ap.w.themen:
        if t.ist_tabelle and not t.ist_ergebnis:
            teile += [f"{t.id}/{id}/{sha256_bytes(p.read_bytes())}" for id, _, p in ap.ergebnisse(t.id)]
    for p in [*sorted((ap.wurzel / "eingaben" / "laengsschnitt").glob("*.boden.npz")), stz.pfad(ap.wurzel)]:
        if p.is_file():
            teile.append(f"{p.name}/{sha256_bytes(p.read_bytes())}")
    p = pj.laden(ap.wurzel, ap.w)
    teile.append(json.dumps([p.werte, p.auswertung], sort_keys=True, default=str))
    return sha256_bytes("\n".join(teile).encode())


def veraltet(ap: Arbeitsplatz) -> bool | None:
    """Passt die gespeicherte Auswertung noch zu den Eingaben? None ohne Auswertung oder aus einer Zeit ohne Kennung."""
    b = bericht(ap)
    return None if not b or not b.get("eingaben") else b["eingaben"] != eingaben_stand(ap)


def bericht(ap: Arbeitsplatz) -> dict | None:
    p = ap.wurzel / "auswertung" / "bericht.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def gespeicherte_ansicht(ap: Arbeitsplatz) -> dict | None:
    p = ap.wurzel / "auswertung" / "ansicht.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def _runde(x) -> list:
    return [None if not np.isfinite(v) else round(float(v), 3) for v in np.asarray(x, dtype=float)]


def ansicht(a: aw.Auswertung, p: pj.Projekt) -> dict:
    """Laengsschnitt fuer die Seite: Schichten als Flaechen, Tunnel, Bohrungen, Fenster und die Ringwerte."""
    r = p.radius
    s_lo = float(a.ringe["station_von"].min()) - 30
    s_hi = float(a.ringe["station_bis"].max()) + 30
    out: dict = {"station": [s_lo, s_hi], "schichten": [], "linien": {}, "bohrungen": [], "fenster": [], "ringe": {}}
    ls = a.laengsschnitt
    s = np.linspace(s_lo, s_hi, 500)
    farbe = md.farben(ls.namen if ls else [], {n: k for b in a.bohr for n, _, _, k in b.schichten})
    if isinstance(ls, Flaechenschnitt):
        farbe.update({ls.name_der_farbe(f): md.hex_rgb(farbe_von(f)) for f in ls.farben})
        for z in ls.streifen(s_lo, s_hi, 300):
            out["schichten"].append({"name": z["name"], "s": _runde(z["s"]), "oben": _runde(z["oben"]),
                                     "unten": _runde(z["unten"]), "farbe": z["farbe"]})
        out["unterkante"] = a.unterkante
    elif ls is not None and a.unterkante is not None:
        for name, oben, unten in ls.kuchen(s, a.unterkante):
            if np.nanmax(oben - unten) > 1e-3:
                out["schichten"].append({"name": name, "oben": _runde(oben), "unten": _runde(unten),
                                         "farbe": "#" + "".join(f"{round(c * 255):02x}" for c in farbe.get(name, md.GRAU))})
        if "grundwasser" in ls.linien:
            out["linien"]["grundwasser"] = _runde(ls.linien["grundwasser"].bei(s))
        out["unterkante"] = a.unterkante
    z = a.achse.hoehe(s)
    s_t = (s >= float(a.ringe["station_von"].min())) & (s <= float(a.ringe["station_bis"].max()))
    out["linien"]["firste"] = _runde(np.where(s_t, z + r, np.nan))
    out["linien"]["sohle"] = _runde(np.where(s_t, z - r, np.nan))
    out["s"] = _runde(s)
    enden = bh.endteufenlinie(a.bohr)
    if enden is not None:
        out["endteufe"] = _runde(np.interp(s, enden.station, enden.hoehe))
    for b in a.bohr:
        if b.station is not None and b.schichten:
            out["bohrungen"].append({"id": b.id, "station": b.station, "versatz": b.versatz,
                                     "schichten": [[n, o, u] for n, o, u, _ in b.schichten], "einheit": b.einheit})
    for _, f in a.fenster.iterrows() if len(a.fenster) else []:
        if f["halbbreite"] == float(p.param("fenster_halbbreite")):
            out["fenster"].append({"id": f["fenster_id"], "station": f["station"], "w": f["halbbreite"],
                                   "referenz": not f["ausschluss"], "ausschluss": f["ausschluss"]})
    ringe = a.ringe
    out["ringe"] = {"ring": ringe["ring"].tolist(), "station": _runde(ringe["station_schneidrad"]),
                    "einheit": ringe.get("ortsbrust_einheit", pd.Series([""] * len(ringe))).fillna("").tolist(),
                    "quelle": ringe.get("geo_quelle", pd.Series([""] * len(ringe))).fillna("").tolist(),
                    "fenster": ringe["fenster_id"].tolist()}
    for c in ("tpi_median", "fpi_median", "se_rot_median", "penetration_median", "vortriebsgeschwindigkeit_median"):
        if c in ringe:
            out["ringe"][c] = _runde(ringe[c])
    out["farben"] = {k: "#" + "".join(f"{round(c * 255):02x}" for c in v) for k, v in farbe.items()}
    return out
