"""Uebergabepaket ground-package/0.1 (docs/04): Schema, Woerterbuch, Dateien, Erbe."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from groundtunnel import WURZEL, paket as pk
from groundtunnel.woerterbuch import standard

ZEIT = datetime(2026, 12, 5, 15, 0, tzinfo=timezone.utc)


@pytest.fixture
def ordner(tmp_path: Path) -> Path:
    (tmp_path / "ringe.parquet").write_bytes(b"synthetisch")
    (tmp_path / "bericht.json").write_text("{}", encoding="utf-8")
    return tmp_path


def _m(ordner: Path, **kw) -> dict:
    dateien = [pk.datei_eintrag(ordner, "ringe.parquet", "Thema", thema="ringbau", zeilen=3),
               pk.datei_eintrag(ordner, "bericht.json", "Bericht")]
    return pk.manifest("demo-tunnel", dateien, crs="EPSG:25832", vertical_crs="EPSG:7837",
                       chainage_axis="achse-1", erstellt=ZEIT, **kw)


def test_manifest_schreiben_und_lesen(ordner):
    m = _m(ordner)
    assert m["from"] == "ground-tunnel" and m["next"] == "ground-ml" and m["dictionary"] == "ground-dict@0.11"
    assert m["created"] == "2026-12-05T15:00:00Z"
    p = pk.schreiben(m, ordner)
    assert p.name == "ground-package.json" and pk.lesen(ordner) == m


def test_beispiel_der_doku_ist_gueltig():
    """Das Beispiel in docs/04 bleibt gueltig (Schema und Woerterbuch)."""
    text = (WURZEL / "docs" / "04_ground_package.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```json\n(.*?)```", text, re.S)
    assert blocks
    for b in blocks:
        assert pk.pruefen(json.loads(b)) == []


@pytest.mark.parametrize("aendern,befund", [
    (lambda m: m.update(package="ground-package/0.2"), "Schema"),
    (lambda m: m.update(crs="25832"), "Schema"),
    (lambda m: m.update(project="Demo Tunnel"), "Schema"),
    (lambda m: m.update(next="ground-cloud"), "Schema"),
    (lambda m: m["files"][0].update(path="../geheim.csv"), "Schema"),
    (lambda m: m["files"][0].update(path="/etc/passwd"), "Schema"),
    (lambda m: m.update(created="gestern"), "created"),
    (lambda m: m.update(created="2026-12-05T15:00:00"), "ohne Zeitzone"),
    (lambda m: m.update(dictionary="ground-dict@0.1"), "passt nicht"),
    (lambda m: m.update(next="ground-tunnel"), "gleich from"),
    (lambda m: m["files"][0].update(thema="wetter"), "unbekanntes Thema"),
    (lambda m: m["files"].append({"path": "fehlt.json", "type": "Bericht"}), "fehlt"),
    (lambda m: m["files"][0].update(sha256="0" * 64), "sha256 stimmt nicht"),
    (lambda m: m["inherits"].append({"manifest": "modell/ground-package.json", "sha256": "0" * 64}), "fehlt"),
])
def test_pruefung_greift(ordner, aendern, befund):
    m = _m(ordner)
    aendern(m)
    befunde = pk.pruefen(m, ordner)
    assert any(befund in b for b in befunde), befunde
    with pytest.raises(pk.PaketFehler):
        pk.schreiben(m, ordner)


def test_erbe_mit_sha256(ordner):
    modell = ordner / "modell"
    modell.mkdir()
    (modell / "model.ifc").write_text("ISO-10303-21;", encoding="utf-8")
    vorgaenger = {"package": pk.PAKET, "project": "demo-tunnel", "from": "ground-model", "next": "ground-tunnel",
                  "dictionary": "ground-dict@0.11", "crs": "EPSG:25832", "created": "2026-12-01T10:00:00Z",
                  "files": [pk.datei_eintrag(modell, "model.ifc", "IFC4X3")], "inherits": []}
    (modell / "ground-package.json").write_text(json.dumps(vorgaenger), encoding="utf-8")
    assert pk.lesen(modell) == vorgaenger
    erbe = [{"manifest": "modell/ground-package.json", "from": "ground-model",
             "sha256": pk.sha256_datei(modell / "ground-package.json")}]
    assert pk.pruefen(_m(ordner, erbt=erbe), ordner) == []
    erbe_fern = [{"manifest": "https://example.org/pakete/ground-package.json", "sha256": "a" * 64}]
    assert pk.pruefen(_m(ordner, erbt=erbe_fern), ordner) == []


@pytest.mark.parametrize("kennung,ok", [
    ("ground-dict@0.11", True), ("ground-dict@0.11.7", True), ("ground-dict@0.10", False), ("ground-dict@0.12", False), ("ground-dict@1.0", False),
    ("ground-dict", False),
])
def test_woerterbuch_passt_unter_1(kennung, ok):
    assert pk.woerterbuch_passt(kennung, standard()) is ok


def test_woerterbuch_passt_ab_1():
    class W:
        version = "1.3.0"
    assert pk.woerterbuch_passt("ground-dict@1.2", W) and pk.woerterbuch_passt("ground-dict@1.3", W)
    assert not pk.woerterbuch_passt("ground-dict@1.4", W) and not pk.woerterbuch_passt("ground-dict@2.0", W)
