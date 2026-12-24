"""Dieselben Faelle in GroundTunnel und GroundML: ob ein Paket gueltig ist, haengt nicht davon ab, wer es liest.
Diese Datei ist in beiden Repositories bis auf die Importe gleich; einen neuen Fall in beiden eintragen."""
from __future__ import annotations

import hashlib
import json

import pytest

from groundtunnel import paket as pk
from groundtunnel.woerterbuch import standard

GEERBT = json.dumps({"egal": 1}).encode()
SHA = hashlib.sha256(GEERBT).hexdigest()


def _manifest(**mehr) -> dict:
    return {"package": "ground-package/0.1", "project": "p", "from": "ground-model", "next": None,
            "dictionary": standard().kennung, "crs": None, "created": "2026-12-23T00:00:00Z",
            "files": [{"path": "a.csv", "type": "Thema", "thema": "bohrungen"}], "inherits": []} | mehr


FAELLE = [
    ("gueltig", {}, None),
    ("Zeitzone als Versatz", {"created": "2026-12-23T00:00:00+01:00"}, None),
    ("ohne Zeitzone", {"created": "2026-12-23T00:00:00"}, "Zeitzone"),
    ("kein Datum", {"created": "gestern"}, "ISO 8601"),
    ("fremdes Thema", {"files": [{"path": "a.csv", "type": "Thema", "thema": "gibtsnicht"}]}, "unbekanntes Thema"),
    ("Datei fehlt", {"files": [{"path": "b.csv", "type": "Thema"}]}, "fehlt"),
    ("falsche Summe", {"files": [{"path": "a.csv", "type": "Thema", "sha256": "0" * 64}]}, "sha256"),
    ("fremdes Woerterbuch", {"dictionary": "ground-dict@0.1"}, "passt nicht"),
    ("Erbe liegt bei", {"inherits": [{"manifest": "erbe/m.json", "sha256": SHA}]}, None),
    ("Erbe im Netz", {"inherits": [{"manifest": "HTTP://x/m.json", "sha256": SHA}]}, None),
    ("Erbe ausserhalb", {"inherits": [{"manifest": "../draussen.json", "sha256": SHA}]}, "unsicherer Pfad"),
    ("Erbe mit Backslash", {"inherits": [{"manifest": "..\\draussen.json", "sha256": SHA}]}, "unsicherer Pfad"),
    ("Erbe mit fremdem Schema", {"inherits": [{"manifest": "x://../../draussen.json", "sha256": SHA}]}, "unsicherer Pfad"),
    ("Erbe verfaelscht", {"inherits": [{"manifest": "erbe/m.json", "sha256": "0" * 64}]}, "sha256"),
]


@pytest.mark.parametrize("mehr, befund", [f[1:] for f in FAELLE], ids=[f[0] for f in FAELLE])
def test_paketvertrag(tmp_path, mehr, befund):
    ordner = tmp_path / "paket"
    (ordner / "erbe").mkdir(parents=True)
    (ordner / "a.csv").write_bytes(b"bohrung_id\nB1\n")
    (ordner / "erbe" / "m.json").write_bytes(GEERBT)
    (tmp_path / "draussen.json").write_bytes(GEERBT)
    befunde = pk.pruefen(_manifest(**mehr), ordner, standard())
    if befund is None:
        assert befunde == []
    else:
        assert len(befunde) == 1 and befund in befunde[0], befunde
