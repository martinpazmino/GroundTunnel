"""Laengsschnitt aus einem vektorisierten PDF (docs/06 §2.2): kalibrieren, Linien finden, Rollen vorschlagen.

1. Kalibrierung: Stationsbeschriftungen (`1+200`, `km 1+250,00`) liefern x → Station, eine Spalte von
   Hoehenbeschriftungen (`35.00`, `NN+30`) liefert y → Hoehe; jeweils eine Gerade durch die meisten Beschriftungen
   (robust gegen andere Zahlen der Zeichnung). Gelingt das nicht, kalibriert die Nutzerin mit zwei Punkten je Achse.
2. Kandidaten: Strichlinien gleichen Stils werden zu Linienzuegen verbunden, gefuellte Flaechen gleicher Farbe zu einer
   Flaeche zusammengefasst (ihre Unterkante ist die Unterkante einer Schicht). Behalten wird, was ueber einen
   nennenswerten Teil der Stationen laeuft und eine Funktion der Station ist (keine Bohrsaeulen, keine Rahmen).
3. Vorschlag: Firste und Sohle (zwei Linien im Abstand des Durchmessers), Gelaende (oberste lange Linie),
   Grundwasser (blau oder gestrichelt), Schichtgrenzen, Raster (viele gleiche waagrechte Linien) ignorieren; Namen
   der Schichten aus den Beschriftungen zwischen den Linien. Uebernommen wird nur, was die Nutzerin bestaetigt (GT11).

Das Ergebnis ist dieselbe Tabelle wie beim Hochladen einer Tabelle des Themas laengsschnitt.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import numpy as np

from .laengsschnitt import Laengsschnitt, Linie, Schicht, ordnen
from . import laengsschnitt_flaechen as lf
from .laengsschnitt_flaechen import Flaechenschnitt, keine_schichtfarbe

ROLLEN = ("gelaende", "achse", "firste", "sohle", "grundwasser", "schichtgrenze", "schicht", "ignorieren")
_STATION = re.compile(r"^(?:km\s*)?([+-]?\d{1,4})\s*\+\s*(\d{1,3}(?:[.,]\d+)?)$", re.I)
_HOEHE = re.compile(r"^(?:NN|NHN|m)?\s*[+]?\s*(-?\d{1,4}(?:[.,]\d{1,3})?)$", re.I)
_WORT = re.compile(r"[A-Za-zÄÖÜäöüß]{2,}")
MAX_KANDIDATEN = 60
LUECKE_ANTEIL = 0.02         # Striche einer Strichlinie: Luecke hoechstens 2 % der Breite der Beschriftungen
MAX_TEILE_HUELLE = 20        # eine Farbe in mehr Teilen ist eine Farbflaeche (laengsschnitt_flaechen), keine Linie


class PdfFehler(ValueError):
    pass


def _pymupdf():
    import pymupdf
    return pymupdf


# --- Kalibrierung -----------------------------------------------------------------------------------------------
@dataclass
class Gerade:
    """Wert = a · Koordinate + b, mit den Beschriftungen, die sie tragen."""
    a: float
    b: float
    punkte: list[tuple[float, float]]
    residuum: float
    quelle: str

    def wert(self, k):
        return self.a * np.asarray(k, dtype=float) + self.b

    def koordinate(self, wert: float) -> float:
        return (wert - self.b) / self.a

    def als_dict(self) -> dict:
        return {"a": self.a, "b": self.b, "punkte": [[round(k, 2), v] for k, v in self.punkte],
                "residuum": round(self.residuum, 4), "quelle": self.quelle}


def _zahl(t: str) -> float:
    return float(t.replace(",", "."))


def station_wert(text: str) -> float | None:
    m = _STATION.match(text.strip())
    if not m:
        return None
    km, m_ = m.groups()
    return int(km) * 1000 + (_zahl(m_) if not km.startswith("-") else -_zahl(m_))


def _robust(punkte: list[tuple[float, float]], toleranz, vorzeichen: int | None = None) -> Gerade | None:
    """Gerade durch die meisten Punkte (alle Paare probieren), dann kleinste Quadrate auf diesen."""
    if len(punkte) < 3:
        return None
    k = np.array([p[0] for p in punkte])
    v = np.array([p[1] for p in punkte])
    beste: tuple[int, float, np.ndarray] | None = None
    n = len(punkte)
    paare = [(i, j) for i in range(n) for j in range(i + 1, n)]
    if len(paare) > 4000:                                              # grosse Mengen: Stichprobe, fest
        rng = np.random.default_rng(0)
        paare = [paare[i] for i in rng.choice(len(paare), 4000, replace=False)]
    for i, j in paare:
        if abs(k[j] - k[i]) < 1.0 or v[i] == v[j]:
            continue
        a = (v[j] - v[i]) / (k[j] - k[i])
        if vorzeichen is not None and np.sign(a) != vorzeichen:
            continue
        b = v[i] - a * k[i]
        tol = toleranz(a)
        drin = np.abs(a * k + b - v) <= tol
        anzahl = int(drin.sum())
        fehler = float(np.abs(a * k + b - v)[drin].mean())
        if beste is None or anzahl > beste[0] or anzahl == beste[0] and fehler < beste[1]:
            beste = (anzahl, fehler, drin)
    if beste is None or beste[0] < 3:
        return None
    drin = beste[2]
    a, b = np.polyfit(k[drin], v[drin], 1)
    res = float(np.max(np.abs(a * k[drin] + b - v[drin])))
    # eindeutige Werte: drei gleiche Beschriftungen tragen keine Gerade
    if len(set(np.round(v[drin], 3))) < 3:
        return None
    return Gerade(float(a), float(b), [(float(x), float(y)) for x, y in zip(k[drin], v[drin])], res, "automatisch")


def kalibrieren(woerter: list[tuple]) -> tuple[Gerade | None, Gerade | None, list[str]]:
    """(Station, Hoehe, Hinweise) aus den Woertern der Seite (x0, y0, x1, y1, text, …)."""
    hinweise = []
    st = []
    for w in woerter:
        s = station_wert(w[4])
        if s is not None:
            st.append(((w[0] + w[2]) / 2, s))
    station = _robust(st, lambda a: max(0.5, abs(a) * 3.0))
    if station is None:
        hinweise.append(f"Station nicht kalibriert ({len(st)} Stationsbeschriftungen gefunden, mindestens 3 nötig)")
    # Hoehen: Zahlen untereinander (gleiche x-Mitte), Hoehe steigt nach oben (y faellt)
    zahlen = []
    for w in woerter:
        if station_wert(w[4]) is not None:
            continue
        m = _HOEHE.match(w[4].strip())
        if m:
            zahlen.append(((w[0] + w[2]) / 2, (w[1] + w[3]) / 2, _zahl(m.group(1)), w[2]))
    spalten: dict[int, list] = defaultdict(list)
    for x, y, v, x1 in zahlen:
        spalten[round(x1 / 4)].append((y, v))                          # rechtsbuendige Spalten: rechte Kante
    hoehe = None
    for _, pkt in sorted(spalten.items(), key=lambda kv: -len(kv[1])):
        if len(pkt) < 3:
            break
        g = _robust(pkt, lambda a: max(0.05, abs(a) * 2.0), vorzeichen=-1)
        if g is not None and (hoehe is None or len(g.punkte) > len(hoehe.punkte)):
            hoehe = g
    if hoehe is None:
        hinweise.append("Höhe nicht kalibriert (keine Spalte mit mindestens 3 Höhenbeschriftungen)")
    return station, hoehe, hinweise


def manuell(punkte: list[list[float]], quelle: str) -> Gerade:
    """Gerade aus zwei (oder mehr) Punkten (Koordinate im PDF, Wert)."""
    if len(punkte) < 2:
        raise PdfFehler(f"{quelle}: mindestens zwei Punkte")
    k = np.array([p[0] for p in punkte], dtype=float)
    v = np.array([p[1] for p in punkte], dtype=float)
    if np.ptp(k) < 1.0 or np.ptp(v) == 0:
        raise PdfFehler(f"{quelle}: die Punkte liegen zu dicht oder haben denselben Wert")
    a, b = np.polyfit(k, v, 1)
    return Gerade(float(a), float(b), [(float(x), float(y)) for x, y in zip(k, v)],
                  float(np.max(np.abs(a * k + b - v))), "manuell")


# --- Kandidaten ---------------------------------------------------------------------------------------------------
@dataclass
class Kandidat:
    id: str
    art: str                         # "linie" oder "flaeche"
    farbe: str                       # Strich- oder Fuellfarbe als #rrggbb
    breite: float
    gestrichelt: bool
    pdf: list[list[float]]           # Linie bzw. Unterkante der Flaeche in PDF-Koordinaten (x, y)
    oben_pdf: list[list[float]] = field(default_factory=list)       # nur Flaechen: Oberkante
    stuecke: int = 1
    raster: bool = False

    def als_dict(self) -> dict:
        return {"id": self.id, "art": self.art, "farbe": self.farbe, "breite": round(self.breite, 2),
                "gestrichelt": self.gestrichelt, "pdf": [[round(x, 2), round(y, 2)] for x, y in self.pdf],
                "oben_pdf": [[round(x, 2), round(y, 2)] for x, y in self.oben_pdf], "stuecke": self.stuecke,
                "raster": self.raster}


def _hex(rgb) -> str:
    if not rgb:
        return ""
    return "#" + "".join(f"{max(0, min(255, round(c * 255))):02x}" for c in rgb[:3])


def _bezier(p0, p1, p2, p3, n=8):
    t = np.linspace(0, 1, n)[:, None]
    pts = ((1 - t) ** 3) * p0 + 3 * ((1 - t) ** 2) * t * p1 + 3 * (1 - t) * t * t * p2 + t ** 3 * p3
    return [tuple(p) for p in pts]


def _segmente(zeichnung: dict) -> list[tuple[tuple, tuple]]:
    segs = []
    for it in zeichnung["items"]:
        if it[0] == "l":
            segs.append(((it[1].x, it[1].y), (it[2].x, it[2].y)))
        elif it[0] == "c":
            pts = _bezier(*(np.array([p.x, p.y]) for p in it[1:5]))
            segs += list(zip(pts[:-1], pts[1:]))
    return segs


def _ketten(segs: list[tuple[tuple, tuple]], tol: float = 0.6) -> list[list[tuple[float, float]]]:
    """Segmente zu Linienzuegen verbinden (Endpunkte innerhalb tol); Verzweigungen beenden einen Zug."""
    def knoten(p):
        return (round(p[0] / tol), round(p[1] / tol))
    nachbarn: dict[tuple, list[int]] = defaultdict(list)
    for i, (a, b) in enumerate(segs):
        if knoten(a) == knoten(b):
            continue
        nachbarn[knoten(a)].append(i)
        nachbarn[knoten(b)].append(i)
    benutzt = [False] * len(segs)
    zuege = []

    def laufen(start_seg: int, start_knoten: tuple) -> list:
        zug = []
        seg, k = start_seg, start_knoten
        while seg is not None and not benutzt[seg]:
            benutzt[seg] = True
            a, b = segs[seg]
            if knoten(a) == k:
                zug.append(a), zug.append(b)
                k = knoten(b)
            else:
                zug.append(b), zug.append(a)
                k = knoten(a)
            weiter = [s for s in nachbarn[k] if not benutzt[s]]
            seg = weiter[0] if len(nachbarn[k]) == 2 and weiter else None
        return zug

    # zuerst von Enden aus (Grad 1 oder Verzweigung), dann geschlossene Zuege
    for k, segs_k in nachbarn.items():
        if len(segs_k) != 2:
            for s in segs_k:
                if not benutzt[s]:
                    zuege.append(laufen(s, k))
    for s in range(len(segs)):
        if not benutzt[s] and knoten(segs[s][0]) != knoten(segs[s][1]):
            zuege.append(laufen(s, knoten(segs[s][0])))
    out = []
    for z in zuege:
        pts = [z[0]] + [p for i, p in enumerate(z[1:], 1) if knoten(p) != knoten(z[i - 1])]
        out.append(pts)
    return out


def _monoton(pts: list[tuple[float, float]], tol: float = 1.0) -> list[list[tuple[float, float]]]:
    """In Stuecke teilen, in denen x nur in eine Richtung laeuft; jedes Stueck nach x sortiert."""
    if len(pts) < 2:
        return []
    stuecke, aktuell, richtung = [], [pts[0]], 0
    for p in pts[1:]:
        dx = p[0] - aktuell[-1][0]
        r = 0 if abs(dx) <= tol else int(np.sign(dx))
        if r and richtung and r != richtung:
            stuecke.append(aktuell)
            aktuell = [aktuell[-1]]
            richtung = 0
        aktuell.append(p)
        richtung = richtung or r
    stuecke.append(aktuell)
    return [sorted(s, key=lambda p: p[0]) for s in stuecke if len(s) >= 2]


def _huelle(polygon: list[tuple[float, float]], unten: bool, n: int = 200) -> list[tuple[float, float]]:
    """Untere (in PDF: groesstes y) bzw. obere Kante eines geschlossenen Polygons ueber x."""
    p = np.array(polygon + [polygon[0]], dtype=float)
    x0, x1 = p[:, 0].min(), p[:, 0].max()
    if x1 - x0 < 1:
        return []
    xs = np.linspace(x0 + 1e-6, x1 - 1e-6, n)
    out = []
    for x in xs:
        ys = []
        for (ax, ay), (bx, by) in zip(p[:-1], p[1:]):
            if (ax - x) * (bx - x) <= 0 and ax != bx:
                ys.append(ay + (x - ax) * (by - ay) / (bx - ax))
        if ys:
            out.append((float(x), float(max(ys) if unten else min(ys))))
    return out


def kandidaten(zeichnungen: list[dict], x_spanne: float) -> list[Kandidat]:
    """Linien und Flaechen, die als Gelaende, Tunnel, Grundwasser oder Schichtgrenze in Frage kommen."""
    mindest = max(0.08 * x_spanne, 20.0)
    gruppen: dict[tuple, list] = defaultdict(list)
    flaechen: dict[str, list] = defaultdict(list)
    for z in zeichnungen:
        segs = _segmente(z)
        if not segs:
            continue
        if z.get("fill") and z.get("type") in ("f", "fs") and not keine_schichtfarbe(z["fill"]):
            for zug in _ketten(segs) or []:
                if len(zug) >= 3:
                    flaechen[_hex(z["fill"])].append(zug)
        if z.get("color") and z.get("type") in ("s", "fs"):
            stil = (_hex(z["color"]), round(float(z.get("width") or 0), 1), bool(z.get("dashes") and
                                                                                   z["dashes"] not in ("[] 0", "")))
            gruppen[stil] += segs
    out: list[Kandidat] = []
    luecke = max(5.0, LUECKE_ANTEIL * x_spanne)
    for (farbe, breite, strich), segs in gruppen.items():
        stuecke = [st for zug in _ketten(segs) for st in _monoton(zug)]
        for stueck, _ in _luecken_schliessen(stuecke, luecke):
            xs = [p[0] for p in stueck]
            if max(xs) - min(xs) >= mindest:
                out.append(Kandidat("", "linie", farbe, breite, strich, [list(p) for p in stueck]))
    for farbe, polys in flaechen.items():
        if len(polys) > MAX_TEILE_HUELLE:
            continue                       # zerstueckelte Farbflaeche: als Raster gelesen, nicht als Huelle
        unten, oben = [], []
        for poly in polys:
            unten += _huelle(poly, True)
            oben += _huelle(poly, False)
        if not unten:
            continue
        unten.sort(key=lambda p: p[0])
        oben.sort(key=lambda p: p[0])
        if unten[-1][0] - unten[0][0] >= mindest:
            out.append(Kandidat("", "flaeche", farbe, 0.0, False, [list(p) for p in unten],
                                [list(p) for p in oben], stuecke=len(polys)))
    raster_markieren(out)
    out.sort(key=lambda k: (k.raster, -(k.pdf[-1][0] - k.pdf[0][0])))
    out = out[:MAX_KANDIDATEN]
    for i, k in enumerate(out, 1):
        k.id = f"K{i}"
    return out


def _luecken_schliessen(stuecke: list[list[tuple[float, float]]], luecke: float
                        ) -> list[tuple[list[tuple[float, float]], int]]:
    """Stuecke desselben Stils, die nach einer kleinen Luecke in derselben Richtung weiterlaufen, verbinden: eine
    Strichlinie, deren Striche einzeln gezeichnet sind, oder eine Linie, die fuer eine Beschriftung unterbrochen ist.
    (Zug, Zahl der geschlossenen Luecken)."""
    import bisect
    stuecke = sorted((list(st) for st in stuecke if st), key=lambda st: st[0][0])
    starts = [st[0][0] for st in stuecke]
    frei = [True] * len(stuecke)
    out: list[tuple[list, int]] = []
    for i in range(len(stuecke)):
        if not frei[i]:
            continue
        frei[i] = False
        zug, n = stuecke[i], 0
        while True:
            ende = zug[-1]
            dxl = zug[-1][0] - zug[-2][0] if len(zug) >= 2 else 0.0
            neigung = (zug[-1][1] - zug[-2][1]) / dxl if dxl > 1e-6 else 0.0
            passend = None
            j = bisect.bisect_left(starts, ende[0])
            while j < len(stuecke) and starts[j] - ende[0] <= luecke:
                if frei[j]:
                    dx = starts[j] - ende[0]
                    if abs(stuecke[j][0][1] - (ende[1] + neigung * dx)) <= max(1.0, 0.05 * dx):
                        passend = j
                        break
                j += 1
            if passend is None:
                break
            frei[passend] = False
            zug = zug + stuecke[passend]
            n += 1
        out.append((zug, n))
    return out


def raster_markieren(kand: list[Kandidat]) -> None:
    """Raster: waagrechte Linien desselben Stils in gleichem Abstand (mindestens drei), gleich wie weit sie reichen
    (Rasterlinien enden oft am Gelaende). Ein einzelner Abstand, der mehrmals vorkommt, ist das Raster."""
    waagrecht: dict[tuple, list] = defaultdict(list)
    for k in kand:
        if k.art == "linie":
            ys = [p[1] for p in k.pdf]
            if max(ys) - min(ys) < 0.3:
                waagrecht[(k.farbe, k.breite, k.gestrichelt)].append(k)
    for gleiche in waagrecht.values():
        if len(gleiche) < 3:
            continue
        hoehen = sorted({round(float(np.mean([p[1] for p in k.pdf])), 1) for k in gleiche})
        abstaende = np.diff(hoehen)
        if len(abstaende) < 2:
            continue
        # der Abstand, der am haeufigsten vorkommt (eine Linie anderer Bedeutung dazwischen stoert den Median)
        schritt = float(max(abstaende, key=lambda d: (sum(abs(a - d) < 0.1 * d for a in abstaende), -d)))
        if schritt <= 0.5 or sum(abs(a - schritt) < 0.1 * schritt for a in abstaende) < 2:
            continue
        # die Lage des Rasters: der Rest (Hoehe modulo Abstand), den die meisten Linien teilen – nicht die oberste Linie,
        # die auch ein Rahmen sein kann
        def nah(r1: float, r2: float) -> bool:
            d = abs(r1 - r2) % schritt
            return min(d, schritt - d) < 0.1 * schritt
        reste = [y % schritt for y in hoehen]
        rest = max(reste, key=lambda r: sum(nah(r, q) for q in reste))
        if sum(nah(rest, q) for q in reste) < 3:
            continue
        for k in gleiche:
            if nah(float(np.mean([p[1] for p in k.pdf])) % schritt, rest):
                k.raster = True


# --- Umrechnen und Vorschlag --------------------------------------------------------------------------------------
def in_station(k_pdf: list[list[float]], station: Gerade, hoehe: Gerade) -> Linie | None:
    pts = np.asarray(k_pdf, dtype=float)
    if len(pts) < 2:
        return None
    return Linie.aus(station.wert(pts[:, 0]), hoehe.wert(pts[:, 1]))


def _blau(farbe: str) -> bool:
    if not farbe:
        return False
    r, g, b = (int(farbe[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return b > 0.5 and b > r + 0.2 and b > g + 0.05


def vorschlagen(kand: list[Kandidat], station: Gerade, hoehe: Gerade,
                durchmesser: float | list[float] | tuple | None) -> dict[str, dict]:
    """Rolle je Kandidat mit Grund; die Nutzerin bestaetigt oder aendert.

    Firste und Sohle: zwei Linien im Abstand eines der Durchmesser (Ausbruch, Ring aussen, Ring innen: gezeichnet
    wird mal der eine, mal der andere); die Achse ist eine Linie in ihrer Mitte."""
    if isinstance(durchmesser, (int, float)):
        durchmesser = [float(durchmesser)]
    durchmesser = [float(d) for d in (durchmesser or []) if d]
    linien = {k.id: in_station(k.pdf, station, hoehe) for k in kand}
    s_min = min((l.bereich[0] for l in linien.values() if l is not None), default=0.0)
    s_max = max((l.bereich[1] for l in linien.values() if l is not None), default=1.0)
    spanne = max(s_max - s_min, 1e-9)
    vorschlag = {k.id: {"rolle": "schichtgrenze", "grund": "lange Linie"} for k in kand}

    def anteil(l: Linie) -> float:
        return (l.bereich[1] - l.bereich[0]) / spanne

    for k in kand:
        if k.raster:
            vorschlag[k.id] = {"rolle": "ignorieren", "grund": "Raster (gleiche waagrechte Linien)"}
        elif k.art == "flaeche":
            vorschlag[k.id] = {"rolle": "schicht", "grund": f"gefüllte Fläche ({k.stuecke} Teile): Unterkante = Schichtgrenze"}
        elif _blau(k.farbe):
            vorschlag[k.id] = {"rolle": "grundwasser", "grund": "blaue Linie"}
        elif k.gestrichelt:
            vorschlag[k.id] = {"rolle": "schichtgrenze", "grund": "gestrichelt: vermutete Grenze?"}
    frei = [k for k in kand if vorschlag[k.id]["rolle"] == "schichtgrenze" and linien[k.id] is not None]
    # Firste und Sohle: zwei Linien im Abstand eines Durchmessers (relativer Fehler unter 5 %). Ist der Tunnel in
    # Stuecken gezeichnet, folgen weitere Paare desselben Durchmessers, die sich in der Station nicht ueberdecken.
    def paar_suchen(kandidaten_dm: list[float], belegt: list[tuple[float, float]]):
        beste = None
        for dm in kandidaten_dm:
            for a in frei:
                for b in frei:
                    if a is b:
                        continue
                    la, lb = linien[a.id], linien[b.id]
                    s0, s1 = max(la.bereich[0], lb.bereich[0]), min(la.bereich[1], lb.bereich[1])
                    kuerzer = min(la.bereich[1] - la.bereich[0], lb.bereich[1] - lb.bereich[0])
                    if s1 <= s0 or s1 - s0 < min(0.3 * spanne, 0.8 * kuerzer):
                        continue
                    if any(min(s1, b1) - max(s0, b0) > 0.1 * (s1 - s0) for b0, b1 in belegt):
                        continue
                    s = np.linspace(s0, s1, 50)
                    d = la.bei(s) - lb.bei(s)
                    if not np.any(np.isfinite(d)) or np.nanmin(d) <= 0:
                        continue
                    fehler = float(np.nanmean(np.abs(d - dm))) / dm
                    if fehler < 0.05 and (beste is None or fehler < beste[0]):
                        beste = (fehler, a, b, dm, (s0, s1))
        return beste

    paare: list[tuple] = []
    belegt: list[tuple[float, float]] = []
    dms = durchmesser
    while dms:
        p = paar_suchen(dms, belegt)
        if p is None:
            break
        _, a, b, dm, bereich = p
        paare.append(p)
        belegt.append(bereich)
        dms = [dm]
        vorschlag[a.id] = {"rolle": "firste", "grund": f"Abstand zur Sohle ≈ Durchmesser {dm:g} m"}
        vorschlag[b.id] = {"rolle": "sohle", "grund": f"Abstand zur Firste ≈ Durchmesser {dm:g} m"}
        frei = [k for k in frei if k not in (a, b)]
    # Achse: eine Linie in der Mitte zwischen Firste und Sohle eines Paares (gestrichelt oder nicht)
    for _, a, b, dm, _ in paare:
        lf, lso = linien[a.id], linien[b.id]
        for k in list(frei):
            l = linien[k.id]
            s0 = max(l.bereich[0], lf.bereich[0], lso.bereich[0])
            s1 = min(l.bereich[1], lf.bereich[1], lso.bereich[1])
            if s1 - s0 < 0.5 * min(l.bereich[1] - l.bereich[0], lf.bereich[1] - lf.bereich[0]):
                continue
            s = np.linspace(s0, s1, 30)
            mitte = (lf.bei(s) + lso.bei(s)) / 2
            if np.nanmean(np.abs(l.bei(s) - mitte)) < 0.05 * dm:
                vorschlag[k.id] = {"rolle": "achse", "grund": "in der Mitte von Firste und Sohle"
                                   + (" (gestrichelt)" if k.gestrichelt else "")}
                frei.remove(k)
    lang = [k for k in frei if anteil(linien[k.id]) >= 0.5 and not k.gestrichelt]
    if lang:
        oben = max(lang, key=lambda k: float(np.mean(linien[k.id].hoehe)))
        vorschlag[oben.id] = {"rolle": "gelaende", "grund": "oberste lange Linie"}
    return vorschlag


def _phrasen(woerter: list[tuple]) -> list[tuple[float, float, str]]:
    """Woerter einer Zeile zu Phrasen (x-Mitte, y-Mitte, Text); ohne Zahlen und Stationen."""
    zeilen: dict[tuple, list] = defaultdict(list)
    for w in woerter:
        zeilen[(w[5], w[6])].append(w)
    out = []
    for ws in zeilen.values():
        ws.sort(key=lambda w: w[0])
        text = " ".join(w[4] for w in ws if _WORT.search(w[4]))
        if len(text) >= 2:
            out.append(((ws[0][0] + ws[-1][2]) / 2, (min(w[1] for w in ws) + max(w[3] for w in ws)) / 2, text))
    return out


def unterste_vorschlagen(grenzen: list[Linie], phrasen, station: Gerade, hoehe: Gerade,
                         unten: float) -> str | None:
    """Name der Schicht unter der tiefsten Grenze (sie hat in der Zeichnung keine Unterkante)."""
    if not grenzen:
        return None
    treffer = Counter()
    for x, y, text in phrasen:
        s, z = float(station.wert(x)), float(hoehe.wert(y))
        zs = [float(g.bei(s)) for g in grenzen]
        zs = [v for v in zs if np.isfinite(v)]
        if zs and unten < z < min(zs):
            treffer[text] += 1
    return treffer.most_common(1)[0][0] if treffer else None


def namen_vorschlagen(grenzen: list[tuple[str, Linie]], gelaende: Linie | None, phrasen, station: Gerade,
                      hoehe: Gerade) -> dict[str, str]:
    """Name je Grenze aus den Beschriftungen zwischen ihr und der Linie darueber (die Schicht oberhalb der Grenze)."""
    geordnet = sorted(grenzen, key=lambda g: -float(np.mean(g[1].hoehe)))
    namen = {}
    for i, (gid, linie) in enumerate(geordnet):
        oben = geordnet[i - 1][1] if i else gelaende
        treffer = Counter()
        for x, y, text in phrasen:
            s, z = float(station.wert(x)), float(hoehe.wert(y))
            zu = float(linie.bei(s))
            zo = float(oben.bei(s)) if oben is not None else math.inf
            if np.isfinite(zu) and zu < z < (zo if np.isfinite(zo) else math.inf):
                treffer[text] += 1
        if treffer:
            namen[gid] = treffer.most_common(1)[0][0]
    return namen


# --- Seite lesen und uebernehmen ----------------------------------------------------------------------------------
@dataclass
class Analyse:
    seite: int
    seiten: int
    breite: float
    hoehe: float
    station: Gerade | None
    hoehe_g: Gerade | None
    kandidaten: list[Kandidat]
    phrasen: list[tuple[float, float, str]]
    hinweise: list[str]
    flaechen: "Flaechenschnitt | None" = None        # farbige Flaechen als Raster (laengsschnitt_flaechen)
    bohrungen: list[dict] = field(default_factory=list)   # beschriftete Aufschluesse mit Station

    def als_dict(self, durchmesser: float | list[float] | None = None) -> dict:
        vorschlag, namen = {}, {}
        if self.station and self.hoehe_g:
            vorschlag = vorschlagen(self.kandidaten, self.station, self.hoehe_g, durchmesser)
            if self.flaechen is not None:       # Flaechen liest das Raster; eine Huelle waere doppelt oder ein Tunnel
                legende = self.flaechen.legende
                for k in self.kandidaten:
                    if k.art == "flaeche":
                        vorschlag[k.id] = {"rolle": "ignorieren", "grund": "als Farbfläche gelesen (unten)"
                                           if k.farbe in legende or k.farbe in self.flaechen.farben
                                           else "Fläche ohne Legendeneintrag (z. B. Tunnel, Symbol)"}
            grenzen = [(k.id, in_station(k.pdf, self.station, self.hoehe_g)) for k in self.kandidaten
                       if vorschlag[k.id]["rolle"] in ("schichtgrenze", "schicht")]
            gel = next((in_station(k.pdf, self.station, self.hoehe_g) for k in self.kandidaten
                        if vorschlag[k.id]["rolle"] == "gelaende"), None)
            namen = namen_vorschlagen([g for g in grenzen if g[1] is not None], gel, self.phrasen, self.station,
                                      self.hoehe_g)
            for k in self.kandidaten:
                l = in_station(k.pdf, self.station, self.hoehe_g)
                if l is not None:
                    vorschlag[k.id].update(von=round(l.bereich[0], 2), bis=round(l.bereich[1], 2),
                                           hoehe_mittel=round(float(np.mean(l.hoehe)), 2))
                if k.id in namen:
                    vorschlag[k.id]["name"] = namen[k.id]
        ueberhoehung, unterste = None, None
        if self.station and self.hoehe_g:
            ueberhoehung = round(abs(self.station.a / self.hoehe_g.a), 2)
            unten = min(v for _, v in self.hoehe_g.punkte)
            unterste = unterste_vorschlagen([l for _, l in grenzen if l is not None], self.phrasen, self.station,
                                            self.hoehe_g, unten)
        return {"seite": self.seite, "seiten": self.seiten, "breite": self.breite, "hoehe": self.hoehe,
                "kalibrierung": {"station": self.station.als_dict() if self.station else None,
                                 "hoehe": self.hoehe_g.als_dict() if self.hoehe_g else None,
                                 "ueberhoehung": ueberhoehung},
                "kandidaten": [{**k.als_dict(), "vorschlag": vorschlag.get(k.id)} for k in self.kandidaten],
                "unterste": unterste,
                "flaechen": self.flaechen.als_dict() if self.flaechen is not None else None,
                "bohrungen": self.bohrungen,
                "hinweise": self.hinweise}


def analysieren(daten: bytes, seite: int = 0) -> Analyse:
    pymupdf = _pymupdf()
    try:
        doc = pymupdf.open(stream=daten, filetype="pdf")
    except (RuntimeError, ValueError) as e:
        raise PdfFehler(f"kein lesbares PDF: {e}") from e
    flaechen, bohrungen = None, []
    with doc:
        if not 0 <= seite < doc.page_count:
            raise PdfFehler(f"Seite {seite + 1} gibt es nicht ({doc.page_count} Seiten)")
        page = doc[seite]
        woerter = page.get_text("words")
        zeichnungen = page.get_drawings()
        breite, hoehe = page.rect.width, page.rect.height
        seiten = doc.page_count
        station, hoehe_g, hinweise = kalibrieren(woerter)
        if station and hoehe_g:
            flaechen = lf.lesen(page, station, hoehe_g, zeichnungen=zeichnungen, woerter=woerter)
            bohrungen = lf.bohrungen_im_schnitt(woerter, station, lf.plotbereich(station, hoehe_g, zeichnungen))
    if not zeichnungen:
        hinweise.append("keine Vektorlinien auf der Seite (gescannt?): ein vektorisiertes PDF oder eine Tabelle nötig")
    x_spanne = breite
    if station:
        xs = [p[0] for p in station.punkte]
        x_spanne = max(xs) - min(xs)
    kand = kandidaten(zeichnungen, x_spanne)
    if station and hoehe_g:
        kand = im_plan(kand, station, hoehe_g)
    if flaechen is not None:
        hinweise.append(f"{len(flaechen.farben)} Schichtfarben als Flächen gelesen (Raster je Station und Höhe)")
    return Analyse(seite, seiten, breite, hoehe, station, hoehe_g, kand, _phrasen(woerter), hinweise, flaechen,
                   bohrungen)


def im_plan(kand: list[Kandidat], station: Gerade, hoehe: Gerade) -> list[Kandidat]:
    """Nur Kandidaten im Bereich der Beschriftungen (Rahmen, Schriftfeld und Legende fallen weg)."""
    s = [v for _, v in station.punkte]
    z = [v for _, v in hoehe.punkte]
    s_rand, z_rand = 0.1 * (max(s) - min(s)), 0.25 * (max(z) - min(z))
    behalten = []
    for k in kand:
        l = in_station(k.pdf, station, hoehe)
        if l is None:
            continue
        if l.bereich[1] < min(s) - s_rand or l.bereich[0] > max(s) + s_rand:
            continue
        if float(np.max(l.hoehe)) < min(z) - z_rand or float(np.min(l.hoehe)) > max(z) + z_rand:
            continue
        behalten.append(k)
    for i, k in enumerate(behalten, 1):
        k.id = f"K{i}"
    return behalten


def seite_png(daten: bytes, seite: int = 0, max_pixel: int = 2400) -> tuple[bytes, float]:
    """Bild der Seite und der Massstab Pixel je PDF-Punkt."""
    pymupdf = _pymupdf()
    with pymupdf.open(stream=daten, filetype="pdf") as doc:
        page = doc[seite]
        zoom = min(4.0, max_pixel / max(page.rect.width, page.rect.height))
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        return pix.tobytes("png"), zoom


def ausschnitt_png(daten: bytes, seite: int, clip: tuple[float, float, float, float], max_pixel: int = 1200
                   ) -> bytes:
    """Ein Ausschnitt der Seite (PDF-Punkte x0, y0, x1, y1) in hoher Aufloesung, z. B. um ein Symbol zu pruefen."""
    pymupdf = _pymupdf()
    with pymupdf.open(stream=daten, filetype="pdf") as doc:
        page = doc[seite]
        r = pymupdf.Rect(*clip) & page.rect
        if r.is_empty or r.width < 1 or r.height < 1:
            raise PdfFehler("Ausschnitt ausserhalb der Seite")
        zoom = min(8.0, max_pixel / max(r.width, r.height))
        return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=r, alpha=False).tobytes("png")


def uebernehmen(analyse: Analyse, rollen: dict[str, dict], station: Gerade | None = None,
                hoehe: Gerade | None = None, unterste: str | None = None) -> Laengsschnitt:
    """Laengsschnitt aus den bestaetigten Rollen {Kandidat: {rolle, name}}; gleiche Rolle/Name wird vereinigt."""
    station = station or analyse.station
    hoehe = hoehe or analyse.hoehe_g
    if station is None or hoehe is None:
        raise PdfFehler("erst kalibrieren: Station und Höhe")
    nach_id = {k.id: k for k in analyse.kandidaten}
    linien: dict[str, list[Linie]] = defaultdict(list)
    basen: list[tuple[str | None, Linie, str]] = []
    for kid, r in rollen.items():
        k = nach_id.get(kid)
        rolle = (r or {}).get("rolle", "ignorieren")
        if k is None:
            raise PdfFehler(f"unbekannter Kandidat {kid}")
        if rolle not in ROLLEN:
            raise PdfFehler(f"{kid}: unbekannte Rolle {rolle!r}")
        if rolle == "ignorieren":
            continue
        linie = in_station(k.pdf, station, hoehe)
        if linie is None:
            continue
        if rolle in ("schichtgrenze", "schicht"):
            basen.append(((r.get("name") or "").strip() or None, linie, kid))
        else:
            linien[rolle].append(linie)
    ls = Laengsschnitt(quelle={"art": "pdf", "seite": analyse.seite + 1,
                               "kalibrierung": {"station": station.als_dict(), "hoehe": hoehe.als_dict()},
                               "rollen": rollen})
    for rolle, teile in linien.items():
        ls.linien[rolle] = Linie.aus(np.concatenate([l.station for l in teile]), np.concatenate([l.hoehe for l in teile]))
    if any(n is None for n, _, _ in basen):
        namen = namen_vorschlagen([(kid, l) for n, l, kid in basen], ls.linien.get("gelaende"), analyse.phrasen,
                                  station, hoehe)
        basen = [(n or namen.get(kid) or f"Schicht über {kid}", l, kid) for n, l, kid in basen]
    ls.schichten = ordnen([(n, l) for n, l, _ in basen])
    if unterste and unterste.strip():
        ls.schichten.append(Schicht(unterste.strip(), None))
    if not ls.schichten and not any(r in ls.linien for r in ("achse", "firste", "sohle")):
        raise PdfFehler("keine Schichtgrenze und kein Tunnel gewählt")
    return ls
