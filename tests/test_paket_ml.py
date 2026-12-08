"""Paket fuer GroundML (docs/04 §5, GT24): der letzte Lauf als ground-package/0.1 mit Ringtabelle, Bohrungsfenstern,
Bericht und dem Paket aus GroundModel als Erbe (Pruefstand der Bohrungen); ohne Lauf keins, nie ein halbes Paket."""
from __future__ import annotations

import io
import json
import zipfile

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from groundtunnel import ablauf, p00, paket as pk, paket_ml
from groundtunnel import projekt as pj
from groundtunnel.__main__ import main
from groundtunnel.arbeitsplatz import Arbeitsplatz
from groundtunnel.demo import vorschlag_uebernehmen
from groundtunnel.server import app_bauen
from groundtunnel.woerterbuch import standard

OHNE_BAUGRUND = ("bohrungen", "bohrprofile", "sondierungen")


@pytest.fixture(scope="module")
def gerechnet(tmp_path_factory):
    """P00 mit den Bohrungen aus dem Paket von GroundModel (B2 ungeprueft), gerechnet."""
    wurzel = tmp_path_factory.mktemp("ml") / "arbeit"
    w = standard()
    ap = Arbeitsplatz(wurzel, w)
    pj.speichern(ap.wurzel, pj.pruefen(p00.PROJEKT, p00.AUSWERTUNG, w), w)
    for thema, (name, daten) in p00.dateien().items():
        if thema not in OHNE_BAUGRUND:
            vorschlag_uebernehmen(ap, thema, name, p00.tbm_csv(je_ring=4) if thema == "tbm_sensoren" else daten)
    c = TestClient(app_bauen(wurzel))
    dateien = p00.groundmodel_paket()
    r = c.post("/api/baugrundmodell/dateien",
               data={"pfade": json.dumps(list(dateien)), "quelle": "http://localhost:8500/paket/x/ground-package.json"},
               files=[("dateien", (pfad.rsplit("/", 1)[-1], dateien[pfad])) for pfad in dateien])
    assert r.status_code == 200 and r.json()["gueltig"], r.text
    ablauf.auswerten(ap)
    return ap


def test_paket_ist_gueltig_mit_themen_und_erbe(gerechnet, tmp_path):
    e = paket_ml.schreiben(gerechnet, tmp_path / "ml")
    m = e["manifest"]
    assert (m["from"], m["next"], m["project"], m["crs"]) == ("ground-tunnel", "ground-ml", "p00", "EPSG:25832")
    assert pk.pruefen(m, tmp_path / "ml") == []
    themen = {f.get("thema"): f for f in m["files"]}
    assert set(themen) == {"ringtabelle", "bohrungsfenster", None}
    ringe = pd.read_parquet(tmp_path / "ml" / themen["ringtabelle"]["path"])
    fenster = pd.read_parquet(tmp_path / "ml" / themen["bohrungsfenster"]["path"])
    assert themen["ringtabelle"]["rows"] == len(ringe) > 0 and themen["bohrungsfenster"]["rows"] == len(fenster) > 0
    assert {"ortsbrust_einheit", "laengsschnitt_einheit", "ausschluss", "halbbreite"} <= set(fenster.columns)
    # das Paket aus GroundModel reist mit: Manifest, herkunft.json (B2 ungeprueft) und seine Tabellen
    assert [(i["manifest"], i["from"]) for i in m["inherits"]] == [("geerbt/ground-model/ground-package.json", "ground-model")]
    erbe = tmp_path / "ml" / "geerbt" / "ground-model"
    em = json.loads((erbe / pk.MANIFEST).read_text(encoding="utf-8"))
    assert pk.pruefen(em, erbe) == []
    herkunft = json.loads((erbe / "herkunft.json").read_text(encoding="utf-8"))
    assert herkunft["bohrungen"]["B2"]["geprueft"] is False
    assert e["hinweise"] == []


def test_ohne_lauf_kein_paket_und_ziel_muss_leer_sein(tmp_path, gerechnet):
    leer = Arbeitsplatz(tmp_path / "leer", standard())
    with pytest.raises(paket_ml.PaketMlFehler, match="erst auswerten"):
        paket_ml.schreiben(leer, tmp_path / "a")
    belegt = tmp_path / "belegt"
    belegt.mkdir()
    (belegt / "x.txt").write_text("x", encoding="utf-8")
    with pytest.raises(paket_ml.PaketMlFehler, match="nicht leer"):
        paket_ml.schreiben(gerechnet, belegt)
    assert sorted(p.name for p in tmp_path.iterdir() if p.name.startswith(".")) == []      # kein halbes Paket


def test_ohne_paket_aus_groundmodel_ein_hinweis(tmp_path):
    ap = Arbeitsplatz(tmp_path / "arbeit", standard())
    pj.speichern(ap.wurzel, pj.pruefen(p00.PROJEKT, p00.AUSWERTUNG, ap.w), ap.w)
    for thema, (name, daten) in p00.dateien().items():
        vorschlag_uebernehmen(ap, thema, name, p00.tbm_csv(je_ring=4) if thema == "tbm_sensoren" else daten)
    ablauf.auswerten(ap)
    e = paket_ml.schreiben(ap, tmp_path / "ml")
    assert e["manifest"]["inherits"] == [] and any("Prüfstand" in h for h in e["hinweise"])


def test_route_gibt_zip_und_409_ohne_lauf(gerechnet, tmp_path):
    r = TestClient(app_bauen(gerechnet.wurzel)).get("/api/paket/ground-ml")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert 'filename="p00_ground-ml.zip"' in r.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        namen = set(z.namelist())
        m = json.loads(z.read(pk.MANIFEST))
    assert {pk.MANIFEST, "tabellen/ringtabelle.parquet", "tabellen/bohrungsfenster.parquet", "bericht.json",
            "geerbt/ground-model/ground-package.json", "geerbt/ground-model/herkunft.json"} <= namen
    assert m["next"] == "ground-ml"
    r = TestClient(app_bauen(tmp_path / "leer")).get("/api/paket/ground-ml")
    assert r.status_code == 409 and "erst auswerten" in r.json()["detail"]


def test_kommandozeile(gerechnet, tmp_path, capsys):
    assert main(["paket-ml", "--arbeit", str(gerechnet.wurzel), "--ziel", str(tmp_path / "ml")]) == 0
    aus = capsys.readouterr().out
    assert "von ground-tunnel für ground-ml" in aus and "1 geerbt" in aus and "groundml lernen" in aus
    assert main(["paket-ml", "--arbeit", str(gerechnet.wurzel), "--ziel", str(tmp_path / "ml")]) == 2


@pytest.mark.parametrize("code, kennung", [("P00", "p00"), ("U5 Süd / Los 2", "u5-sued-los-2"), ("", "projekt"),
                                           ("Straße_A.1", "strasse_a.1")])
def test_projekt_kennung(code, kennung):
    assert paket_ml.projekt_kennung(code) == kennung
