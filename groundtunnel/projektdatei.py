"""Projektdatei: ein Arbeitsplatz als eine Datei, zum Sichern und fuer einen anderen Rechner (docs/02 §8a, GT53).

Ein ZIP mit den Ordnern des Arbeitsplatzes, wie sie sind, und `ground-project.json`: Format, Version der App und des
Woerterbuchs, jede Datei mit Groesse, sha256 und Zeitpunkt. Nichts wird umgerechnet. Geoeffnet wird nur in einen
Arbeitsordner ohne Projekt, nie ueber ein anderes; vorher wird alles geprueft, bei einem Befund bleibt nichts zurueck.

Die Pruefsummen zeigen, dass eine Datei beschaedigt oder veraendert ist. Sie sind keine Unterschrift: wer die Datei
absichtlich aendert, kann auch die Liste aendern.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import zipfile
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from . import __version__, ablauf
from . import projekt as pj
from .arbeitsplatz import Arbeitsplatz, max_bytes, pfad_unsicher
from .einlesen import ENDUNGEN_EXCEL, ENDUNGEN_TEXT
from .woerterbuch import Woerterbuch

LISTE = "ground-project.json"
FORMAT = "groundtunnel-projekt/0.1"
TEILE = ("projekt.json", "eingaben", "ergebnisse", "zuordnung", "baugrundmodell", "auswertung", "modell")
BLOCK = 1024 * 1024


class ProjektdateiFehler(ValueError):
    """Die Datei laesst sich nicht sichern oder nicht oeffnen; befunde nennt jeden Grund."""

    def __init__(self, *befunde: str):
        super().__init__("; ".join(befunde))
        self.befunde = list(befunde)


def max_entpackt() -> int:
    """Grenze fuer den Inhalt: 40-mal eine einzelne Eingabe (GROUNDTUNNEL_MAX_MB)."""
    return 40 * max_bytes()


def dateien(wurzel: Path) -> list[Path]:
    """Alle Dateien des Projekts; halb geschriebene (.tmp) und Verknuepfungen nicht."""
    out = []
    for teil in TEILE:
        p = wurzel / teil
        kandidaten = sorted(p.rglob("*")) if p.is_dir() else [p]
        out += [q for q in kandidaten if q.is_file() and not q.is_symlink() and q.suffix != ".tmp"]
    return out


def uebersicht(ap: Arbeitsplatz) -> dict:
    """Was die Projektdatei enthielte, und was im Arbeitsordner liegt, aber nicht zum Projekt gehoert."""
    da = dateien(ap.wurzel)
    fremd = sorted(p.name for p in ap.wurzel.iterdir() if p.name not in TEILE and not p.name.startswith(".")) \
        if ap.wurzel.is_dir() else []
    return {"dateien": len(da), "bytes": sum(p.stat().st_size for p in da), "nicht_dabei": fremd, "frei": not da}


def dateiname(ap: Arbeitsplatz) -> str:
    code = str(pj.laden(ap.wurzel, ap.w).wert("projekt_code") or "projekt")
    return f"{re.sub(r'[^\w.-]+', '_', code).strip('._') or 'projekt'}_{datetime.now().date().isoformat()}.groundtunnel.zip"


def sichern(ap: Arbeitsplatz, ziel: Path) -> dict:
    """Schreibt die Projektdatei nach `ziel`; die Liste nennt die Pruefsumme genau der Bytes, die im ZIP stehen."""
    quellen = dateien(ap.wurzel)
    if not quellen:
        raise ProjektdateiFehler("Der Arbeitsordner ist leer: es gibt noch kein Projekt zu sichern")
    liste = {"projektdatei": FORMAT, "app": "ground-tunnel", "version": __version__, "woerterbuch": ap.w.kennung,
             "projekt": pj.laden(ap.wurzel, ap.w).wert("projekt_code") or "",
             "gesichert": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"), "dateien": []}
    with zipfile.ZipFile(ziel, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for q in quellen:
            name = q.relative_to(ap.wurzel).as_posix()
            if pfad_unsicher(name):
                raise ProjektdateiFehler(f"Dateiname nicht übertragbar: {name!r}")
            zeit, summe, n = q.stat().st_mtime_ns, hashlib.sha256(), 0
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            with open(q, "rb") as ein, z.open(info, "w", force_zip64=True) as aus:
                while block := ein.read(BLOCK):
                    aus.write(block)
                    summe.update(block)
                    n += len(block)
            liste["dateien"].append({"path": name, "bytes": n, "sha256": summe.hexdigest(), "geaendert_ns": zeit})
        z.writestr(LISTE, json.dumps(liste, ensure_ascii=False, indent=1) + "\n")
    return liste


# --- Oeffnen ----------------------------------------------------------------------------------------------------------
def _liste_lesen(z: zipfile.ZipFile) -> dict:
    infos = [i for i in z.infolist() if not i.is_dir()]
    namen = [i.filename for i in infos]
    if LISTE not in namen:
        raise ProjektdateiFehler("keine Projektdatei von GroundTunnel (ground-project.json fehlt)"
                                 + ("; das ist ein Paket: im Schritt Baugrund übernehmen" if "ground-package.json" in namen else ""))
    if z.getinfo(LISTE).file_size > 50 * 1024 * 1024:
        raise ProjektdateiFehler("ground-project.json ist zu groß")
    try:
        liste = json.loads(z.read(LISTE).decode("utf-8"))
        eintraege = {str(e["path"]): (int(e["bytes"]), str(e["sha256"]), int(e.get("geaendert_ns") or 0)) for e in liste["dateien"]}
        format_ = str(liste["projektdatei"])
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise ProjektdateiFehler(f"ground-project.json nicht lesbar: {e}") from e
    if format_.rsplit(".", 1)[0] != FORMAT.rsplit(".", 1)[0]:
        raise ProjektdateiFehler(f"Format {format_} kennt diese Version nicht ({FORMAT}); gesichert mit GroundTunnel "
                                 f"{liste.get('version', '?')}, hier läuft {__version__}")
    befunde = [f"unsicherer Pfad: {i.filename!r}" for i in infos if pfad_unsicher(i.filename) or stat.S_ISLNK(i.external_attr >> 16)]
    befunde += [f"gehört nicht in ein Projekt: {n}" for n in namen if n != LISTE and n.split("/")[0] not in TEILE]
    if len({n.casefold() for n in namen}) != len(namen):
        befunde.append("Dateien doppelt im ZIP")
    befunde += [f"fehlt: {n}" for n in sorted(set(eintraege) - set(namen))]
    befunde += [f"nicht in der Liste: {n}" for n in sorted(set(namen) - set(eintraege) - {LISTE})]
    befunde += [f"Größe passt nicht: {i.filename}" for i in infos if i.filename in eintraege and i.file_size != eintraege[i.filename][0]]
    if befunde:
        raise ProjektdateiFehler(*befunde[:20])
    return liste | {"_eintraege": eintraege}


def _entpacken(z: zipfile.ZipFile, eintraege: dict, ziel: Path) -> None:
    verschieden = []
    for name, (groesse, soll, zeit) in eintraege.items():
        p = ziel / name
        p.parent.mkdir(parents=True, exist_ok=True)
        summe, n = hashlib.sha256(), 0
        with z.open(name) as ein, open(p, "wb") as aus:
            while block := ein.read(BLOCK):
                n += len(block)
                if n > groesse:                                    # mehr, als das Verzeichnis des ZIP nennt
                    break
                summe.update(block)
                aus.write(block)
        if n != groesse or summe.hexdigest() != soll:
            verschieden.append(name)
        if zeit > 0:                                               # die Reihenfolge gleich alter Eingaben haengt daran
            os.utime(p, ns=(zeit, zeit))
    if verschieden:
        raise ProjektdateiFehler(*(f"verändert oder beschädigt (Prüfsumme): {n}" for n in verschieden[:20]))


def _verweise_pruefen(ordner: Path) -> None:
    """Pfade, die in den JSON-Dateien stehen, muessen im Projekt bleiben: eine fremde Projektdatei darf nicht auf andere
    Dateien dieses Rechners zeigen."""
    erlaubt = ENDUNGEN_EXCEL | ENDUNGEN_TEXT | {".pdf"}
    befunde = []
    for p in sorted((ordner / "eingaben").glob("*/*.json")):
        if re.fullmatch(r"[0-9a-f]{64}", p.stem):
            endung = json.loads(p.read_text(encoding="utf-8")).get("endung")
            if endung not in erlaubt or not p.with_suffix(endung).is_file():
                befunde.append(f"Eingabe ohne ihre Datei: {p.relative_to(ordner).as_posix()}")
    for p in sorted((ordner / "baugrundmodell").glob("*/pruefung.json")):
        pr = json.loads(p.read_text(encoding="utf-8"))
        m = pr.get("manifest") or {}
        pfade = [pr.get("ordner"), *(f.get("path") for f in m.get("files", [])),
                 *(e.get("manifest") for e in m.get("inherits", []) if not str(e.get("manifest")).lower().startswith(("http://", "https://")))]
        if pr.get("id") != p.parent.name or any(pfad_unsicher(x) for x in pfade):
            befunde.append(f"Paket verweist aus dem Projekt hinaus: {p.relative_to(ordner).as_posix()}")
    if befunde:
        raise ProjektdateiFehler(*befunde[:20])


def _belegt(wurzel: Path) -> list[str]:
    da = {p.relative_to(wurzel).parts[0] for p in dateien(wurzel)}
    return [t for t in TEILE if t in da]


def oeffnen(quelle: Path | BinaryIO, wurzel: Path | str, w: Woerterbuch) -> dict:
    """Prueft die Projektdatei und legt ihren Inhalt in den Arbeitsordner `wurzel`, der kein Projekt halten darf."""
    wurzel = Path(wurzel)
    if belegt := _belegt(wurzel):
        raise ProjektdateiFehler(f"Der Arbeitsordner hält schon ein Projekt ({', '.join(belegt)}); es wird nicht überschrieben")
    try:
        archiv = zipfile.ZipFile(quelle)
    except (zipfile.BadZipFile, OSError) as e:
        raise ProjektdateiFehler(f"kein lesbares ZIP: {e}") from e
    neu = not wurzel.exists()
    wurzel.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".oeffnen-", dir=wurzel))    # derselbe Datentraeger: am Ende nur umbenennen
    fertig = False
    try:
        with archiv:
            liste = _liste_lesen(archiv)
            umfang = sum(n for n, _, _ in liste["_eintraege"].values())
            if umfang > max_entpackt():
                raise ProjektdateiFehler(f"entpackt größer als {max_entpackt() // BLOCK} MB (GROUNDTUNNEL_MAX_MB)")
            if umfang > shutil.disk_usage(wurzel).free:
                raise ProjektdateiFehler(f"zu wenig Platz: das Projekt braucht {umfang // BLOCK + 1} MB")
            _entpacken(archiv, liste["_eintraege"], tmp)
        _verweise_pruefen(tmp)
        probe = Arbeitsplatz(tmp, w)                               # lesen, wie es die Seite tut, bevor es gilt
        probe.stand()
        code, veraltet = pj.laden(tmp, w).wert("projekt_code") or "", ablauf.veraltet(probe)
        _hinlegen(tmp, wurzel)
        fertig = True
    except ProjektdateiFehler:
        raise
    except pj.ProjektFehler as e:
        raise ProjektdateiFehler(*e.befunde) from e
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError, EOFError, OSError) as e:
        raise ProjektdateiFehler(f"ZIP nicht lesbar: {e}") from e
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise ProjektdateiFehler(f"Inhalt nicht lesbar: {type(e).__name__}: {e}") from e
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        if neu and not fertig and not any(wurzel.iterdir()):
            wurzel.rmdir()
    hinweise = []
    if (liste.get("version"), liste.get("woerterbuch")) != (__version__, w.kennung):
        hinweise.append(f"gesichert mit GroundTunnel {liste.get('version', '?')} ({liste.get('woerterbuch', '?')}), hier läuft "
                        f"{__version__} ({w.kennung})")
    if veraltet:
        hinweise.append("die Auswertung ist gespeichert, wie sie war; sie passt nicht mehr zu Eingaben oder Version: neu auswerten")
    return {"projekt": code, "gesichert": str(liste.get("gesichert", "")), "version": str(liste.get("version", "")),
            "dateien": len(liste["_eintraege"]), "bytes": umfang, "veraltet": veraltet, "hinweise": hinweise}


def _hinlegen(tmp: Path, wurzel: Path) -> None:
    """Die Teile an ihren Platz umbenennen; scheitert einer, kommen die schon gelegten wieder weg."""
    if belegt := _belegt(wurzel):                                  # inzwischen hat jemand etwas hochgeladen
        raise ProjektdateiFehler(f"Der Arbeitsordner hält schon ein Projekt ({', '.join(belegt)}); es wird nicht überschrieben")
    gelegt: list[Path] = []
    try:
        for teil in TEILE:
            if (tmp / teil).exists():
                ziel = wurzel / teil
                if ziel.is_dir():
                    _leere_entfernen(ziel)
                os.replace(tmp / teil, ziel)
                gelegt.append(ziel)
    except OSError as e:
        for p in gelegt:
            shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
        raise ProjektdateiFehler(f"Ablegen im Arbeitsordner gescheitert: {e}") from e


def _leere_entfernen(ordner: Path) -> None:
    """Entfernt einen Ordner, der nur leere Ordner haelt; mit einer Datei darin scheitert rmdir (nichts geht verloren)."""
    for p in sorted((q for q in ordner.rglob("*") if q.is_dir()), key=lambda q: -len(q.parts)):
        p.rmdir()
    ordner.rmdir()
