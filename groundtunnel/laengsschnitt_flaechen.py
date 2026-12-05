"""Laengsschnitt mit farbigen Flaechen (docs/06 §2.3): Farben als Raster in Station und Hoehe, Namen aus der Legende.

Viele Laengsschnitte zeichnen die Schichten nicht als Linien, sondern als gefuellte Flaechen, oft in tausenden
Teilstuecken. Dann ist die Farbe die Schicht. Gelesen wird so:

1. Plot: der Bereich der Stations- und Hoehenbeschriftungen, erweitert um einen Beschriftungsabstand (die Zeichnung
   reicht oft ueber die letzte Beschriftung hinaus).
2. Legende: kleine einfache Kaestchen ausserhalb des Plots, in einer Spalte (gleiche linke Kante, gleiche Groesse,
   mindestens zwei), mit Text rechts daneben auf derselben Zeile. Kaestchen im Schriftfeld oder in Uebersichtsplaenen
   stehen nicht in einer solchen Spalte und zaehlen nicht.
3. Farben: Weiss ist Hintergrund oder Maske hinter Text, Schwarz ist Schrift, Symbol oder Schraffur; beide sind nie
   eine Schicht. Farben ohne Legendeneintrag werden zuerst gezeichnet, darunter: Tunnel, Schrift und Symbole verdecken
   so keine Schicht der Legende; wo nichts darueber liegt, bleiben sie und heissen *ohne Legende* (auch eine Schicht,
   die die Legende vergisst). Eine Farbe, die keine Schicht ist (Tuebbing, Symbol), markiert die Nutzerin; ihre Zellen
   bekommen dann die naechste Schichtfarbe derselben Station (hoechstens 1 m entfernt).
4. Raster: die gezeichneten Flaechen auf einer eigenen Seite ohne Kantenglaettung: jedes Pixel hat genau eine Farbe;
   ein Pixel ist eine Zelle in Station und Hoehe (die Kalibrierung gibt beide Achsen).
5. Namen: bestaetigt (`benennung`) vor genau einem Legendeneintrag; hat eine Farbe mehrere Eintraege (die Zeichnung
   unterscheidet sie durch Schraffuren), heisst sie `<Farbe> (mehrdeutig)` und bleibt markiert, nie geraten.

Der Boden an der Ortsbrust folgt aus der Farbabfolge an der Station (Flaechengewichtung wie im Schichtenkuchen); ein
Teil ohne Farbe heisst *ohne Farbe*.
"""
from __future__ import annotations

import io
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from .laengsschnitt import kreisanteil

OHNE = "ohne Farbe"
KAESTCHEN_MAX = (90.0, 45.0)        # pt: groesstes Legendenkaestchen (Breite, Hoehe)
KAESTCHEN_ELEMENTE = 8              # Rechteck = 1 Element, als Linienzug 4–6: Schrift und Muster haben mehr
TEXT_ABSTAND = 40.0                 # pt: Text hoechstens so weit rechts vom Kaestchen
MAX_PIXEL = (8000, 4000)            # Raster hoechstens so gross (Breite, Hoehe)
LUECKE_MAX = 1.0                    # m: so weit sucht eine ignorierte Farbe die naechste Schichtfarbe
_KENNUNG = re.compile(r"\b(B|BK|KB|KRB|RKS|BS|GWM|SCH|DS|DPH|CPT)\s*(\d+[a-z]?)(/\d{2,4})?\b")


def _hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c * 255))):02x}" for c in rgb[:3])


def keine_schichtfarbe(rgb) -> bool:
    """Weiss (Hintergrund, Maske) und Schwarz (Schrift, Symbol, Schraffur) sind nie eine Schicht."""
    return min(rgb[:3]) >= 0.97 or max(rgb[:3]) <= 0.15


@dataclass
class Flaechenschnitt:
    """Raster der Farben: Zeilen = Hoehe (oben nach unten), Spalten = Station (aufsteigend)."""
    station: np.ndarray               # Mitte jeder Spalte, aufsteigend
    hoehe: np.ndarray                 # Mitte jeder Zeile, absteigend
    raster: np.ndarray                # int16, Index in farben, -1 = keine Farbe
    farben: list[str]
    benennung: dict[str, str] = field(default_factory=dict)       # Farbe -> bestaetigter Name
    legende: dict[str, list[str]] = field(default_factory=dict)   # Farbe -> alle Legendeneintraege dieser Farbe
    quelle: dict = field(default_factory=dict)
    hinweise: list[str] = field(default_factory=list)
    klasse: str = "prognose"
    linien: dict = field(default_factory=dict)                     # keine Linien (Schnittstelle wie Laengsschnitt)
    ignoriert: list[str] = field(default_factory=list)             # Farben, die keine Schicht sind (Tuebbing, Symbol)
    _wirksam: tuple | None = field(default=None, repr=False, compare=False)

    def wirksam(self) -> np.ndarray:
        """Das Raster, in dem jede Zelle einer ignorierten Farbe die naechste Schichtfarbe derselben Station bekommt
        (oben oder unten, hoechstens LUECKE_MAX m entfernt): die Zeichnung verdeckt dort den Boden, z. B. mit dem
        Tuebbing. Weiter weg bleibt die Zelle ohne Farbe."""
        schluessel = tuple(sorted(self.ignoriert))
        if self._wirksam is not None and self._wirksam[0] == schluessel:
            return self._wirksam[1]
        r = self.raster
        weg = [i for i, f in enumerate(self.farben) if f in set(self.ignoriert)]
        if not weg:
            self._wirksam = (schluessel, r)
            return r
        loch = np.isin(r, weg)
        gut = (r >= 0) & ~loch
        n = r.shape[0]
        idx = np.arange(n)[:, None].repeat(r.shape[1], axis=1)
        oben = np.where(gut, idx, -1)
        oben = np.maximum.accumulate(oben, axis=0)                       # letzte gute Zeile darueber
        unten = np.where(gut, idx, n)
        unten = np.minimum.accumulate(unten[::-1], axis=0)[::-1]       # naechste gute Zeile darunter
        d_o = np.where(oben >= 0, idx - oben, n)
        d_u = np.where(unten < n, unten - idx, n)
        quelle = np.where(d_o <= d_u, oben, unten)
        grenze = LUECKE_MAX / max(self.dz, 1e-9)
        ok = loch & (np.minimum(d_o, d_u) <= grenze)
        spalten = np.arange(r.shape[1])[None, :].repeat(n, axis=0)
        out = r.copy()
        out[ok] = r[np.clip(quelle[ok], 0, n - 1), spalten[ok]]
        out[loch & ~ok] = -1
        self._wirksam = (schluessel, out)
        return out

    def name_der_farbe(self, f: str) -> str:
        if self.benennung.get(f):
            return self.benennung[f]
        eintraege = self.legende.get(f) or []
        if len(eintraege) == 1:
            return eintraege[0]
        return f"{f} (mehrdeutig)" if eintraege else f"{f} (ohne Legende)"

    def name(self, i: int) -> str:
        return OHNE if i < 0 else self.name_der_farbe(self.farben[i])

    @property
    def namen(self) -> list[str]:
        return list(dict.fromkeys(self.name_der_farbe(f) for f in self.farben if f not in self.ignoriert))

    @property
    def bereich(self) -> tuple[float, float]:
        return float(self.station[0]), float(self.station[-1])

    @property
    def dz(self) -> float:
        return abs(float(self.hoehe[0] - self.hoehe[1])) if len(self.hoehe) > 1 else 0.0

    def _spalte(self, s: float) -> int | None:
        if not self.station[0] <= s <= self.station[-1]:
            return None
        return int(np.argmin(np.abs(self.station - s)))

    def _laeufe(self, s: float) -> list[tuple[int, float, float]]:
        """(Farbindex, Oberkante, Unterkante) der Farbabschnitte an der Station s, oben nach unten."""
        j = self._spalte(s)
        if j is None:
            return []
        spalte = self.wirksam()[:, j]
        dz = self.dz
        out = []
        start = 0
        for k in range(1, len(spalte) + 1):
            if k == len(spalte) or spalte[k] != spalte[start]:
                if spalte[start] >= 0:
                    out.append((int(spalte[start]), float(self.hoehe[start]) + dz / 2, float(self.hoehe[k - 1]) - dz / 2))
                start = k
        return out

    def profil(self, s: float) -> list[tuple[str, float, float]]:
        """(Name, Oberkante, Unterkante) der Farbabschnitte an der Station s, oben nach unten."""
        return [(self.name(i), o, u) for i, o, u in self._laeufe(s)]

    def streifen(self, s_lo: float, s_hi: float, n: int = 400) -> list[dict]:
        """Zusammenhaengende Farbstreifen zwischen s_lo und s_hi fuer Ansicht und Modell: an n Stationen die
        Farbabschnitte; ein Abschnitt setzt den Streifen derselben Farbe fort, mit dem er sich in der Hoehe am meisten
        ueberdeckt, sonst beginnt ein neuer. Je Streifen Name, Farbe, Stationen, Ober- und Unterkante."""
        s0, s1 = max(s_lo, float(self.station[0])), min(s_hi, float(self.station[-1]))
        if s1 <= s0 or n < 2:
            return []
        st = np.linspace(s0, s1, n)
        ds = float(st[1] - st[0])
        offen: list[dict] = []
        fertig: list[dict] = []
        for s in st:
            weiter: list[dict] = []
            benutzt: set[int] = set()
            for i, o, u in self._laeufe(float(s)):
                beste = None
                for k, zug in enumerate(offen):
                    if k in benutzt or zug["i"] != i:
                        continue
                    ueber = min(o, zug["oben"][-1]) - max(u, zug["unten"][-1])
                    if ueber > 0 and (beste is None or ueber > beste[0]):
                        beste = (ueber, k)
                if beste is not None:
                    zug = offen[beste[1]]
                    benutzt.add(beste[1])
                    zug["s"].append(float(s)), zug["oben"].append(o), zug["unten"].append(u)
                else:
                    zug = {"i": i, "s": [float(s)], "oben": [o], "unten": [u]}
                weiter.append(zug)
            fertig += [z for k, z in enumerate(offen) if k not in benutzt]
            offen = weiter
        fertig += offen
        out = []
        for z in fertig:
            ss = [max(s0, z["s"][0] - ds / 2)] + z["s"] + [min(s1, z["s"][-1] + ds / 2)]
            out.append({"name": self.name(z["i"]), "farbe": self.farben[z["i"]], "s": ss,
                        "oben": [z["oben"][0]] + z["oben"] + [z["oben"][-1]],
                        "unten": [z["unten"][0]] + z["unten"] + [z["unten"][-1]]})
        return out

    def tunnel_mitte(self, s, radius=None) -> np.ndarray:
        return np.full(np.shape(np.asarray(s, dtype=float)), np.nan)

    def unterkante_vorschlag(self, radius: float | None = None) -> float:
        """Tiefste Hoehe mit Farbe (die Flaechen enden, wo die Zeichnung endet)."""
        zeilen = np.where((self.wirksam() >= 0).any(axis=1))[0]
        return float(self.hoehe[zeilen[-1]]) - self.dz / 2 if len(zeilen) else float(self.hoehe[-1])

    def ortsbrust(self, s: float, mitte: float, radius: float, unterkante: float | None = None) -> dict[str, float]:
        """Flaechenanteile der Farben an der Ortsbrust; der Rest des Kreises ist *ohne Farbe*."""
        anteile: dict[str, float] = {}
        for name, oben, unten in self.profil(s):
            a = kreisanteil(unten - mitte, oben - mitte, radius)
            if a > 1e-9:
                anteile[name] = anteile.get(name, 0.0) + a
        rest = 1.0 - sum(anteile.values())
        if anteile and rest > 1e-3:
            anteile[OHNE] = rest
        return anteile

    def anteile_plot(self) -> dict[str, float]:
        """Flaechenanteil jeder Farbe am Raster (fuer die Anzeige)."""
        n = self.raster.size
        return {f: round(float((self.raster == i).sum()) / n, 5) for i, f in enumerate(self.farben)}

    def als_dict(self) -> dict:
        """Zusammenfassung fuer die Seite (ohne Raster)."""
        anteile = self.anteile_plot()
        return {"bereich": [round(v, 2) for v in self.bereich],
                "hoehen": [round(float(self.hoehe[-1]), 2), round(float(self.hoehe[0]), 2)],
                "aufloesung": {"station": round(float(np.median(np.diff(self.station))), 3), "hoehe": round(self.dz, 3)},
                "farben": [{"farbe": f, "name": self.name_der_farbe(f), "legende": self.legende.get(f, []),
                            "bestaetigt": bool(self.benennung.get(f)), "anteil": anteile.get(f, 0.0),
                            "mehrdeutig": len(self.legende.get(f, [])) > 1 and not self.benennung.get(f),
                            "ohne_legende": not self.legende.get(f) and not self.benennung.get(f),
                            "ignoriert": f in self.ignoriert}
                           for f in self.farben],
                "hinweise": self.hinweise}

    def speichern(self) -> bytes:
        puffer = io.BytesIO()
        kopf = {"farben": self.farben, "benennung": self.benennung, "legende": self.legende, "quelle": self.quelle,
                "hinweise": self.hinweise, "klasse": self.klasse, "ignoriert": self.ignoriert}
        np.savez_compressed(puffer, station=self.station, hoehe=self.hoehe, raster=self.raster,
                            kopf=np.array(json.dumps(kopf, ensure_ascii=False)))
        return puffer.getvalue()

    @classmethod
    def laden(cls, daten: bytes) -> "Flaechenschnitt":
        z = np.load(io.BytesIO(daten), allow_pickle=False)
        kopf = json.loads(str(z["kopf"]))
        return cls(z["station"], z["hoehe"], z["raster"], kopf["farben"], kopf.get("benennung", {}),
                   kopf.get("legende", {}), kopf.get("quelle", {}), kopf.get("hinweise", []),
                   kopf.get("klasse", "prognose"), ignoriert=kopf.get("ignoriert", []))


# --- Lesen ----------------------------------------------------------------------------------------------------------
def plotbereich(station, hoehe, zeichnungen: list[dict] | None = None) -> tuple[float, float, float, float]:
    """Plot (x0, x1, y0, y1 in pt): der Bereich der Beschriftungen, erweitert auf die gefuellten Flaechen, die in ihn
    hineinreichen (die Zeichnung geht oft ueber die letzte Beschriftung hinaus). Legende, Schriftfeld und
    Uebersichtsplaene reichen nicht hinein und bleiben draussen."""
    xs = [k for k, _ in station.punkte]
    ys = [k for k, _ in hoehe.punkte]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    for z in zeichnungen or []:
        if not (z.get("fill") and z.get("type") in ("f", "fs")) or keine_schichtfarbe(z["fill"]):
            continue
        r = z["rect"]
        if r.x1 > min(xs) and r.x0 < max(xs) and r.y1 > min(ys) and r.y0 < max(ys):
            x0, x1, y0, y1 = min(x0, r.x0), max(x1, r.x1), min(y0, r.y0), max(y1, r.y1)
    return x0, x1, y0, y1


def _phrasen(woerter: list[tuple]) -> list[tuple[float, float, float, str]]:
    """Woerter einer Zeile: (x links, x rechts, y Mitte, Text)."""
    zeilen: dict[tuple, list] = defaultdict(list)
    for w in woerter:
        zeilen[(w[5], w[6])].append(w)
    out = []
    for ws in zeilen.values():
        ws.sort(key=lambda w: w[0])
        out.append((ws[0][0], ws[-1][2], (min(w[1] for w in ws) + max(w[3] for w in ws)) / 2,
                    " ".join(w[4] for w in ws)))
    return out


def legende_lesen(zeichnungen: list[dict], woerter: list[tuple], plot: tuple[float, float, float, float]
                  ) -> dict[str, list[str]]:
    """Legendeneintraege je Farbe: Kaestchen in einer Spalte ausserhalb des Plots, Text rechts daneben."""
    x0, x1, y0, y1 = plot
    phrasen = [p for p in _phrasen(woerter) if any(c.isalpha() for c in p[3])]
    kaestchen = []
    for z in zeichnungen:
        if not (z.get("fill") and z.get("type") in ("f", "fs")) or keine_schichtfarbe(z["fill"]):
            continue
        r = z["rect"]
        if not (4 <= r.width <= KAESTCHEN_MAX[0] and 3 <= r.height <= KAESTCHEN_MAX[1]):
            continue
        if len(z["items"]) > KAESTCHEN_ELEMENTE:
            continue
        xm, ym = (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2
        if x0 <= xm <= x1 and y0 <= ym <= y1:
            continue                                                       # im Plot: keine Legende
        nah = [p for p in phrasen if abs(p[2] - ym) <= max(4.0, r.height / 2 + 2) and 0 <= p[0] - r.x1 <= TEXT_ABSTAND]
        if nah:
            text = min(nah, key=lambda p: p[0] - r.x1)[3].strip()
            kaestchen.append((r.x0, r.width, r.height, ym, _hex(z["fill"]), text))
    # Spalten: gleiche linke Kante und gleiche Groesse (je 1 pt), mindestens zwei Kaestchen auf verschiedenen Zeilen
    spalten: dict[tuple, list] = defaultdict(list)
    for k in kaestchen:
        spalten[(round(k[0]), round(k[1]), round(k[2]))].append(k)
    eintraege: dict[str, list[str]] = defaultdict(list)
    for gruppe in spalten.values():
        if len({round(k[3]) for k in gruppe}) < 2:
            continue
        for _, _, _, _, f, text in sorted(gruppe, key=lambda k: k[3]):
            if text not in eintraege[f]:
                eintraege[f].append(text)
    return dict(eintraege)


def _zeichnen(shape, pfad: dict, dx: float, dy: float) -> bool:
    import pymupdf
    gezeichnet = False
    for it in pfad["items"]:
        if it[0] == "l":
            shape.draw_line(pymupdf.Point(it[1].x - dx, it[1].y - dy), pymupdf.Point(it[2].x - dx, it[2].y - dy))
        elif it[0] == "c":
            shape.draw_bezier(*(pymupdf.Point(p.x - dx, p.y - dy) for p in it[1:5]))
        elif it[0] == "re":
            r = it[1]
            shape.draw_rect(pymupdf.Rect(r.x0 - dx, r.y0 - dy, r.x1 - dx, r.y1 - dy))
        elif it[0] == "qu":
            q = it[1]
            shape.draw_quad(pymupdf.Quad(*(pymupdf.Point(p.x - dx, p.y - dy) for p in (q.ul, q.ur, q.ll, q.lr))))
        else:
            continue
        gezeichnet = True
    return gezeichnet


def lesen(page, station, hoehe, aufloesung_m: float = 0.05, zeichnungen: list[dict] | None = None,
          woerter: list[tuple] | None = None) -> Flaechenschnitt | None:
    """Flaechen einer Seite (pymupdf.Page) mit Kalibrierung; None, wenn im Plot keine Schichtfarbe gefuellt ist."""
    import pymupdf
    zeichnungen = zeichnungen if zeichnungen is not None else page.get_drawings()
    woerter = woerter if woerter is not None else page.get_text("words")
    plot = plotbereich(station, hoehe, zeichnungen)
    x0, x1, y0, y1 = plot
    pfade = [z for z in zeichnungen if z.get("fill") and z.get("type") in ("f", "fs")
             and not keine_schichtfarbe(z["fill"])
             and z["rect"].x1 > x0 and z["rect"].x0 < x1 and z["rect"].y1 > y0 and z["rect"].y0 < y1]
    if not pfade:
        return None
    legende = legende_lesen(zeichnungen, woerter, plot)
    hinweise = []
    if legende:
        # Farben ohne Legendeneintrag zuerst (darunter): Tunnel, Schrift und Symbole verdecken keine Schicht mit
        # Legende; wo nichts darueber liegt, bleiben sie sichtbar und als "ohne Legende" markiert
        zaehler: dict[str, int] = defaultdict(int)
        for z in pfade:
            zaehler[_hex(z["fill"])] += 1
        ohne = {f: n for f, n in zaehler.items() if f not in legende}
        if ohne:
            hinweise.append("ohne Legendeneintrag (unter den Farben der Legende gezeichnet): "
                            + ", ".join(f"{f} ({n} Flächen)" for f, n in sorted(ohne.items(), key=lambda x: -x[1])))
        pfade = [z for z in pfade if _hex(z["fill"]) not in legende] + [z for z in pfade if _hex(z["fill"]) in legende]
    elif not legende:
        hinweise.append("keine Legende gefunden: Farben ohne Namen (bitte benennen)")
    zoom = abs(hoehe.a) / aufloesung_m                               # Pixel je Punkt
    zoom = max(0.25, min(zoom, MAX_PIXEL[0] / max(x1 - x0, 1.0), MAX_PIXEL[1] / max(y1 - y0, 1.0)))
    doc = pymupdf.open()
    seite = doc.new_page(width=x1 - x0, height=y1 - y0)
    shape = seite.new_shape()
    farben: list[str] = []
    for z in pfade:
        f = _hex(z["fill"])
        if _zeichnen(shape, z, x0, y0):
            shape.finish(fill=tuple(z["fill"][:3]), color=None, even_odd=bool(z.get("even_odd")), closePath=True,
                         fill_opacity=1)
            if f not in farben:
                farben.append(f)
    shape.commit()
    alt = pymupdf.TOOLS.show_aa_level()
    pymupdf.TOOLS.set_aa_level(0)
    try:
        pix = seite.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    finally:
        pymupdf.TOOLS.set_aa_level(int(alt.get("graphics", 8)) if isinstance(alt, dict) else 8)
    bild = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].astype(np.int16)
    raster = np.full(bild.shape[:2], -1, dtype=np.int16)
    for i, f in enumerate(farben):                  # je Kanal ±2: der Renderer rundet 0,5·255 mal auf, mal ab
        r, g, b = (int(f[k:k + 2], 16) for k in (1, 3, 5))
        raster[(np.abs(bild[:, :, 0] - r) <= 2) & (np.abs(bild[:, :, 1] - g) <= 2) & (np.abs(bild[:, :, 2] - b) <= 2)] = i
    belegt = [i for i in range(len(farben)) if (raster == i).any()]       # ganz verdeckte Farben fallen weg
    neu_index = np.full(len(farben) + 1, -1, dtype=np.int16)
    for j, i in enumerate(belegt):
        neu_index[i] = j
    raster = neu_index[raster]                                          # -1 bleibt -1 (letzter Eintrag)
    farben = [farben[i] for i in belegt]
    xs = x0 + (np.arange(raster.shape[1]) + 0.5) / zoom
    ys = y0 + (np.arange(raster.shape[0]) + 0.5) / zoom
    st = station.wert(xs)
    hz = hoehe.wert(ys)
    if st[0] > st[-1]:                                                 # Station faellt nach rechts: Spalten drehen
        st, raster = st[::-1], raster[:, ::-1]
    if hz[0] < hz[-1]:
        hz, raster = hz[::-1], raster[::-1, :]
    mehrdeutig = [f for f in farben if len(legende.get(f, [])) > 1]
    if mehrdeutig:
        hinweise.append("eine Farbe für mehrere Legendeneinträge (Schraffur unterscheidet sie): "
                        + "; ".join(f"{f}: {' / '.join(legende[f])}" for f in mehrdeutig) + " – bitte benennen")
    return Flaechenschnitt(np.ascontiguousarray(st), np.ascontiguousarray(hz), np.ascontiguousarray(raster),
                           farben, {}, {f: legende[f] for f in farben if f in legende},
                           {"art": "pdf-flaechen", "aufloesung_m": aufloesung_m}, hinweise)


def bohrungen_im_schnitt(woerter: list[tuple], station, plot: tuple[float, float, float, float] | None = None
                         ) -> list[dict]:
    """Aufschluesse, die im Laengsschnitt beschriftet sind: Kennung und Station (Mitte der Beschriftung, kalibriert).

    Kennungen: Kuerzel (B, BK, KB, KRB, RKS, BS, GWM, SCH, DS, DPH, CPT) + Nummer, optional /Jahr. Das Kuerzel sagt
    nicht sicher, was fuer ein Aufschluss es ist: die Aufschlussart bleibt leer (die Legende oder das Gutachten sagt
    es). Kommt eine Kennung mehrmals vor, gilt der Median; liegen die Stellen mehr als 5 m auseinander, wird das
    vermerkt. Nur Beschriftungen im Plot oder knapp darueber zaehlen (nicht im Schriftfeld).

    Die Mitte der Beschriftung ist nicht die Lage der Bohrsaeule: `unsicherheit` ist die halbe Breite der Beschriftung
    in Metern Station (bei starker Ueberhoehung leicht einige zehn Meter). Ein Bohrungsfenster mit kleinerer
    Halbbreite ist damit nicht belegt; die Station wird beim Uebernehmen markiert.
    """
    stellen: dict[str, list[float]] = defaultdict(list)
    breiten: dict[str, list[float]] = defaultdict(list)
    kuerzel: dict[str, str] = {}
    zeilen: dict[tuple, list] = defaultdict(list)
    for w in woerter:
        zeilen[(w[5], w[6])].append(w)
    for ws in zeilen.values():
        ws.sort(key=lambda w: w[0])
        teile, text = [], ""
        for w in ws:
            if text:
                text += " "
            teile.append((len(text), len(text) + len(w[4]), w))
            text += w[4]
        for m in _KENNUNG.finditer(text):
            getroffen = [w for a, b, w in teile if a < m.end() and b > m.start()]
            x = (min(w[0] for w in getroffen) + max(w[2] for w in getroffen)) / 2
            y = (min(w[1] for w in getroffen) + max(w[3] for w in getroffen)) / 2
            if plot is not None:
                x0, x1, y0, y1 = plot
                if not (x0 <= x <= x1 and y0 - 0.25 * (y1 - y0) <= y <= y1):
                    continue
            code = re.sub(r"\s+", " ", m.group(0))          # wie geschrieben (B1 bleibt B1, B 12/20 bleibt B 12/20)
            kuerzel[code] = m.group(1)
            stellen[code].append(float(station.wert(x)))
            breiten[code].append(abs(float(station.a)) * (max(w[2] for w in getroffen) - min(w[0] for w in getroffen)))
    out = []
    for code, s in stellen.items():
        spanne = max(s) - min(s)
        unsicher = round(max(float(np.median(breiten[code])) / 2, spanne / 2), 1)
        out.append({"bohrung_id": code, "kuerzel": kuerzel[code], "station": round(float(np.median(s)), 2),
                    "unsicherheit": unsicher, "anzahl": len(s),
                    "hinweis": f"{len(s)} Stellen, {spanne:.1f} m auseinander" if spanne > 5 else ""})
    return sorted(out, key=lambda b: b["station"])
