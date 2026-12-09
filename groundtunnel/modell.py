"""Gestrecktes 3D-Modell des Vortriebs als IFC 4.3 und als Vorschau (docs/06 §4).

Die Trasse wird gerade gelegt: x = Station − Bezugsstation, y quer zur Achse (links positiv), z = Hoehe in m NHN.
Kurven im Grundriss verschwinden, die Gradiente bleibt. Ein repraesentatives Modell, keine Lage im Raum: deshalb ohne
Georeferenz, mit der Bezugsstation im Pset. Inhalt:

- Schichten des Laengsschnitts (oder aus den Bohrungen interpoliert) als geschlossene Koerper, quer extrudiert;
- der Tunnel als Tuebbingringe (je Ring ein Koerper mit den Werten der Ringtabelle) oder als eine Roehre;
- die Bohrungen als Saeulen mit ihren Schichten, am Versatz quer zur Achse;
- die Sondierungen als schlanke Saeulen vom Ansatzpunkt bis zur Endteufe, die Kurven (q_c, f_s, R_f oder N10) als
  Tabellenwerte (IfcPropertyTableValue); sie gehen nicht in die Schichten ein;
- die Bohrungsfenster (Hauptbreite) als durchscheinende Koerper um die Ortsbrust.

Jeder Koerper ist ein geschlossenes Dreiecksnetz (jede Kante einmal hin, einmal zurueck; Test). Einheit Meter.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .auswertung import Auswertung
from .laengsschnitt_flaechen import Flaechenschnitt, farbe_von
from .projekt import Projekt
from . import sondierungen as sd

FARBEN_KLASSE = {"bindig": (0.55, 0.45, 0.30), "sand": (0.93, 0.80, 0.42), "kies_steine": (0.90, 0.55, 0.25),
                 "fels": (0.50, 0.55, 0.62), "organisch": (0.35, 0.25, 0.15), "auffuellung": (0.72, 0.72, 0.72)}
PALETTE = ((0.85, 0.72, 0.45), (0.62, 0.50, 0.35), (0.95, 0.83, 0.50), (0.48, 0.52, 0.66), (0.70, 0.60, 0.80),
           (0.55, 0.70, 0.55), (0.80, 0.55, 0.45))
GRAU = (0.62, 0.62, 0.62)


@dataclass
class Koerper:
    name: str
    art: str                         # schicht, ring, roehre, bohrung, sondierung, fenster
    knoten: np.ndarray               # (n, 3)
    dreiecke: np.ndarray             # (m, 3), aussen gegen den Uhrzeigersinn
    farbe: tuple[float, float, float]
    transparenz: float = 0.0
    eigenschaften: dict = field(default_factory=dict)
    gruppe: str = ""                 # Bohrung bzw. Schicht, zu der ein Teilkoerper gehoert
    tabellen: list = field(default_factory=list)   # Sondierung: (Name, Tiefen, Werte, Einheit) je Kurve


# --- Netze ---------------------------------------------------------------------------------------------------------
def _band(x: np.ndarray, oben: np.ndarray, unten: np.ndarray, y0: float, y1: float, eps: float = 1e-4):
    """Geschlossener Koerper zwischen zwei Linien ueber x, quer von y0 bis y1; None, wenn ohne Dicke."""
    n = len(x)
    if n < 2:
        return None
    # Profil P im (x, z): oben vorwaerts, unten rueckwaerts (im Uhrzeigersinn); gleiche Punkte werden einer
    punkte, index_oben, index_unten = [], [], []
    for i in range(n):
        index_oben.append(len(punkte))
        punkte.append((x[i], oben[i]))
    for i in range(n):
        if oben[i] - unten[i] <= eps:
            index_unten.append(index_oben[i])
        else:
            index_unten.append(len(punkte))
            punkte.append((x[i], unten[i]))
    flaeche = []
    for i in range(n - 1):
        for t in ((index_oben[i], index_oben[i + 1], index_unten[i + 1]),
                  (index_oben[i], index_unten[i + 1], index_unten[i])):
            if len(set(t)) == 3:
                flaeche.append(t)
    if not flaeche:
        return None
    rand = [index_oben[i] for i in range(n)] + [index_unten[i] for i in range(n - 1, -1, -1)]
    kanten = [(a, b) for a, b in zip(rand, rand[1:] + rand[:1]) if a != b]
    m = len(punkte)
    knoten = np.array([(px, y0, pz) for px, pz in punkte] + [(px, y1, pz) for px, pz in punkte], dtype=float)
    dreiecke = [(c + m, b + m, a + m) for a, b, c in flaeche]            # y1-Seite
    dreiecke += [(a, b, c) for a, b, c in flaeche]                          # y0-Seite
    for a, b in kanten:                       # Wand: die Kante a→b liegt auf der y0-Seite, ihre Gegenrichtung hier
        dreiecke += [(a + m, b + m, b), (a + m, b, a)]
    d = np.array(dreiecke, dtype=np.int64)
    return knoten, _ausrichten(knoten, d)


def _ausrichten(knoten: np.ndarray, d: np.ndarray) -> np.ndarray:
    """Alle Dreiecke umdrehen, wenn das Volumen negativ ist (Normalen nach aussen)."""
    a, b, c = knoten[d[:, 0]], knoten[d[:, 1]], knoten[d[:, 2]]
    vol = float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6
    return d[:, ::-1].copy() if vol < 0 else d


def volumen(knoten: np.ndarray, d: np.ndarray) -> float:
    a, b, c = knoten[d[:, 0]], knoten[d[:, 1]], knoten[d[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6


def geschlossen(d: np.ndarray) -> bool:
    """Jede gerichtete Kante kommt genau einmal vor und ihre Gegenrichtung auch."""
    kanten = {}
    for t in d:
        for i in range(3):
            k = (int(t[i]), int(t[(i + 1) % 3]))
            kanten[k] = kanten.get(k, 0) + 1
    return all(n == 1 and kanten.get((b, a)) == 1 for (a, b), n in kanten.items())


def _rohr(x: np.ndarray, z: np.ndarray, r_aussen: float, r_innen: float, n: int = 16):
    """Hohlzylinder entlang der Achse (x, 0, z); Querschnitte senkrecht zu x (die Gradiente ist flach)."""
    w = np.linspace(0, 2 * math.pi, n, endpoint=False)
    knoten = []
    for xi, zi in zip(x, z):
        for r in (r_aussen, r_innen):
            knoten += [(xi, r * math.cos(t), zi + r * math.sin(t)) for t in w]
    knoten = np.array(knoten, dtype=float)
    k = len(x)

    def idx(i, ring, j):                    # Querschnitt i, 0 aussen / 1 innen, Punkt j
        return i * 2 * n + ring * n + (j % n)
    d = []
    for i in range(k - 1):
        for j in range(n):
            a, b = idx(i, 0, j), idx(i, 0, j + 1)
            c, e = idx(i + 1, 0, j + 1), idx(i + 1, 0, j)
            d += [(a, b, c), (a, c, e)]                                    # aussen
            a, b = idx(i, 1, j), idx(i, 1, j + 1)
            c, e = idx(i + 1, 1, j + 1), idx(i + 1, 1, j)
            d += [(a, c, b), (a, e, c)]                                    # innen (umgekehrt)
    for i, umkehr in ((0, True), (k - 1, False)):
        for j in range(n):
            a, b = idx(i, 0, j), idx(i, 0, j + 1)
            c, e = idx(i, 1, j + 1), idx(i, 1, j)
            t1, t2 = (a, b, c), (a, c, e)
            d += [t1[::-1], t2[::-1]] if umkehr else [t1, t2]
    d = np.array(d, dtype=np.int64)
    return knoten, _ausrichten(knoten, d)


def _quader(x0, x1, y0, y1, z0, z1):
    knoten = np.array([(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                       (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], dtype=float)
    d = np.array([(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5),
                  (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)], dtype=np.int64)
    return knoten, _ausrichten(knoten, d)


def _saeule(x, y, z_oben, z_unten, r=0.4, n=10):
    w = np.linspace(0, 2 * math.pi, n, endpoint=False)
    knoten = np.array([(x + r * math.cos(t), y + r * math.sin(t), z_oben) for t in w]
                      + [(x + r * math.cos(t), y + r * math.sin(t), z_unten) for t in w], dtype=float)
    d = [(0, j, j + 1) for j in range(1, n - 1)] + [(n, n + j + 1, n + j) for j in range(1, n - 1)]
    for j in range(n):
        a, b = j, (j + 1) % n
        d += [(a, n + a, n + b), (a, n + b, b)]
    d = np.array(d, dtype=np.int64)
    return knoten, _ausrichten(knoten, d)


# --- Farben ---------------------------------------------------------------------------------------------------------
def _abstand(a, b) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def farben(namen: list[str], klassen: dict[str, str]) -> dict[str, tuple[float, float, float]]:
    """Farbe je Einheit: die ihrer Bodenklasse, sonst die naechste der Palette, die sich von den schon vergebenen
    sichtbar unterscheidet (zwei bindige Einheiten sollen nicht beide braun-gelb sein)."""
    out, i = {}, 0
    for n in namen:
        if klassen.get(n) in FARBEN_KLASSE and FARBEN_KLASSE[klassen[n]] not in out.values():
            out[n] = FARBEN_KLASSE[klassen[n]]
            continue
        kandidat = PALETTE[i % len(PALETTE)]
        for k in range(len(PALETTE)):
            kandidat = PALETTE[(i + k) % len(PALETTE)]
            if all(_abstand(kandidat, f) >= 0.25 for f in out.values()):
                i += k
                break
        out[n] = kandidat
        i += 1
    out["gemischt"] = GRAU
    return out


def hex_rgb(f: str) -> tuple[float, float, float]:
    return tuple(int(f[k:k + 2], 16) / 255 for k in (1, 3, 5))


# --- Modell ---------------------------------------------------------------------------------------------------------
FARBE_SONDIERUNG = {"CPT": (0.12, 0.37, 0.75), "DPH": (0.54, 0.35, 0.0)}


def koerper(a: Auswertung, projekt: Projekt, bohr: list | None = None,
            sond: list | None = None) -> tuple[list[Koerper], dict]:
    """Alle Koerper des gestreckten Modells und die Angaben zum Modell (Bezug, Breite, Unterkante)."""
    r = projekt.radius
    s_lo = float(a.ringe["station_von"].min()) - 30.0
    s_hi = float(a.ringe["station_bis"].max()) + 30.0
    ls = a.laengsschnitt
    if ls is not None:
        b0, b1 = ls.bereich
        s_lo, s_hi = max(s_lo, b0), min(s_hi, b1)
    bezug = math.floor(s_lo / 10.0) * 10.0
    breite = float(projekt.param("modell_breite")) or 4.0 * 2 * r
    y0, y1 = -breite / 2, breite / 2
    out: list[Koerper] = []
    klassen = {}
    for b in bohr or []:
        for name, _, _, klasse in b.schichten:
            klassen.setdefault(name, klasse)
    namen = ls.namen if ls is not None else []
    farbe = farben(namen + [n for n in klassen if n not in namen], klassen)
    unterkante = a.unterkante
    if isinstance(ls, Flaechenschnitt):
        # Farbflaechen: je zusammenhaengender Streifen ein Koerper in der Farbe der Zeichnung
        farbe.update({ls.name_der_farbe(f): hex_rgb(farbe_von(f)) for f in ls.farben})
        teile: dict[str, int] = {}
        for z in ls.streifen(s_lo, s_hi, int(min(800, max(100, (s_hi - s_lo) / 0.5)))):
            netz = _band(np.array(z["s"]) - bezug, np.array(z["oben"]), np.array(z["unten"]), y0, y1)
            if netz is None:
                continue
            teile[z["name"]] = teile.get(z["name"], 0) + 1
            out.append(Koerper(z["name"], "schicht", *netz, hex_rgb(z["farbe"]), 0.0,
                               {"Schicht": z["name"], "Farbe_Zeichnung": z["farbe"], "Klasse": ls.klasse,
                                "Teil": teile[z["name"]], "Station_von": round(float(z["s"][0]), 2),
                                "Station_bis": round(float(z["s"][-1]), 2), "Quelle": ls.quelle.get("art", "pdf-flaechen")},
                               gruppe=z["name"]))
    elif ls is not None and unterkante is not None:
        stationen = [np.linspace(s_lo, s_hi, int(min(1500, max(50, (s_hi - s_lo) / 2))))]
        for l in list(ls.linien.values()) + [sch.basis for sch in ls.schichten if sch.basis]:
            stationen.append(l.station[(l.station > s_lo) & (l.station < s_hi)])
        s = np.unique(np.concatenate(stationen))
        x = s - bezug
        for name, oben, unten in ls.kuchen(s, unterkante):
            dicke = oben - unten
            # zusammenhaengende Stuecke mit Dicke; an den Enden die Station, an der die Dicke null wird
            drin = dicke > 1e-3
            i = 0
            teil = 0
            while i < len(s):
                if not drin[i]:
                    i += 1
                    continue
                j = i
                while j + 1 < len(s) and drin[j + 1]:
                    j += 1
                xs, zo, zu = list(x[i:j + 1]), list(oben[i:j + 1]), list(unten[i:j + 1])
                if i > 0:                                     # Anfang: Nullstelle der Dicke
                    t = dicke[i] / (dicke[i] - dicke[i - 1])
                    xn = x[i] + t * (x[i - 1] - x[i])
                    zn = oben[i] + t * (oben[i - 1] - oben[i])
                    xs.insert(0, xn), zo.insert(0, zn), zu.insert(0, zn)
                if j < len(s) - 1:
                    t = dicke[j] / (dicke[j] - dicke[j + 1])
                    xn = x[j] + t * (x[j + 1] - x[j])
                    zn = oben[j] + t * (oben[j + 1] - oben[j])
                    xs.append(xn), zo.append(zn), zu.append(zn)
                netz = _band(np.array(xs), np.array(zo), np.array(zu), y0, y1)
                if netz is not None:
                    teil += 1
                    out.append(Koerper(name, "schicht", *netz, farbe.get(name, GRAU), 0.0,
                                       {"Schicht": name, "Klasse": ls.klasse, "Teil": teil,
                                        "Station_von": round(float(xs[0] + bezug), 2),
                                        "Station_bis": round(float(xs[-1] + bezug), 2),
                                        "Quelle": ls.quelle.get("art", "tabelle")}, gruppe=name))
                i = j + 1
    # --- Tunnel ---------------------------------------------------------------------------------------------------
    art = str(projekt.param("modell_ringe"))
    ra = float(projekt.wert("ring_aussendurchmesser") or 2 * r) / 2
    ri = float(projekt.wert("ring_innendurchmesser") or 0.9 * 2 * ra) / 2
    ringe = a.ringe.sort_values("station_ring")
    if art == "alle":
        for _, z in ringe.iterrows():
            sv, sb = float(z["station_von"]), float(z["station_bis"])
            zz = a.achse.hoehe([sv, sb])
            if not np.all(np.isfinite(zz)):
                continue
            netz = _rohr(np.array([sv, sb]) - bezug, zz, ra, ri)
            einheit = z.get("ortsbrust_einheit") or ""
            eig = {"Ring": int(z["ring"]), "Station_Ring": round(float(z["station_ring"]), 3),
                   "Station_Schneidrad": round(float(z["station_schneidrad"]), 3),
                   "Ortsbrust_Einheit": einheit, "Fenster": z.get("fenster_id") or "",
                   "Geo_Quelle": z.get("geo_quelle") or "", "Anlaufphase": z.get("anlaufphase") or "",
                   "Datensaetze_Vortrieb": int(z.get("datensaetze_vortrieb") or 0)}
            for c in ("tpi_median", "fpi_median", "se_rot_median", "penetration_median", "vortriebsgeschwindigkeit_median",
                      "schneidraddrehmoment_median", "vorschubkraft_median", "abstand_bohrung", "abstand_grenze"):
                if c in z and z[c] == z[c]:
                    eig[c] = round(float(z[c]), 3)
            for c in z.index:
                if str(c).startswith("ortsbrust_anteil[") and z[c] == z[c] and z[c] > 0:
                    eig["Anteil_" + str(c)[17:-1]] = round(float(z[c]), 2)
            out.append(Koerper(f"Ring {int(z['ring'])}", "ring", *netz, farbe.get(einheit, GRAU), 0.0, eig))
    elif art == "roehre":
        s = np.linspace(float(ringe["station_von"].min()), float(ringe["station_bis"].max()),
                        max(2, int(len(ringe) / 2) + 1))
        zz = a.achse.hoehe(s)
        ok = np.isfinite(zz)
        if ok.sum() >= 2:
            netz = _rohr(s[ok] - bezug, zz[ok], ra, ri)
            out.append(Koerper("Tunnelröhre", "roehre", *netz, (0.75, 0.75, 0.78), 0.0,
                               {"Ringe": int(len(ringe)), "Station_von": round(float(s[0]), 2),
                                "Station_bis": round(float(s[-1]), 2)}))
    # --- Bohrungen -------------------------------------------------------------------------------------------------
    for b in bohr or []:
        if b.station is None or not b.schichten:
            continue
        xb, yb = b.station - bezug, -(b.versatz or 0.0)
        for name, oben, unten, klasse in b.schichten:
            netz = _saeule(xb, yb, oben, unten)
            out.append(Koerper(f"{b.id}: {name}", "bohrung", *netz, farbe.get(name, GRAU), 0.0,
                               {"Bohrung": b.id, "Schicht": name, "Klasse_Boden": klasse, "Oberkante": round(oben, 2),
                                "Unterkante": round(unten, 2), "Station": round(b.station, 2),
                                "Versatz": round(b.versatz, 2) if b.versatz is not None else None,
                                "Ortsbrust_Einheit": b.einheit}, gruppe=b.id))
    # --- Sondierungen (docs/07 §5): Saeule Ansatzpunkt → Endteufe, Kurven als Tabellen --------------------------
    for x in sond or []:
        if x.station is None or x.gok is None or not len(x.tiefe):
            continue
        netz = _saeule(x.station - bezug, -(x.versatz or 0.0), x.gok, x.gok - x.endteufe, r=0.25, n=8)
        werte = {f"{sd.KURZ[g]}_Ortsbrust_Median": v[0] for g, v in x.ortsbrust.items()}
        werte |= {f"{sd.KURZ[g]}_Ortsbrust_IQR": v[1] for g, v in x.ortsbrust.items()}
        out.append(Koerper(x.id, "sondierung", *netz, FARBE_SONDIERUNG.get(x.art_text, (0.3, 0.3, 0.3)), 0.0,
                           {"Sondierung": x.id, "Art": x.art_text, "Station": round(x.station, 2),
                            "Station_unsicher": x.station_unsicher,
                            "Versatz": round(x.versatz, 2) if x.versatz is not None else None,
                            "GOK": round(x.gok, 2), "Endteufe": round(x.endteufe, 2), "Werte_n": int(len(x.tiefe)),
                            "Ortsbrust_von": x.ortsbrust_von, "Ortsbrust_bis": x.ortsbrust_bis,
                            "Abdeckung_Prozent": None if x.abdeckung is None else round(100 * x.abdeckung, 1),
                            **werte, "Lage": x.quelle_station, "Hinweise": "; ".join(x.hinweise),
                            "Kontext": "Messwert, keine Schicht: geht nicht in den Boden des Modells ein"},
                           gruppe=x.id, tabellen=x.kurven()))
    # --- Fenster ---------------------------------------------------------------------------------------------------
    haupt = float(projekt.param("fenster_halbbreite"))
    if len(a.fenster):
        for _, f in a.fenster[a.fenster["halbbreite"] == haupt].iterrows():
            st = float(f["station"])
            z = float(a.achse.hoehe([st])[0])
            if not math.isfinite(z):
                continue
            netz = _quader(st - haupt - bezug, st + haupt - bezug, -ra - 0.6, ra + 0.6, z - ra - 0.6, z + ra + 0.6)
            referenz = not f["ausschluss"]
            out.append(Koerper(str(f["fenster_id"]), "fenster", *netz,
                               (0.2, 0.75, 0.35) if referenz else (0.85, 0.3, 0.25), 0.7,
                               {"Fenster": f["fenster_id"], "Bohrung": f["bohrung_id"], "Halbbreite": haupt,
                                "Ringe_gueltig": int(f["ringe_gueltig"]), "Referenz": referenz,
                                "Ausschluss": f["ausschluss"] or "", "Ortsbrust_Einheit": f["ortsbrust_einheit"],
                                **({"TPI_Median": round(float(f["tpi_median"]), 2)}
                                   if "tpi_median" in f and f["tpi_median"] == f["tpi_median"] else {})}))
    info = {"bezug_station": bezug, "breite": breite, "unterkante": unterkante, "station_von": s_lo, "station_bis": s_hi,
            "ringe": art, "farben": {k: "#" + "".join(f"{round(c * 255):02x}" for c in v) for k, v in farbe.items()}}
    return out, info


def vorschau(koerper_liste: list[Koerper], info: dict) -> dict:
    """Fuer die Seite: je Koerper Knoten und Dreiecke (gerundet), Farbe, Art, Eigenschaften."""
    return {"info": info, "koerper": [
        {"name": k.name, "art": k.art, "gruppe": k.gruppe, "farbe": "#" + "".join(f"{round(c * 255):02x}" for c in k.farbe),
         "transparenz": k.transparenz, "knoten": np.round(k.knoten, 3).ravel().tolist(),
         "dreiecke": k.dreiecke.ravel().tolist(), "eigenschaften": k.eigenschaften} for k in koerper_liste]}


def ifc_schreiben(koerper_liste: list[Koerper], info: dict, projekt: Projekt, pfad, bericht: dict | None = None) -> None:
    """IFC 4.3: IfcGeomodel mit IfcGeotechnicalStratum je Schicht, Ringe als IfcBuildingElementProxy (Tuebbingring),
    Bohrungen als IfcBorehole mit IfcGeotechnicalStratum, Sondierungen als IfcBorehole (ObjectType Sondierung <Art>)
    mit den Kurven als IfcPropertyTableValue, Fenster als IfcBuildingElementProxy (Bohrungsfenster)."""
    import ifcopenshell.api as api
    import ifcopenshell.api.aggregate  # noqa: F401
    import ifcopenshell.api.context  # noqa: F401
    import ifcopenshell.api.geometry  # noqa: F401
    import ifcopenshell.api.project  # noqa: F401
    import ifcopenshell.api.pset  # noqa: F401
    import ifcopenshell.api.root  # noqa: F401
    import ifcopenshell.api.spatial  # noqa: F401
    import ifcopenshell.api.style  # noqa: F401
    import ifcopenshell.api.unit  # noqa: F401

    f = api.project.create_file(version="IFC4X3")
    code = projekt.wert("projekt_code", "Projekt")
    proj = api.root.create_entity(f, ifc_class="IfcProject", name=f"GroundTunnel {code}")
    # Meter ausdruecklich (ohne Angabe setzt ifcopenshell Millimeter)
    api.unit.assign_unit(f, units=[api.unit.add_si_unit(f, unit_type=t) for t in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT")])
    model = api.context.add_context(f, context_type="Model")
    body = api.context.add_context(f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW",
                                   parent=model)
    site = api.root.create_entity(f, ifc_class="IfcSite", name=f"{code} – gestreckte Achse")
    api.aggregate.assign_object(f, products=[site], relating_object=proj)
    stile: dict[tuple, object] = {}

    def stil(rgb, transparenz):
        key = (tuple(round(c, 4) for c in rgb), round(transparenz, 2))
        if key not in stile:
            st = api.style.add_style(f, name=f"GroundTunnel {len(stile) + 1}")
            api.style.add_surface_style(f, style=st, ifc_class="IfcSurfaceStyleShading", attributes={
                "SurfaceColour": {"Name": None, "Red": rgb[0], "Green": rgb[1], "Blue": rgb[2]},
                "Transparency": float(transparenz)})
            stile[key] = st
        return stile[key]

    def geometrie(produkt, k: Koerper):
        pts = f.create_entity("IfcCartesianPointList3D", CoordList=[tuple(map(float, p)) for p in k.knoten])
        fs = f.create_entity("IfcTriangulatedFaceSet", Coordinates=pts, Closed=True,
                             CoordIndex=[tuple(int(i) + 1 for i in t) for t in k.dreiecke])
        rep = f.create_entity("IfcShapeRepresentation", ContextOfItems=body, RepresentationIdentifier="Body",
                              RepresentationType="Tessellation", Items=[fs])
        api.style.assign_representation_styles(f, shape_representation=rep, styles=[stil(k.farbe, k.transparenz)])
        api.geometry.assign_representation(f, product=produkt, representation=rep)
        api.geometry.edit_object_placement(f, product=produkt)

    def pset(produkt, name, werte):
        werte = {k: v for k, v in werte.items() if v is not None and v != ""}
        if werte:
            ps = api.pset.add_pset(f, product=produkt, name=name)
            api.pset.edit_pset(f, pset=ps, properties=werte)

    pset(site, "CPset_GroundTunnel_Modell", {
        "Darstellung": "gestreckte Achse: x = Station − Bezugsstation, y quer (links positiv), z = Höhe",
        "Bezugsstation": float(info["bezug_station"]), "Breite": float(info["breite"]),
        "Unterkante": float(info["unterkante"]) if info.get("unterkante") is not None else None,
        "Hoehensystem": projekt.wert("hoehensystem"), "TBM_Typ": projekt.wert("tbm_typ"),
        "Ausbruchdurchmesser": projekt.wert("ausbruchdurchmesser"), "Baugrund": projekt.wert("baugrund_art"),
        "Quelle_Achshoehe": (bericht or {}).get("achshoehe"), "Lage_der_Ringe": (bericht or {}).get("lage_der_ringe"),
        "Klasse_Boden": (bericht or {}).get("boden_klasse"), "Woerterbuch": (bericht or {}).get("woerterbuch")})
    geo = None
    bohrloecher: dict[str, object] = {}
    for k in koerper_liste:
        if k.art == "schicht":
            if geo is None:
                geo = api.root.create_entity(f, ifc_class="IfcGeomodel", name="Baugrundmodell entlang der Achse")
                api.aggregate.assign_object(f, products=[geo], relating_object=site)
            ent = api.root.create_entity(f, ifc_class="IfcGeotechnicalStratum", name=k.name)
            ent.Description = "Modelleinheit"
            api.aggregate.assign_object(f, products=[ent], relating_object=geo)
            geometrie(ent, k)
            pset(ent, "CPset_Schicht", k.eigenschaften)
        elif k.art == "sondierung":
            # IFC 4.3 kennt keine Klasse und keinen PredefinedType fuer Sondierungen: IfcBorehole mit ObjectType
            ent = api.root.create_entity(f, ifc_class="IfcBorehole", name=k.name)
            ent.ObjectType = f"Sondierung {k.eigenschaften.get('Art', '')}".strip()
            ent.Description = "Sondierung"
            api.spatial.assign_container(f, products=[ent], relating_structure=site)
            geometrie(ent, k)
            pset(ent, "CPset_Sondierung", k.eigenschaften)
            tabellen = [f.create_entity(
                "IfcPropertyTableValue", Name=name, Specification=f"{name} über der Tiefe, wie gelesen",
                DefiningValues=[f.create_entity("IfcLengthMeasure", float(t)) for t in tiefen],
                DefinedValues=[f.create_entity("IfcReal", float(w)) for w in werte],
                Expression=f"Tiefe [m] -> {name} [{einheit}]",
                CurveInterpolation="LINEAR" if name != "N10" else "NOTDEFINED") for name, tiefen, werte, einheit in k.tabellen]
            if tabellen:
                ps = api.pset.add_pset(f, product=ent, name="CPset_Sondierung_Werte")
                ps.HasProperties = list(ps.HasProperties or []) + tabellen
        elif k.art == "bohrung":
            if k.gruppe not in bohrloecher:
                bl = api.root.create_entity(f, ifc_class="IfcBorehole", name=k.gruppe)
                api.spatial.assign_container(f, products=[bl], relating_structure=site)
                api.geometry.edit_object_placement(f, product=bl)
                bohrloecher[k.gruppe] = bl
            ent = api.root.create_entity(f, ifc_class="IfcGeotechnicalStratum", name=k.name)
            ent.Description = "Bohrsaeule"
            api.aggregate.assign_object(f, products=[ent], relating_object=bohrloecher[k.gruppe])
            geometrie(ent, k)
            pset(ent, "CPset_Bohrschicht", k.eigenschaften)
        else:
            ent = api.root.create_entity(f, ifc_class="IfcBuildingElementProxy", name=k.name)
            ent.ObjectType = {"ring": "Tübbingring", "roehre": "Tunnelröhre", "fenster": "Bohrungsfenster"}[k.art]
            api.spatial.assign_container(f, products=[ent], relating_structure=site)
            geometrie(ent, k)
            pset(ent, {"ring": "CPset_Ring", "roehre": "CPset_Tunnel", "fenster": "CPset_Bohrungsfenster"}[k.art],
                 k.eigenschaften)
    f.write(str(pfad))
