"""Uebergabepaket der Ground Family (ground-package/0.1): Manifest bauen, schreiben und pruefen (docs/04).

Jede App endet mit einem ground-package.json neben ihren Dateien; die naechste App prueft es gegen das Schema und
die Version des Woerterbuchs, bevor sie anfaengt. Ein Paket erbt die vorigen (inherits) mit deren sha256.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import jsonschema

from . import APP, WURZEL
from .woerterbuch import Woerterbuch, standard

PAKET = "ground-package/0.1"
MANIFEST = "ground-package.json"
SCHEMA = WURZEL / "schemas" / "ground-package-0.1.schema.json"
APPS = ("ground-model", "ground-analysis", "ground-tunnel", "ground-ml", "ground-twin")


class PaketFehler(ValueError):
    """Das Manifest ist ungueltig; die Befunde stehen in .befunde."""

    def __init__(self, befunde: list[str]):
        super().__init__("; ".join(befunde))
        self.befunde = befunde


def sha256_datei(pfad: Path | str) -> str:
    h = hashlib.sha256()
    with open(pfad, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


@lru_cache(maxsize=1)
def _schema() -> dict:
    return json.loads(SCHEMA.read_text(encoding="utf-8"))


def woerterbuch_passt(kennung: str, woerterbuch: Woerterbuch) -> bool:
    """Passt ein Paket mit ground-dict@<major>.<minor> zu dieser Version des Woerterbuchs?

    Unter 1.0 kann jede Nebenversion brechen: major und minor gleich. Ab 1.0 gleiche Hauptversion und das Paket
    nicht neuer als das Woerterbuch der App (neue Groessen kommen nur hinzu, docs/03 §5).
    """
    try:
        major, minor = (int(x) for x in kennung.split("@", 1)[1].split(".")[:2])
    except (IndexError, ValueError):
        return False
    w_major, w_minor = (int(x) for x in woerterbuch.version.split(".")[:2])
    if major == 0 or w_major == 0:
        return (major, minor) == (w_major, w_minor)
    return major == w_major and minor <= w_minor


def pruefen(manifest: dict, ordner: Path | str | None = None, woerterbuch: Woerterbuch | None = None) -> list[str]:
    """Befunde zum Manifest (leer = gueltig).

    Schema, Zeitpunkt, Version des Woerterbuchs; mit dem Ordner des Pakets ausserdem: jede Datei vorhanden und ihre
    sha256 gleich, jedes geerbte Manifest mit seiner sha256 (sofern es lokal liegt).
    """
    validator = jsonschema.Draft202012Validator(_schema())
    befunde = [f"Schema: {'/'.join(map(str, e.absolute_path)) or '(Wurzel)'}: {e.message}"
               for e in sorted(validator.iter_errors(manifest), key=lambda e: list(map(str, e.absolute_path)))]
    if befunde:
        return befunde
    try:
        erstellt = datetime.fromisoformat(manifest["created"].replace("Z", "+00:00"))
        if erstellt.tzinfo is None:
            befunde.append("created: ohne Zeitzone")
    except ValueError:
        befunde.append(f"created: kein Zeitpunkt nach ISO 8601: {manifest['created']!r}")
    w = woerterbuch or standard()
    if not woerterbuch_passt(manifest["dictionary"], w):
        befunde.append(f"dictionary: {manifest['dictionary']} passt nicht zu ground-dict {w.version}")
    if manifest["from"] == manifest["next"]:
        befunde.append("next: gleich from")
    for f in manifest["files"]:
        if "thema" in f and f["thema"] not in {t.id for t in w.themen}:
            befunde.append(f"files/{f['path']}: unbekanntes Thema {f['thema']!r}")
    if ordner is not None:
        basis = Path(ordner)
        for f in manifest["files"]:
            p = basis / f["path"]
            if not p.is_file():
                befunde.append(f"files/{f['path']}: fehlt")
            elif "sha256" in f and sha256_datei(p) != f["sha256"]:
                befunde.append(f"files/{f['path']}: sha256 stimmt nicht")
        for e in manifest["inherits"]:
            if e["manifest"].lower().startswith(("http://", "https://")):
                continue  # entfernte Pakete prueft die App, die sie holt; hier gibt es kein Netz (GT10)
            if (e["manifest"].startswith("/") or "\\" in e["manifest"] or ".." in Path(e["manifest"]).parts
                    or e["manifest"][1:2] == ":"):
                befunde.append(f"inherits: unsicherer Pfad {e['manifest']!r}")      # nie ausserhalb des Pakets lesen
                continue
            p = basis / e["manifest"]
            if not p.is_file():
                befunde.append(f"inherits/{e['manifest']}: fehlt")
            elif sha256_datei(p) != e["sha256"]:
                befunde.append(f"inherits/{e['manifest']}: sha256 stimmt nicht")
    return befunde


def manifest(projekt: str, dateien: list[dict], *, crs: str, weiter: str | None = "ground-ml",
             vertical_crs: str | None = None, chainage_axis: str | None = None, erbt: list[dict] | None = None,
             woerterbuch: Woerterbuch | None = None, erstellt: datetime | None = None) -> dict:
    """Manifest eines Pakets von GroundTunnel (from = ground-tunnel)."""
    m: dict = {
        "package": PAKET,
        "project": projekt,
        "from": APP,
        "next": weiter,
        "dictionary": (woerterbuch or standard()).kennung,
        "crs": crs,
    }
    if vertical_crs:
        m["vertical_crs"] = vertical_crs
    if chainage_axis:
        m["chainage_axis"] = chainage_axis
    m["created"] = (erstellt or datetime.now(timezone.utc)).isoformat(timespec="seconds").replace("+00:00", "Z")
    m["files"] = dateien
    m["inherits"] = erbt or []
    return m


def datei_eintrag(ordner: Path | str, pfad: str, typ: str, *, thema: str | None = None,
                  zeilen: int | None = None) -> dict:
    """Eintrag fuer files[] mit sha256 der Datei im Paketordner."""
    e: dict = {"path": pfad, "type": typ}
    if thema:
        e["thema"] = thema
    e["sha256"] = sha256_datei(Path(ordner) / pfad)
    if zeilen is not None:
        e["rows"] = zeilen
    return e


def schreiben(m: dict, ordner: Path | str) -> Path:
    """Prueft das Manifest gegen den Ordner und schreibt es atomar als ground-package.json."""
    befunde = pruefen(m, ordner)
    if befunde:
        raise PaketFehler(befunde)
    ziel = Path(ordner) / MANIFEST
    fd, tmp = tempfile.mkstemp(dir=ziel.parent, prefix=".manifest-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, ziel)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return ziel


def lesen(pfad: Path | str, pruefe: bool = True) -> dict:
    """Liest ein Manifest; mit pruefe=True nur, wenn es gueltig ist (sonst PaketFehler mit den Befunden)."""
    p = Path(pfad)
    if p.is_dir():
        p = p / MANIFEST
    m = json.loads(p.read_text(encoding="utf-8"))
    if pruefe:
        befunde = pruefen(m, p.parent)
        if befunde:
            raise PaketFehler(befunde)
    return m
