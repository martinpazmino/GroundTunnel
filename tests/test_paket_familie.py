"""Paket aus Ground Model (docs/04 §4, GT23): ?pkg= holt die Seite, der Server nimmt die Dateien, die Tabellen werden
Eingaben der Themen ohne Zuordnung, Ungepruefte markiert, ein neues Paket ersetzt das alte, Koordinaten nur im EPSG des
Projekts, Schichten einer Bohrung nur aus einer Quelle."""
from __future__ import annotations

import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from groundtunnel import ablauf, p00, paket as pk
from groundtunnel import projekt as pj
from groundtunnel.arbeitsplatz import Arbeitsplatz
from groundtunnel.demo import vorschlag_uebernehmen
from groundtunnel.server import app_bauen
from groundtunnel.woerterbuch import standard

OHNE_BAUGRUND = ("bohrungen", "bohrprofile", "sondierungen")


@pytest.fixture
def arbeit(tmp_path):
    """P00 ohne Bohrungen, Bohrprofile und Sondierungen: die kommen aus dem Paket."""
    w = standard()
    ap = Arbeitsplatz(tmp_path / "arbeit", w)
    pj.speichern(ap.wurzel, pj.pruefen(p00.PROJEKT, p00.AUSWERTUNG, w), w)
    for thema, (name, daten) in p00.dateien().items():
        if thema not in OHNE_BAUGRUND:
            vorschlag_uebernehmen(ap, thema, name, p00.tbm_csv(je_ring=4) if thema == "tbm_sensoren" else daten)
    return tmp_path / "arbeit"


def _senden(client, dateien: dict[str, bytes], quelle: str = "http://localhost:8500/paket/x/ground-package.json"):
    pfade = list(dateien)
    return client.post("/api/baugrundmodell/dateien", data={"pfade": json.dumps(pfade), "quelle": quelle},
                       files=[("dateien", (pfad.rsplit("/", 1)[-1], dateien[pfad])) for pfad in pfade])


def test_paket_wird_eingabe_der_themen_und_rechnet(arbeit):
    c = TestClient(app_bauen(arbeit))
    r = _senden(c, p00.groundmodel_paket())
    assert r.status_code == 200, r.text
    pr = r.json()
    assert pr["gueltig"] and pr["quelle"].endswith("/ground-package.json")
    themen = pr["themen"]["themen"]
    assert set(themen) == {"bohrungen", "bohrprofile", "sondierungen"}
    n_kopf = len(p00.BOHRUNGEN) + len(p00.SONDIERUNGEN)
    assert themen["bohrungen"]["zeilen"]["uebernommen"] == n_kopf
    # B2 ist in Ground Model ungeprueft: markiert im Kopf und in jeder seiner Schichten
    assert themen["bohrungen"]["markierungen"]["ungeprueft"] == {"bohrung_id": 1}
    assert themen["bohrprofile"]["markierungen"]["ungeprueft"]["bohrung_id"] >= 2

    stand = c.get("/api/stand").json()
    paket = stand["baugrundmodell"][0]
    assert paket["ruecklink"] == "http://localhost:8500/#/p00/modell" and paket["crs"] == "EPSG:25832"
    assert [d["name"] for d in stand["bohrungen"]] == ["Ground Model p00 · bohrungen.csv"]
    assert c.get("/api/info").json()["groundmodel"] == "http://localhost:8500"

    # Rechnen mit den Bohrungen aus dem Paket: Station aus den Koordinaten (Trasse), Schichten mit der Einheit
    ap = Arbeitsplatz(arbeit, standard())
    bericht = ablauf.auswerten(ap)
    assert bericht["bohrungen"] == bericht["bohrungen_mit_station"] == len(p00.BOHRUNGEN)
    b1 = _bohrung(ap, "B1")
    assert abs(b1["station"] - 1040.0) < 0.5 and "projiziert" in b1["quelle_station"]
    assert b1["ortsbrust_einheit"] in {name for name, *_ in p00.SCHICHTEN} | {"gemischt"}
    schichten = next(b for b in ablauf.gespeicherte_ansicht(ap)["bohrungen"] if b["id"] == "B1")["schichten"]
    assert {s[0] for s in schichten} <= {name for name, *_ in p00.SCHICHTEN}


def _bohrung(ap, kennung: str) -> dict:
    df = pd.read_csv(ablauf.datei(ap, "bohrungen.csv"))
    return df[df["bohrung_id"] == kennung].iloc[0].to_dict()


def test_neues_paket_ersetzt_das_alte_und_entfernen_raeumt_auf(arbeit):
    c = TestClient(app_bauen(arbeit))
    erstes = _senden(c, p00.groundmodel_paket(erstellt="2026-12-07T12:00:00+00:00")).json()
    zweites = _senden(c, p00.groundmodel_paket(erstellt="2026-12-07T13:00:00+00:00", ungeprueft=())).json()
    assert erstes["id"] != zweites["id"] and zweites["themen"]["ersetzt"] == [erstes["id"]]
    stand = c.get("/api/stand").json()
    assert [p["id"] for p in stand["baugrundmodell"]] == [zweites["id"]]
    assert len(stand["bohrungen"]) == len(stand["bohrprofile"]) == len(stand["sondierungen"]) == 1
    assert not stand["bohrungen"][0]["markierungen"]                     # jetzt alles geprueft
    weg = c.delete(f"/api/baugrundmodell/{zweites['id']}").json()
    assert {e["thema"] for e in weg["eingaben"]} == {"bohrungen", "bohrprofile", "sondierungen"}
    stand = c.get("/api/stand").json()
    assert stand["baugrundmodell"] == [] and stand["bohrungen"] == [] and stand["bohrprofile"] == []


def test_koordinaten_nur_im_epsg_des_projekts(arbeit):
    c = TestClient(app_bauen(arbeit))
    pr = _senden(c, p00.groundmodel_paket(crs="EPSG:25833")).json()
    assert any("EPSG:25833" in h and "nicht übernommen" in h for h in pr["themen"]["hinweise"])
    ap = Arbeitsplatz(arbeit, standard())
    df = pd.read_parquet(ap.ergebnisse("bohrungen")[0][2])
    assert "rechtswert" not in df.columns and df["gok_hoehe"].notna().all()


def test_lokales_paket_ohne_crs_ist_gueltig(arbeit):
    dateien = p00.groundmodel_paket(crs=None)
    assert pk.pruefen(json.loads(dateien["ground-package.json"]), None, standard()) == []
    c = TestClient(app_bauen(arbeit))
    pr = _senden(c, dateien).json()
    assert pr["gueltig"] and pr["themen"]["themen"]["bohrungen"]["zeilen"]["uebernommen"] > 0


def test_schichten_einer_bohrung_nur_aus_einer_quelle(arbeit):
    ap = Arbeitsplatz(arbeit, standard())
    name, daten = p00.dateien()["bohrprofile"]
    vorschlag_uebernehmen(ap, "bohrprofile", name, daten)                  # zuerst die Tabelle
    vorschlag_uebernehmen(ap, "bohrungen", *p00.dateien()["bohrungen"])
    c = TestClient(app_bauen(arbeit))
    assert _senden(c, p00.groundmodel_paket()).json()["gueltig"]
    ablauf.auswerten(ap)
    hinweise = str(_bohrung(ap, "B1")["hinweise"])
    assert "Schichten auch aus Ground Model p00 · bohrprofile.csv" in hinweise and "es gilt P00_bohrprofile.csv" in hinweise
    oben = [s[1] for s in next(b for b in ablauf.gespeicherte_ansicht(ap)["bohrungen"] if b["id"] == "B1")["schichten"]]
    assert oben == sorted(oben, reverse=True) and len(oben) == len(set(oben))   # eine Folge, nicht zwei uebereinander


def test_pfade_muessen_passen_und_sicher_sein(arbeit):
    c = TestClient(app_bauen(arbeit))
    r = c.post("/api/baugrundmodell/dateien", data={"pfade": json.dumps(["a", "b"])},
               files=[("dateien", ("a", b"x"))])
    assert r.status_code == 400 and "passen nicht" in r.json()["detail"]
    r = _senden(c, {"../boese.json": b"{}"})
    assert r.status_code == 400 and "unsicherer Pfad" in r.json()["detail"]
    r = c.post("/api/baugrundmodell/dateien", data={"pfade": "kein json"}, files=[("dateien", ("a", b"x"))])
    assert r.status_code == 400


def test_nicht_vergleichbares_koordinatensystem_wird_genannt(arbeit):
    c = TestClient(app_bauen(arbeit))
    pr = _senden(c, p00.groundmodel_paket()).json()
    assert not any("nicht verglichen" in h for h in pr["themen"]["hinweise"])   # beide nennen dasselbe: nichts zu sagen
    dateien = p00.groundmodel_paket()
    m = json.loads(dateien["ground-package.json"])
    m["crs"] = None                                                       # Koordinaten da, System nicht genannt
    dateien["ground-package.json"] = json.dumps(m).encode()
    pr = _senden(c, dateien).json()
    assert sum("das Paket nennt keines" in h for h in pr["themen"]["hinweise"]) == 1


def test_schlagzahlen_als_untergrenze_werden_genannt(arbeit):
    import hashlib
    dateien = p00.groundmodel_paket()
    h = json.loads(dateien["herkunft.json"])
    kennung = next(iter(h["sondierungen"]))
    h["sondierungen"][kennung]["zensiert"] = 3
    dateien["herkunft.json"] = json.dumps(h).encode()
    m = json.loads(dateien["ground-package.json"])
    for f in m["files"]:
        if f["path"] == "herkunft.json" and "sha256" in f:
            f["sha256"] = hashlib.sha256(dateien["herkunft.json"]).hexdigest()
    dateien["ground-package.json"] = json.dumps(m).encode()
    pr = _senden(TestClient(app_bauen(arbeit)), dateien).json()
    assert any(f"3 Schlagzahlen sind Untergrenzen" in x and kennung in x for x in pr["themen"]["hinweise"])
