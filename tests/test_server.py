"""Seite und API der Eingaben (docs/02 §7): Ablauf je Thema, Profil, Baugrundmodell, Sicherheit der Pfade."""
from __future__ import annotations

import io
import json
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
    assert info["kennung"] == "ground-dict@0.1" and info["quellcode"].startswith("https://github.com/")
    wb = client.get("/api/woerterbuch").json()
    assert [t["id"] for t in wb["themen"]][:2] == ["trasse", "tbm_sensoren"]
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
         "dictionary": "ground-dict@0.1", "crs": "EPSG:25832", "created": "2026-12-01T10:00:00Z",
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


@pytest.mark.parametrize("name", ["../boese.txt", "/etc/boese", "a/../../boese", "C:/boese", "a\\b"])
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


def test_jede_route_steht_in_docs_02():
    """Wie die feature_map in GroundModel: jede API-Route ist in docs/02 §7 beschrieben."""
    text = (WURZEL / "docs" / "02_inputs_by_thema.md").read_text(encoding="utf-8")
    routen = {(m, r.path) for r in app_bauen(WURZEL / "arbeit_test_nicht_angelegt").routes
              for m in getattr(r, "methods", None) or [] if r.path.startswith("/api") and m != "HEAD"}
    fehlen = sorted(f"{m} {p}" for m, p in routen if f"`{m} {p}`" not in text)
    assert fehlen == []
    assert re.search(r"`GET /gesund`", text)
