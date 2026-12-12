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
    from groundtunnel.ereignisse import profil_speichern
    profil_speichern(ap.wurzel, p00.EREIGNIS_PROFIL)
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
    assert set(themen) == {"ringtabelle", "bohrungsfenster", "schichtberichte", "ereignisse", None}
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
    assert e["hinweise"] == ["1 Ereignisse ohne Klasse (unklassifiziert): Regel im Klassifikationsprofil ergänzen"]


def test_schichtberichte_nur_zeit_ring_und_taetigkeit(gerechnet, tmp_path):
    """GT26: Schicht, Bemerkung, Stillstandsgrund und Geologie (Freitext) verlassen den Arbeitsplatz nicht; die
    Ereignisse, die GroundML zum Erklaeren einer Abweichung braucht, schon."""
    paket_ml.schreiben(gerechnet, tmp_path / "ml")
    sb = pd.read_parquet(tmp_path / "ml" / paket_ml.SCHICHTBERICHTE)
    assert set(sb.columns) <= set(paket_ml.SCHICHTBERICHT_SPALTEN) | {"_pruefung"}
    assert not {"schicht", "bemerkung", "stillstandsgrund", "geologie_beobachtet"} & set(sb.columns)
    roh = p00.schichtberichte_csv().decode("utf-8", "replace")
    assert "Förderband" in roh and "Förderband" not in sb.astype(str).to_csv()
    ww = sb[sb["taetigkeit"] == "werkzeugwechsel"]
    assert list(ww["ring_von"]) == [p00.WERKZEUGWECHSEL_RING] and list(ww["werkzeugwechsel_anzahl"]) == [6]
    assert {"vortrieb", "wartung", "stillstand"} <= set(sb["taetigkeit"])
    assert sb["ring_von"].min() == 1 and sb["ring_bis"].max() == p00.RINGE


def test_marken_ohne_gelesenen_wert(tmp_path):
    """Eine Marke nennt die Art und die Spalte, nie den gelesenen Wert (er kann Freitext sein)."""
    ap = Arbeitsplatz(tmp_path / "arbeit", standard())
    csv = "Datum;von;bis;Ring von;Ring bis;Tätigkeit\n05.01.2026;07:00;08:00;1;2;Pause laut Notiz\n".encode()
    vorschlag_uebernehmen(ap, "schichtberichte", "s.csv", csv)
    sb = paket_ml.schichtberichte(ap)
    assert list(sb["_pruefung"]) == ["kategorie_unbekannt:taetigkeit"] and "Notiz" not in sb.astype(str).to_csv()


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


def test_ohne_paket_aus_groundmodel_und_ohne_schichtberichte_je_ein_hinweis(tmp_path):
    ap = Arbeitsplatz(tmp_path / "arbeit", standard())
    pj.speichern(ap.wurzel, pj.pruefen(p00.PROJEKT, p00.AUSWERTUNG, ap.w), ap.w)
    for thema, (name, daten) in p00.dateien().items():
        if thema != "schichtberichte":
            vorschlag_uebernehmen(ap, thema, name, p00.tbm_csv(je_ring=4) if thema == "tbm_sensoren" else daten)
    ablauf.auswerten(ap)
    e = paket_ml.schreiben(ap, tmp_path / "ml")
    assert e["manifest"]["inherits"] == [] and any("Prüfstand" in h for h in e["hinweise"])
    assert any("keine Schichtberichte" in h for h in e["hinweise"])
    assert "schichtberichte" not in {f.get("thema") for f in e["manifest"]["files"]}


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


# --- Weiter in GroundML (GT25): Paket eine Stunde unter einem Token, die Seite von GroundML holt es mit ?pkg= ---------
def test_weitergeben_gibt_pkg_adresse_und_dateien_mit_cors(gerechnet, monkeypatch):
    monkeypatch.setenv("GROUNDTUNNEL_GROUNDML", "http://groundml.test:8700/")
    c = TestClient(app_bauen(gerechnet.wurzel))
    u = c.post("/api/paket/ground-ml/weitergeben").json()
    assert u["groundml"] == "http://groundml.test:8700" and u["ziel"].startswith("http://groundml.test:8700/?pkg=http%3A%2F%2F")
    assert u["pkg"].endswith(f"/paket/{u['token']}/ground-package.json") and len(u["token"]) >= 30
    pfad = u["pkg"].split("/", 3)[3]
    r = c.get("/" + pfad)
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "*"
    m = r.json()
    assert m["next"] == "ground-ml" and m["inherits"][0]["manifest"] == "geerbt/ground-model/ground-package.json"
    # jede Datei des Manifests und das Erbe sind abholbar, relativ zum Manifest
    for f in m["files"]:
        assert c.get(f"/paket/{u['token']}/{f['path']}").status_code == 200, f["path"]
    assert c.get(f"/paket/{u['token']}/geerbt/ground-model/herkunft.json").json()["bohrungen"]["B2"]["geprueft"] is False
    assert c.get(f"/paket/{u['token']}/../projekt.json").status_code == 404
    assert c.get("/paket/falsch/ground-package.json").status_code == 404
    assert c.get("/api/info").json()["groundml"] == "http://groundml.test:8700"


def test_uebergabe_laeuft_ab_und_haelt_hoechstens_acht(gerechnet, monkeypatch):
    u = paket_ml.Uebergaben()
    erste = u.anlegen(gerechnet)["token"]
    assert u.datei(erste, "ground-package.json")
    jetzt = paket_ml.time.time()
    monkeypatch.setattr(paket_ml.time, "time", lambda: jetzt + paket_ml.UEBERGABE_S + 1)
    with pytest.raises(KeyError, match="abgelaufen"):
        u.datei(erste, "ground-package.json")
    monkeypatch.setattr(paket_ml.time, "time", lambda: jetzt)
    tokens = [u.anlegen(gerechnet)["token"] for _ in range(paket_ml.UEBERGABEN_MAX + 1)]
    with pytest.raises(KeyError):
        u.datei(tokens[0], "ground-package.json")                 # das aelteste ist verdraengt
    assert u.datei(tokens[-1], "ground-package.json")


def test_uebergabe_ohne_passwort_api_mit(gerechnet, monkeypatch):
    monkeypatch.setenv("GROUNDTUNNEL_PASSWORT", "geheim-im-test")
    c = TestClient(app_bauen(gerechnet.wurzel))
    assert c.post("/api/paket/ground-ml/weitergeben").status_code == 401
    u = c.post("/api/paket/ground-ml/weitergeben", auth=("groundtunnel", "geheim-im-test")).json()
    assert c.get(f"/paket/{u['token']}/ground-package.json").status_code == 200     # das Token ist der Zugang


def test_weitergeben_ohne_lauf_409(tmp_path):
    r = TestClient(app_bauen(tmp_path / "leer")).post("/api/paket/ground-ml/weitergeben")
    assert r.status_code == 409 and "erst auswerten" in r.json()["detail"]
