"""Erklaerungen zu Werten, Einstellungen und Schritten (dictionary/ground-cards.json, docs/03 §6).

Eine Karte sagt, was ein Wert bedeutet, wie er gerechnet wird, wo man vorsichtig sein muss und worauf das beruht: Werk,
Seite und Stand der Quelle, oder dass es eine eigene Festlegung ist. Die Datei gehoert GroundTunnel, GroundML liest eine
byte-gleiche Kopie. Sie aendert keine Berechnung und steht nicht im Data Dictionary: Pakete und Ergebnisse bleiben gleich.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from . import WURZEL

DATEI = WURZEL / "dictionary" / "ground-cards.json"
FORMAT = "ground-cards/0.1"
TEXTE = ("titel", "bedeutung", "rechnung", "vorsicht")
STAENDE = ("seite_bestaetigt", "seite_offen", "nur_kurzfassung", "eigene_festlegung")


@lru_cache(maxsize=1)
def standard() -> dict:
    return json.loads(DATEI.read_text(encoding="utf-8"))


def befunde(d: dict) -> list[str]:
    """Was an der Datei nicht stimmt: jede Karte ganz, jede Quelle mit Stelle und Stand, jeder Verweis aufloesbar."""
    b = [] if d.get("format") == FORMAT else [f"Format {d.get('format')!r} statt {FORMAT}"]
    if set(d["staende"]) != set(STAENDE):
        b.append(f"Stände {sorted(d['staende'])} statt {sorted(STAENDE)}")
    ids = [k["id"] for k in d["karten"]]
    b += [f"Karte {i} doppelt" for i in sorted({i for i in ids if ids.count(i) > 1})]
    genutzt = set()
    for k in d["karten"]:
        b += [f"{k['id']}: {t} fehlt" for t in TEXTE if not str(k.get(t) or "").strip()]
        if not k.get("quellen"):
            b.append(f"{k['id']}: keine Quelle und keine eigene Festlegung")
        for q in k.get("quellen") or []:
            wo = f"{k['id']} – {q.get('werk') or 'eigene Festlegung'}"
            if q.get("stand") not in STAENDE:
                b.append(f"{wo}: Stand {q.get('stand')!r} unbekannt")
            if not str(q.get("stelle") or "").strip() or not str(q.get("wofuer") or "").strip():
                b.append(f"{wo}: Stelle oder Aussage fehlt")
            if (q.get("werk") is None) != (q.get("stand") == "eigene_festlegung"):
                b.append(f"{wo}: eine eigene Festlegung hat kein Werk, jede andere Quelle hat eines")
            if q.get("werk") is not None and q["werk"] not in d["quellen"]:
                b.append(f"{wo}: Werk steht nicht in den Quellen")
            if (q.get("stand") == "seite_bestaetigt") != bool(q.get("bestaetigt_am")):
                b.append(f"{wo}: bestätigt nur mit Datum (bestaetigt_am), das eine Person einträgt")
            genutzt.add(q.get("werk"))
    b += [f"Quelle {w} wird nicht zitiert" for w in sorted(set(d["quellen"]) - genutzt)]
    begriffe = [g["begriff"] for g in d["glossar"]]
    b += [f"Begriff {g} doppelt" for g in sorted({g for g in begriffe if begriffe.count(g) > 1})]
    for g in d["glossar"]:
        if not str(g.get("erklaerung") or "").strip():
            b.append(f"Begriff {g['begriff']}: Erklärung fehlt")
        if g.get("karte") and g["karte"] not in ids:
            b.append(f"Begriff {g['begriff']}: Karte {g['karte']} gibt es nicht")
    return b
