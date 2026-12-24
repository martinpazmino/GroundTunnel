"""Erklaerungen (dictionary/ground-cards.json): jede Karte ganz, jede Quelle mit Stelle und Stand, jeder Wert der Seite mit
Karte. Die Datei wird gelesen, nie gerechnet: Pakete und Ergebnisse haengen nicht von ihr ab."""
from __future__ import annotations

import copy
import importlib
import re

import pytest
from fastapi.testclient import TestClient

from groundtunnel import WURZEL, karten
from groundtunnel.server import app_bauen
from groundtunnel.woerterbuch import standard

WEB = WURZEL / "groundtunnel" / "web"


def test_karten_sind_vollstaendig():
    assert karten.befunde(karten.standard()) == []


def _mit(aendern) -> list[str]:
    d = copy.deepcopy(karten.standard())
    aendern(d)
    return karten.befunde(d)


@pytest.mark.parametrize("aendern, befund", [
    (lambda d: d["karten"][0].pop("vorsicht"), "vorsicht fehlt"),
    (lambda d: d["karten"][0].update(quellen=[]), "keine Quelle"),
    (lambda d: d["karten"][0]["quellen"][0].update(stelle=""), "Stelle oder Aussage fehlt"),
    (lambda d: d["karten"][0]["quellen"][0].pop("stand"), "unbekannt"),
    (lambda d: d["karten"][0]["quellen"][0].update(stand="seite_bestaetigt"), "nur mit Datum"),
    (lambda d: d["karten"][0]["quellen"][0].update(stand="eigene_festlegung"), "hat kein Werk"),
    (lambda d: d["karten"][0]["quellen"][0].update(werk="erfunden-2020"), "steht nicht in den Quellen"),
    (lambda d: d["quellen"].update({"uebrig-2020": {"titel": "x"}}), "wird nicht zitiert"),
    (lambda d: d["glossar"][0].update(karte="fehlt"), "gibt es nicht"),
    (lambda d: d["karten"].append(d["karten"][0]), "doppelt"),
])
def test_pruefung_greift(aendern, befund):
    assert any(befund in b for b in _mit(aendern)), _mit(aendern)


def test_groessen_stehen_im_woerterbuch():
    bekannt = {g.id for g in standard().groessen()}
    assert {g for k in karten.standard()["karten"] for g in k["groessen"]} <= bekannt


def test_jeder_wert_der_seite_hat_eine_karte():
    """Die Auswahl unter »Ringwerte«: wer einen Wert hinzufuegt, schreibt seine Karte."""
    js = (WEB / "ansichten.js").read_text(encoding="utf-8")
    auswahl = js[js.index('const wahl = el("select"'):]
    werte = re.findall(r'\["(\w+)_median"', auswahl[:auswahl.index(".filter(")])
    mit_karte = {g for k in karten.standard()["karten"] for g in k["groessen"]}
    assert len(werte) >= 5 and set(werte) <= mit_karte, sorted(set(werte) - mit_karte)


def test_verweise_der_seite_gibt_es():
    ids = {k["id"] for k in karten.standard()["karten"]}
    js = (WEB / "ansichten.js").read_text(encoding="utf-8") + (WEB / "app.js").read_text(encoding="utf-8")
    genannt = set(re.findall(r'karteFinden\("(\w+)"\)', js))
    assert genannt and genannt <= ids


def test_rechenstellen_gibt_es():
    """`implementierung` zeigt auf den Code, den die Karte beschreibt (die Stellen in GroundML prueft GroundML)."""
    eigene = [i for k in karten.standard()["karten"] for i in k["implementierung"] if i.startswith("groundtunnel.")]
    assert eigene
    for stelle in eigene:
        modul, name = stelle.split(":")
        assert hasattr(importlib.import_module(modul), name), stelle


def test_keine_internen_kennungen_in_den_texten():
    """Kennungen der Entscheidungen und Hypothesen (GT15, D3.2, H10) sagen der Leserin nichts."""
    d = karten.standard()
    texte = [k[t] for k in d["karten"] for t in karten.TEXTE] + [g["erklaerung"] for g in d["glossar"]]
    assert [t for t in texte if re.search(r"\b(GT|ML|D|H|F|RQ|Z|M)\d+(\.\d)?\b", t)] == []


def test_route(tmp_path):
    r = TestClient(app_bauen(tmp_path)).get("/api/karten")
    assert r.status_code == 200 and r.json() == karten.standard()
