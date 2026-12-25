"""Projektdatei (GT53, docs/02 §8a): sichern und oeffnen gibt dasselbe Projekt, nie ueber ein anderes, und eine
veraenderte oder fremde Datei hinterlaesst nichts."""
from __future__ import annotations

import io
import json
import os
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from groundtunnel import __main__ as cli
from groundtunnel import ablauf, p00, projektdatei as pd_
from groundtunnel.arbeitsplatz import Arbeitsplatz
from groundtunnel.server import app_bauen
from groundtunnel.woerterbuch import standard

WERTE = {"projekt_code": "Prüf/Vortrieb 1", "ausbruchdurchmesser": 5.0, "ringbreite": 1.5, "ring_anzahl": 20,
         "vortrieb_station_start": 1000.0}


@pytest.fixture(scope="module")
def quelle(tmp_path_factory) -> tuple[Path, Path]:
    """Ein kleines gerechnetes Projekt mit Paket aus GroundModel und seine Projektdatei."""
    wurzel = tmp_path_factory.mktemp("quelle") / "arbeit"
    c = TestClient(app_bauen(wurzel))
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        for name, inhalt in p00.groundmodel_paket().items():
            z.writestr(name, inhalt)
    assert c.put("/api/projekt", json={"werte": WERTE, "auswertung": {}}).status_code == 200
    assert c.post("/api/baugrundmodell", files={"datei": ("p.zip", puffer.getvalue())}).json()["gueltig"]
    assert c.post("/api/auswertung").status_code == 200
    (wurzel / "notiz.txt").write_text("gehört nicht dazu", encoding="utf-8")
    ziel = wurzel.parent / "projekt.zip"
    pd_.sichern(Arbeitsplatz(wurzel, standard()), ziel)
    return wurzel, ziel


def _inhalt(wurzel: Path) -> dict[str, bytes]:
    return {p.relative_to(wurzel).as_posix(): p.read_bytes() for p in pd_.dateien(wurzel)}


def _umbauen(datei: Path, ziel: Path, *, inhalt: dict[str, bytes] | None = None, liste=None, dazu=()) -> Path:
    """Projektdatei mit ausgetauschtem Inhalt; die Liste wird nur angepasst, wenn `liste` sie aendert."""
    with zipfile.ZipFile(datei) as z:
        teile = {i.filename: z.read(i) for i in z.infolist()}
    teile |= inhalt or {}
    if liste:
        l = json.loads(teile[pd_.LISTE])
        liste(l, teile)
        teile[pd_.LISTE] = json.dumps(l).encode()
    with zipfile.ZipFile(ziel, "w") as z:
        for n, b in [*teile.items(), *dazu]:
            z.writestr(n, b)
    return ziel


def _summen(l: dict, teile: dict[str, bytes]) -> None:
    """Die Liste passend zum geaenderten Inhalt, wie es jemand mit Absicht taete."""
    import hashlib
    for e in l["dateien"]:
        e["bytes"], e["sha256"] = len(teile[e["path"]]), hashlib.sha256(teile[e["path"]]).hexdigest()


def _scheitert(datei: Path, ziel: Path, text: str) -> None:
    with pytest.raises(pd_.ProjektdateiFehler, match=text):
        pd_.oeffnen(datei, ziel, standard())
    assert not ziel.exists() or not list(ziel.iterdir()), "es bleibt etwas zurück"


def test_sichern_und_oeffnen_gibt_dasselbe_projekt(quelle, tmp_path):
    wurzel, datei = quelle
    e = pd_.oeffnen(datei, tmp_path / "neu", standard())
    assert _inhalt(tmp_path / "neu") == _inhalt(wurzel) and "notiz.txt" not in os.listdir(tmp_path / "neu")
    a, b = (Arbeitsplatz(x, standard()) for x in (wurzel, tmp_path / "neu"))
    assert a.stand() == b.stand() and ablauf.bericht(a) == ablauf.bericht(b)
    assert ablauf.veraltet(b) is False and e["veraltet"] is False and e["hinweise"] == []   # ohne neues Rechnen gueltig
    assert [p.stat().st_mtime_ns for p in pd_.dateien(wurzel)] == [p.stat().st_mtime_ns for p in pd_.dateien(tmp_path / "neu")]
    assert (e["projekt"], e["dateien"]) == (WERTE["projekt_code"], len(_inhalt(wurzel)))


def test_nie_ueber_ein_anderes_projekt(quelle, tmp_path):
    ziel = tmp_path / "arbeit"
    (ziel / "zuordnung" / "ringbau").mkdir(parents=True)
    (ziel / "zuordnung" / "ringbau" / "profil.json").write_text("{}", encoding="utf-8")
    with pytest.raises(pd_.ProjektdateiFehler, match="hält schon ein Projekt \\(zuordnung\\)"):
        pd_.oeffnen(quelle[1], ziel, standard())
    assert [p.name for p in ziel.rglob("*") if p.is_file()] == ["profil.json"]
    (ziel / "zuordnung" / "ringbau" / "profil.json").unlink()
    (ziel / "eigenes.txt").write_text("bleibt", encoding="utf-8")                  # leere Ordner und Fremdes stoeren nicht
    pd_.oeffnen(quelle[1], ziel, standard())
    assert (ziel / "eigenes.txt").read_text(encoding="utf-8") == "bleibt" and not list(ziel.glob(".oeffnen-*"))


def test_ein_geaendertes_byte_faellt_auf(quelle, tmp_path):
    with zipfile.ZipFile(quelle[1]) as z:
        roh = z.read("auswertung/ringtabelle.csv")
    anders = roh[:-3] + bytes([roh[-3] ^ 1]) + roh[-2:]
    _scheitert(_umbauen(quelle[1], tmp_path / "a.zip", inhalt={"auswertung/ringtabelle.csv": anders}), tmp_path / "neu",
               "Prüfsumme.*auswertung/ringtabelle.csv")
    kaputt = bytearray(quelle[1].read_bytes())
    kaputt[len(kaputt) // 2] ^= 0xFF
    (tmp_path / "b.zip").write_bytes(kaputt)
    _scheitert(tmp_path / "b.zip", tmp_path / "neu", "Prüfsumme|nicht lesbar")


@pytest.mark.parametrize(("name", "text"), [
    ("../aussen.txt", "unsicherer Pfad"), ("/tmp/aussen.txt", "unsicherer Pfad"), ("eingaben\\x.txt", "unsicherer Pfad"),
    ("C:/x.txt", "unsicherer Pfad"), ("start.bat", "gehört nicht in ein Projekt"), ("eingaben/fremd.txt", "nicht in der Liste"),
])
def test_fremde_dateien_kommen_nicht_hinein(quelle, tmp_path, name, text):
    _scheitert(_umbauen(quelle[1], tmp_path / "a.zip", dazu=[(name, b"x")]), tmp_path / "neu", text)
    assert not (tmp_path / "aussen.txt").exists()


def test_verweise_bleiben_im_projekt(quelle, tmp_path):
    """Auch mit passenden Prüfsummen: ein Pfad im JSON darf nicht auf andere Dateien des Rechners zeigen."""
    with zipfile.ZipFile(quelle[1]) as z:
        paket = next(n for n in z.namelist() if n.endswith("/pruefung.json"))
        eingabe = next(n for n in z.namelist() if n.startswith("eingaben/bohrungen/") and n.endswith(".json"))
        pr, ein = json.loads(z.read(paket)), json.loads(z.read(eingabe))
    faelle = [(paket, pr | {"ordner": "../../.."}), (eingabe, ein | {"endung": "/../../../../geheim.csv"})]
    for falsch in ({"path": "../../../geheim.csv", "type": "Bohrungen"},):
        faelle.append((paket, pr | {"manifest": pr["manifest"] | {"files": [falsch]}}))
    faelle.append((paket, pr | {"manifest": pr["manifest"] | {"inherits": [{"manifest": "x://../../../geheim", "sha256": "0" * 64}]}}))
    for i, (name, daten) in enumerate(faelle):
        d = _umbauen(quelle[1], tmp_path / f"{i}.zip", inhalt={name: json.dumps(daten).encode()}, liste=_summen)
        _scheitert(d, tmp_path / "neu", "hinaus|ohne ihre Datei")


def test_unlesbares_wird_genannt(quelle, tmp_path):
    (tmp_path / "text.zip").write_text("kein ZIP", encoding="utf-8")
    _scheitert(tmp_path / "text.zip", tmp_path / "neu", "kein lesbares ZIP")
    with zipfile.ZipFile(tmp_path / "paket.zip", "w") as z:
        z.writestr("ground-package.json", "{}")
    _scheitert(tmp_path / "paket.zip", tmp_path / "neu", "das ist ein Paket")
    _scheitert(_umbauen(quelle[1], tmp_path / "v.zip", liste=lambda l, _t: l.update(projektdatei="groundtunnel-projekt/1.0")),
               tmp_path / "neu", "Format groundtunnel-projekt/1.0")
    _scheitert(_umbauen(quelle[1], tmp_path / "p.zip", inhalt={"projekt.json": b"[1]"}, liste=_summen), tmp_path / "neu", "nicht lesbar")
    leer = tmp_path / "leer"
    leer.mkdir()
    with pytest.raises(pd_.ProjektdateiFehler, match="noch kein Projekt"):
        pd_.sichern(Arbeitsplatz(leer, standard()), tmp_path / "x.zip")


def test_zu_grosses_wird_nicht_entpackt(quelle, tmp_path, monkeypatch):
    monkeypatch.setattr(pd_, "max_entpackt", lambda: 1000)
    _scheitert(quelle[1], tmp_path / "neu", "entpackt größer")


def test_andere_version_oeffnet_mit_hinweis(quelle, tmp_path, monkeypatch):
    d = _umbauen(quelle[1], tmp_path / "alt.zip", liste=lambda l, _t: l.update(version="0.1.0"))
    monkeypatch.setattr(ablauf, "__version__", "0.99.0")                       # die App, die oeffnet, ist eine andere
    e = pd_.oeffnen(d, tmp_path / "neu", standard())
    assert "GroundTunnel 0.1.0" in e["hinweise"][0] and "neu auswerten" in e["hinweise"][1] and e["veraltet"] is True


def test_seite_sichert_und_oeffnet(quelle, tmp_path):
    a, b = TestClient(app_bauen(quelle[0])), TestClient(app_bauen(tmp_path / "neu"))
    u = a.get("/api/projektdatei").json()
    assert u["frei"] is False and u["nicht_dabei"] == ["notiz.txt"] and u["dateien"] > 10
    r = a.get("/api/projektdatei/zip")
    assert r.status_code == 200 and "groundtunnel.zip" in r.headers["content-disposition"] and "/" not in r.headers["content-disposition"].split("filename")[1]
    assert b.get("/api/projektdatei/zip").status_code == 409 and b.get("/api/projektdatei").json()["frei"] is True
    assert b.post("/api/projektdatei", files={"datei": ("x.zip", b"nichts")}).status_code == 422
    e = b.post("/api/projektdatei", files={"datei": ("x.zip", r.content)})
    assert e.status_code == 200 and e.json()["projekt"] == WERTE["projekt_code"]
    assert b.get("/api/auswertung").json() == a.get("/api/auswertung").json()
    r = b.post("/api/projektdatei", files={"datei": ("x.zip", r.content)})
    assert r.status_code == 409 and "projekt-oeffnen" in r.json()["detail"]


def test_kommandozeile(quelle, tmp_path, capsys):
    ziel = tmp_path / "p.zip"
    assert cli.main(["projekt-sichern", "--arbeit", str(quelle[0]), "--ziel", str(ziel)]) == 0
    assert "alle Projektdaten" in capsys.readouterr().out
    assert cli.main(["projekt-sichern", "--arbeit", str(quelle[0]), "--ziel", str(ziel)]) == 1       # nie ueberschreiben
    assert cli.main(["projekt-oeffnen", str(ziel), "--arbeit", str(tmp_path / "neu")]) == 0
    assert cli.main(["projekt-oeffnen", str(ziel), "--arbeit", str(tmp_path / "neu")]) == 1
    assert "nicht überschrieben" in capsys.readouterr().err
