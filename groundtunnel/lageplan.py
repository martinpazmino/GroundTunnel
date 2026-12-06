"""Lageplan als PDF (docs/06 §2.5): Station und Versatz der Aufschluesse aus der Stationierung der Achse.

Ein Lageplan zeigt die Achse mit ihrer Stationierung (`0+100.000` je 100 m) und die Aufschluesse als Symbole mit
Kennung. Ohne Koordinaten ist das der genaueste Weg zur Station einer Bohrung. Gelesen wird so (GT21):

1. **Stationsreihen**: Stationsbeschriftungen gleicher Ebene (falls das PDF Ebenen traegt) und Schriftgroesse, nach
   der Station geordnet; der Abstand zweier Beschriftungen passt zur Stationsdifferenz (ein Massstab, ±10 %). Ein
   Plan traegt oft mehrere Reihen (alte und neue Stationierung, ein Hoehenplan-Band): alle werden gezeigt, die
   Nutzerin waehlt; vorgeschlagen wird die Reihe, deren Bereich zum Laengsschnitt des Projekts passt.
2. **Achse**: jede Beschriftung steht auf ihrem Stationsstrich, einer Geraden in Schreibrichtung (tragen zwei
   Reihen ihre Striche an fast derselben Stelle, gilt der Strich auf der Ebene der Beschriftung). Die Achse ist die
   Linie, die alle Striche kreuzt, in einem fuer die Reihe festen Abstand von der Beschriftung (Linienstil mit Ebene,
   der die meisten Striche kreuzt; Abstand, der am haeufigsten vorkommt). Die Kreuzungspunkte sind Punkte der Achse
   mit bekannter Station. Dazwischen wird die gezeichnete Achslinie verfolgt (auch durch Boegen und kleine Luecken
   einer Strichlinie); die Station laeuft mit der Bogenlaenge. Laesst sich die Linie nicht verfolgen, gilt die Sehne
   und das wird vermerkt.
3. **Aufschluesse**: Kennung wie im Laengsschnitt; das Symbol ist das Ende einer Bezugslinie (auch mit Knick), die
   an der Kennung beginnt, sonst das naechste kleine Symbol (Kreis, Dreieck, Quadrat; Teile gleicher Farbe, die sich
   beruehren, sind ein Symbol). Sein Punkt ist der Schnitt eines Fadenkreuzes, sonst die Mitte. Station und Versatz
   sind die Projektion dieses Punkts auf die Achse (Versatz rechts der Richtung steigender Station positiv). Kommt eine Kennung
   mehrmals vor (Uebersichtsplan), gilt die Stelle mit dem kleinsten Versatz. "(entfallen)" bei der Kennung wird
   vermerkt, nie still uebernommen. Die Unsicherheit ist zwei Punkt des Plans in Metern plus die Abweichung der
   Achsenpunkte vom Massstab.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import numpy as np

from .laengsschnitt_flaechen import _KENNUNG
from .laengsschnitt_pdf import PdfFehler, station_wert

MIN_REIHE = 4                 # Beschriftungen je Stationsreihe
MASSSTAB_TOLERANZ = 0.10      # ±10 % zwischen zwei Beschriftungen
ABSTAND_TOLERANZ = 4.0        # pt: Kreuzung im festen Abstand der Reihe
SYMBOL_MAX = 4.0              # Symbol hoechstens 4 × Schrifthoehe gross
FANG = 0.6                    # pt: zwei Linienenden gelten als verbunden
LUECKE_ACHSE = 4.0            # pt: Luecke einer Strichlinie, die beim Verfolgen der Achse ueberbrueckt wird
FORTSCHREIBEN_ANTEIL = 0.05   # Achslinie ueber die Stationsmarken hinaus: mindestens 5 % ihrer Laenge
WEIT_FAKTOR = 3.0             # weiter als 3 × Abstand Beschriftung–Achse: vermutlich eine andere Ansicht


@dataclass
class Reihe:
    id: str
    ebene: str
    groesse: float
    beschriftungen: list[tuple[float, tuple[float, float]]]     # (Station, Mitte der Beschriftung)
    achse: list[tuple[float, float, float]] = field(default_factory=list)   # (Station, x, y) auf der Achse
    massstab: float = 0.0          # m je pt
    abweichung: float = 0.0        # m: groesste Abweichung der Achsenpunkte vom Massstab
    abstand: float | None = None   # pt: Beschriftung → Achse
    hinweise: list[str] = field(default_factory=list)
    sehnen: list[tuple[float, float]] = field(default_factory=list)   # Stationsbereiche ohne verfolgbare Achslinie
    fortgeschrieben: list[tuple[float, float]] = field(default_factory=list)   # vor/hinter den Achsenpunkten

    @property
    def bereich(self) -> tuple[float, float]:
        return self.beschriftungen[0][0], self.beschriftungen[-1][0]

    def als_dict(self) -> dict:
        return {"id": self.id, "ebene": self.ebene, "schrift": self.groesse, "anzahl": len(self.beschriftungen),
                "bereich": [round(v, 3) for v in self.bereich], "achsenpunkte": len(self.achse),
                "massstab_m_je_pt": round(self.massstab, 4), "abweichung_m": round(self.abweichung, 2),
                "sehnen": [[round(a, 3), round(b, 3)] for a, b in self.sehnen],
                "fortgeschrieben": [[round(a, 3), round(b, 3)] for a, b in self.fortgeschrieben],
                "achse_pdf": [[round(x, 1), round(y, 1)] for _, x, y in self.achse], "hinweise": self.hinweise}

    def projizieren(self, p: tuple[float, float]) -> tuple[float, float, float] | None:
        """(Station, Versatz rechts positiv, Abstand vor dem Anfang oder hinter dem Ende der Achse) des Punkts p, in m."""
        if len(self.achse) < 2:
            return None
        arr = np.asarray(self.achse, dtype=float)
        st, a, b = arr[:, 0], arr[:-1, 1:], arr[1:, 1:]
        ab = b - a
        l2 = np.einsum("ij,ij->i", ab, ab)
        gut = l2 > 0
        if not gut.any():
            return None
        q = np.asarray(p, dtype=float)
        t = np.where(gut, np.einsum("ij,ij->i", q - a, ab) / np.where(gut, l2, 1.0), 0.0)
        tc = np.clip(t, 0.0, 1.0)
        fuss = a + tc[:, None] * ab
        d = np.where(gut, np.hypot(*(q - fuss).T), np.inf)
        i = int(np.argmin(d))
        # rechts der Richtung steigender Station (PDF-y zeigt nach unten): Normale (-t_y, t_x)
        laenge = float(np.sqrt(l2[i]))
        tang = ab[i] / laenge
        seite = float((q - fuss[i]) @ np.array([-tang[1], tang[0]]))
        station = st[i] + tc[i] * (st[i + 1] - st[i])
        aussen = 0.0
        if (i == 0 and t[i] < 0.0) or (i == len(ab) - 1 and t[i] > 1.0):
            # vor dem Anfang / hinter dem Ende der Achslinie: entlang der Tangente weiter, Versatz senkrecht dazu
            aussen = abs(float(t[i] - tc[i])) * laenge
            station += (1.0 if t[i] > 1.0 else -1.0) * aussen * self.massstab
            fuss_t = a[i] + t[i] * ab[i]
            seite = float((q - fuss_t) @ np.array([-tang[1], tang[0]]))
            return float(station), float(seite * self.massstab), float(aussen * self.massstab)
        return float(station), float(np.sign(seite) * d[i] * self.massstab), 0.0

    def auf_sehne(self, station: float) -> bool:
        return any(a <= station <= b for a, b in self.sehnen)

    def ist_fortgeschrieben(self, station: float) -> bool:
        return any(a < station < b for a, b in self.fortgeschrieben)


@dataclass
class LageplanAnalyse:
    seite: int
    seiten: int
    reihen: list[Reihe]
    vorschlag: str | None
    bohrungen: dict[str, list[dict]]          # Reihe → Aufschluesse
    hinweise: list[str] = field(default_factory=list)
    breite: float = 0.0                       # Seite in PDF-Punkten
    hoehe: float = 0.0

    def als_dict(self) -> dict:
        return {"seite": self.seite, "seiten": self.seiten, "breite": round(self.breite, 1),
                "hoehe": round(self.hoehe, 1), "reihen": [r.als_dict() for r in self.reihen],
                "vorschlag": self.vorschlag, "bohrungen": self.bohrungen, "hinweise": self.hinweise}


# --- Stationsreihen ------------------------------------------------------------------------------------------------
def _beschriftungen(page) -> list[dict]:
    """Stationsbeschriftungen mit Ebene, Schriftgroesse, Schreibrichtung und Huelle."""
    out = []
    for sp in page.get_texttrace():
        text = "".join(chr(c[0]) for c in sp["chars"]).strip()
        wert = station_wert(text)
        if wert is None:
            continue
        b = sp["bbox"]
        out.append({"wert": wert, "ebene": sp.get("layer") or "", "groesse": round(float(sp["size"]), 1),
                    "dir": (float(sp["dir"][0]), float(sp["dir"][1])), "bbox": tuple(float(v) for v in b),
                    "mitte": ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)})
    return out


def _reihe_pruefen(liste: list[dict]) -> tuple[list[dict], float]:
    """Beschriftungen einer Gruppe, deren Abstaende zum Massstab passen (laengste passende Folge)."""
    liste = sorted({round(e["wert"], 3): e for e in liste}.values(), key=lambda e: e["wert"])
    if len(liste) < MIN_REIHE:
        return [], 0.0
    m = []
    for a, b in zip(liste[:-1], liste[1:]):
        d = float(np.hypot(b["mitte"][0] - a["mitte"][0], b["mitte"][1] - a["mitte"][1]))
        if d > 1e-6:
            m.append((b["wert"] - a["wert"]) / d)
    if not m:
        return [], 0.0
    massstab = float(np.median(m))
    behalten = [liste[0]]
    for e in liste[1:]:
        a = behalten[-1]
        d = float(np.hypot(e["mitte"][0] - a["mitte"][0], e["mitte"][1] - a["mitte"][1]))
        soll = (e["wert"] - a["wert"]) / massstab
        if soll > 0 and abs(d - soll) <= max(MASSSTAB_TOLERANZ * soll, 3.0):
            behalten.append(e)
    return (behalten, massstab) if len(behalten) >= MIN_REIHE else ([], 0.0)


def _nicht_in_reihe(liste: list[dict], behalten: list[dict]) -> list[float]:
    """Stationen einer Gruppe, die nicht zum Abstand der uebrigen passen (nie still verworfen: Hinweis)."""
    drin = {round(e["wert"], 3) for e in behalten}
    return sorted({round(e["wert"], 3) for e in liste} - drin)


def _segmente(zeichnungen: list[dict], fuellungen: bool = False) -> tuple[np.ndarray, np.ndarray, list[tuple]]:
    """Gerade Linienstuecke als Anfang, Ende und Stil (Farbe, Breite, Ebene). Mit `fuellungen` auch die Raender
    gefuellter Flaechen (eine breite Linie wird oft als schmale Flaeche gezeichnet, z. B. eine Bezugslinie)."""
    a, b, stil = [], [], []
    for z in zeichnungen:
        farbe = z.get("color") if z.get("type") in ("s", "fs") else None
        if farbe is None and fuellungen and z.get("type") == "f":
            farbe = z.get("fill")
        if farbe is None:
            continue
        s = (tuple(round(float(c), 2) for c in farbe[:3]), round(float(z.get("width") or 0.0), 2),
             z.get("layer") or "")
        for it in z["items"]:
            if it[0] == "l":
                a.append((it[1].x, it[1].y))
                b.append((it[2].x, it[2].y))
                stil.append(s)
    return np.array(a, dtype=float).reshape(-1, 2), np.array(b, dtype=float).reshape(-1, 2), stil


def _ausreisser_weg(punkte: list[tuple], laenge) -> list[tuple]:
    """Achsenpunkte, die nicht zum Massstab passen (eine andere Linie desselben Stils im selben Abstand), entfernen:
    ein Punkt faellt, wenn die Strecke zu beiden Nachbarn (Laenge entlang der Achse) um mehr als einen Punkt des Plans
    + 1 % von der Stationsdifferenz abweicht (am Anfang und Ende der Reihe genuegt der eine Nachbar)."""
    for _ in range(3):
        if len(punkte) < 3:
            return punkte
        m = float(np.median([(b[0] - a[0]) / max(laenge(a, b), 1e-9) for a, b in zip(punkte[:-1], punkte[1:])]))

        def fehler(a, b):
            ds = b[0] - a[0]
            return abs(ds - m * laenge(a, b)) > m + 0.01 * abs(ds)
        weg = set()
        for i in range(len(punkte)):
            links = fehler(punkte[i - 1], punkte[i]) if i > 0 else True
            rechts = fehler(punkte[i], punkte[i + 1]) if i + 1 < len(punkte) else True
            if links and rechts:
                weg.add(i)
        if not weg:
            return punkte
        punkte = [p for i, p in enumerate(punkte) if i not in weg]
    return punkte


class _Netz:
    """Linienstuecke eines Stils als Graph: Knoten sind die Linienenden (naeher als FANG zusammengefasst), Kanten die
    Stuecke. Freie Enden, die nach einer Luecke bis LUECKE_ACHSE in derselben Richtung weiterlaufen (Strichlinie aus
    einzeln gezeichneten Strichen), sind ebenfalls verbunden."""

    def __init__(self, A: np.ndarray, B: np.ndarray, idx: list[int]):
        self.punkte: list[np.ndarray] = []
        self.ende: dict[int, tuple[int, int]] = {}
        self.nachbarn: dict[int, list[tuple[int, float]]] = defaultdict(list)
        zellen: dict[tuple[int, int], list[int]] = defaultdict(list)

        def knoten(q: np.ndarray) -> int:
            k = (int(np.floor(q[0] / FANG)), int(np.floor(q[1] / FANG)))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for n in zellen.get((k[0] + dx, k[1] + dy), ()):
                        if np.hypot(*(self.punkte[n] - q)) <= FANG:
                            return n
            self.punkte.append(np.asarray(q, dtype=float))
            zellen[k].append(len(self.punkte) - 1)
            return len(self.punkte) - 1
        for i in idx:
            n0, n1 = knoten(A[i]), knoten(B[i])
            self.ende[i] = (n0, n1)
            if n0 != n1:
                lg = float(np.hypot(*(A[i] - B[i])))
                self.nachbarn[n0].append((n1, lg))
                self.nachbarn[n1].append((n0, lg))
        frei = [n for n in range(len(self.punkte)) if len(self.nachbarn[n]) == 1]
        luecken: dict[tuple[int, int], list[int]] = defaultdict(list)
        for n in frei:
            luecken[(int(self.punkte[n][0] // LUECKE_ACHSE), int(self.punkte[n][1] // LUECKE_ACHSE))].append(n)

        def raus(n):        # Richtung, in der die Linie am freien Ende n endet
            d = self.punkte[n] - self.punkte[self.nachbarn[n][0][0]]
            return d / max(float(np.hypot(*d)), 1e-9)
        for n in frei:
            k = (int(self.punkte[n][0] // LUECKE_ACHSE), int(self.punkte[n][1] // LUECKE_ACHSE))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for m in luecken.get((k[0] + dx, k[1] + dy), ()):
                        if m <= n:
                            continue
                        v = self.punkte[m] - self.punkte[n]
                        lv = float(np.hypot(*v))
                        if FANG < lv <= LUECKE_ACHSE and raus(n) @ v > 0.9 * lv and raus(m) @ -v > 0.9 * lv:
                            self.nachbarn[n].append((m, lv))
                            self.nachbarn[m].append((n, lv))

    def weiter(self, i: int, p: np.ndarray, weg_von: np.ndarray, grenze: float) -> list[np.ndarray]:
        """Die Linie von p (auf Stueck i) in der Richtung weg von `weg_von` verfolgen, bis sie endet oder `grenze`
        lang ist; an einer Verzweigung geht es geradeaus weiter."""
        p = np.asarray(p, dtype=float)
        richtung = p - np.asarray(weg_von, dtype=float)
        richtung = richtung / max(float(np.hypot(*richtung)), 1e-9)
        n0, n1 = self.ende[i]
        vor, n = max(((float((self.punkte[m] - p) @ richtung), m) for m in (n0, n1)))
        vorher = None
        if vor <= FANG:         # p liegt am Ende des Stuecks, das zurueck laeuft: am Knoten dort weiter
            n = min((n0, n1), key=lambda m: float(np.hypot(*(self.punkte[m] - p))))
            vorher = n1 if n == n0 else n0
        kette, lg, besucht = [p], 0.0, set()
        while n not in besucht:
            besucht.add(n)
            q = self.punkte[n]
            schritt = float(np.hypot(*(q - kette[-1])))
            if lg + schritt > grenze:
                if schritt > 0:
                    kette.append(kette[-1] + (q - kette[-1]) * (grenze - lg) / schritt)
                break
            lg += schritt
            if schritt > 1e-9:
                kette.append(q)
                richtung = (q - kette[-2]) / schritt
            weiter = [m for m, _ in self.nachbarn[n] if m != vorher and m not in besucht
                      and float((self.punkte[m] - q) @ richtung) > 0]
            if not weiter:
                break
            vorher = n
            n = max(weiter, key=lambda m: float((self.punkte[m] - q) @ richtung)
                    / max(float(np.hypot(*(self.punkte[m] - q))), 1e-9))
        return kette

    def weg(self, i: int, p: np.ndarray, j: int, q: np.ndarray, grenze: float) -> list[np.ndarray] | None:
        """Kuerzester Weg entlang der Linien von p (auf Stueck i) nach q (auf Stueck j), hoechstens `grenze` lang."""
        import heapq
        p, q = np.asarray(p, dtype=float), np.asarray(q, dtype=float)
        if i == j:
            return [p, q]
        dist: dict[int, float] = {}
        vor: dict[int, int | None] = {}
        haufen = []
        for n in self.ende[i]:
            d = float(np.hypot(*(self.punkte[n] - p)))
            if d < dist.get(n, np.inf):
                dist[n], vor[n] = d, None
                heapq.heappush(haufen, (d, n))
        ziel = {n: float(np.hypot(*(self.punkte[n] - q))) for n in self.ende[j]}
        beste, bester = np.inf, None
        while haufen:
            d, n = heapq.heappop(haufen)
            if d > dist.get(n, np.inf) or d >= min(beste, grenze):
                continue
            if n in ziel and d + ziel[n] < beste:
                beste, bester = d + ziel[n], n
            for m, lg in self.nachbarn[n]:
                if d + lg < dist.get(m, np.inf):
                    dist[m], vor[m] = d + lg, n
                    heapq.heappush(haufen, (d + lg, m))
        if bester is None or beste > grenze:
            return None
        kette = []
        n = bester
        while n is not None:
            kette.append(self.punkte[n])
            n = vor[n]
        return [p] + kette[::-1] + [q]


def _achse_verfolgen(punkte: list[tuple], A: np.ndarray, B: np.ndarray, netz: _Netz, bereich: tuple[float, float]
                     ) -> tuple[list[tuple], list[tuple[float, float, float]], float, float, list[tuple[float, float]],
                                list[tuple[float, float]]]:
    """Achsenpunkte (Station, x, y, Stueck) entlang der gezeichneten Linie verbinden. Ergebnis: verwendete Punkte,
    dichte Achse (Station, x, y), Massstab, Abweichung, Stationsbereiche als Sehne, Stationsbereiche vor dem ersten
    und hinter dem letzten Achsenpunkt, die ueber den Massstab entlang der Linie fortgeschrieben sind (bis zum
    Bereich der Beschriftungen)."""
    wege: dict[tuple, tuple[list[np.ndarray], float, bool]] = {}

    def strecke(a, b):
        key = (a[0], b[0])
        if key not in wege:
            pa, pb = np.array(a[1:3]), np.array(b[1:3])
            sehne = float(np.hypot(*(pb - pa)))
            w = netz.weg(a[3], pa, b[3], pb, 1.5 * sehne + 20.0)
            if w is None:
                wege[key] = ([pa, pb], sehne, False)
            else:
                wege[key] = (w, float(sum(np.hypot(*(y - x)) for x, y in zip(w[:-1], w[1:]))), True)
        return wege[key]
    punkte = _ausreisser_weg(punkte, lambda a, b: strecke(a, b)[1])
    if len(punkte) < 2:
        return punkte, [], 0.0, 0.0, [], []
    massstab = float(np.median([(b[0] - a[0]) / max(strecke(a, b)[1], 1e-9) for a, b in zip(punkte[:-1], punkte[1:])]))
    achse, sehnen, abweichung = [], [], 0.0
    for a, b in zip(punkte[:-1], punkte[1:]):
        w, lg, verfolgt = strecke(a, b)
        abweichung = max(abweichung, abs((b[0] - a[0]) - massstab * lg))
        if not verfolgt:
            sehnen.append((a[0], b[0]))
        s = 0.0
        for x, y in zip(w[:-1], w[1:]):
            if not achse or np.hypot(achse[-1][1] - x[0], achse[-1][2] - x[1]) > 1e-6:     # keine doppelten Punkte
                achse.append((a[0] + (b[0] - a[0]) * s / max(lg, 1e-9), float(x[0]), float(x[1])))
            s += float(np.hypot(*(y - x)))
    if np.hypot(achse[-1][1] - punkte[-1][1], achse[-1][2] - punkte[-1][2]) > 1e-6:
        achse.append((punkte[-1][0], float(punkte[-1][1]), float(punkte[-1][2])))
    else:
        achse[-1] = (punkte[-1][0], float(punkte[-1][1]), float(punkte[-1][2]))
    fortgeschrieben = []
    gesamt = (punkte[-1][0] - punkte[0][0]) / massstab
    for ende, nachbar, vorzeichen, ziel in ((punkte[0], punkte[1], -1.0, bereich[0]), (punkte[-1], punkte[-2], 1.0, bereich[1])):
        # bis zum Ende der Beschriftungen, mindestens 5 % der Achse weiter (die Linie laeuft oft bis in den Schacht)
        rest = max((ende[0] - ziel) * -vorzeichen / massstab, FORTSCHREIBEN_ANTEIL * gesamt)
        kette = netz.weiter(ende[3], np.array(ende[1:3]), np.array(nachbar[1:3]), rest)
        stuecke, s = [], 0.0
        for x, y in zip(kette[:-1], kette[1:]):
            if float(np.hypot(*(y - x))) <= 1e-9:
                continue
            s += float(np.hypot(*(y - x)))
            stuecke.append((ende[0] + vorzeichen * massstab * s, float(y[0]), float(y[1])))
        if stuecke:
            fortgeschrieben.append(tuple(sorted((ende[0], stuecke[-1][0]))))
            achse = (stuecke[::-1] + achse) if vorzeichen < 0 else (achse + stuecke)
    return punkte, achse, massstab, abweichung, sehnen, fortgeschrieben


def _schnitte(p: np.ndarray, r: np.ndarray, A: np.ndarray, B: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Parameter t auf p + t·r und Index der Segmente A–B, die die Strecke kreuzen."""
    s = B - A
    rxs = r[0] * s[:, 1] - r[1] * s[:, 0]
    ok = np.abs(rxs) > 1e-9
    qp = A - p
    t = np.where(ok, (qp[:, 0] * s[:, 1] - qp[:, 1] * s[:, 0]) / np.where(ok, rxs, 1), -1)
    u = np.where(ok, (qp[:, 0] * r[1] - qp[:, 1] * r[0]) / np.where(ok, rxs, 1), -1)
    treffer = ok & (t >= 0) & (t <= 1) & (u >= 0) & (u <= 1)
    return t[treffer], np.where(treffer)[0]


def _strich(e: dict, A: np.ndarray, B: np.ndarray, stil: list[tuple], richtung: np.ndarray, laenge: np.ndarray
            ) -> tuple[int | None, bool]:
    """Der Stationsstrich einer Beschriftung: gerade Linie in Schreibrichtung, ein Ende an der Beschriftung. Tragen
    zwei Reihen ihre Striche fast an derselben Stelle (alte und neue Stationierung), gilt der Strich auf der Ebene
    der Beschriftung, sonst der Strich, dessen Gerade der Beschriftung am naechsten liegt. Zweites Ergebnis: mehrdeutig
    (mehrere Striche, keine Ebene entscheidet)."""
    u = np.array(e["dir"])
    x0, y0, x1, y1 = e["bbox"]
    c = np.array(e["mitte"])
    halb = max(x1 - x0, y1 - y0) / 2.0
    nah = np.minimum(np.hypot(*(A - c).T), np.hypot(*(B - c).T))
    idx = [int(i) for i in np.where((np.abs(richtung @ u) > 0.98) & (laenge > 10) & (nah < halb + 8))[0]]
    if not idx:
        return None, False
    gleich = [i for i in idx if stil[i][2] == e["ebene"]]
    if e["ebene"] and gleich:
        idx = gleich

    def quer(i):            # Abstand der Beschriftungsmitte von der Geraden des Strichs
        t = richtung[i]
        d = c - A[i]
        return abs(float(d[0] * t[1] - d[1] * t[0]))
    lagen = {(round(float(A[i][0]), 1), round(float(A[i][1]), 1), round(float(B[i][0]), 1), round(float(B[i][1]), 1))
             for i in idx}
    return min(idx, key=lambda i: (round(quer(i), 1), -laenge[i])), len(lagen) > 1 and not (e["ebene"] and gleich)


def _achsstil_waehlen(bewertet: dict, stile: Counter, innen: float, mitte_strich: float) -> tuple:
    """Unter den Stilen, die (fast) so viele Striche im festen Abstand kreuzen wie der beste, der am inneren Ende oder
    in der Mitte der Striche."""
    meiste = max(t for t, _ in bewertet.values())
    return min((s_ for s_ in bewertet if bewertet[s_][0] >= 0.9 * meiste),
               key=lambda s_: (min(abs(bewertet[s_][1] - innen), abs(bewertet[s_][1] - mitte_strich)),
                               -bewertet[s_][0], -stile[s_]))


def _achse_finden(reihe: list[dict], A: np.ndarray, B: np.ndarray, stil: list[tuple]
                  ) -> tuple[list[tuple[float, float, float, int]], float | None, list[str], tuple | None]:
    """Achsenpunkte (Station, x, y, gekreuztes Stueck) aus den Kreuzungen der Stationsstriche mit der Achse (siehe
    Modulbeschreibung, Schritt 2), Abstand Beschriftung → Achse, Hinweise, Stil der Achse."""
    hinweise: list[str] = []
    if not len(A):
        return [], None, ["keine Linien im Plan"], None
    v = B - A
    laenge = np.hypot(v[:, 0], v[:, 1]) + 1e-9
    richtung = v / laenge[:, None]
    striche, mehrdeutig = [], 0
    for e in reihe:
        i, zwei = _strich(e, A, B, stil, richtung, laenge)
        striche.append(i)
        mehrdeutig += zwei
    if mehrdeutig:
        hinweise.append(f"{mehrdeutig} Beschriftungen mit mehreren Stationsstrichen ohne Ebene: der naechste gilt")
    # Stil, der die meisten Striche kreuzt; Abstand der Kreuzung von der Beschriftung, der am haeufigsten vorkommt
    kreuzungen: list[list[tuple[tuple, float, np.ndarray]]] = []
    enden: list[tuple[float, float]] = []        # je Strich: Abstand seines inneren Endes und seiner Mitte
    stile = Counter()
    for e, i in zip(reihe, striche):
        if i is None:
            kreuzungen.append([])
            continue
        p, r = A[i], B[i] - A[i]
        ts, js = _schnitte(p, r, A, B)
        c = np.array(e["mitte"])
        liste = [(stil[j], float(np.hypot(*(p + t * r - c))), p + t * r, int(j)) for t, j in zip(ts, js) if j != i]
        kreuzungen.append(liste)
        enden.append((max(float(np.hypot(*(A[i] - c))), float(np.hypot(*(B[i] - c)))),
                      float(np.hypot(*((A[i] + B[i]) / 2.0 - c)))))
        for s_ in {k[0] for k in liste}:
            stile[s_] += 1
    if not stile:
        return [], None, ["keine Stationsstriche gefunden: Achse nicht bestimmbar"], None
    # Die Achse kreuzt die Striche in einem festen Abstand: je Stil der haeufigste Abstand und die Zahl der Striche,
    # die er in diesem Abstand kreuzt; es gilt der Stil mit den meisten (eine Linie, die alle Striche irgendwo kreuzt,
    # z. B. eine Grenze, ist nicht die Achse). Kreuzen mehrere Stile gleich oft (Achse und Roehre daneben), gilt der,
    # der am inneren Ende des Strichs oder in seiner Mitte liegt: ein Stationsstrich beginnt an der Achse (oder knapp
    # dahinter) oder steht mittig auf ihr.
    innen = float(np.median([a for a, _ in enden])) if enden else 0.0
    mitte_strich = float(np.median([m for _, m in enden])) if enden else 0.0

    def guete(s_):
        abst = Counter(round(d / 2.0) for liste in kreuzungen for t, d, _, _ in liste if t == s_)
        mitte = abst.most_common(1)[0][0] * 2.0
        treffer = sum(1 for liste in kreuzungen
                      if any(t == s_ and abs(d - mitte) <= ABSTAND_TOLERANZ for t, d, _, _ in liste))
        return treffer, mitte
    bewertet = {s_: guete(s_) for s_, _ in stile.most_common(12)}
    achsstil = _achsstil_waehlen(bewertet, stile, innen, mitte_strich)
    abstand = bewertet[achsstil][1]
    # je Beschriftung die Kreuzungen im Abstand der Reihe (doppelt gezeichnete Linien zusammengefasst)
    kandidaten = []
    for e, liste in zip(reihe, kreuzungen):
        qs = {}
        for s_, d, q, j in liste:
            if s_ == achsstil and abs(d - abstand) <= ABSTAND_TOLERANZ:
                qs[(round(float(q[0]), 1), round(float(q[1]), 1))] = (abs(d - abstand), q, j)
        kandidaten.append((e["wert"], list(qs.values())))
    # eindeutige Kreuzungen zuerst; liegen zwei Linien des Achsstils nebeneinander, gilt die Kreuzung, die zur
    # Geraden zwischen den eindeutigen Nachbarn passt (zwischen zwei Achsenpunkten gilt der Massstab)
    sicher = [(w, ks[0][1]) for w, ks in kandidaten if len(ks) == 1]
    punkte = []
    for w, ks in kandidaten:
        if not ks:
            continue
        if len(ks) == 1 or len(sicher) < 2:
            _, q, j = min(ks, key=lambda k: k[0])
        else:
            vor = [p for p in sicher if p[0] < w]
            nach = [p for p in sicher if p[0] > w]
            a, b = (vor[-1], nach[0]) if vor and nach else ((sicher[0], sicher[1]) if not vor else (sicher[-2], sicher[-1]))
            erwartet = a[1] + (w - a[0]) / (b[0] - a[0]) * (b[1] - a[1])
            _, q, j = min(ks, key=lambda k: float(np.hypot(*(k[1] - erwartet))))
        punkte.append((w, float(q[0]), float(q[1]), j))
    fehlt = len(reihe) - len(punkte)
    if fehlt:
        hinweise.append(f"{fehlt} Beschriftungen ohne Kreuzung mit der Achse im Abstand {abstand:.0f} pt")
    return punkte, abstand, hinweise, achsstil


def reihen_lesen(page, zeichnungen: list[dict] | None = None) -> list[Reihe]:
    zeichnungen = zeichnungen if zeichnungen is not None else page.get_drawings()
    gruppen: dict[tuple, list[dict]] = defaultdict(list)
    for e in _beschriftungen(page):
        gruppen[(e["ebene"], e["groesse"])].append(e)
    A, B, stil = _segmente(zeichnungen)
    reihen = []
    netze: dict[tuple, _Netz] = {}
    for (ebene, groesse), liste in sorted(gruppen.items(), key=lambda kv: -len(kv[1])):
        behalten, massstab = _reihe_pruefen(liste)
        if not behalten:
            continue
        punkte, abstand, hinweise, achsstil = _achse_finden(behalten, A, B, stil)
        draussen = _nicht_in_reihe(liste, behalten)
        if draussen:
            hinweise.insert(0, "Beschriftung " + ", ".join(f"{w + 0.0:.3f}" for w in draussen)
                            + " passt nicht zum Abstand der uebrigen: nicht in der Reihe (bitte im Plan pruefen)")
        r = Reihe(f"R{len(reihen) + 1}", ebene, groesse, [(e["wert"], e["mitte"]) for e in behalten], [], massstab,
                  0.0, abstand, hinweise)
        if achsstil is not None and len(punkte) >= 2:
            if achsstil not in netze:
                netze[achsstil] = _Netz(A, B, [i for i, s_ in enumerate(stil) if s_ == achsstil])
            vorher = {p[0] for p in punkte}
            punkte, achse, m, abw, sehnen, fort = _achse_verfolgen(punkte, A, B, netze[achsstil], r.bereich)
            weg = sorted(vorher - {p[0] for p in punkte})
            if weg:
                hinweise.append("Station " + ", ".join(f"{w + 0.0:.3f}" for w in weg) + " passt nicht zum Massstab der "
                                "uebrigen Reihe: nicht verwendet (bitte im Plan pruefen)")
            if len(punkte) >= max(2, len(behalten) // 2):
                r.achse, r.massstab, r.abweichung, r.sehnen, r.fortgeschrieben = achse, m, abw, sehnen, fort
                for a, b in sehnen:
                    hinweise.append(f"zwischen Station {a:.3f} und {b:.3f} keine durchgehende Achslinie: Sehne")
                for a, b in fort:
                    hinweise.append(f"Station {a + 0.0:.3f} bis {b + 0.0:.3f} ohne passende Stationsmarke: entlang der Achslinie "
                                    "ueber den Massstab fortgeschrieben")
            else:
                hinweise.append(f"nur {len(punkte)} von {len(behalten)} Beschriftungen auf einer Achse: keine Achse "
                                "(z. B. ein Band des Hoehenplans)")
                r.abstand = None
        if not r.achse:
            r.hinweise.append("Achse nicht gefunden: Station nur ungefaehr (Mitte der Beschriftungen)")
            r.achse = [(e["wert"], e["mitte"][0], e["mitte"][1]) for e in behalten]
            r.abstand = None
        reihen.append(r)
    return reihen


# --- Aufschluesse --------------------------------------------------------------------------------------------------
def _textfarben(page) -> list[tuple[tuple[float, float, float, float], tuple[float, float, float], str]]:
    """(Huelle, Farbe, Text) jeder Textspanne."""
    out = []
    for block in page.get_text("dict")["blocks"]:
        for zeile in block.get("lines", []):
            for sp in zeile.get("spans", []):
                c = int(sp.get("color", 0))
                out.append((tuple(sp["bbox"]), ((c >> 16) / 255.0, ((c >> 8) & 255) / 255.0, (c & 255) / 255.0),
                            sp.get("text", "")))
    return out


def _farbe_der_kennung(box: tuple, code: str, farben: list) -> tuple[float, float, float] | None:
    """Farbe der Spanne, die den Text der Kennung traegt (andere Texte koennen darunter liegen); sonst die Spanne,
    die die Kennung am meisten ueberdeckt."""
    kern = re.sub(r"\s+", "", code)
    beste, flaeche = None, 0.0
    for fb, fc, *text in farben:
        ux = min(fb[2], box[2]) - max(fb[0], box[0])
        uy = min(fb[3], box[3]) - max(fb[1], box[1])
        if ux <= 0 or uy <= 0:
            continue
        if text and kern in re.sub(r"\s+", "", text[0]):
            return fc
        if ux * uy > flaeche:
            beste, flaeche = fc, ux * uy
    return beste


def _kennungen(woerter: list[tuple], farben: list | None = None) -> list[dict]:
    zeilen: dict[tuple, list] = defaultdict(list)
    for w in woerter:
        zeilen[(w[5], w[6])].append(w)
    out = []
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
            box = (min(w[0] for w in getroffen), min(w[1] for w in getroffen),
                   max(w[2] for w in getroffen), max(w[3] for w in getroffen))
            rest = text[m.end():]
            farbe = _farbe_der_kennung(box, m.group(0), farben or [])
            out.append({"code": re.sub(r"\s+", " ", m.group(0)), "kuerzel": m.group(1), "box": box, "farbe": farbe,
                        "entfallen": bool(re.match(r"\s*\(?\s*entfallen", rest, re.I))})
    # Block der Beschriftung: Zeilen gleicher Farbe direkt darunter ("+ GWM", "(entfallen)"); dort beginnt oft die
    # Bezugslinie. "(entfallen)" in einer dieser Zeilen gilt fuer die Kennung.
    unten = []
    for ws in zeilen.values():
        t = " ".join(w[4] for w in sorted(ws, key=lambda w: w[0]))
        if _KENNUNG.search(t):
            continue
        box = (min(w[0] for w in ws), min(w[1] for w in ws), max(w[2] for w in ws), max(w[3] for w in ws))
        unten.append((box, t, _farbe_der_kennung(box, t, farben or [])))
    for k in out:
        block = list(k["box"])
        h = k["box"][3] - k["box"][1]
        for _ in range(3):
            weiter = [(b, t, f) for b, t, f in unten
                      if -0.3 * h <= b[1] - block[3] <= 0.8 * h and b[0] <= block[2] and b[2] >= block[0]
                      and (f == k["farbe"] or _gleiche_farbe(f, k["farbe"]))]
            if not weiter:
                break
            b, t, _ = min(weiter, key=lambda x: x[0][1])
            block = [min(block[0], b[0]), block[1], max(block[2], b[2]), b[3]]
            if re.match(r"\s*\(?\s*entfallen", t, re.I):
                k["entfallen"] = True
        k["block"] = tuple(block)
    return out


def _farbe(z: dict) -> tuple[float, float, float] | None:
    for k in ("fill", "color"):
        c = z.get(k)
        if c is not None and min(c[:3]) < 0.97:
            return tuple(float(v) for v in c[:3])
    return None


def _gleiche_farbe(a, b) -> bool:
    return a is not None and b is not None and max(abs(x - y) for x, y in zip(a, b)) <= 0.12


def _geschlossen(items: list) -> bool:
    if any(it[0] in ("re", "qu") for it in items):
        return True
    if len(items) < 3 or any(it[0] != "l" for it in items):
        return False
    return float(np.hypot(items[0][1].x - items[-1][2].x, items[0][1].y - items[-1][2].y)) <= FANG


def _fuellgrad(z: dict) -> float:
    """Flaeche des Linienzugs im Verhaeltnis zu seiner Huelle (eine Bezugslinie als schmale Flaeche: fast 0)."""
    r = z["rect"]
    huelle = r.width * r.height
    if huelle <= 0:
        return 0.0
    pts = []
    for it in z["items"]:
        if it[0] != "l":
            return 1.0                      # Kurve, Rechteck, Viereck
        if not pts:
            pts.append(it[1])
        pts.append(it[2])
    if len(pts) < 3:
        return 0.0
    flaeche = abs(sum(a.x * b.y - b.x * a.y for a, b in zip(pts, pts[1:] + pts[:1]))) / 2.0
    return flaeche / huelle


def _symbole(zeichnungen: list[dict], hoehe_max: float) -> list[dict]:
    """Kleine Symbole (Kreis, Dreieck, Quadrat; mit oder ohne Fuellung) als dict(x, y, groesse, farbe, box).

    Koerper sind Kurven, gefuellte Flaechen und geschlossene Umrisse bis `hoehe_max`; Koerper gleicher Farbe, die sich
    beruehren, sind ein Symbol (ein Dreieck aus Umriss und zwei gefuellten Haelften). Einzelne Striche gleicher Farbe
    in seiner Huelle (ein Fadenkreuz) gehoeren dazu: der Punkt des Symbols ist dann ihr Schnitt, sonst die Mitte."""
    koerper, striche = [], []
    for z in zeichnungen:
        r = z["rect"]
        g = max(r.width, r.height)
        if not 2.0 <= g <= hoehe_max:
            continue
        items = z["items"]
        gefuellt = z.get("fill") is not None and min(z["fill"][:3]) < 0.97
        sichtbar = _farbe(z) is not None        # nur weisse Flaeche: Abdeckung des Hintergrunds, kein Symbol
        flaechig = (gefuellt or z.get("closePath") or _geschlossen(items)) and _fuellgrad(z) >= 0.2
        if sichtbar and min(r.width, r.height) >= 0.3 * g and (any(it[0] == "c" for it in items) or flaechig):
            koerper.append(((r.x0, r.y0, r.x1, r.y1), _farbe(z)))
        elif z.get("color") is not None:
            for it in items:
                if it[0] == "l":
                    striche.append((np.array([it[1].x, it[1].y]), np.array([it[2].x, it[2].y]), _farbe(z)))
    # Koerper, die sich beruehren und gleiche Farbe haben, zusammenfassen (Raster der Zellengroesse hoehe_max)
    eltern = list(range(len(koerper)))

    def finde(i):
        while eltern[i] != i:
            eltern[i] = eltern[eltern[i]]
            i = eltern[i]
        return i

    def farbe_gleich(a, b):
        return (a is None and b is None) or _gleiche_farbe(a, b)
    zellen: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, (b, f) in enumerate(koerper):
        for cx in range(int(b[0] // hoehe_max), int(b[2] // hoehe_max) + 1):
            for cy in range(int(b[1] // hoehe_max), int(b[3] // hoehe_max) + 1):
                for j in zellen[(cx, cy)]:
                    bj, fj = koerper[j]
                    if (b[0] <= bj[2] + 0.5 and bj[0] <= b[2] + 0.5 and b[1] <= bj[3] + 0.5 and bj[1] <= b[3] + 0.5
                            and farbe_gleich(f, fj)):
                        eltern[finde(i)] = finde(j)
                zellen[(cx, cy)].append(i)
    gruppen: dict[int, list[int]] = defaultdict(list)
    for i in range(len(koerper)):
        gruppen[finde(i)].append(i)
    symbole = []
    for glieder in gruppen.values():
        box = [min(koerper[i][0][0] for i in glieder), min(koerper[i][0][1] for i in glieder),
               max(koerper[i][0][2] for i in glieder), max(koerper[i][0][3] for i in glieder)]
        g = max(box[2] - box[0], box[3] - box[1])
        if g > hoehe_max:           # zusammenhaengende Schraffur, kein Symbol
            continue
        symbole.append({"box": box, "farbe": koerper[glieder[0]][1], "striche": []})
    # Striche einer Huelle (etwas erweitert: das Fadenkreuz steht ueber den Umriss hinaus) zuordnen
    raster: dict[tuple[int, int], list[int]] = defaultdict(list)
    for n, sy in enumerate(symbole):
        b = sy["box"]
        raster[(int((b[0] + b[2]) / 2 // hoehe_max), int((b[1] + b[3]) / 2 // hoehe_max))].append(n)
    for a, b, f in striche:
        mitte = (a + b) / 2.0
        k = (int(mitte[0] // hoehe_max), int(mitte[1] // hoehe_max))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for n in raster.get((k[0] + dx, k[1] + dy), ()):
                    sy = symbole[n]
                    x0, y0, x1, y1 = sy["box"]
                    rand = 0.5 * max(x1 - x0, y1 - y0)
                    if (farbe_gleich(f, sy["farbe"]) and all(x0 - rand <= q[0] <= x1 + rand and y0 - rand <= q[1] <= y1 + rand
                                                              for q in (a, b))
                            and float(np.hypot(*(b - a))) >= 0.5 * max(x1 - x0, y1 - y0)):
                        sy["striche"].append((a, b))
    out = []
    for sy in symbole:
        x0, y0, x1, y1 = sy["box"]
        punkt, kreuz = ((x0 + x1) / 2.0, (y0 + y1) / 2.0), False
        st = sorted(sy["striche"], key=lambda ab: -float(np.hypot(*(ab[1] - ab[0]))))
        for i in range(len(st)):
            for j in range(i + 1, len(st)):
                (a, b), (c, d) = st[i], st[j]
                r_, s_ = b - a, d - c
                rxs = r_[0] * s_[1] - r_[1] * s_[0]
                if abs(rxs) < 0.5 * np.hypot(*r_) * np.hypot(*s_):      # fast parallel
                    continue
                t = ((c - a)[0] * s_[1] - (c - a)[1] * s_[0]) / rxs
                u = ((c - a)[0] * r_[1] - (c - a)[1] * r_[0]) / rxs
                if 0 <= t <= 1 and 0 <= u <= 1:
                    q = a + t * r_
                    punkt, kreuz = (float(q[0]), float(q[1])), True
                    break
            if kreuz:
                break
        for a, b in sy["striche"]:
            x0, y0 = min(x0, a[0], b[0]), min(y0, a[1], b[1])
            x1, y1 = max(x1, a[0], b[0]), max(y1, a[1], b[1])
        out.append({"x": punkt[0], "y": punkt[1], "groesse": max(x1 - x0, y1 - y0), "farbe": sy["farbe"],
                    "box": (x0, y0, x1, y1), "fadenkreuz": kreuz})
    return out


def _in_box(P: np.ndarray, box: tuple, rand: float) -> np.ndarray:
    x0, y0, x1, y1 = box
    return (P[..., 0] >= x0 - rand) & (P[..., 0] <= x1 + rand) & (P[..., 1] >= y0 - rand) & (P[..., 1] <= y1 + rand)


def _symbol_der_kennung(k: dict, symbole: list[dict], A: np.ndarray, B: np.ndarray, farben: np.ndarray
                        ) -> tuple[dict, str] | None:
    """Das Symbol einer Kennung: am Ende einer Bezugslinie (Linienzug in der Farbe der Kennung, der an ihr beginnt,
    auch mit Knick), sonst das naechste Symbol neben ihr (in ihrer Farbe, wenn sie farbig ist). Ein Symbol, das die
    Kennung selbst ueberdeckt (Hintergrund der Beschriftung), zaehlt nicht."""
    h = k["box"][3] - k["box"][1]
    mitte = np.array([(k["box"][0] + k["box"][2]) / 2.0, (k["box"][1] + k["box"][3]) / 2.0])
    block = k.get("block", k["box"])
    x0, y0, x1, y1 = block
    farbig = k.get("farbe") is not None and max(k["farbe"]) - min(k["farbe"]) > 0.1
    passend = [sy for sy in symbole if (not farbig or _gleiche_farbe(sy["farbe"], k["farbe"]))
               and not _in_box(mitte, sy["box"], 0.0)]
    if len(A) and passend:
        maske = np.ones(len(A), dtype=bool)
        if k.get("farbe") is not None:
            maske = np.max(np.abs(farben - np.array(k["farbe"])), axis=1) <= 0.12
        idx = np.where(maske)[0]
        PA, PB = A[idx], B[idx]
        start = idx[_in_box(PA, block, 3.0) | _in_box(PB, block, 3.0)]
        besucht = set(int(i) for i in start)
        schlange = [(A[i], 0, float(np.hypot(*(B[i] - A[i]))), i) for i in start] + \
                   [(B[i], 0, float(np.hypot(*(B[i] - A[i]))), i) for i in start]
        while schlange:
            q, tiefe, weg, i_letzt = schlange.pop(0)
            if not _in_box(q, block, 1.0):
                treffer = [sy for sy in passend if _in_box(q, sy["box"], 1.5)]
                if treffer:
                    # mehrere Symbole an der Stelle: zuerst das in der Farbe der Linie, dann das naechste
                    sy = min(treffer, key=lambda sy: (not _gleiche_farbe(sy["farbe"], tuple(farben[i_letzt])),
                                                      float(np.hypot(sy["x"] - q[0], sy["y"] - q[1]))))
                    # ein kurzer Strich, der Kennung und Symbol beruehrt (Fadenkreuz), ist keine Bezugslinie
                    return sy, ("Bezugslinie" if weg > 1.5 * h + sy["groesse"] / 2.0 else "neben der Kennung")
            if tiefe >= 6:
                continue
            for P, Q in ((PA, PB), (PB, PA)):
                for n in np.where(np.hypot(*(P - q).T) <= FANG)[0]:
                    i = int(idx[n])
                    if i not in besucht:
                        besucht.add(i)
                        schlange.append((Q[n], tiefe + 1, weg + float(np.hypot(*(Q[n] - P[n]))), i))

    def abstand(sy):
        dx = max(x0 - sy["x"], 0.0, sy["x"] - x1)
        dy = max(y0 - sy["y"], 0.0, sy["y"] - y1)
        return float(np.hypot(dx, dy))
    nah = [sy for sy in passend if abstand(sy) <= 1.5 * h + sy["groesse"] / 2.0]
    if nah:
        return min(nah, key=abstand), "neben der Kennung"
    return None


def bohrungen_lesen(page, reihen: list[Reihe], zeichnungen: list[dict] | None = None,
                    woerter: list[tuple] | None = None) -> dict[str, list[dict]]:
    zeichnungen = zeichnungen if zeichnungen is not None else page.get_drawings()
    woerter = woerter if woerter is not None else page.get_text("words")
    kennungen = _kennungen(woerter, _textfarben(page))
    if not kennungen:
        return {r.id: [] for r in reihen}
    hoehe = float(np.median([k["box"][3] - k["box"][1] for k in kennungen]))
    symbole = _symbole(zeichnungen, SYMBOL_MAX * hoehe)
    A, B, stile = _segmente(zeichnungen, fuellungen=True)
    farben = np.array([st[0] for st in stile], dtype=float).reshape(-1, 3)
    lagen = []
    for k in kennungen:
        s = _symbol_der_kennung(k, symbole, A, B, farben)
        if s is not None:
            sy, wie = s
            if sy["fadenkreuz"]:
                wie += ", Fadenkreuz"
            lagen.append((k, (sy["x"], sy["y"]), wie, sy["groesse"]))
        else:
            x0, y0, x1, y1 = k["box"]
            lagen.append((k, ((x0 + x1) / 2.0, (y0 + y1) / 2.0), "ohne Symbol: Mitte der Kennung", max(x1 - x0, y1 - y0)))
    out: dict[str, list[dict]] = {}
    for r in reihen:
        beste: dict[str, dict] = {}
        anzahl: Counter = Counter()
        for k, p, wie, g in lagen:
            proj = r.projizieren(p)
            if proj is None:
                continue
            s, versatz, aussen = proj
            anzahl[k["code"]] += 1
            grund = 2.0 if not wie.startswith("ohne Symbol") else g / 2.0
            hinweise = ["im Plan als entfallen bezeichnet"] if k["entfallen"] else []
            if aussen > 0:
                hinweise.append(f"{aussen:.0f} m vor dem Anfang oder hinter dem Ende der Achslinie: Station entlang "
                                "der Tangente fortgeschrieben")
            if r.ist_fortgeschrieben(s):
                hinweise.append("Station ueber den Massstab fortgeschrieben (keine passende Stationsmarke in der Naehe)")
            if r.auf_sehne(s):
                hinweise.append("Achse dort als Sehne (Achslinie nicht verfolgbar)")
            grenze = WEIT_FAKTOR * r.abstand * r.massstab if r.abstand is not None else None
            weit = grenze is not None and abs(versatz) > grenze
            if weit:
                hinweise.append(f"{abs(versatz):.0f} m neben der Achse: vermutlich eine andere Ansicht des Plans")
            elif grenze is not None and aussen > grenze / WEIT_FAKTOR:
                weit = True
                hinweise.append("weit vor dem Anfang oder hinter dem Ende der Achslinie: Station unsicher")
            e = {"bohrung_id": k["code"], "kuerzel": k["kuerzel"], "station": round(s, 2), "versatz": round(versatz, 2),
                 "unsicherheit": round(grund * r.massstab + r.abweichung, 1), "symbol": wie,
                 "entfallen": k["entfallen"], "weit": weit, "hinweis": "; ".join(hinweise),
                 "pdf": [round(float(p[0]), 1), round(float(p[1]), 1)]}
            e["_rang"] = (weit, aussen > 0, abs(versatz))
            alt = beste.get(k["code"])
            if alt is None or e["_rang"] < alt["_rang"]:
                beste[k["code"]] = e
        for code, e in beste.items():
            e.pop("_rang")
            if anzahl[code] > 1:
                e["hinweis"] = "; ".join(t for t in (e["hinweis"], "mehrfach im Plan: die Stelle nahe der Achse") if t)
        out[r.id] = sorted(beste.values(), key=lambda e: e["station"])
    return out


def vorschlagen(reihen: list[Reihe], bereich: tuple[float, float] | None) -> str | None:
    """Die Reihe, deren Bereich zum Laengsschnitt passt (groesste Ueberdeckung, dann kleinster Unterschied der
    Enden); ohne Laengsschnitt die Reihe mit den meisten Achsenpunkten."""
    if not reihen:
        return None
    mit_achse = [r for r in reihen if r.abstand is not None] or reihen
    if bereich is None:
        return max(mit_achse, key=lambda r: len(r.achse)).id

    def guete(r: Reihe):
        a, b = r.bereich
        ueber = max(0.0, min(b, bereich[1]) - max(a, bereich[0]))
        return (round(ueber / max(bereich[1] - bereich[0], 1e-9), 2), -abs(a - bereich[0]) - abs(b - bereich[1]))
    return max(mit_achse, key=guete).id


def analysieren(daten: bytes, seite: int = 0, bereich: tuple[float, float] | None = None) -> LageplanAnalyse:
    import pymupdf
    try:
        doc = pymupdf.open(stream=daten, filetype="pdf")
    except (RuntimeError, ValueError) as e:
        raise PdfFehler(f"kein lesbares PDF: {e}") from e
    with doc:
        if not 0 <= seite < doc.page_count:
            raise PdfFehler(f"Seite {seite + 1} gibt es nicht ({doc.page_count} Seiten)")
        page = doc[seite]
        zeichnungen = page.get_drawings()
        woerter = page.get_text("words")
        reihen = reihen_lesen(page, zeichnungen)
        bohrungen = bohrungen_lesen(page, reihen, zeichnungen, woerter)
        seiten = doc.page_count
        breite, hoehe = float(page.rect.width), float(page.rect.height)
    hinweise = []
    if not reihen:
        hinweise.append("keine Stationierung gefunden (Beschriftungen wie 0+100.000 entlang der Achse)")
    elif len(reihen) > 1:
        hinweise.append(f"{len(reihen)} Stationsreihen im Plan (z. B. alte und neue Stationierung): bitte die richtige wählen")
    return LageplanAnalyse(seite, seiten, reihen, vorschlagen(reihen, bereich), bohrungen, hinweise, breite, hoehe)
