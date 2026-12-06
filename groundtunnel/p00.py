"""P00: ein synthetischer Vortrieb mit allen Eingaben (docs/06 §6).

Ein Fluessigkeitsschild, 500 Ringe zu 2 m, Station 1000 bis 2000, vier Schichten. Alles ist erfunden und folgt nur
dem Schema: Laengsschnitt (Tabelle und vektorisiertes PDF), Trasse mit einer Kurve im Grundriss, vermessene Ringe,
zehn Bohrungen mit Profilen, die vom Laengsschnitt etwas abweichen (der Laengsschnitt ist eine Prognose), und
TBM-Daten, deren Drehmoment und Vorschubkraft je Penetration vom Boden an der Ortsbrust abhaengen. Damit laeuft die
ganze Kette ohne Projektdaten (GT7) – fuer Tests und fuer die Vorfuehrung.
"""
from __future__ import annotations

import io
import math
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

S0, S1 = 1000.0, 2000.0              # Station des Schneidrads am Start und am Ziel
RINGE = 500
RINGBREITE = 2.0
DURCHMESSER = 9.5
ABSTAND_RINGBAU = 10.0               # Schneidrad – Ringbau
RAND = 50.0                          # Laengsschnitt reicht 50 m ueber Start und Ziel hinaus

PROJEKT = {
    "projekt_code": "P00", "vortrieb_bezeichnung": "Synthetischer Vortrieb", "vortriebsrichtung": "steigend",
    "koordinatensystem": "EPSG:25832", "hoehensystem": "DHHN2016", "baugrund_art": "lockergestein",
    "tbm_typ": "fluessigkeitsschild", "tbm_bezeichnung": "Mixschild (synthetisch)", "ausbruchdurchmesser": DURCHMESSER,
    "schildlaenge": 11.0, "abstand_schneidrad_station": 0.0, "abstand_schneidrad_ringbau": ABSTAND_RINGBAU,
    "oeffnungsgrad": 30.0, "antriebsleistung": 3200.0, "max_drehmoment": 15.0, "max_vorschubkraft": 80000.0,
    "max_drehzahl": 3.0, "max_stuetzdruck": 5.0, "ringbreite": RINGBREITE, "ring_aussendurchmesser": 9.2,
    "ring_innendurchmesser": 8.4, "segmente_je_ring": 7, "konizitaet": 40.0, "vortrieb_station_start": S0,
    "vortrieb_station_ende": S1, "ring_erster": 1, "ring_anzahl": RINGE,
}
AUSWERTUNG = {"anlaufphase_ringe": 50}

# Schichten von oben nach unten: Name, Bodenklasse (gruppiert), TPI und FPI im Boden (kNm bzw. kN je mm/U),
# Penetration (mm/U)
SCHICHTEN = (
    ("Auffüllung", "auffuellung", 150.0, 700.0, 22.0),
    ("Geschiebemergel", "bindig", 420.0, 1500.0, 11.0),
    ("Quartärer Sand", "sand", 170.0, 850.0, 21.0),
    ("Tertiärer Ton", "bindig", 380.0, 1350.0, 12.0),
)
FARBEN = {"Auffüllung": (0.75, 0.75, 0.75), "Geschiebemergel": (0.55, 0.42, 0.25), "Quartärer Sand": (0.95, 0.75, 0.2),
          "Tertiärer Ton": (0.45, 0.45, 0.65)}


def gelaende(s):
    return 40.0 + 3.0 * np.sin(np.asarray(s, dtype=float) / 150.0)


def basen(s) -> list[np.ndarray]:
    """Unterkanten der Prognose (Laengsschnitt) fuer Auffuellung, Mergel, Sand, Ton."""
    s = np.asarray(s, dtype=float)
    return [gelaende(s) - 2.5,
            26.0 + 8.0 * np.sin((s - S0) / 170.0),
            np.minimum(17.0 + 5.0 * np.cos((s - S0) / 130.0), 26.0 + 8.0 * np.sin((s - S0) / 170.0) - 0.5),
            np.full(s.shape, 2.0)]


def achse(s):
    s = np.asarray(s, dtype=float)
    return 26.0 - 0.004 * (s - S0)


def wahre_basen(s) -> list[np.ndarray]:
    """Der 'angetroffene' Boden: die Prognose mit einer Abweichung, die mit dem Abstand zu den Bohrungen waechst."""
    s = np.asarray(s, dtype=float)
    abweichung = 1.2 * np.sin((s - S0) / 37.0) * np.minimum(1.0, _abstand_bohrung(s) / 40.0)
    b = basen(s)
    return [b[0], b[1] + abweichung, b[2] - abweichung, b[3]]


BOHRUNGEN = [  # (Kennung, Station, Versatz in m)
    ("B1", 1040.0, 8.0), ("B2", 1150.0, -12.0), ("B3", 1255.0, 4.0), ("B4", 1370.0, 40.0), ("B5", 1460.0, -6.0),
    ("B6", 1575.0, 15.0), ("B7", 1660.0, -22.0), ("B8", 1770.0, 3.0), ("B9", 1880.0, -9.0), ("B10", 1965.0, 11.0),
]


def _abstand_bohrung(s):
    st = np.array([b[1] for b in BOHRUNGEN])
    return np.min(np.abs(np.asarray(s, dtype=float)[..., None] - st), axis=-1)


# --- Grundriss: Gerade, Bogen R = 800 m, Gerade -------------------------------------------------------------------
def lage(s):
    """Rechts- und Hochwert der Achse an der Station s (ETRS89/UTM, erfunden)."""
    s = np.atleast_1d(np.asarray(s, dtype=float))
    x0, y0, r, b0, b1 = 690000.0, 5335000.0, 800.0, 1300.0, 1700.0
    x, y = np.empty_like(s), np.empty_like(s)
    for i, si in enumerate(s):
        if si <= b0:
            x[i], y[i] = x0 + (si - S0 + RAND), y0
        elif si <= b1:
            t = (si - b0) / r
            x[i] = x0 + (b0 - S0 + RAND) + r * math.sin(t)
            y[i] = y0 + r * (1 - math.cos(t))
        else:
            t = (b1 - b0) / r
            xe = x0 + (b0 - S0 + RAND) + r * math.sin(t)
            ye = y0 + r * (1 - math.cos(t))
            x[i] = xe + (si - b1) * math.cos(t)
            y[i] = ye + (si - b1) * math.sin(t)
    return x, y


def _kreisanteil(von, bis, r):
    def unten(h):
        h = max(-r, min(r, h))
        return r * r * math.acos(-h / r) + h * math.sqrt(max(r * r - h * h, 0.0))
    return max(0.0, unten(bis) - unten(von)) / (math.pi * r * r) if bis > von else 0.0


def ortsbrust_wahr(s: float) -> dict[str, float]:
    z, r = float(achse(s)), DURCHMESSER / 2
    oben = float(gelaende(s))
    anteile = {}
    for (name, *_), b in zip(SCHICHTEN, wahre_basen(s)):
        unten = float(b)
        anteile[name] = _kreisanteil(max(unten, z - r) - z, min(oben, z + r) - z, r)
        oben = unten
    return anteile


# --- Eingaben als Dateien ------------------------------------------------------------------------------------------
def _csv(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False, sep=";", decimal=",").encode("utf-8")


def laengsschnitt_csv() -> bytes:
    s = np.arange(S0 - RAND, S1 + RAND + 0.1, 10.0)
    b = basen(s)
    df = pd.DataFrame({"Station": [f"{int(x // 1000)}+{x % 1000:06.2f}".replace(".", ",") for x in s],
                       "Gelände [m NN]": gelaende(s).round(2), "Achse [m NN]": achse(s).round(2),
                       "GW [m NN]": np.full(s.shape, 35.0)})
    for (name, *_), bb in zip(SCHICHTEN, b):
        df[f"Basis {name} [m NN]"] = bb.round(2)
    return _csv(df)


def trasse_csv() -> bytes:
    s = np.arange(S0 - RAND, S1 + RAND + 0.1, 5.0)
    x, y = lage(s)
    return _csv(pd.DataFrame({"Station": s, "Rechtswert": x.round(3), "Hochwert": y.round(3),
                              "Höhe Gradiente [m]": achse(s).round(3)}))


def ringe_mitte() -> np.ndarray:
    ringe = np.arange(1, RINGE + 1)
    return S0 + (ringe - 0.5) * RINGBREITE - ABSTAND_RINGBAU


def ringbau_csv() -> bytes:
    rng = np.random.default_rng(3)
    ringe = np.arange(1, RINGE + 1)
    s = ringe_mitte()
    x, y = lage(s)
    t0 = datetime(2026, 1, 5, 7, 0)
    beginn = [t0 + timedelta(minutes=90 * (int(r) - 1)) for r in ringe]
    return _csv(pd.DataFrame({
        "Ring": ringe, "Rechtswert": (x + rng.normal(0, 0.01, len(s))).round(3),
        "Hochwert": (y + rng.normal(0, 0.01, len(s))).round(3),
        "Höhe Ringmitte [m]": (achse(s) + rng.normal(0, 0.005, len(s))).round(3),
        "Vortrieb Beginn": [b.strftime("%d.%m.%Y %H:%M") for b in beginn],
        "Vortrieb Ende": [(b + timedelta(minutes=60)).strftime("%d.%m.%Y %H:%M") for b in beginn],
        "Ringbau Beginn": [(b + timedelta(minutes=60)).strftime("%d.%m.%Y %H:%M") for b in beginn],
        "Ringbau Ende": [(b + timedelta(minutes=90)).strftime("%d.%m.%Y %H:%M") for b in beginn]}))


def bohrungen_csv() -> bytes:
    zeilen = []
    for bid, s, v in BOHRUNGEN:
        x, y = lage(s)
        # Rechts der Richtung steigender Station: Normale der Achse
        x2, y2 = lage(s + 1.0)
        dx, dy = float(x2[0] - x[0]), float(y2[0] - y[0])
        zeilen.append({"Bohrung": bid, "Rechtswert": round(float(x[0]) + v * dy, 2),
                       "Hochwert": round(float(y[0]) - v * dx, 2), "Ansatzhöhe [m NN]": round(float(gelaende(s)), 2),
                       "Endteufe [m]": 40.0, "Art": "Kernbohrung"})
    return _csv(pd.DataFrame(zeilen))


def bohrprofile_csv() -> bytes:
    zeilen = []
    for bid, s, _ in BOHRUNGEN:
        gok = float(gelaende(s))
        oben = 0.0
        for (name, klasse, *_), b in zip(SCHICHTEN, wahre_basen(s)):
            unten = min(40.0, round(gok - float(b), 2))
            if unten > oben:
                zeilen.append({"Bohrung": bid, "von [m]": oben, "bis [m]": unten, "Benennung": name,
                               "Bodenklasse": klasse, "Homogenbereich": name})
            oben = unten
    return _csv(pd.DataFrame(zeilen))


def tbm_csv(je_ring: int = 20, ringe: int = RINGE) -> bytes:
    """Datenlogger: je Ring `je_ring` Datensaetze im Vortrieb und drei im Ringbau (v = 0)."""
    rng = np.random.default_rng(7)
    t0 = datetime(2026, 1, 5, 7, 0)
    zeilen = []
    for r in range(1, ringe + 1):
        s_ring = S0 + (r - 0.5) * RINGBREITE - ABSTAND_RINGBAU
        anteile = ortsbrust_wahr(s_ring + ABSTAND_RINGBAU)
        tpi = sum(anteile[n] * t for n, _, t, _, _ in SCHICHTEN)
        fpi = sum(anteile[n] * f for n, _, _, f, _ in SCHICHTEN)
        p_soll = sum(anteile[n] * p for n, _, _, _, p in SCHICHTEN)
        n_soll = 1.6 + 0.4 * (r % 37) / 37                  # der Fahrer aendert die Drehzahl
        beginn = t0 + timedelta(minutes=90 * (r - 1))
        for i in range(je_ring):
            n = n_soll * rng.normal(1, 0.03)
            p = p_soll * rng.normal(1, 0.08)
            v = p * n
            s_cutter = s_ring + ABSTAND_RINGBAU - RINGBREITE / 2 + RINGBREITE * (i + 0.5) / je_ring
            zeilen.append({"Datum/Uhrzeit": (beginn + timedelta(minutes=3 * i)).strftime("%d.%m.%Y %H:%M:%S"),
                           "Ring Nr": r, "Station [m]": round(s_cutter, 3), "Betriebsart": "Vortrieb",
                           "Vorschubgeschwindigkeit [mm/min]": round(v, 2), "Penetration [mm/U]": round(p, 3),
                           "Drehzahl Schneidrad [U/min]": round(n, 3),
                           "Drehmoment Schneidrad [MNm]": round(tpi * p * rng.normal(1, 0.06) / 1000, 4),
                           "Vorschubkraft [kN]": round(fpi * p * rng.normal(1, 0.06), 1),
                           "Stützdruck Firste [bar]": round(1.0 + 0.1 * (35.0 - float(achse(s_cutter)) + DURCHMESSER / 2)
                                                            + rng.normal(0, 0.03), 3)})
        for i in range(3):
            zeilen.append({"Datum/Uhrzeit": (beginn + timedelta(minutes=62 + 10 * i)).strftime("%d.%m.%Y %H:%M:%S"),
                           "Ring Nr": r, "Station [m]": round(s_ring + ABSTAND_RINGBAU + RINGBREITE / 2, 3),
                           "Betriebsart": "Ringbau", "Vorschubgeschwindigkeit [mm/min]": 0.0,
                           "Penetration [mm/U]": 0.0, "Drehzahl Schneidrad [U/min]": 0.0,
                           "Drehmoment Schneidrad [MNm]": 0.0, "Vorschubkraft [kN]": round(rng.normal(9000, 300), 1),
                           "Stützdruck Firste [bar]": 2.0})
    return _csv(pd.DataFrame(zeilen))


def laengsschnitt_pdf() -> bytes:
    """Der Laengsschnitt als vektorisiertes PDF (A3 quer): Raster, Beschriftungen, Linien, Bohrsaeulen, Schriftfeld."""
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page(width=1191, height=842)
    sa, sb = S0 - RAND, S1 + RAND
    x0, x1, y_null, m_hoehe = 90.0, 1150.0, 720.0, 11.0      # y bei 0 m NN, Punkte je Meter Hoehe

    def x(s):
        return x0 + (np.asarray(s, dtype=float) - sa) / (sb - sa) * (x1 - x0)

    def y(z):
        return y_null - np.asarray(z, dtype=float) * m_hoehe

    page.draw_rect(pymupdf.Rect(20, 20, 1171, 822), color=(0, 0, 0), width=1.0)       # Rahmen
    for z in range(0, 51, 10):                                                            # Raster und Hoehen
        page.draw_line((x0, float(y(z))), (x1, float(y(z))), color=(0.8, 0.8, 0.8), width=0.3)
        text = f"{z:.2f}"
        page.insert_text((70 - pymupdf.get_text_length(text, fontsize=8), float(y(z)) + 2.8), text, fontsize=8)
    for s in range(int(sa // 100 * 100 + 100), int(sb) + 1, 100):                       # Stationen
        text = f"{s // 1000}+{s % 1000:03d}"
        page.insert_text((float(x(s)) - pymupdf.get_text_length(text, fontsize=8) / 2, 760), text, fontsize=8)
        page.draw_line((float(x(s)), 735), (float(x(s)), 745), color=(0, 0, 0), width=0.5)
    s = np.linspace(sa, sb, 221)

    def linie(z, farbe, breite, strich=None):
        pts = [pymupdf.Point(float(a), float(b)) for a, b in zip(x(s), y(z))]
        page.draw_polyline(pts, color=farbe, width=breite, dashes=strich)

    linie(gelaende(s), (0, 0, 0), 1.2)
    farben = [(0.4, 0.4, 0.4), (0.55, 0.35, 0.1), (0.85, 0.55, 0.0)]
    for b, farbe in zip(basen(s)[:3], farben):
        linie(b, farbe, 0.8)
    linie(np.full(s.shape, 35.0), (0.0, 0.3, 0.9), 0.8, "[6 3] 0")                     # Grundwasser
    sl = s[(s >= S0 - ABSTAND_RINGBAU) & (s <= S1)]
    for z in (achse(sl) + DURCHMESSER / 2, achse(sl) - DURCHMESSER / 2):                  # Firste, Sohle
        pts = [pymupdf.Point(float(a), float(b)) for a, b in zip(x(sl), y(z))]
        page.draw_polyline(pts, color=(0.8, 0, 0), width=1.5)
    pts = [pymupdf.Point(float(a), float(b)) for a, b in zip(x(sl), y(achse(sl)))]
    page.draw_polyline(pts, color=(0.8, 0, 0), width=0.5, dashes="[10 3 2 3] 0")          # Achse
    for bid, st, _ in BOHRUNGEN:                                                          # Bohrsaeulen
        xb = float(x(st))
        page.draw_line((xb, float(y(gelaende(st)))), (xb, float(y(float(gelaende(st)) - 40))), color=(0, 0, 0), width=2)
        page.insert_text((xb - 6, float(y(gelaende(st))) - 6), bid, fontsize=7)
    for name, z_mitte in (("Auffüllung", None), ("Geschiebemergel", None), ("Quartärer Sand", None),
                          ("Tertiärer Ton", None)):
        for st in (1120.0, 1520.0, 1910.0):
            b = [float(v) for v in basen(st)]
            oben = [float(gelaende(st))] + b[:3]
            i = [n for n, *_ in SCHICHTEN].index(name)
            zm = (oben[i] + (b[i] if i < 3 else b[2] - 8)) / 2
            page.insert_text((float(x(st)), float(y(zm)) + 3), name, fontsize=7 if i == 0 else 9)
    page.insert_text((float(x(1200)), float(y(35)) - 4), "GW", fontsize=8, color=(0, 0.3, 0.9))
    page.insert_text((900, 800), "Längsschnitt P00 (synthetisch) – M 1:1000 / 1:100", fontsize=10)
    puffer = io.BytesIO()
    doc.save(puffer)
    doc.close()
    return puffer.getvalue()


# Farben der Flaechen wie in vielen Laengsschnitten (keine Farbe ist Weiss oder Schwarz)
FLAECHEN_FARBEN = {"Auffüllung": (0.8, 0.8, 0.6), "Geschiebemergel": (0.6, 0.8, 0.4), "Quartärer Sand": (1.0, 0.75, 0.0),
                   "Tertiärer Ton": (0.5, 1.0, 0.85)}
TUEBBING_GRAU = (0.73, 0.73, 0.73)


def laengsschnitt_flaechen_pdf(mehrdeutig: bool = False, ebenen: bool = False) -> bytes:
    """Der Laengsschnitt mit den Schichten als farbigen Flaechen (docs/06 §2.3), so wie viele Gutachten zeichnen:
    jede Schicht in 20-m-Streifen zerstueckelt, Legende rechts als Spalte von Kaestchen, Tunnel als graue
    Tuebbingflaeche (Ring aussen/innen, ohne Legende) mit schwarzen Linien, Achse in einzelnen Strichen, Raster bis
    zum Gelaende, weisse Maske hinter einer Beschriftung, ein farbiges Kaestchen im Schriftfeld, Bohrungen beschriftet.
    `mehrdeutig`: die Legende nennt eine zweite Einheit in der Farbe des Sands (die Schraffur unterschiede sie).
    `ebenen`: wie ein aus dem CAD exportiertes PDF – jede Schicht und jedes Legendenkaestchen auf einer Ebene
    (`0-boden-0n-<Name>`, in der Legende `PDF_0-boden-0n-<Name>`), der Ton in der Farbe des Sands, die Kaestchen in
    leicht anderen Toenen als der Plan, und eine Flaeche nur mit Ebene (Kalkstein unter dem Ton, ohne Legende)."""
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page(width=1191, height=842)
    sa, sb = S0 - RAND, S1 + RAND
    x0, x1, y_null, m_hoehe = 90.0, 1000.0, 720.0, 11.0

    def x(s):
        return x0 + (np.asarray(s, dtype=float) - sa) / (sb - sa) * (x1 - x0)

    def y(z):
        return y_null - np.asarray(z, dtype=float) * m_hoehe

    def flaeche(ss, oben, unten, farbe, oc=0):
        pts = [pymupdf.Point(float(a), float(b)) for a, b in zip(x(ss), y(oben))]
        pts += [pymupdf.Point(float(a), float(b)) for a, b in zip(x(ss[::-1]), y(unten[::-1]))]
        page.draw_polyline(pts + [pts[0]], color=None, fill=farbe, closePath=True, oc=oc)

    namen = [n for n, *_ in SCHICHTEN]
    farbe_von = dict(FLAECHEN_FARBEN)
    ebene = {n: 0 for n in namen}
    ebene_legende = {n: 0 for n in namen}
    if ebenen:
        farbe_von["Tertiärer Ton"] = FLAECHEN_FARBEN["Quartärer Sand"]
        for i, n in enumerate(namen, 1):
            ebene[n] = doc.add_ocg(f"0-boden-0{i}-{n}")
            ebene_legende[n] = doc.add_ocg(f"PDF_0-boden-0{i}-{n}")

    page.draw_rect(pymupdf.Rect(20, 20, 1171, 822), color=(0, 0, 0), width=1.0)
    for z in range(0, 51, 10):
        text = f"{z:.2f}"
        page.insert_text((70 - pymupdf.get_text_length(text, fontsize=8), float(y(z)) + 2.8), text, fontsize=8)
    for st in range(int(sa // 100 * 100 + 100), int(sb) + 1, 100):
        text = f"{st // 1000}+{st % 1000:03d}"
        page.insert_text((float(x(st)) - pymupdf.get_text_length(text, fontsize=8) / 2, 760), text, fontsize=8)
    # Schichten als Flaechen, in Streifen
    for k in np.arange(sa, sb, 20.0):
        ss = np.linspace(k, min(k + 20.0, sb), 6)
        b = basen(ss)
        oben = gelaende(ss)
        for i, name in enumerate(namen):
            unten = b[i]
            flaeche(ss, oben, np.minimum(unten, oben), farbe_von[name], ebene[name])
            oben = np.minimum(unten, oben)
    if ebenen:                                      # nur Ebene, keine Legende: unter dem Ton, Station 1200–1300
        ss = np.linspace(1200.0, 1300.0, 6)
        flaeche(ss, np.full(6, 2.0), np.full(6, -0.5), (0.85, 0.55, 0.85), doc.add_ocg("0-boden-09-Kalkstein"))
    # Raster: waagrechte Linien alle 5 m, nur unter dem Gelaende (sie enden verschieden weit)
    sr = np.linspace(sa, sb, 400)
    for z in range(5, 46, 5):
        unter = gelaende(sr) > z
        if unter.any():
            i0, i1 = int(np.argmax(unter)), len(sr) - 1 - int(np.argmax(unter[::-1]))
            page.draw_line((float(x(sr[i0])), float(y(z))), (float(x(sr[i1])), float(y(z))), color=(0.6, 0.6, 0.6), width=0.3)
    # Tunnel: graue Tuebbingflaeche zwischen Ring aussen und innen, schwarze Linien aussen, Achse in Strichen
    sl = np.linspace(S0 - ABSTAND_RINGBAU, S1, 120)
    ra, ri = PROJEKT["ring_aussendurchmesser"] / 2, PROJEKT["ring_innendurchmesser"] / 2
    for vz in (1, -1):
        flaeche(sl, achse(sl) + vz * ra, achse(sl) + vz * ri, TUEBBING_GRAU)
        pts = [pymupdf.Point(float(a), float(b)) for a, b in zip(x(sl), y(achse(sl) + vz * ra))]
        page.draw_polyline(pts, color=(0, 0, 0), width=1.4)
    for k in np.arange(S0 - ABSTAND_RINGBAU, S1, 20.0):
        a_, b_ = k, min(k + 14.0, S1)
        page.draw_line((float(x(a_)), float(y(achse(a_)))), (float(x(b_)), float(y(achse(b_)))), color=(1.0, 0.25, 0.0),
                       width=0.96)
    # Bohrungen: Saeule und Kennung ueber dem Gelaende
    for bid, st, _ in BOHRUNGEN:
        xb = float(x(st))
        page.draw_line((xb, float(y(gelaende(st)))), (xb, float(y(float(gelaende(st)) - 40))), color=(0, 0, 0), width=1.5)
        page.insert_text((xb - pymupdf.get_text_length(bid, fontsize=7) / 2, float(y(gelaende(st))) - 6), bid, fontsize=7)
    # weisse Maske hinter einer Beschriftung im Plot
    page.draw_rect(pymupdf.Rect(float(x(1300)) - 2, float(y(20)) - 9, float(x(1300)) + 60, float(y(20)) + 3),
                   color=None, fill=(1, 1, 1))
    page.insert_text((float(x(1300)), float(y(20))), "Hinweis", fontsize=8)
    # Legende: Kaestchen in einer Spalte, Text rechts daneben
    def getoent(farbe):                             # Legende in leicht anderem Ton als der Plan (wie oft im CAD-Export)
        return tuple(max(0.0, c - 0.03) for c in farbe) if ebenen else farbe

    eintraege = [(n, getoent(farbe_von[n]), ebene_legende[n]) for n in namen]
    if mehrdeutig:
        eintraege.insert(3, ("Sand, kiesig", getoent(farbe_von["Quartärer Sand"]),
                             doc.add_ocg("PDF_0-boden-05-Sand kiesig") if ebenen else 0))
    page.insert_text((1030, 140), "Legende", fontsize=9)
    for j, (name, farbe, oc) in enumerate(eintraege):
        yk = 160 + 22 * j
        page.draw_rect(pymupdf.Rect(1030, yk, 1060, yk + 10), color=(0, 0, 0), fill=farbe, width=0.3, oc=oc)
        page.insert_text((1066, yk + 8), name, fontsize=8)
        if ebenen:                                  # zweite Zeile des Eintrags (wie der Homogenbereich in vielen Legenden)
            page.insert_text((1066, yk + 17), f"Homogenbereich H{j + 1}", fontsize=7)
    if ebenen:                                      # erklaertes Kuerzel und eine Beschriftung in der Flaeche
        page.insert_text((1030, 160 + 22 * len(eintraege) + 14), "Quartär, pleistozän (qp)", fontsize=8)
        page.insert_text((float(x(1450)), float(y(20.0))), "qp", fontsize=8)
    # Schriftfeld mit einem farbigen Kaestchen (keine Legende)
    page.draw_rect(pymupdf.Rect(1030, 770, 1070, 790), color=None, fill=(0.88, 1.0, 1.0))
    page.insert_text((1076, 783), "Freigabe", fontsize=8)
    page.insert_text((700, 800), "Längsschnitt P00 mit Farbflächen (synthetisch) – M 1:1000 / 1:100", fontsize=10)
    puffer = io.BytesIO()
    doc.save(puffer)
    doc.close()
    return puffer.getvalue()


def dateien() -> dict[str, tuple[str, bytes]]:
    """Alle Eingaben von P00: Thema → (Dateiname, Inhalt)."""
    return {"laengsschnitt": ("P00_laengsschnitt.csv", laengsschnitt_csv()),
            "trasse": ("P00_trasse.csv", trasse_csv()),
            "bohrungen": ("P00_bohrungen.csv", bohrungen_csv()),
            "bohrprofile": ("P00_bohrprofile.csv", bohrprofile_csv()),
            "ringbau": ("P00_ringe.csv", ringbau_csv()),
            "tbm_sensoren": ("P00_tbm.csv", tbm_csv())}
