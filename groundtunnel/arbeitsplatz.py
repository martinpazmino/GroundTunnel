"""Arbeitsplatz eines Projekts: Eingaben, Ergebnisse, Zuordnungsprofile, Pakete des Baugrundmodells (docs/02 §8).

Ordner aus GROUNDTUNNEL_ARBEIT (Standard ./arbeit; nie im Repository, GT7):

    eingaben/<thema>/<sha256>.<endung>   die hochgeladene Datei, unveraendert
    eingaben/<thema>/<sha256>.json       Name, Groesse, Zeitpunkt
    ergebnisse/<thema>/<sha256>.*        Parquet, CSV, Bericht der Uebernahme
    zuordnung/<thema>/<signatur>.json    Zuordnungsprofile (je Kopfsignatur einer Datei)
    baugrundmodell/<sha256>/             entpacktes Paket aus Ground Model + pruefung.json

Dateinamen der Nutzerin werden nie als Pfad benutzt: jede Datei heisst nach ihrer sha256.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import zipfile
import zlib
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from . import paket as pk
from .einlesen import ENDUNGEN_EXCEL, ENDUNGEN_TEXT, Rohtabelle, sha256_bytes
from .normalisieren import Ergebnis, schreiben
from .woerterbuch import Woerterbuch
from .zuordnung import Zuordnung, signatur

ID = re.compile(r"^[0-9a-f]{64}$")
PROFIL = "groundtunnel-zuordnung/0.1"


class ArbeitsplatzFehler(ValueError):
    """Ungueltige Anfrage an den Arbeitsplatz (unbekanntes Thema, falsche Id, zu gross, unsicheres ZIP)."""


def max_bytes() -> int:
    return int(float(os.environ.get("GROUNDTUNNEL_MAX_MB", "200")) * 1024 * 1024)


def standard_wurzel() -> Path:
    return Path(os.environ.get("GROUNDTUNNEL_ARBEIT", "arbeit"))


def pfad_unsicher(name: object) -> bool:
    """Ein relativer Pfad aus einem fremden ZIP oder Manifest, der aus seinem Ordner herausfuehren koennte."""
    return (not isinstance(name, str) or not name or name.startswith("/") or "\\" in name or "\0" in name
            or ".." in name.split("/") or re.match(r"^[A-Za-z]:", name) is not None)


def _jetzt() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _json_schreiben(pfad: Path, daten: dict) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    tmp = pfad.with_suffix(pfad.suffix + ".tmp")
    tmp.write_text(json.dumps(daten, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, pfad)


class Arbeitsplatz:
    def __init__(self, wurzel: Path | str, w: Woerterbuch):
        self.wurzel = Path(wurzel)
        self.w = w

    # --- Pruefungen der Anfrage -------------------------------------------------------------------------------
    def _thema(self, thema: str) -> str:
        if thema not in {t.id for t in self.w.themen if t.ist_tabelle}:
            raise ArbeitsplatzFehler(f"unbekanntes Thema {thema!r}")
        return thema

    @staticmethod
    def _id(id: str) -> str:
        if not ID.match(id):
            raise ArbeitsplatzFehler("ungültige Datei-Id")
        return id

    # --- Eingaben ---------------------------------------------------------------------------------------------
    def eingabe_speichern(self, thema: str, name: str, daten: bytes) -> str:
        self._thema(thema)
        endung = Path(name).suffix.lower()
        erlaubt = ENDUNGEN_EXCEL | ENDUNGEN_TEXT | ({".pdf"} if "pdf" in self.w.thema(thema).formate else set())
        if endung not in erlaubt:
            raise ArbeitsplatzFehler(f"Format {endung or '(ohne Endung)'} wird nicht gelesen "
                                     f"({', '.join(sorted(e.lstrip('.') for e in erlaubt))})")
        if len(daten) > max_bytes():
            raise ArbeitsplatzFehler(f"Datei größer als {max_bytes() // (1024 * 1024)} MB (GROUNDTUNNEL_MAX_MB)")
        id = sha256_bytes(daten)
        ordner = self.wurzel / "eingaben" / thema
        ordner.mkdir(parents=True, exist_ok=True)
        (ordner / f"{id}{endung}").write_bytes(daten)
        _json_schreiben(ordner / f"{id}.json", {"name": Path(name).name, "endung": endung, "bytes": len(daten),
                                                 "hochgeladen": _jetzt()})
        return id

    def eingabe_meta(self, thema: str, id: str) -> dict:
        p = self.wurzel / "eingaben" / self._thema(thema) / f"{self._id(id)}.json"
        if not p.is_file():
            raise FileNotFoundError(id)
        return json.loads(p.read_text(encoding="utf-8"))

    def eingabe(self, thema: str, id: str) -> tuple[bytes, dict]:
        meta = self.eingabe_meta(thema, id)
        return (self.wurzel / "eingaben" / thema / f"{id}{meta['endung']}").read_bytes(), meta

    def zwischenablage(self, thema: str, id: str, name: str) -> Path:
        """Ablage fuer Abgeleitetes einer Eingabe (Analyse und Bild eines PDF); wird mit ihr entfernt."""
        self.eingabe_meta(thema, id)
        return self.wurzel / "eingaben" / thema / f"{id}.{name}"

    def entfernen(self, thema: str, id: str) -> None:
        """Entfernt eine Eingabe mit ihrem Ergebnis und allem, was aus ihr abgeleitet ist (eine falsche Datei soll man
        loswerden koennen): auch Ergebnisse anderer Themen aus derselben Datei, z. B. Bohrungen aus einem Laengsschnitt.
        Ein abgeleitetes Ergebnis allein laesst sich ebenso entfernen."""
        try:
            meta = self.eingabe_meta(thema, id)
        except FileNotFoundError:
            if not self.ergebnis_pfade(thema, id)["bericht"].is_file():
                raise
            for p in self.ergebnis_pfade(thema, id).values():
                p.unlink(missing_ok=True)
            return
        abgeleitet = [p for t in self.w.themen if t.ist_tabelle and t.id != thema
                      and not (self.wurzel / "eingaben" / t.id / f"{id}.json").is_file()
                      for p in self.ergebnis_pfade(t.id, id).values()]
        for p in (self.wurzel / "eingaben" / thema / f"{id}{meta['endung']}",
                  self.wurzel / "eingaben" / thema / f"{id}.json",
                  *(self.wurzel / "eingaben" / thema).glob(f"{id}.*.*"),
                  *self.ergebnis_pfade(thema, id).values(), *abgeleitet):
            p.unlink(missing_ok=True)

    # --- Ergebnisse -------------------------------------------------------------------------------------------
    def ergebnis_pfade(self, thema: str, id: str) -> dict[str, Path]:
        o = self.wurzel / "ergebnisse" / self._thema(thema)
        id = self._id(id)
        return {"parquet": o / f"{id}.parquet", "csv": o / f"{id}.csv", "bericht": o / f"{id}.bericht.json"}

    def ergebnis_speichern(self, thema: str, id: str, e: Ergebnis) -> dict[str, Path]:
        self._id(id)
        return schreiben(e, self.wurzel / "ergebnisse" / self._thema(thema), id)

    def bericht(self, thema: str, id: str) -> dict | None:
        p = self.ergebnis_pfade(thema, id)["bericht"]
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None

    def ergebnisse(self, thema: str) -> list[tuple[str, dict, Path]]:
        """Uebernommene Eingaben eines Themas, aelteste zuerst: (Id, Bericht, Pfad der Parquet-Datei)."""
        o = self.wurzel / "ergebnisse" / self._thema(thema)
        out = []
        for b in sorted(o.glob("*.bericht.json")) if o.is_dir() else []:
            id = b.name.split(".")[0]
            pq = o / f"{id}.parquet"
            if ID.match(id) and pq.is_file():
                out.append((id, json.loads(b.read_text(encoding="utf-8")), pq))
        return sorted(out, key=lambda e: (e[1].get("erstellt") or "", e[2].stat().st_mtime))

    # --- Zuordnungsprofile ------------------------------------------------------------------------------------
    def profil_speichern(self, thema: str, tabelle: Rohtabelle, zuordnungen: list[Zuordnung]) -> Path:
        sig = signatur(tabelle)
        p = self.wurzel / "zuordnung" / self._thema(thema) / f"{sig}.json"
        _json_schreiben(p, {
            "profil": PROFIL, "thema": thema, "woerterbuch": self.w.kennung, "kopf_signatur": sig,
            "blatt": tabelle.blatt, "kopfzeile": tabelle.kopfzeile, "koepfe": [sp.kopf for sp in tabelle.spalten],
            "zuordnung": [{"spalte": z.spalte, "groesse": z.groesse, "einheit": z.einheit, "instanz": z.instanz,
                           **({"fehlwerte": list(z.fehlwerte)} if z.fehlwerte else {})}
                          for z in zuordnungen],
            "erstellt": _jetzt(),
        })
        return p

    def profil_finden(self, thema: str, tabelle: Rohtabelle) -> dict | None:
        """Profil derselben Kopfsignatur und derselben Woerterbuchversion; sonst None (dann neuer Vorschlag)."""
        p = self.wurzel / "zuordnung" / self._thema(thema) / f"{signatur(tabelle)}.json"
        if not p.is_file():
            return None
        profil = json.loads(p.read_text(encoding="utf-8"))
        eigene = {g.id for g in self.w.groessen(thema)}
        if profil.get("woerterbuch") != self.w.kennung or any(z["groesse"] not in eigene for z in profil["zuordnung"]):
            return None
        return profil

    # --- Baugrundmodell (Paket aus Ground Model) --------------------------------------------------------------
    def paket_uebernehmen(self, name: str, daten: bytes, adresse: str = "") -> dict:
        """Entpackt ein ZIP mit ground-package.json sicher und prueft es (docs/04 §2). adresse: die des Manifests,
        wenn die Seite das Paket mit ?pkg= abgeholt hat."""
        if Path(name).suffix.lower() != ".zip":
            raise ArbeitsplatzFehler("Baugrundmodell als ZIP mit ground-package.json")
        if len(daten) > max_bytes():
            raise ArbeitsplatzFehler(f"Datei größer als {max_bytes() // (1024 * 1024)} MB (GROUNDTUNNEL_MAX_MB)")
        id = sha256_bytes(daten)
        ziel = self.wurzel / "baugrundmodell" / id
        try:
            archiv = zipfile.ZipFile(BytesIO(daten))
        except zipfile.BadZipFile as e:
            raise ArbeitsplatzFehler(f"kein gültiges ZIP: {e}") from e
        with archiv:
            eintraege = [i for i in archiv.infolist() if not i.is_dir()]
            if sum(i.file_size for i in eintraege) > 4 * max_bytes():
                raise ArbeitsplatzFehler("ZIP entpackt zu groß")
            for i in eintraege:
                if stat.S_ISLNK(i.external_attr >> 16) or pfad_unsicher(i.filename):
                    raise ArbeitsplatzFehler(f"unsicherer Pfad im ZIP: {i.filename!r}")
            if ziel.exists():
                shutil.rmtree(ziel)
            ziel.mkdir(parents=True)
            try:
                for i in eintraege:
                    p = ziel / i.filename
                    p.parent.mkdir(parents=True, exist_ok=True)
                    with archiv.open(i) as quelle, open(p, "wb") as senke:
                        shutil.copyfileobj(quelle, senke)
            except (zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError, EOFError) as e:
                shutil.rmtree(ziel, ignore_errors=True)         # beschaedigt oder verschluesselt: nichts Halbes behalten
                raise ArbeitsplatzFehler(f"ZIP nicht lesbar: {e}") from e
        manifeste = sorted(ziel.rglob(pk.MANIFEST), key=lambda p: len(p.parts))
        if not manifeste:
            befunde, manifest, basis = ["ground-package.json fehlt im ZIP"], None, ziel
        else:
            basis = manifeste[0].parent
            try:
                manifest = json.loads(manifeste[0].read_text(encoding="utf-8"))
                befunde = pk.pruefen(manifest, basis, self.w)
            except ValueError as e:                             # kein JSON oder kein UTF-8
                manifest, befunde = None, [f"ground-package.json ist kein JSON: {e}"]
        pruefung = {"id": id, "name": Path(name).name, "uebernommen": _jetzt(), "gueltig": not befunde,
                    "befunde": befunde, "manifest": manifest, "quelle": adresse,
                    "ordner": str(basis.relative_to(ziel)) if basis != ziel else "."}
        _json_schreiben(ziel / "pruefung.json", pruefung)
        return pruefung

    def paket_entfernen(self, id: str) -> None:
        ziel = self.wurzel / "baugrundmodell" / self._id(id)
        if not ziel.is_dir():
            raise FileNotFoundError(id)
        shutil.rmtree(ziel)

    @staticmethod
    def _ruecklink(ordner: Path, pr: dict) -> str:
        """Adresse des Projekts in der App, die das Paket geschrieben hat (herkunft.json); nur http(s)."""
        f = next((f for f in (pr.get("manifest") or {}).get("files", []) if f.get("type") == "Herkunft"), None)
        pfad = ordner / pr.get("ordner", ".") / f["path"] if f else None
        try:
            link = json.loads(pfad.read_text(encoding="utf-8")).get("ruecklink", "") if pfad and pfad.is_file() else ""
        except json.JSONDecodeError:
            return ""
        return link if isinstance(link, str) and re.match(r"^https?://", link) else ""

    # --- Stand ------------------------------------------------------------------------------------------------
    def stand(self) -> dict:
        themen = {}
        for t in self.w.themen:
            if not t.ist_tabelle:
                continue
            liste = []
            ordner = self.wurzel / "eingaben" / t.id
            for meta_pfad in sorted(ordner.glob("*.json")) if ordner.is_dir() else []:
                id = meta_pfad.stem
                if not ID.match(id):
                    continue
                meta = json.loads(meta_pfad.read_text(encoding="utf-8"))
                b = self.bericht(t.id, id)
                liste.append({"id": id, "name": meta["name"], "bytes": meta["bytes"], "hochgeladen": meta["hochgeladen"],
                              "uebernommen": b is not None,
                              "zeilen": b["zeilen"] if b else None, "bereich": b["bereich"] if b else None,
                              "markierungen": b["markierungen"] if b else None,
                              "paket": b.get("quelle_paket") if b else None})
            # abgeleitete Ergebnisse: aus einer Datei eines anderen Themas (Bohrungen aus dem Laengsschnitt-PDF)
            erg = self.wurzel / "ergebnisse" / t.id
            for b_pfad in sorted(erg.glob("*.bericht.json")) if erg.is_dir() else []:
                id = b_pfad.name.split(".")[0]
                if not ID.match(id) or (ordner / f"{id}.json").is_file():
                    continue
                b = json.loads(b_pfad.read_text(encoding="utf-8"))
                liste.append({"id": id, "name": b.get("datei"), "bytes": None, "hochgeladen": b.get("erstellt") or "",
                              "uebernommen": True, "abgeleitet": b.get("quelle_pdf") or {"art": "abgeleitet"},
                              "zeilen": b.get("zeilen"), "bereich": b.get("bereich"),
                              "markierungen": b.get("markierungen")})
            themen[t.id] = sorted(liste, key=lambda e: e["hochgeladen"])
        pakete = []
        ordner = self.wurzel / "baugrundmodell"
        for p in sorted(ordner.glob("*/pruefung.json")) if ordner.is_dir() else []:
            pr = json.loads(p.read_text(encoding="utf-8"))
            m = pr["manifest"] or {}
            themen_ = pr.get("themen") or {}
            pakete.append({k: pr[k] for k in ("id", "name", "uebernommen", "gueltig", "befunde")}
                          | {"von": m.get("from"), "projekt": m.get("project"), "dateien": len(m.get("files", [])),
                             "crs": m.get("crs"), "quelle": pr.get("quelle", ""), "themen": themen_.get("themen", {}),
                             "hinweise": themen_.get("hinweise", []), "ruecklink": self._ruecklink(p.parent, pr)})
        themen["baugrundmodell"] = pakete
        return themen
