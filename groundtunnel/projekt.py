"""Projekt und TBM: die Angaben zu Beginn eines Projekts (docs/06 §1).

Baugrund, Maschine (Maschinen-Deckblatt der Datenanforderung), Tübbingring und Vortrieb sind Groessen des Themas
`projekt` im Woerterbuch; die Parameter der Auswertung (Bohrungsfenster, Modell) sind Einstellungen dieser App. Alles
liegt in <arbeit>/projekt.json. Werte ausserhalb des Bereichs werden gespeichert und markiert (GT9); ein Wert, der
sich nicht lesen laesst, wird abgelehnt (ein Formular kann man korrigieren).
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .werte import ganzzahl_lesen, ist_leer, kategorie_lesen, text_lesen, zahl_lesen
from .woerterbuch import Woerterbuch

PROFIL = "groundtunnel-projekt/0.1"
DATEI = "projekt.json"

# Gruppen des Formulars (Reihenfolge der Seite); jede Groesse des Themas steht in genau einer Gruppe (Test).
GRUPPEN: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("projekt", "Projekt", ("projekt_code", "vortrieb_bezeichnung", "vortriebsrichtung", "koordinatensystem",
                            "hoehensystem")),
    ("baugrund", "Baugrund", ("baugrund_art",)),
    ("tbm", "TBM", ("tbm_typ", "tbm_bezeichnung", "ausbruchdurchmesser", "schildlaenge", "abstand_schneidrad_station",
                    "abstand_schneidrad_ringbau", "oeffnungsgrad", "antriebsleistung", "max_drehmoment",
                    "max_vorschubkraft", "max_drehzahl", "max_stuetzdruck")),
    ("ring", "Tübbingring", ("ringbreite", "ring_aussendurchmesser", "ring_innendurchmesser", "segmente_je_ring",
                             "konizitaet")),
    ("vortrieb", "Vortrieb", ("vortrieb_station_start", "vortrieb_station_ende", "ring_erster", "ring_anzahl")),
)

# Parameter der Auswertung: (Standard, kleinster, groesster Wert, Erklaerung). Die Fenster folgen dem Vorgehensplan
# der Bachelorarbeit (D3.2, D4.1–D4.3): ±5 m, Kontrolle ±2 m und ±10 m, Versatz ≤ 25 m, mindestens 3 Ringe.
AUSWERTUNG: dict[str, tuple[object, float, float, str]] = {
    "fenster_halbbreite": (5.0, 0.5, 50.0, "Halbe Breite des Bohrungsfensters in m (Hauptauswertung)"),
    "fenster_kontrolle": ([2.0, 10.0], 0.5, 50.0, "Weitere halbe Breiten in m als Kontrolle"),
    "max_versatz": (25.0, 0.0, 500.0, "Größter seitlicher Versatz einer Bohrung zur Achse in m"),
    "interpolation_korridor": (0.0, 0.0, 5000.0, "Größter Versatz der Nachbarbohrungen der Interpolation ohne die "
                               "Bohrung in m (0 = alle Bohrungen)"),
    "navigation": ("ja", 0, 0, "Gefahrene Lage (Lageabweichung je Ring) auf Achshöhe und Versatz anwenden: ja, nein"),
    "navigation_vorzeichen_h": (1, -1, 1, "Horizontale Lageabweichung der Quelle: 1 = rechts in Vortriebsrichtung "
                                "positiv, −1 = links"),
    "navigation_vorzeichen_v": (1, -1, 1, "Vertikale Lageabweichung der Quelle: 1 = nach oben positiv, −1 = nach unten"),
    "ringnummer_pruefen": ("ja", 0, 0, "Ringnummer und Tunnelmeter der TBM-Daten gegen den gefahrenen Weg prüfen und "
                           "festgehaltene Werte berichtigen: ja, nein"),
    "min_ringe": (3, 1, 100, "Mindestanzahl gültiger Ringe je Fenster"),
    "dominanz": (75.0, 50.0, 100.0, "Anteil an der Ortsbrust in %, ab dem eine Schicht vorherrscht"),
    "anlaufphase_ringe": (0, 0, 5000, "Ringe der Anlaufphase ab dem ersten Ring (nicht in der Referenz)"),
    "modell_breite": (0.0, 0.0, 1000.0, "Breite des Modells quer zur Achse in m (0 = 4 × Durchmesser)"),
    "modell_ringe": ("alle", 0, 0, "Tunnel im Modell: alle (je Ring ein Körper), roehre (ein Körper), keine"),
}
MODELL_RINGE = ("alle", "roehre", "keine")
AUSWAHL = {"modell_ringe": MODELL_RINGE, "navigation": ("ja", "nein"), "ringnummer_pruefen": ("ja", "nein")}


class ProjektFehler(ValueError):
    def __init__(self, befunde: list[str]):
        super().__init__("; ".join(befunde))
        self.befunde = befunde


@dataclass
class Projekt:
    werte: dict[str, object] = field(default_factory=dict)
    auswertung: dict[str, object] = field(default_factory=dict)
    hinweise: list[str] = field(default_factory=list)
    geaendert: str | None = None

    def wert(self, id: str, standard: object = None) -> object:
        v = self.werte.get(id)
        return standard if v is None else v

    @property
    def radius(self) -> float | None:
        d = self.werte.get("ausbruchdurchmesser")
        return float(d) / 2 if d else None

    @property
    def ortsbrustflaeche(self) -> float | None:
        r = self.radius
        return math.pi * r * r if r else None

    @property
    def richtung(self) -> int:
        """+1, wenn die Station im Vortrieb steigt (Standard), sonst -1."""
        return -1 if self.werte.get("vortriebsrichtung") == "fallend" else 1

    def param(self, name: str) -> object:
        return self.auswertung.get(name, AUSWERTUNG[name][0])

    def als_dict(self, w: Woerterbuch) -> dict:
        return {"profil": PROFIL, "woerterbuch": w.kennung, "werte": self.werte,
                "auswertung": {k: self.param(k) for k in AUSWERTUNG}, "hinweise": self.hinweise,
                "geaendert": self.geaendert}


def _lesen(g, roh: object) -> tuple[object, str | None]:
    """Ein Formularwert in der Einheit des Woerterbuchs; (None, Befund), wenn er nicht lesbar ist."""
    if ist_leer(roh):
        return None, None
    if g.typ == "zahl":
        return zahl_lesen(roh)
    if g.typ == "ganzzahl":
        return ganzzahl_lesen(roh)
    if g.typ == "kategorie":
        return kategorie_lesen(roh, g)
    return text_lesen(roh)


def pruefen(werte: dict, auswertung: dict | None, w: Woerterbuch) -> Projekt:
    """Liest und prueft ein Formular; ProjektFehler mit allen Befunden, wenn etwas nicht lesbar ist."""
    eigene = {g.id: g for g in w.groessen("projekt")}
    fehler: list[str] = []
    hinweise: list[str] = []
    gelesen: dict[str, object] = {}
    for k, roh in (werte or {}).items():
        g = eigene.get(k)
        if g is None:
            fehler.append(f"{k!r} gehört nicht zum Projekt")
            continue
        v, befund = _lesen(g, roh)
        if befund:
            fehler.append(f"{g.name}: „{roh}“ nicht lesbar"
                          + (f" (erlaubt: {', '.join(g.werte)})" if g.typ == "kategorie" else ""))
            continue
        if v is None:
            continue
        if g.bereich and isinstance(v, (int, float)) and not g.bereich[0] <= v <= g.bereich[1]:
            hinweise.append(f"{g.name}: {v:g} {g.einheit or ''} außerhalb {g.bereich[0]:g} … {g.bereich[1]:g}".strip())
        gelesen[k] = v
    a = dict(auswertung or {})
    aus: dict[str, object] = {}
    for k, roh in a.items():
        if k not in AUSWERTUNG:
            fehler.append(f"unbekannter Parameter {k!r}")
            continue
        std, lo, hi, text = AUSWERTUNG[k]
        if k in AUSWAHL:
            if roh not in AUSWAHL[k]:
                fehler.append(f"{text}: „{roh}“ (erlaubt: {', '.join(AUSWAHL[k])})")
            else:
                aus[k] = roh
            continue
        liste = roh if k == "fenster_kontrolle" else [roh]
        if not isinstance(liste, list):
            fehler.append(f"{text}: Liste erwartet")
            continue
        zahlen = []
        for x in liste:
            z, befund = zahl_lesen(x)
            if befund or z is None or not lo <= z <= hi or (k.startswith("navigation_vorzeichen") and abs(z) != 1):
                fehler.append(f"{text}: „{x}“ (erlaubt {lo:g} … {hi:g})")
            else:
                zahlen.append(int(z) if isinstance(std, int) else float(z))
        if len(zahlen) == len(liste):
            aus[k] = sorted(set(zahlen)) if k == "fenster_kontrolle" else zahlen[0]
    if fehler:
        raise ProjektFehler(fehler)
    hinweise += _stimmigkeit(gelesen)
    return Projekt(gelesen, aus, hinweise)


def _stimmigkeit(v: dict) -> list[str]:
    """Angaben, die sich widersprechen; markiert, nicht abgelehnt (vielleicht ist nur eine davon falsch)."""
    h = []
    d, da, di = v.get("ausbruchdurchmesser"), v.get("ring_aussendurchmesser"), v.get("ring_innendurchmesser")
    if da and di and di >= da:
        h.append("Innendurchmesser des Rings ist nicht kleiner als der Außendurchmesser")
    if d and da and da > d:
        h.append("Außendurchmesser des Rings ist größer als der Ausbruchdurchmesser")
    s0, s1 = v.get("vortrieb_station_start"), v.get("vortrieb_station_ende")
    if s0 is not None and s1 is not None:
        steigt = s1 > s0
        if v.get("vortriebsrichtung") == "fallend" and steigt or v.get("vortriebsrichtung") == "steigend" and not steigt:
            h.append("Station am Ziel passt nicht zur Vortriebsrichtung")
        n, b = v.get("ring_anzahl"), v.get("ringbreite")
        if n and b and abs(abs(s1 - s0) - n * b) > max(5 * b, 0.02 * abs(s1 - s0)):
            h.append(f"Ringanzahl × Ringbreite ({n * b:.1f} m) passt nicht zur Länge des Vortriebs ({abs(s1 - s0):.1f} m)")
    return h


def vollstaendig(p: Projekt, w: Woerterbuch) -> list[str]:
    """Pflichtangaben, die noch fehlen (leer = vollstaendig)."""
    gruppe = w.thema("projekt").pflicht[0]
    return [w.groesse(g).name for g in gruppe if p.werte.get(g) is None]


def laden(wurzel: Path | str, w: Woerterbuch) -> Projekt:
    """Projekt des Arbeitsplatzes; ein leeres, wenn noch keins gespeichert ist."""
    pfad = Path(wurzel) / DATEI
    if not pfad.is_file():
        return Projekt()
    try:
        d = json.loads(pfad.read_text(encoding="utf-8"))
        werte, auswertung = d.get("werte", {}), d.get("auswertung", {})
    except (ValueError, AttributeError) as e:
        raise ProjektFehler([f"{DATEI} ist nicht lesbar ({pfad}): {e}. Neu speichern hebt die Datei als "
                             f"{DATEI}.defekt auf"]) from e
    p = pruefen(werte, auswertung, w)
    p.geaendert = d.get("geaendert")
    return p


def speichern(wurzel: Path | str, p: Projekt, w: Woerterbuch) -> Path:
    pfad = Path(wurzel) / DATEI
    pfad.parent.mkdir(parents=True, exist_ok=True)
    try:
        laden(wurzel, w)
    except ProjektFehler:                                       # nicht lesbar: aufheben, nicht ueberschreiben (GT50)
        os.replace(pfad, pfad.with_name(DATEI + ".defekt"))
    p.geaendert = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    tmp = pfad.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(p.als_dict(w), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, pfad)
    return pfad
