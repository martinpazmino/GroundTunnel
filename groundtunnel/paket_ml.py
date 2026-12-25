"""Paket fuer GroundML (docs/04 §5, GT24): der letzte Lauf von `auswerten` als ground-package/0.1.

    <ziel>/ground-package.json                       from ground-tunnel, next ground-ml
    <ziel>/tabellen/ringtabelle.parquet              Thema ringtabelle (eine Zeile je Ring)
    <ziel>/tabellen/bohrungsfenster.parquet          Thema bohrungsfenster (je Bohrung und Halbbreite, mit Ausschluss)
    <ziel>/tabellen/schichtberichte.parquet          Thema schichtberichte, nur Zeit, Ring, Station und Taetigkeit
    <ziel>/tabellen/ereignisse.parquet               Thema ereignisse, nur Zeit, Dauer, Ring, Klasse und Code (GT34)
    <ziel>/bericht.json                              Bericht der Auswertung (Quellen, Regeln, Fenster)
    <ziel>/geerbt/<app>/...                          die Pakete aus GroundModel, aus denen der Lauf Tabellen hat

Die Schichtberichte braucht GroundML, um eine Abweichung vom Erwartungsband der Maschine oder dem Betrieb
zuzuordnen (Vault: Procedure Plan D8.2–D8.3). Aus ihnen geht nur hinaus, was dafuer noetig ist: Zeit, Ring, Station,
Taetigkeit und die Zahl gewechselter Werkzeuge. Schicht, Bemerkung, Stillstandsgrund und beobachtete Geologie (Freitext)
bleiben im Arbeitsplatz (DSGVO, § 87 BetrVG; GT26); von den Markierungen nur die Art, nie der gelesene Wert.

Gerechnet wird nichts Neues. Ein Paket aus GroundModel wird mit seinen Dateien mitgegeben (inherits), damit GroundML
den Pruefstand der Bohrungen (herkunft.json) kennt; ungepruefte Bohrungen bleiben drin und sind dort markiert.
"""
from __future__ import annotations

import io
import json
import re
import secrets
import shutil
import tempfile
import threading
import time
import unicodedata
import zipfile
from collections import OrderedDict
from pathlib import Path

import pandas as pd
import pyarrow.parquet as papq

from . import ablauf
from . import paket as pk
from . import projekt as pj
from .arbeitsplatz import Arbeitsplatz

WEITER = "ground-ml"
UEBERGABE_S = 3600                         # so lange kann die Seite von GroundML das Paket abholen (wie GroundModel)
UEBERGABEN_MAX = 8
TABELLEN = (("ringtabelle", "ringtabelle.parquet", "tabellen/ringtabelle.parquet", "Ringtabelle"),
            ("bohrungsfenster", "fenster.parquet", "tabellen/bohrungsfenster.parquet", "Bohrungsfenster"))

SCHICHTBERICHTE = "tabellen/schichtberichte.parquet"
EREIGNISSE = "tabellen/ereignisse.parquet"
SCHICHTBERICHT_SPALTEN = ("datum", "zeit_von", "zeit_bis", "dauer", "ring_von", "ring_bis", "station_von", "station_bis",
                          "taetigkeit", "werkzeugwechsel_anzahl")
WERT_DER_MARKE = re.compile(r"=[^;]*")


class PaketMlFehler(ValueError):
    pass


def projekt_kennung(code: object) -> str:
    """Kennung des Projekts im Manifest (klein, ohne Leer- und Sonderzeichen): 'P00 Süd' → 'p00-sued'."""
    s = str(code or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-z0-9._-]+", "-", s).strip("-._")
    return s or "projekt"


def schichtberichte(ap: Arbeitsplatz) -> pd.DataFrame | None:
    """Alle uebernommenen Schichtberichte, reduziert auf SCHICHTBERICHT_SPALTEN; None ohne Schichtberichte."""
    teile = []
    for _id, _bericht, pq in ap.ergebnisse("schichtberichte"):
        d = pd.read_parquet(pq)
        t = d[[c for c in SCHICHTBERICHT_SPALTEN if c in d.columns]].copy()
        if "_pruefung" in d.columns:                      # nur die Art der Marke, nie der gelesene Wert
            t["_pruefung"] = [WERT_DER_MARKE.sub("", m) if isinstance(m, str) else None for m in d["_pruefung"]]
        teile.append(t)
    return pd.concat(teile, ignore_index=True) if teile else None


def ereignisse(ap: Arbeitsplatz, ringe: pd.DataFrame) -> pd.DataFrame | None:
    """Alle uebernommenen Ereignisse fuer das Paket (GT34): klassifiziert, mit Ring, ohne Meldetext; None ohne."""
    from . import ereignisse as er
    teile = [pd.read_parquet(pq) for _id, _b, pq in ap.ergebnisse("ereignisse")]
    if not teile:
        return None
    return er.fuer_paket(pd.concat(teile, ignore_index=True), ringe, er.profil_laden(ap.wurzel))


def _uebernommene_pakete(ap: Arbeitsplatz) -> list[tuple[Path, dict]]:
    """Gueltige Pakete im Arbeitsplatz, deren Tabellen als Eingaben uebernommen sind (Basisordner, Manifest)."""
    out = []
    ordner = ap.wurzel / "baugrundmodell"
    for p in sorted(ordner.glob("*/pruefung.json")) if ordner.is_dir() else []:
        pr = json.loads(p.read_text(encoding="utf-8"))
        if pr.get("gueltig") and pr.get("manifest") and (pr.get("themen") or {}).get("themen"):
            out.append((p.parent / pr.get("ordner", "."), pr["manifest"]))
    return out


def _erbe_kopieren(basis: Path, manifest: dict, ziel: Path) -> None:
    """Manifest, seine Dateien und lokal liegende geerbte Manifeste mit denselben relativen Pfaden."""
    pfade = [pk.MANIFEST] + [f["path"] for f in manifest.get("files", [])]
    pfade += [e["manifest"] for e in manifest.get("inherits", []) if not e["manifest"].lower().startswith(("http://", "https://"))]
    for rel in pfade:
        q = basis / rel
        if q.is_file():
            (ziel / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(q, ziel / rel)


def schreiben(ap: Arbeitsplatz, ziel: Path | str) -> dict:
    """Das Paket fuer GroundML nach `ziel` (leer oder neu), erst in einem Nachbarordner gebaut und geprueft, dann
    umbenannt: scheitert etwas, bleibt kein halbes Paket. Gibt Manifest und Hinweise zurueck."""
    ziel = Path(ziel)
    o = ap.wurzel / "auswertung"
    fehlt = [q for _, q, _, _ in TABELLEN if not (o / q).is_file()]
    if fehlt or not (o / "bericht.json").is_file():
        raise PaketMlFehler("noch keine Auswertung im Arbeitsplatz: erst auswerten (python -m groundtunnel auswerten)")
    if ziel.exists() and (not ziel.is_dir() or any(ziel.iterdir())):
        raise PaketMlFehler(f"Zielordner ist nicht leer: {ziel}")
    ziel.parent.mkdir(parents=True, exist_ok=True)
    bau = Path(tempfile.mkdtemp(dir=ziel.parent, prefix=f".{ziel.name}-"))
    try:
        e = _bauen(ap, o, bau)
        if ziel.exists():
            ziel.rmdir()
        bau.rename(ziel)
    except BaseException:
        shutil.rmtree(bau, ignore_errors=True)
        raise
    return e | {"ziel": str(ziel)}


def _bauen(ap: Arbeitsplatz, o: Path, ziel: Path) -> dict:
    p = pj.laden(ap.wurzel, ap.w)
    hinweise: list[str] = []
    dateien = []
    for thema, quelle, pfad, typ in TABELLEN:
        (ziel / pfad).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(o / quelle, ziel / pfad)
        zeilen = papq.read_metadata(ziel / pfad).num_rows       # nicht read_parquet(columns=[]): ohne Index 0 Zeilen
        dateien.append(pk.datei_eintrag(ziel, pfad, typ, thema=thema, zeilen=zeilen))
    sb = schichtberichte(ap)
    if sb is None or sb.empty:
        hinweise.append("keine Schichtberichte im Arbeitsplatz: GroundML kann eine Abweichung weder der Maschine noch "
                        "dem Betrieb zuordnen (nicht prüfbar)")
    else:
        (ziel / SCHICHTBERICHTE).parent.mkdir(parents=True, exist_ok=True)
        sb.to_parquet(ziel / SCHICHTBERICHTE, index=False)
        dateien.append(pk.datei_eintrag(ziel, SCHICHTBERICHTE, "Schichtberichte", thema="schichtberichte",
                                        zeilen=len(sb)))
    ev = ereignisse(ap, pd.read_parquet(o / "ringtabelle.parquet"))
    if ev is None or ev.empty:
        hinweise.append("keine Ereignisse der Maschine im Arbeitsplatz: GroundML prüft 'von der Maschine erklärt' "
                        "nur über die Schichtberichte")
    else:
        ev.to_parquet(ziel / EREIGNISSE, index=False)
        dateien.append(pk.datei_eintrag(ziel, EREIGNISSE, "Ereignisse", thema="ereignisse", zeilen=len(ev)))
        offen = int((ev["ereignis_klasse"] == "unklassifiziert").sum())
        if offen:
            hinweise.append(f"{offen} Ereignisse ohne Klasse (unklassifiziert): Regel im Klassifikationsprofil ergänzen")
    shutil.copyfile(o / "bericht.json", ziel / "bericht.json")
    dateien.append(pk.datei_eintrag(ziel, "bericht.json", "Bericht"))

    erbt, namen = [], {}
    for basis, m in _uebernommene_pakete(ap):
        app = m.get("from") or "unbekannt"
        namen[app] = namen.get(app, 0) + 1
        rel = Path("geerbt") / (app if namen[app] == 1 else f"{app}-{namen[app]}")
        _erbe_kopieren(basis, m, ziel / rel)
        erbt.append({"manifest": (rel / pk.MANIFEST).as_posix(), "sha256": pk.sha256_datei(ziel / rel / pk.MANIFEST),
                     "from": app})
    if ablauf.veraltet(ap):
        hinweise.append("Eingaben oder Projekt sind nach der Auswertung geändert: das Paket enthält den alten Stand, neu rechnen")
    if not erbt:
        hinweise.append("kein Paket aus GroundModel im Lauf: GroundML kennt den Prüfstand der Bohrungen nicht")

    crs = ablauf._epsg(p.wert("koordinatensystem"))
    ringe = pd.read_parquet(ziel / "tabellen/ringtabelle.parquet")
    if crs is None and "rechtswert" in ringe.columns and ringe["rechtswert"].notna().any():
        hinweise.append("Koordinaten in der Ringtabelle, aber kein EPSG im Projekt: crs bleibt leer")
    m = pk.manifest(projekt_kennung(p.wert("projekt_code", "projekt")), dateien, crs=crs, weiter=WEITER, erbt=erbt,
                    woerterbuch=ap.w)
    pk.schreiben(m, ziel)
    return {"manifest": m, "hinweise": hinweise}


def zip_erzeugen(ap: Arbeitsplatz) -> tuple[bytes, dict]:
    """Das Paket als ZIP im Speicher (fuer die Seite: Weiter in GroundML)."""
    with tempfile.TemporaryDirectory(prefix="groundtunnel-ml-") as tmp:
        e = schreiben(ap, Path(tmp) / "paket")
        puffer = io.BytesIO()
        with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(Path(e["ziel"]).rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(e["ziel"]).as_posix())
    return puffer.getvalue(), e


class Uebergaben:
    """Pakete fuer GroundML unter einem zufaelligen Token, eine Stunde lang, hoechstens acht (GT25). Die Seite von
    GroundML holt sie im Browser ab (?pkg=); ihr Server geht nie ins Netz. Gehalten im Speicher, nicht im Arbeitsordner."""

    def __init__(self) -> None:
        self._eintraege: OrderedDict[str, tuple[float, dict[str, bytes]]] = OrderedDict()
        self._sperre = threading.Lock()

    def anlegen(self, ap: Arbeitsplatz) -> dict:
        with tempfile.TemporaryDirectory(prefix="groundtunnel-ml-") as tmp:
            e = schreiben(ap, Path(tmp) / "paket")
            ordner = Path(e["ziel"])
            dateien = {p.relative_to(ordner).as_posix(): p.read_bytes() for p in sorted(ordner.rglob("*")) if p.is_file()}
        token = secrets.token_urlsafe(24)
        with self._sperre:
            jetzt = time.time()
            for alt in [k for k, (ablauf, _) in self._eintraege.items() if ablauf < jetzt]:
                del self._eintraege[alt]
            self._eintraege[token] = (jetzt + UEBERGABE_S, dateien)
            while len(self._eintraege) > UEBERGABEN_MAX:
                self._eintraege.popitem(last=False)
        return {"token": token, "manifest": e["manifest"], "hinweise": e["hinweise"], "dateien": sorted(dateien)}

    def datei(self, token: str, pfad: str) -> bytes:
        with self._sperre:
            eintrag = self._eintraege.get(token)
        if eintrag is None or eintrag[0] < time.time():
            raise KeyError("Übergabe unbekannt oder abgelaufen")
        if pfad not in eintrag[1]:
            raise KeyError(pfad)
        return eintrag[1][pfad]
