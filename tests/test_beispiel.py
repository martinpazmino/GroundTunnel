"""Der Beispielvortrieb der Ground Family (docs/08, GT27): erfunden, dieselben Bohrungen in GroundModel, GroundTunnel
und GroundML; nur in einen leeren Arbeitsplatz; die abgelegten Pakete passen zu dem, was die Kette erzeugt."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from groundtunnel import WURZEL, beispiel, paket as pk, paket_ml
from groundtunnel import projekt as pj
from groundtunnel.__main__ import main
from groundtunnel.server import app_bauen
from groundtunnel.woerterbuch import standard

def _daneben(*namen: str, pfad: str) -> Path:
    """Ein Geschwister-Repository, wenn es neben diesem liegt (sonst ein Pfad, den es nicht gibt)."""
    return next((WURZEL.parent / n for n in namen if (WURZEL.parent / n / pfad).exists()), WURZEL / "fehlt")


GROUNDMODEL = _daneben("GroundModel", "groundmodel", "CAD_Extract", pfad="data/beispiele")
GROUNDML = _daneben("GroundML", "groundml", pfad="beispiel/paket")


@pytest.fixture(scope="module")
def ap(tmp_path_factory):
    return beispiel.anlegen(tmp_path_factory.mktemp("beispiel") / "arbeit")


def test_groundmodel_beispiel_nennt_die_bohrungen():
    d = json.loads(beispiel.groundmodel_json())
    codes = [b["code"] for b in d["boreholes"]]
    assert codes == [b for b, *_ in beispiel.BOHRUNGEN]
    assert set(d["document"]["geprueft"]) == set(codes) - set(beispiel.UNGEPRUEFT)
    assert all(b["crs_epsg"] == beispiel.EPSG and b["x"] and b["layers"] for b in d["boreholes"])
    assert {ly["soil_class"] for b in d["boreholes"] for ly in b["layers"]} <= set(beispiel.NAMEN)


def test_abgelegtes_paket_aus_groundmodel():
    dateien = beispiel.groundmodel_paket_dateien()
    m = json.loads(dateien["ground-package.json"])
    assert pk.pruefen(m, beispiel.GROUNDMODEL_PAKET) == []
    assert (m["from"], m["next"], m["project"]) == ("ground-model", "ground-tunnel", beispiel.KENNUNG)
    herkunft = json.loads(dateien["herkunft.json"])
    assert {k for k, v in herkunft["bohrungen"].items() if not v["geprueft"]} == set(beispiel.UNGEPRUEFT)
    profile = pd.read_csv(beispiel.GROUNDMODEL_PAKET / "themen" / "bohrprofile.csv")
    assert set(profile["homogenbereich"]) <= set(beispiel.NAMEN)
    gm = {b["code"]: (b["x"], b["y"]) for b in json.loads(beispiel.groundmodel_json())["boreholes"]}
    kopf = pd.read_csv(beispiel.GROUNDMODEL_PAKET / "themen" / "bohrungen.csv")
    assert {r.bohrung_id: (r.rechtswert, r.hochwert) for r in kopf.itertuples()} == gm


@pytest.mark.skipif(not (GROUNDMODEL / "data" / "beispiele").is_dir(), reason="GroundModel liegt nicht daneben")
def test_beispiel_in_groundmodel_ist_dasselbe():
    assert (GROUNDMODEL / "data" / "beispiele" / "beispielvortrieb.json").read_bytes() == beispiel.groundmodel_json()


def test_eingaben_und_fenster(ap):
    from groundtunnel import ablauf
    b = ablauf.bericht(ap)
    assert b["ringe"] == beispiel.RINGE and b["bohrungen"] == b["bohrungen_mit_station"] == len(beispiel.BOHRUNGEN)
    assert b["schichten"] == beispiel.NAMEN
    assert len(b["hinweise"]) == 1 and b["hinweise"][0].endswith("Ringe ohne Schichtbericht: Stillstand dort nicht "
                                                                   "berichtet (leer)")             # GT40
    f = pd.read_parquet(ap.wurzel / "auswertung" / "fenster.parquet")
    f5 = f[f["halbbreite"] == 5.0].set_index("bohrung_id")
    gueltig = f5[f5["ausschluss"].fillna("") == ""]
    assert len(gueltig) == 12 and set(gueltig["ortsbrust_einheit"]) >= {"Geschiebemergel", "Sand", "Baenderton"}
    assert "Versatz" in f5.loc["BK 5", "ausschluss"] and "Versatz" in f5.loc["BK 12", "ausschluss"]
    assert "Anlaufphase" in f5.loc["BK 1", "ausschluss"]
    sb = [pd.read_parquet(pq) for _, _, pq in ap.ergebnisse("schichtberichte")][0]
    assert {"werkzeugwechsel", "wartung", "stillstand", "vortrieb"} <= set(sb["taetigkeit"].dropna())
    luecke = set(range(beispiel.BERICHT_LUECKE[0], beispiel.BERICHT_LUECKE[1] + 1))
    assert not any(set(range(int(a), int(e) + 1)) & luecke for a, e in zip(sb["ring_von"], sb["ring_bis"]))
    r = pd.read_parquet(ap.wurzel / "auswertung" / "ringtabelle.parquet").set_index("ring")
    lueckenringe = sorted(luecke & set(r.index))
    ohne = set(r.index[r["schichtbericht_deckung"] == "nein"])
    assert luecke <= ohne and len(ohne) - len(luecke) < 5                         # dazu der angeschnittene Block
    assert b["hinweise"][0].startswith(f"{len(ohne)} Ringe")
    assert r.loc[lueckenringe, "taetigkeit_dauer[stillstand]"].isna().all()       # nicht berichtet, nicht 0
    profile = [pd.read_parquet(pq) for _, _, pq in ap.ergebnisse("bohrprofile")][0]
    assert not profile["_pruefung"].fillna("").str.contains("kategorie_unbekannt").any()     # Woerterbuch 0.4.1


def test_paket_fuer_groundml(ap, tmp_path):
    e = paket_ml.schreiben(ap, tmp_path / "ml")
    assert e["hinweise"] == ["1 Ereignisse ohne Klasse (unklassifiziert): Regel im Klassifikationsprofil ergänzen"]
    assert e["manifest"]["project"] == beispiel.KENNUNG
    themen = {f.get("thema") for f in e["manifest"]["files"]}
    assert {"ringtabelle", "bohrungsfenster", "schichtberichte"} <= themen
    # dieselbe Ringtabelle, die GroundML abgelegt hat (die Kette ist wiederholbar)
    abgelegt = GROUNDML / "beispiel" / "paket" / "tabellen" / "ringtabelle.parquet"
    if abgelegt.is_file():
        pd.testing.assert_frame_equal(pd.read_parquet(tmp_path / "ml" / "tabellen" / "ringtabelle.parquet"),
                                      pd.read_parquet(abgelegt))


def test_nur_in_einen_leeren_arbeitsplatz(ap, tmp_path, monkeypatch):
    assert beispiel.zustand(ap.wurzel) == "beispiel" and beispiel.zustand(tmp_path / "neu") == "leer"
    c = TestClient(app_bauen(ap.wurzel))
    assert c.get("/api/info").json()["beispiel"]["zustand"] == "beispiel"
    assert c.post("/api/beispiel").json() == {"beispiel": beispiel.KENNUNG, "angelegt": False, "zustand": "beispiel"}
    # ein anderes Projekt: nie ueberschrieben
    from groundtunnel import p00
    anderes = tmp_path / "anderes"
    pj.speichern(anderes, pj.pruefen(p00.PROJEKT, p00.AUSWERTUNG, standard()), standard())
    assert beispiel.zustand(anderes) == "anderes"
    r = TestClient(app_bauen(anderes)).post("/api/beispiel")
    assert r.status_code == 409 and "anderes Projekt" in r.json()["detail"]
    assert main(["beispiel", "--arbeit", str(anderes)]) == 2
    # leer: angelegt (hier ohne zu rechnen, das prueft test_eingaben_und_fenster)
    gerufen = []
    monkeypatch.setattr(beispiel, "anlegen", lambda arbeit, w=None, **k: gerufen.append(Path(arbeit)))
    r = TestClient(app_bauen(tmp_path / "leer")).post("/api/beispiel").json()
    assert r["angelegt"] and gerufen == [tmp_path / "leer"]


def test_zeilenenden_umgewandelt_sagt_warum_und_legt_nichts_an(tmp_path, monkeypatch):
    """Unter Windows wandelte Git die Zeilenenden des abgelegten Pakets um (core.autocrlf): die sha256 stimmt nicht
    mehr. Dann wird nichts angelegt, und der Fehler nennt die Ursache und den Ausweg."""
    import shutil
    kopie = tmp_path / "groundmodel"
    shutil.copytree(beispiel.GROUNDMODEL_PAKET, kopie)
    for f in kopie.rglob("*.csv"):
        f.write_bytes(f.read_bytes().replace(b"\n", b"\r\n"))
    monkeypatch.setattr(beispiel, "GROUNDMODEL_PAKET", kopie)
    with pytest.raises(ValueError, match="sha256 stimmt nicht.*core.autocrlf"):
        beispiel.anlegen(tmp_path / "arbeit", rechnen=False)
    assert beispiel.zustand(tmp_path / "arbeit") == "leer"
    assert main(["beispiel", "--arbeit", str(tmp_path / "arbeit")]) == 2


def test_veraltetes_beispiel_wird_erneuert(ap, tmp_path, monkeypatch):
    """GT43: ein Beispiel, gerechnet mit einem anderen Data Dictionary, ist nicht mehr dasselbe wie in GroundML:
    server --beispiel legt es neu an; ein anderes Projekt nie."""
    import shutil
    assert not beispiel.veraltet(ap.wurzel)                      # frisch gerechnet: aktuell
    alt = tmp_path / "alt"
    shutil.copytree(ap.wurzel, alt)
    b = alt / "auswertung" / "bericht.json"
    b.write_text(json.dumps({**json.loads(b.read_text(encoding="utf-8")), "woerterbuch": "ground-dict@0.4"}), encoding="utf-8")
    assert beispiel.veraltet(alt)
    gerufen = []
    monkeypatch.setattr(beispiel, "anlegen", lambda arbeit, w=None, **k: gerufen.append(Path(arbeit)))
    beispiel.erneuern(alt)
    assert gerufen == [alt] and not any(alt.iterdir())           # alles des alten Beispiels weg, dann neu angelegt
    from groundtunnel import p00
    anderes = tmp_path / "anderes"
    pj.speichern(anderes, pj.pruefen(p00.PROJEKT, p00.AUSWERTUNG, standard()), standard())
    assert not beispiel.veraltet(anderes)
    with pytest.raises(ValueError, match="nicht den"):
        beispiel.erneuern(anderes)
