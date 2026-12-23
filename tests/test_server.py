"""Seite und API der Eingaben (docs/02 §7): Ablauf je Thema, Profil, Baugrundmodell, Sicherheit der Pfade."""
from __future__ import annotations

import io
import json
import os
import re
import zipfile

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import synth
from groundtunnel import WURZEL, paket as pk
from groundtunnel.server import app_bauen


@pytest.fixture
def client(tmp_path):
    return TestClient(app_bauen(tmp_path / "arbeit"))


def _hoch(client, thema, name, daten):
    return client.post(f"/api/thema/{thema}/datei", files={"datei": (name, daten)})


def _bestaetigen(vorschau: dict, **extra) -> dict:
    return {"blatt": vorschau["blatt"], "kopfzeile": vorschau["kopfzeile"],
            "zuordnung": [{"spalte": v["spalte"], "groesse": v["groesse"], "einheit": v["einheit"],
                           "instanz": v["instanz"]} for v in vorschau["vorschlag"] if v["groesse"]], **extra}


def test_seite_und_info(client):
    r = client.get("/")
    assert r.status_code == 200 and "GroundTunnel" in r.text and "/static/app.js" in r.text
    assert client.get("/static/app.js").status_code == 200 and client.get("/static/stil.css").status_code == 200
    info = client.get("/api/info").json()
    assert info["kennung"] == "ground-dict@0.11" and info["quellcode"].startswith("https://github.com/")
    wb = client.get("/api/woerterbuch").json()
    assert [t["id"] for t in wb["themen"]][:3] == ["projekt", "trasse", "laengsschnitt"]
    stuetz = next(g for g in wb["groessen"] if g["id"] == "stuetzdruck")
    assert stuetz["mehrfach"] and "kPa" in stuetz["einheiten"]


def test_ablauf_tbm(client, tmp_path):
    r = _hoch(client, "tbm_sensoren", "export.xlsx", synth.tbm_excel())
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["blatt"] == "Daten" and v["kopfzeile"] == 4 and v["zeilen"] == 30 and not v["profil"]
    assert v["bericht"] is None
    id = v["datei"]["id"]
    r = client.post(f"/api/thema/tbm_sensoren/datei/{id}/uebernehmen", json=_bestaetigen(v))
    assert r.status_code == 200, r.text
    b = r.json()["bericht"]
    assert b["zeilen"]["uebernommen"] == 30 and b["zeilen"]["markiert"] == 2
    p = client.get(f"/api/thema/tbm_sensoren/datei/{id}/ergebnis/parquet")
    assert p.status_code == 200 and "tbm_sensoren_export.parquet" in p.headers["content-disposition"]
    assert len(pd.read_parquet(io.BytesIO(p.content))) == 30
    assert client.get(f"/api/thema/tbm_sensoren/datei/{id}/ergebnis/csv").text.startswith("_zeile,")
    assert client.get(f"/api/thema/tbm_sensoren/datei/{id}/ergebnis/bericht").json()["sha256"] == id
    stand = client.get("/api/stand").json()
    assert stand["tbm_sensoren"][0]["uebernommen"] and stand["tbm_sensoren"][0]["bereich"]["ring"] == [101, 103]
    assert stand["baugrundmodell"] == [] and stand["trasse"] == []
    # derselbe Export noch einmal: das Zuordnungsprofil schlaegt vor
    v2 = _hoch(client, "tbm_sensoren", "export_dezember.xlsx", synth.tbm_excel(zeilen=12)).json()
    assert v2["profil"] and all(x["sicherheit"] == "profil" for x in v2["vorschlag"])
    assert {x["groesse"] for x in v2["vorschlag"]} == {x["groesse"] for x in v["vorschlag"]}
    # entfernen
    assert client.delete(f"/api/thema/tbm_sensoren/datei/{id}").status_code == 200
    assert client.get(f"/api/thema/tbm_sensoren/datei/{id}/ergebnis/parquet").status_code == 404
    assert len(client.get("/api/stand").json()["tbm_sensoren"]) == 1


def test_blatt_und_kopfzeile_waehlen(client):
    id = _hoch(client, "tbm_sensoren", "export.xlsx", synth.tbm_excel()).json()["datei"]["id"]
    r = client.get(f"/api/thema/tbm_sensoren/datei/{id}/vorschau", params={"blatt": "Daten", "kopfzeile": 4})
    assert r.status_code == 200 and r.json()["kopfzeile"] == 4
    r = client.get(f"/api/thema/tbm_sensoren/datei/{id}/vorschau", params={"blatt": "Info"})
    assert r.status_code == 422 and "Kopfzeile" in r.json()["detail"]


def test_pflicht_fehlt_422(client):
    v = _hoch(client, "trasse", "trasse.csv", synth.trasse_csv()).json()
    r = client.post(f"/api/thema/trasse/datei/{v['datei']['id']}/uebernehmen", json=_bestaetigen(v))
    assert r.status_code == 422 and any("Pflicht fehlt" in b for b in r.json()["befunde"])
    ein = _bestaetigen(v)
    ein["zuordnung"] += [{"spalte": 1, "groesse": "rechtswert"}, {"spalte": 2, "groesse": "hochwert"}]
    assert client.post(f"/api/thema/trasse/datei/{v['datei']['id']}/uebernehmen", json=ein).status_code == 200


@pytest.mark.parametrize("pfad,code", [
    ("/api/thema/wetter/datei/" + "a" * 64 + "/vorschau", 400),
    ("/api/thema/baugrundmodell/datei/" + "a" * 64 + "/vorschau", 400),
    ("/api/thema/tbm_sensoren/datei/nicht-hex/vorschau", 400),
    ("/api/thema/tbm_sensoren/datei/..%2F..%2Fetc/vorschau", 404),
    ("/api/thema/tbm_sensoren/datei/" + "a" * 64 + "/vorschau", 404),
    ("/api/thema/tbm_sensoren/datei/" + "a" * 64 + "/ergebnis/exe", 404),
])
def test_ungueltige_anfragen(client, pfad, code):
    assert client.get(pfad).status_code == code


def test_hochladen_falsches_format_und_zu_gross(client, monkeypatch):
    r = _hoch(client, "tbm_sensoren", "bericht.pdf", b"%PDF-1.7")
    assert r.status_code == 400 and "nicht gelesen" in r.json()["detail"]
    monkeypatch.setenv("GROUNDTUNNEL_MAX_MB", "0.0001")
    r = _hoch(client, "tbm_sensoren", "export.xlsx", synth.tbm_excel())
    assert r.status_code == 400 and "MB" in r.json()["detail"]


def _zip(dateien: dict[str, bytes]) -> bytes:
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        for name, daten in dateien.items():
            z.writestr(name, daten)
    return puffer.getvalue()


def _modellpaket(ifc: bytes = b"ISO-10303-21;") -> bytes:
    m = {"package": pk.PAKET, "project": "demo-tunnel", "from": "ground-model", "next": "ground-tunnel",
         "dictionary": "ground-dict@0.11", "crs": "EPSG:25832", "created": "2026-12-01T10:00:00Z",
         "files": [{"path": "model.ifc", "type": "IFC4X3", "sha256": pk.hashlib.sha256(b"ISO-10303-21;").hexdigest()}],
         "inherits": []}
    return _zip({"paket/ground-package.json": json.dumps(m).encode(), "paket/model.ifc": ifc})


def test_baugrundmodell_paket(client):
    r = client.post("/api/baugrundmodell", files={"datei": ("modell.zip", _modellpaket())})
    assert r.status_code == 200 and r.json()["gueltig"] and r.json()["ordner"] == "paket"
    r = client.post("/api/baugrundmodell", files={"datei": ("kaputt.zip", _modellpaket(b"anders"))})
    assert not r.json()["gueltig"] and r.json()["befunde"] == ["files/model.ifc: sha256 stimmt nicht"]
    stand = client.get("/api/stand").json()["baugrundmodell"]
    assert [p["gueltig"] for p in stand] == [True, False] or [p["gueltig"] for p in stand] == [False, True]
    assert all(p["von"] == "ground-model" for p in stand)
    assert client.delete(f"/api/baugrundmodell/{r.json()['id']}").status_code == 200
    assert len(client.get("/api/stand").json()["baugrundmodell"]) == 1


# Unter Windows macht zipfile aus "a\\b" schon beim Schreiben und beim Lesen "a/b", einen Pfad im Ordner: nichts abzulehnen
@pytest.mark.parametrize("name", ["../boese.txt", "/etc/boese", "a/../../boese", "C:/boese", pytest.param(
    "a\\b", marks=pytest.mark.skipif(os.sep == "\\", reason="zipfile liest den Rückstrich unter Windows als /"))])
def test_zip_mit_unsicherem_pfad(client, tmp_path, name):
    r = client.post("/api/baugrundmodell", files={"datei": ("x.zip", _zip({name: b"x"}))})
    assert r.status_code == 400 and "unsicherer Pfad" in r.json()["detail"]
    assert not (tmp_path / "boese.txt").exists()


def test_baugrundmodell_ohne_manifest_oder_kein_zip(client):
    assert client.post("/api/baugrundmodell", files={"datei": ("x.zip", _zip({"a.txt": b"x"}))}).json()["befunde"] == [
        "ground-package.json fehlt im ZIP"]
    assert client.post("/api/baugrundmodell", files={"datei": ("x.zip", b"kein zip")}).status_code == 400
    assert client.post("/api/baugrundmodell", files={"datei": ("x.json", b"{}")}).status_code == 400


def test_passwort(tmp_path, monkeypatch):
    monkeypatch.setenv("GROUNDTUNNEL_PASSWORT", "geheim")
    c = TestClient(app_bauen(tmp_path))
    assert c.get("/gesund").status_code == 200
    assert c.get("/api/info").status_code == 401
    assert c.get("/api/info", auth=("groundtunnel", "geheim")).status_code == 200
    assert c.get("/api/info", auth=("groundtunnel", "falsch")).status_code == 401


def test_jede_route_steht_in_der_doku():
    """Wie die feature_map in GroundModel: jede API-Route steht in einer Routentabelle (docs/02 §7, 06, 07)."""
    text = "\n".join((WURZEL / "docs" / n).read_text(encoding="utf-8")
                     for n in ("02_inputs_by_thema.md", "06_project_section_and_model.md", "07_ring_table_and_windows.md"))
    routen = {(m, r.path) for r in app_bauen(WURZEL / "arbeit_test_nicht_angelegt").routes
              for m in getattr(r, "methods", None) or [] if r.path.startswith("/api") and m != "HEAD"}
    fehlen = sorted(f"{m} {p}" for m, p in routen if f"`{m} {p}`" not in text)
    assert fehlen == []
    assert re.search(r"`GET /gesund`", text)


# --- Projekt, Laengsschnitt aus PDF, Auswertung (docs/06, 07) ---------------------------------------------------
def test_projekt_lesen_und_schreiben(client):
    p = client.get("/api/projekt").json()
    assert p["werte"] == {} and "TBM-Typ" in p["fehlt"] and p["parameter"]["fenster_halbbreite"]["standard"] == 5.0
    assert [g["id"] for g in p["gruppen"]][:3] == ["projekt", "baugrund", "tbm"]
    r = client.put("/api/projekt", json={"werte": {"tbm_typ": "Bagger"}, "auswertung": {}})
    assert r.status_code == 422 and "Bagger" in r.json()["befunde"][0]
    r = client.put("/api/projekt", json={"werte": {"projekt_code": "P00", "baugrund_art": "fels", "tbm_typ": "EPB",
                                                   "ausbruchdurchmesser": "30", "ringbreite": 1.5},
                                         "auswertung": {"fenster_halbbreite": 3}})
    assert r.status_code == 200 and r.json()["fehlt"] == [] and "außerhalb" in r.json()["hinweise"][0]
    assert client.get("/api/stand").json()["projekt"]["fehlt"] == []


def test_katalog_csv(client):
    r = client.get("/api/woerterbuch/katalog.csv")
    assert r.status_code == 200 and r.text.startswith("thema,feld,name") and "laengsschnitt,schichtbasis" in r.text


def test_laengsschnitt_pdf_ablauf(client):
    from groundtunnel import p00
    r = _hoch(client, "laengsschnitt", "schnitt.pdf", p00.laengsschnitt_pdf())
    assert r.status_code == 200 and r.json()["pdf"] is True
    id = r.json()["datei"]["id"]
    assert client.get(f"/api/thema/laengsschnitt/datei/{id}/vorschau").json()["pdf"] is True
    a = client.get(f"/api/laengsschnitt/pdf/{id}").json()
    assert a["kalibrierung"]["station"] and len(a["kandidaten"]) >= 8 and a["unterste"] == "Tertiärer Ton"
    bild = client.get(a["bild"])
    assert bild.status_code == 200 and bild.content[:4] == b"\x89PNG"
    rollen = {k["id"]: {"rolle": k["vorschlag"]["rolle"], "name": k["vorschlag"].get("name")} for k in a["kandidaten"]}
    r = client.post(f"/api/laengsschnitt/pdf/{id}/uebernehmen", json={"rollen": rollen, "unterste": a["unterste"]})
    assert r.status_code == 200, r.text
    b = r.json()["bericht"]
    assert b["zeilen"]["markiert"] == 0 and b["quelle_pdf"]["unterste"] == "Tertiärer Ton"
    assert any(z["ziel"] == "schichtbasis[Geschiebemergel]" for z in b["zuordnung"])
    r = client.post(f"/api/laengsschnitt/pdf/{id}/uebernehmen", json={"rollen": {"K1": {"rolle": "fluss"}}})
    assert r.status_code == 422
    tabelle = _hoch(client, "laengsschnitt", "ls.csv", p00.laengsschnitt_csv()).json()["datei"]["id"]
    assert client.get(f"/api/laengsschnitt/pdf/{tabelle}").status_code == 400


def test_farbflaechen_und_bohrungen_aus_pdf(client):
    """docs/06 §2.3: Flaechen mit Namen uebernehmen, verwerfen; beschriftete Bohrungen als Thema bohrungen."""
    from groundtunnel import p00
    id = _hoch(client, "laengsschnitt", "flaechen.pdf", p00.laengsschnitt_flaechen_pdf(mehrdeutig=True)).json()["datei"]["id"]
    a = client.get(f"/api/laengsschnitt/pdf/{id}").json()
    farben = a["flaechen"]["farben"]
    assert len(farben) == 4 and sum(f["mehrdeutig"] for f in farben) == 1 and len(a["bohrungen"]) == 10
    sand = next(f["farbe"] for f in farben if f["mehrdeutig"])
    assert client.get("/api/stand").json()["flaechen"] is None
    r = client.post(f"/api/laengsschnitt/pdf/{id}/flaechen", json={"namen": {}})
    assert r.status_code == 200 and r.json()["offen"] == [sand]
    r = client.post(f"/api/laengsschnitt/pdf/{id}/flaechen", json={"namen": {sand: "Quartärer Sand"}})
    assert r.status_code == 200 and r.json()["offen"] == []
    assert "Quartärer Sand" in client.get("/api/stand").json()["flaechen"]["namen"]
    assert client.post(f"/api/laengsschnitt/pdf/{id}/flaechen", json={"namen": {"#010203": "x"}}).status_code == 422
    alle = [f["farbe"] for f in farben]
    assert client.post(f"/api/laengsschnitt/pdf/{id}/flaechen", json={"ignorieren": alle}).status_code == 422
    r = client.post(f"/api/laengsschnitt/pdf/{id}/flaechen", json={"namen": {sand: "Quartärer Sand"}, "ignorieren": [alle[0]]})
    assert r.status_code == 200 and r.json()["ignoriert"] == [alle[0]] and len(r.json()["namen"]) == 3
    assert client.delete(f"/api/laengsschnitt/pdf/{id}/flaechen").status_code == 200
    assert client.get("/api/stand").json()["flaechen"] is None
    r = client.post(f"/api/laengsschnitt/pdf/{id}/bohrungen", json={"auswahl": ["B2", "B3"]})
    assert r.status_code == 200 and r.json()["bericht"]["zeilen"]["uebernommen"] == 2
    assert client.get(r.json()["downloads"]["csv"]).status_code == 200
    assert client.post(f"/api/laengsschnitt/pdf/{id}/bohrungen", json={"auswahl": []}).status_code == 422
    eintrag = client.get("/api/stand").json()["bohrungen"]
    assert len(eintrag) == 1 and eintrag[0]["abgeleitet"]["datei"] == "flaechen.pdf"
    assert client.delete(f"/api/thema/bohrungen/datei/{id}").status_code == 200
    assert client.get("/api/stand").json()["bohrungen"] == []


def test_lageplan_aus_pdf(client):
    """docs/06 §2.5: Lageplan als PDF im Thema bohrungen: Reihen mit Vorschlag (passend zum Laengsschnitt), Bild,
    Uebernahme der gewaehlten Aufschluesse mit Station, Versatz und Markierungen; ohne Auswahl ohne die entfallenen und
    die weit neben der Achse."""
    from groundtunnel import p00
    v = _hoch(client, "laengsschnitt", "ls.csv", p00.laengsschnitt_csv()).json()
    assert client.post(f"/api/thema/laengsschnitt/datei/{v['datei']['id']}/uebernehmen", json=_bestaetigen(v)).status_code == 200
    id = _hoch(client, "bohrungen", "lageplan.pdf", p00.lageplan_pdf()).json()["datei"]["id"]
    a = client.get(f"/api/lageplan/pdf/{id}").json()
    neu = next(r for r in a["reihen"] if r["ebene"] == "Stationierung")
    assert a["vorschlag"] == neu["id"] and a["laengsschnitt_bereich"] == [950.0, 2050.0]
    assert a["breite"] > 0 and len(neu["achse_pdf"]) > 100
    assert client.get(a["bild"]).headers["content-type"] == "image/png"
    x, y = next(b["pdf"] for b in a["bohrungen"][neu["id"]] if b["bohrung_id"] == "B4")
    r = client.get(f"/api/lageplan/pdf/{id}/ausschnitt?x0={x - 60}&y0={y - 40}&x1={x + 60}&y1={y + 40}")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert client.get(f"/api/lageplan/pdf/{id}/ausschnitt?x0=10&y0=10&x1=5&y1=20").status_code == 400
    assert client.get(f"/api/lageplan/pdf/{id}/ausschnitt?x0=-500&y0=-500&x1=-400&y1=-400").status_code == 422
    liste = {b["bohrung_id"]: b for b in a["bohrungen"][neu["id"]]}
    assert liste["B4"]["station"] == pytest.approx(1370.0, abs=0.3) and liste["B4"]["versatz"] == pytest.approx(40.0, abs=0.3)
    r = client.post(f"/api/lageplan/pdf/{id}/uebernehmen", json={"reihe": neu["id"]})
    assert r.status_code == 200
    b = r.json()["bericht"]
    assert b["zeilen"]["uebernommen"] == len(liste) - 2                    # ohne B7 (entfallen) und B 11 (weit)
    assert b["quelle_pdf"]["art"] == "lageplan" and b["markierungen"]["unsicher"]["station"] == b["zeilen"]["uebernommen"]
    r = client.post(f"/api/lageplan/pdf/{id}/uebernehmen", json={"reihe": neu["id"], "auswahl": ["B7"]})
    assert r.status_code == 200 and r.json()["bericht"]["markierungen"]["entfallen"]["bohrung_id"] == 1
    assert client.post(f"/api/lageplan/pdf/{id}/uebernehmen", json={"reihe": "R9"}).status_code == 422
    assert client.post(f"/api/lageplan/pdf/{id}/uebernehmen", json={"reihe": neu["id"], "auswahl": ["X 1"]}).status_code == 422
    tabelle = _hoch(client, "bohrungen", "b.csv", p00.bohrungen_csv()).json()["datei"]["id"]
    assert client.get(f"/api/lageplan/pdf/{tabelle}").status_code == 400


def test_pdf_nur_im_laengsschnitt(client):
    r = _hoch(client, "tbm_sensoren", "x.pdf", b"%PDF-1.7")
    assert r.status_code == 400 and "pdf" not in r.json()["detail"].split("(")[1]


def test_auswertung_ablauf(tmp_path):
    from groundtunnel import demo
    ap = demo.anlegen(tmp_path / "a", tbm_je_ring=3, pdf=False)
    c = TestClient(app_bauen(ap.wurzel))
    assert c.get("/api/auswertung").json()["bericht"] is None
    assert c.get("/api/auswertung/datei/modell.ifc").status_code == 404
    r = c.post("/api/auswertung")
    assert r.status_code == 200, r.text
    assert r.json()["bericht"]["fenster"]["±5"]["referenz"] == 8
    a = c.get("/api/auswertung").json()
    assert a["ansicht"]["schichten"] and a["ansicht"]["ringe"]["tpi_median"]
    for name in ("ringtabelle.csv", "fenster.csv", "bohrungen.csv", "bericht.json", "modell.ifc", "vorschau.json",
                 "ringtabelle.parquet"):
        d = c.get(a["dateien"][name])
        assert d.status_code == 200 and len(d.content) > 100, name
    assert "P00_modell.ifc" in c.get(a["dateien"]["modell.ifc"]).headers["content-disposition"]
    assert c.get("/api/auswertung/datei/..%2Fprojekt.json").status_code == 404
    assert c.get("/api/stand").json()["auswertung"]["ringe"] == 500


def test_auswertung_ohne_projekt_422(client):
    r = client.post("/api/auswertung")
    assert r.status_code == 422 and "Ausbruchdurchmesser" in r.json()["befunde"][0]


def test_fehlwerte_ueber_die_seite_und_im_profil(client):
    """GT37/GT38: Fehlwerte einer Spalte kommen mit der Zuordnung, werden leer und markiert und stehen im Profil; der
    naechste Export derselben Maschine schlaegt sie wieder vor."""
    from groundtunnel import p00
    daten = p00.tbm_csv_nur_zeit(je_ring=4, ringe=160)               # der Fehlwert steht bei Ring 150
    v = _hoch(client, "tbm_sensoren", "logger.csv", daten).json()
    ein = _bestaetigen(v)
    for z in ein["zuordnung"]:
        if z["groesse"] == "stuetzdruck":
            z["fehlwerte"] = ["-1"]
    r = client.post(f"/api/thema/tbm_sensoren/datei/{v['datei']['id']}/uebernehmen", json=ein)
    assert r.status_code == 200, r.text
    assert "fehlwert" in json.dumps(r.json()["bericht"]["markierungen"])
    v2 = _hoch(client, "tbm_sensoren", "logger_2.csv", p00.tbm_csv_nur_zeit(je_ring=4, ringe=30)).json()
    sp = next(x for x in v2["vorschlag"] if x["groesse"] == "stuetzdruck")
    assert v2["profil"] and sp["fehlwerte"] == ["-1"]


def test_skripte_mit_version(client):
    """GT44: jede Datei aus /static/ steht mit ?v=<Hash ihres Inhalts> in der Seite, damit der Browser nach einem Update
    nie alte und neue Skripte mischt; Seite und Skripte mit Cache-Control: no-cache."""
    import hashlib
    from groundtunnel.server import WEB
    r = client.get("/")
    assert r.headers["cache-control"] == "no-cache"
    for name in ("app.js", "ansichten.js", "stil.css"):
        v = hashlib.sha256((WEB / name).read_bytes()).hexdigest()[:10]
        assert f'/static/{name}?v={v}"' in r.text
        assert client.get(f"/static/{name}?v={v}").headers["cache-control"] == "no-cache"


def test_schreiben_nur_von_der_eigenen_seite(client):
    """GT50: eine fremde Seite im selben Browser darf nichts veraendern; die eigene, curl und Lesen gehen."""
    fremd = {"Sec-Fetch-Site": "cross-site"}
    assert client.put("/api/projekt", json={"werte": {}, "auswertung": {}}, headers=fremd).status_code == 403
    assert client.put("/api/projekt", json={"werte": {}, "auswertung": {}}, headers={"Sec-Fetch-Site": "same-site"}).status_code == 403
    assert client.put("/api/projekt", json={"werte": {}, "auswertung": {}}, headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200
    assert client.put("/api/projekt", json={"werte": {}, "auswertung": {}}).status_code == 200
    assert client.get("/api/stand", headers=fremd).status_code == 200


def test_zu_grosse_datei_wird_vor_dem_lesen_abgelehnt(client, monkeypatch):
    monkeypatch.setenv("GROUNDTUNNEL_MAX_MB", "1")
    assert _hoch(client, "ringbau", "a.csv", b"x" * (6 * 1024 * 1024)).status_code == 413


def test_defekte_projektdatei_ist_kein_serverfehler(client, tmp_path):
    """GT50: eine unlesbare projekt.json wird genannt, und Speichern hebt sie auf statt sie zu ueberschreiben."""
    p = tmp_path / "arbeit" / "projekt.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("{kaputt", encoding="utf-8")
    r = client.get("/api/stand")
    assert r.status_code == 422 and "projekt.json" in r.text
    assert client.put("/api/projekt", json={"werte": {}, "auswertung": {}}).status_code == 200
    assert (p.parent / "projekt.json.defekt").read_text(encoding="utf-8") == "{kaputt"


def test_beschaedigtes_zip_und_manifest_sind_kein_serverfehler(client):
    import io
    import zipfile
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        z.writestr("ground-package.json", "ä".encode("latin-1") * 200)
    roh = puffer.getvalue()
    r = client.post("/api/baugrundmodell", files={"datei": ("a.zip", roh)})
    assert r.status_code == 200 and r.json()["gueltig"] is False
    kaputt = roh[:60] + b"Z" * 20 + roh[80:]
    assert client.post("/api/baugrundmodell", files={"datei": ("b.zip", kaputt)}).status_code == 400


def test_auswertung_nach_geaendertem_projekt_ist_veraltet(client, p00_werte=None):
    """GT50: aendern sich Eingaben oder Projekt nach dem Lauf, nennt der Stand die Auswertung veraltet."""
    werte = {"ausbruchdurchmesser": 5.0, "ringbreite": 1.5, "ring_anzahl": 20, "vortrieb_station_start": 1000.0}
    client.put("/api/projekt", json={"werte": werte, "auswertung": {}})
    assert client.post("/api/auswertung").status_code == 200, client.post("/api/auswertung").text
    assert client.get("/api/stand").json()["auswertung"]["veraltet"] is False
    client.put("/api/projekt", json={"werte": werte, "auswertung": {}})
    assert client.get("/api/stand").json()["auswertung"]["veraltet"] is False          # gleich gespeichert
    client.put("/api/projekt", json={"werte": werte | {"ringbreite": 1.6}, "auswertung": {}})
    assert client.get("/api/stand").json()["auswertung"]["veraltet"] is True
    assert client.get("/api/auswertung").json()["veraltet"] is True
