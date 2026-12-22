"""Beispielvortrieb: das Hauptbeispiel der Ground Family (docs/08).

Ein Vortrieb, den alle drei Apps zeigen: GroundModel baut aus den Bohrungen das Baugrundmodell, GroundTunnel verbindet
es mit den Daten der Maschine, GroundML lernt daraus. Alles ist erfunden (GT7): Lage, Stationen, Boden, Bohrungen und
Maschinenwerte stammen aus keinem Projekt. Nachgebildet ist nur die Art der Daten, wie ein echter Vortrieb sie liefert:
ein Mixschild im norddeutschen Lockergestein, Bohrungen in unregelmaessigem Abstand (zwei weit neben der Achse), ein
Laengsschnitt als Prognose, der vom angetroffenen Boden abweicht, eine Sandlinse, die er nicht zeichnet, ein
Datenlogger (Kennwerte der Schneidradseite und Stuetzdruck), Vermessung der Ringe mit Verpressmenge, Schichtberichte als
Excel-Datei mit Werkzeugwechsel, Wartung und Stillstaenden, ein Bediener, der den Stuetzdruck nach dem Laengsschnitt
einstellt und einmal anhebt, und ein Alarmprotokoll, dessen Meldungen alle eine Klasse haben.

Vollstaendig (GT45): jede Auswertung von GroundML ist mit diesen Daten moeglich (Datenlage ueberall ✓, ±5 m): drei
Bodenklassen mit je mindestens drei gueltigen Bohrungsfenstern an eigenen Bohrungen, kein Fenster mit gemischter
Ortsbrust, jeder Ring mit Maschinendaten und in einem Schichtbericht, mindestens zehn Ringe mit Stillstand
(Z5-Permutationstest). Ausschluesse bleiben zum Zeigen (Anlaufphase, Versatz, Schichtgrenze im Fenster).

Die Kette (werkzeuge/beispiel_kette.py): diese Wahrheit → `groundmodel_json()` (Beispiel in GroundModel) →
GroundModel schreibt das Paket fuer GroundTunnel (abgelegt in `beispiel/groundmodel/`) → `anlegen()` hier →
`paket_ml` → Paket fuer GroundML (dort abgelegt). Jede App zeigt so dieselben Bohrungen und denselben Vortrieb.
"""
from __future__ import annotations

import io
import json
import math
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from . import WURZEL
from . import paket as pk

KENNUNG = "beispielvortrieb"                 # Projekt in allen drei Apps; ?beispiel=<KENNUNG> oeffnet es
NAME = "Beispielvortrieb"
ORDNER = WURZEL / "beispiel"                 # abgelegte Ergebnisse der Kette (Paket aus GroundModel)
GROUNDMODEL_PAKET = ORDNER / "groundmodel"

S0 = 2150.0                                  # Station des Schneidrads am Start
RINGE = 900
RINGBREITE = 1.5
S1 = S0 + RINGE * RINGBREITE                 # 3500
DURCHMESSER = 7.6
ABSTAND_RINGBAU = 8.0
RAND = 60.0
EPSG = 25832
T0 = datetime(2026, 3, 2, 6, 0)              # Beginn des Vortriebs (erfunden)
MINUTEN_JE_RING = 75

PROJEKT = {
    "projekt_code": NAME, "vortrieb_bezeichnung": "Beispielvortrieb der Ground Family (synthetisch)",
    "vortriebsrichtung": "steigend", "koordinatensystem": f"EPSG:{EPSG}", "hoehensystem": "DHHN2016",
    "baugrund_art": "lockergestein", "tbm_typ": "fluessigkeitsschild", "tbm_bezeichnung": "Mixschild (synthetisch)",
    "ausbruchdurchmesser": DURCHMESSER, "schildlaenge": 9.5, "abstand_schneidrad_station": 0.0,
    "abstand_schneidrad_ringbau": ABSTAND_RINGBAU, "oeffnungsgrad": 35.0, "antriebsleistung": 2000.0,
    "max_drehmoment": 9.0, "max_vorschubkraft": 55000.0, "max_drehzahl": 3.5, "max_stuetzdruck": 4.5,
    "ringbreite": RINGBREITE, "ring_aussendurchmesser": 7.3, "ring_innendurchmesser": 6.6, "segmente_je_ring": 7,
    "konizitaet": 35.0, "vortrieb_station_start": S0, "vortrieb_station_ende": S1, "ring_erster": 1,
    "ring_anzahl": RINGE,
}
AUSWERTUNG = {"anlaufphase_ringe": 60}

# Einheiten von oben nach unten: Bodenart in GroundModel, Benennung im Schichtenverzeichnis, Bodenklasse (gruppiert),
# TPI und FPI im Boden (kNm bzw. kN je mm/U), Penetration (mm/U)
EINHEITEN = (
    ("Auffuellung", "Auffüllung: Sand, schluffig, mit Ziegelresten, locker", "auffuellung", 140.0, 650.0, 24.0),
    ("Geschiebemergel", "Geschiebemergel: Schluff, sandig, schwach kiesig, steif bis halbfest", "bindig",
     420.0, 1500.0, 10.0),
    ("Sand", "Schmelzwassersand: Fein- bis Mittelsand, schwach schluffig, mitteldicht", "sand", 160.0, 800.0, 22.0),
    ("Baenderton", "Beckenton (Bänderton): Ton und Schluff in Wechsellagerung, steif", "bindig",
     270.0, 1050.0, 16.0),
)
NAMEN = [e[0] for e in EINHEITEN]

# Bohrungen: (Kennung, Station, Versatz rechts der Achse in m); BK 5 und BK 12 weit neben der Achse
BOHRUNGEN = [
    ("BK 1", 2185.0, 6.0), ("BK 2", 2270.0, -9.0), ("BK 3", 2430.0, 4.0), ("BK 4", 2455.0, 12.0),
    ("BK 5", 2540.0, 38.0), ("BK 6", 2630.0, -5.0), ("BK 7", 2700.0, 8.0), ("BK 8", 2810.0, -14.0),
    ("BK 9", 2895.0, 3.0), ("BK 10", 2985.0, -7.0), ("BK 11", 3070.0, 10.0), ("BK 12", 3150.0, -45.0),
    ("BK 13", 3230.0, 5.0), ("BK 14", 3310.0, -11.0), ("BK 15", 3395.0, 7.0), ("BK 16", 3470.0, -4.0),
    ("BK 17", 2735.0, 6.0),                  # nachtraeglich im Beckenton abgeteuft: drei Bohrungen je Bodenklasse
]
UNGEPRUEFT = ("BK 7",)                       # in GroundModel nicht geprueft (ML9: bleibt drin und ist markiert)
ENDTEUFE = 32.0
LINSE = (3330.0, 3372.0)                     # Sandlinse im Geschiebemergel zwischen BK 14 und BK 15, nicht gezeichnet

# Ereignisse im Vortrieb (Ring): Verschleiss vor dem Werkzeugwechsel, Wartung, Druckstufe des Bedieners, Stillstand
VERSCHLEISS = (330, 336)
WERKZEUGWECHSEL = 337
WARTUNG = 452
DRUCKSTUFE = (580, 586)
DRUCKSTUFE_BAR = 1.2
DRUCK_BEZUG, DRUCK_ANTWORT = 2.4, 0.25      # Drehmoment +25 % je bar ueber 2,4 bar an der Firste (Vorschubkraft das 1,5-fache)
STILLSTAND = 660
# Kurze Stillstaende (Ring, Minuten, Grund) aus den Schichtberichten: einige nahe den Wechseln des Bodens an der
# Ortsbrust, andere mitten in einer Einheit; mit den drei oben genug Ringe fuer den Test in GroundML (Z5, >= 10)
KURZE_STILLSTAENDE = (
    (100, 40, "Wartezeit Tübbinge"), (151, 55, "Störung Separieranlage"), (156, 35, "Störung Förderpumpe"),
    (250, 30, "Wartezeit Tübbinge"), (366, 60, "Störung Separieranlage"), (372, 45, "Werkzeugkontrolle"),
    (420, 35, "Wartezeit Tübbinge"), (526, 50, "Störung Separieranlage"), (531, 40, "Störung Förderpumpe"),
    (600, 30, "Wartezeit Tübbinge"), (754, 65, "Störung Separieranlage"), (758, 45, "Werkzeugkontrolle"),
    (850, 35, "Wartezeit Tübbinge"),
)
STILLSTAENDE = ((WERKZEUGWECHSEL, "Werkzeugwechsel", 9, None, 180), (WARTUNG, "Wartung", None, None, 240),
                (STILLSTAND, "Stillstand", None, "Störung Förderpumpe", 480)) + tuple(
    (ring, "Stillstand", None, grund, minuten) for ring, minuten, grund in KURZE_STILLSTAENDE)
DREHZAHL_STUFEN = (90, 240, 300, 440, 610, 690, 840)   # Ringe, ab denen der Fahrer die Drehzahl wechselt
DREHZAHLEN = (1.9, 2.15, 2.4)


# --- Wahrheit ------------------------------------------------------------------------------------------------------
def _d(s):
    return np.asarray(s, dtype=float) - S0


def gelaende(s):
    d = _d(s)
    return 22.0 + 2.5 * np.sin(d / 210.0) + 1.2 * np.sin(d / 67.0)


def achse(s):
    """Gradiente: faellt zuerst, steigt zum Zielschacht wieder (Wanne)."""
    d = _d(s)
    return 3.0 - 0.012 * np.minimum(d, 700.0) + 0.009 * np.maximum(d - 700.0, 0.0)


def grundwasser(s):
    return gelaende(s) - 2.2


def basen(s) -> list[np.ndarray]:
    """Unterkanten der Prognose (Laengsschnitt) fuer Auffuellung, Geschiebemergel, Sand, Baenderton: an der Ortsbrust
    erst Geschiebemergel, dann Schmelzwassersand, in der Wanne Beckenton, wieder Sand, am Ende Geschiebemergel."""
    d = _d(s)
    welle = 0.8 * np.sin(d / 50.0)
    mergel = np.interp(d, [0, 200, 280, 1060, 1160, 1350], [-3.0, -2.0, 9.0, 9.0, -6.0, -8.0]) + welle
    sand = np.interp(d, [0, 500, 580, 760, 840, 1350], [-13.0, -12.0, 0.5, 0.5, -12.0, -13.0]) + 0.5 * welle
    return [gelaende(s) - 2.0, mergel, np.minimum(sand, mergel - 1.0), np.full(np.shape(d), -60.0)]


def _abstand_bohrung(s):
    st = np.array([b[1] for b in BOHRUNGEN])
    return np.min(np.abs(np.asarray(s, dtype=float)[..., None] - st), axis=-1)


def wahre_basen(s) -> list[np.ndarray]:
    """Der angetroffene Boden: die Prognose mit einer Abweichung, die mit dem Abstand zu den Bohrungen waechst (an
    einer Bohrung stimmt der Laengsschnitt, dazwischen ist er Interpolation)."""
    s = np.asarray(s, dtype=float)
    ab = 3.2 * np.sin(_d(s) / 53.0 + 0.4) * np.minimum(1.0, _abstand_bohrung(s) / 40.0)
    b = basen(s)
    return [b[0], b[1] + ab, np.minimum(b[2] - 0.7 * ab, b[1] + ab - 1.0), b[3]]


def _kreisanteil(von, bis, r):
    def unten(h):
        h = max(-r, min(r, h))
        return r * r * math.acos(-h / r) + h * math.sqrt(max(r * r - h * h, 0.0))
    return max(0.0, unten(bis) - unten(von)) / (math.pi * r * r) if bis > von else 0.0


def ortsbrust_wahr(s: float) -> dict[str, float]:
    """Anteil jeder Einheit an der Ortsbrust; in der Linse ist der Mergel an der Ortsbrust Sand."""
    z, r = float(achse(s)), DURCHMESSER / 2
    oben = float(gelaende(s))
    anteile = {}
    for name, b in zip(NAMEN, wahre_basen(s)):
        unten = float(b)
        anteile[name] = _kreisanteil(max(unten, z - r) - z, min(oben, z + r) - z, r)
        oben = unten
    if LINSE[0] <= s <= LINSE[1]:
        anteile["Sand"] += anteile["Geschiebemergel"]
        anteile["Geschiebemergel"] = 0.0
    return anteile


def profil(s: float) -> list[tuple[float, float, str]]:
    """Schichten einer Bohrung an der Station s: (von, bis, Bodenart) in m unter GOK, bis zur Endteufe."""
    gok = float(gelaende(s))
    out, oben = [], 0.0
    for name, b in zip(NAMEN, wahre_basen(s)):
        unten = min(ENDTEUFE, round(gok - float(b), 2))
        if unten > oben + 0.05:
            out.append((round(oben, 2), unten, name))
            oben = unten
    return out


# --- Grundriss: Gerade, Bogen R = 650 m, Gerade --------------------------------------------------------------------
def lage(s):
    """Rechts- und Hochwert der Achse (ETRS89/UTM 32, erfunden, in offenem Gelaende)."""
    s = np.atleast_1d(np.asarray(s, dtype=float))
    x0, y0, r, b0, b1 = 548200.0, 5871400.0, 650.0, 2600.0, 3000.0
    richtung = math.radians(20.0)                        # gegen Ost, im Gegenuhrzeigersinn
    x, y = np.empty_like(s), np.empty_like(s)
    for i, si in enumerate(s):
        if si <= b0:
            a, t = si - (S0 - RAND), 0.0
            x[i], y[i] = x0 + a * math.cos(richtung), y0 + a * math.sin(richtung)
            continue
        a0 = b0 - (S0 - RAND)
        xa, ya = x0 + a0 * math.cos(richtung), y0 + a0 * math.sin(richtung)
        t = (min(si, b1) - b0) / r                       # Bogen nach links
        xb = xa + r * (math.sin(richtung + t) - math.sin(richtung))
        yb = ya - r * (math.cos(richtung + t) - math.cos(richtung))
        if si <= b1:
            x[i], y[i] = xb, yb
        else:
            x[i] = xb + (si - b1) * math.cos(richtung + t)
            y[i] = yb + (si - b1) * math.sin(richtung + t)
    return x, y


def _rechts(s: float) -> tuple[float, float]:
    x, y = lage([s, s + 1.0])
    dx, dy = float(x[1] - x[0]), float(y[1] - y[0])
    n = math.hypot(dx, dy)
    return dy / n, -dx / n


def bohrung_lage(s: float, v: float) -> tuple[float, float]:
    x, y = lage([s])
    r = _rechts(s)
    return round(float(x[0]) + v * r[0], 2), round(float(y[0]) + v * r[1], 2)


# --- Beispiel in GroundModel ---------------------------------------------------------------------------------------
def groundmodel_json() -> bytes:
    """Die Bohrungen als Beispiel fuer GroundModel (kanonisches JSON wie aus der Extraktion, data/beispiele dort):
    Koordinaten in ETRS89/UTM 32, GOK in m NHN, Schichten mit Benennung und Bodenart; document.geprueft nennt die
    Bohrungen, die GroundModel beim Anlegen als geprueft markiert (alle ausser UNGEPRUEFT)."""
    benennung = {e[0]: e[1] for e in EINHEITEN}
    bohrungen = []
    for bid, s, v in BOHRUNGEN:
        x, y = bohrung_lage(s, v)
        schichten = []
        for von, bis, name in profil(s):
            text = benennung[name]
            if name == "Geschiebemergel" and LINSE[0] - 30 <= s <= LINSE[1] + 30:
                text += ", mit Sandlagen"
            schichten.append({"top_depth": von, "bottom_depth": bis, "description_raw": text, "soil_class": name,
                              "hatch_class": None, "confidence": 1.0, "label_confirmed": True, "issues": [],
                              "provenance": [{"page": 0, "method": "synthetisch", "bbox": None}]})
        bohrungen.append({"code": bid, "kind": "Bohrung", "gok_nhn": round(float(gelaende(s)), 2),
                          "end_depth": ENDTEUFE, "x": x, "y": y, "crs_epsg": EPSG, "coord_source": "synthetisch",
                          "layers": schichten, "groundwater": [], "groundwater_status": None,
                          "checks": {"label_support": 1.0, "scale": None, "mode": "synthetisch",
                                     "schichtenverzeichnis": None, "duplicates": []},
                          "issues": [], "provenance": [{"page": 0, "method": "synthetisch", "bbox": None}]})
    doc = {"document": {"file": f"{NAME}.pdf", "sha256": "0" * 64, "parser_version": "synthetisch", "pages": 1,
                        "titel": NAME, "geprueft": [b for b, *_ in BOHRUNGEN if b not in UNGEPRUEFT]},
           "boreholes": bohrungen, "soundings": [], "sondierungen": []}
    return (json.dumps(doc, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


# --- Eingaben von GroundTunnel -------------------------------------------------------------------------------------
def _csv(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False, sep=";", decimal=",").encode("utf-8")


def _station_text(x: float) -> str:
    return f"{int(x // 1000)}+{x % 1000:06.2f}".replace(".", ",")


def laengsschnitt_csv() -> bytes:
    """Prognose des Gutachtens: Basis jeder Einheit alle 10 m (ohne die Linse)."""
    s = np.arange(S0 - RAND, S1 + RAND + 0.1, 10.0)
    df = pd.DataFrame({"Station": [_station_text(x) for x in s], "Gelände [m NN]": gelaende(s).round(2),
                       "Achse [m NN]": achse(s).round(2), "GW [m NN]": grundwasser(s).round(2)})
    for name, b in zip(NAMEN, basen(s)):
        df[f"Basis {name} [m NN]"] = b.round(2)
    return _csv(df)


def trasse_csv() -> bytes:
    s = np.arange(S0 - RAND, S1 + RAND + 0.1, 5.0)
    x, y = lage(s)
    return _csv(pd.DataFrame({"Station": s, "Rechtswert": x.round(3), "Hochwert": y.round(3),
                              "Höhe Gradiente [m]": achse(s).round(3)}))


def _ring_beginn(r: int) -> datetime:
    """Beginn des Vortriebs fuer Ring r: 75 Minuten je Ring, Wartung und Stillstand verschieben alles danach."""
    extra = sum(minuten for ring, _, _, _, minuten in STILLSTAENDE if r > ring)
    return T0 + timedelta(minutes=MINUTEN_JE_RING * (r - 1) + extra)


def ringe_mitte() -> np.ndarray:
    return S0 + (np.arange(1, RINGE + 1) - 0.5) * RINGBREITE - ABSTAND_RINGBAU


def ringbau_csv() -> bytes:
    rng = np.random.default_rng(13)
    ringe = np.arange(1, RINGE + 1)
    s = ringe_mitte()
    x, y = lage(s)
    beginn = [_ring_beginn(int(r)) for r in ringe]
    return _csv(pd.DataFrame({
        "Ring": ringe, "Rechtswert": (x + rng.normal(0, 0.012, len(s))).round(3),
        "Hochwert": (y + rng.normal(0, 0.012, len(s))).round(3),
        "Höhe Ringmitte [m]": (achse(s) + rng.normal(0, 0.006, len(s))).round(3),
        "Vortrieb Beginn": [b.strftime("%d.%m.%Y %H:%M") for b in beginn],
        "Vortrieb Ende": [(b + timedelta(minutes=50)).strftime("%d.%m.%Y %H:%M") for b in beginn],
        "Ringbau Beginn": [(b + timedelta(minutes=50)).strftime("%d.%m.%Y %H:%M") for b in beginn],
        "Ringbau Ende": [(b + timedelta(minutes=MINUTEN_JE_RING)).strftime("%d.%m.%Y %H:%M") for b in beginn],
        "Verpressmenge [m3]": (2.6 + rng.normal(0, 0.15, len(s))).round(2)}))


def _klasse_prognose(s: float) -> str:
    """Einheit des Laengsschnitts in Hoehe der Achse (der Bediener stellt den Druck danach ein)."""
    z = float(achse(s))
    for name, b in zip(NAMEN, basen(s)):
        if z > float(b):
            return name
    return NAMEN[-1]


def tbm_csv(je_ring: int = 20) -> bytes:
    """Datenlogger: je Ring `je_ring` Datensaetze im Vortrieb und zwei im Ringbau (v = 0). Drehmoment und
    Vorschubkraft je Penetration folgen dem Boden an der Ortsbrust und reagieren auf den Stuetzdruck; Verschleiss vor
    dem Werkzeugwechsel, eine Druckstufe des Bedieners, Wiederanlauf nach dem Stillstand."""
    rng = np.random.default_rng(17)
    para = {e[0]: e for e in EINHEITEN}
    zeilen = []
    druck_rauschen = 0.0
    for r in range(1, RINGE + 1):
        s_ring = S0 + (r - 0.5) * RINGBREITE - ABSTAND_RINGBAU
        s_brust = s_ring + ABSTAND_RINGBAU
        a = ortsbrust_wahr(s_brust)
        tpi = sum(a[n] * para[n][3] for n in NAMEN)
        fpi = sum(a[n] * para[n][4] for n in NAMEN)
        p_soll = sum(a[n] * para[n][5] for n in NAMEN)
        # Stuetzdruck: Wasser und Erde ueber der Firste, der Bediener legt im Sand der Prognose etwas zu
        firste = float(achse(s_brust)) + DURCHMESSER / 2
        p_ueblich = 0.1 * (float(grundwasser(s_brust)) - firste) + 0.4 + (0.2 if _klasse_prognose(s_brust) == "Sand" else 0)
        druck_rauschen = 0.8 * druck_rauschen + rng.normal(0, 0.05)
        mehr = DRUCKSTUFE_BAR if DRUCKSTUFE[0] <= r <= DRUCKSTUFE[1] else 0.0
        p_firste = p_ueblich + mehr + druck_rauschen
        verschleiss = 1.3 if VERSCHLEISS[0] <= r <= VERSCHLEISS[1] else 1.0
        n_soll = DREHZAHLEN[sum(r >= x for x in DREHZAHL_STUFEN) % 3]      # der Fahrer aendert die Drehzahl in Stufen
        beginn = _ring_beginn(r)
        for i in range(je_ring):
            anlauf = 1.35 if (r == STILLSTAND + 1 and i < 4) else 1.0
            n = n_soll * rng.normal(1, 0.025)
            p = p_soll * rng.normal(1, 0.07) / (verschleiss ** 0.5)
            v = p * n
            s_cutter = s_brust - RINGBREITE / 2 + RINGBREITE * (i + 0.5) / je_ring
            druck = 1 + DRUCK_ANTWORT * (p_firste - DRUCK_BEZUG)      # mehr Stuetzdruck, mehr Moment und Kraft
            m = tpi * p * verschleiss * anlauf * druck * rng.normal(1, 0.05) / 1000
            f = fpi * p * verschleiss * (1 + 1.5 * DRUCK_ANTWORT * (p_firste - DRUCK_BEZUG)) * rng.normal(1, 0.05)
            zeilen.append({
                "Datum/Uhrzeit": (beginn + timedelta(seconds=150 * i)).strftime("%d.%m.%Y %H:%M:%S"),
                "Ring Nr": r, "Station [m]": round(s_cutter, 3), "Betriebsart": "Vortrieb",
                "Vorschubgeschwindigkeit [mm/min]": round(v, 2), "Penetration [mm/U]": round(p, 3),
                "Drehzahl Schneidrad [U/min]": round(n, 3), "Drehmoment Schneidrad [MNm]": round(m, 4),
                "Vorschubkraft [kN]": round(f, 1), "Stützdruck Firste [bar]": round(p_firste + rng.normal(0, 0.02), 3)})
        for i in range(2):
            zeilen.append({
                "Datum/Uhrzeit": (beginn + timedelta(minutes=55 + 10 * i)).strftime("%d.%m.%Y %H:%M:%S"),
                "Ring Nr": r, "Station [m]": round(s_brust + RINGBREITE / 2, 3), "Betriebsart": "Ringbau",
                "Vorschubgeschwindigkeit [mm/min]": 0.0, "Penetration [mm/U]": 0.0, "Drehzahl Schneidrad [U/min]": 0.0,
                "Drehmoment Schneidrad [MNm]": 0.0, "Vorschubkraft [kN]": round(rng.normal(6000, 200), 1),
                "Stützdruck Firste [bar]": round(p_ueblich + druck_rauschen, 3)})
    return _csv(pd.DataFrame(zeilen))


def _schicht(t: datetime) -> str:
    return "Früh" if 6 <= t.hour < 14 else "Spät" if 14 <= t.hour < 22 else "Nacht"


def schichtberichte_xlsx() -> bytes:
    """Schichtberichte als Excel-Mappe, wie Bauleitungen sie fuehren: je Schicht der Vortrieb mit Ring von/bis, dazu
    Werkzeugwechsel, Wartung und Stillstand mit Grund; Schicht und Bemerkung stehen drin und bleiben in GroundTunnel
    (GT26). Jeder Ring steht in einem Bericht."""
    from openpyxl import Workbook
    zeilen = []
    trennen = {WERKZEUGWECHSEL, WARTUNG + 1, STILLSTAND + 1} | {ring + 1 for ring, *_ in KURZE_STILLSTAENDE}
    r = 1
    while r <= RINGE:
        a = _ring_beginn(r)
        ende_schicht = a.replace(minute=0, second=0) + timedelta(hours=8 - (a.hour - 6) % 8)
        r1 = r
        while r1 < RINGE and _ring_beginn(r1 + 1) + timedelta(minutes=MINUTEN_JE_RING) <= ende_schicht \
                and r1 + 1 not in trennen:
            r1 += 1
        b = _ring_beginn(r1) + timedelta(minutes=MINUTEN_JE_RING)
        zeilen.append([a.date(), _schicht(a), a.strftime("%H:%M"), b.strftime("%H:%M"), r, r1, "Vortrieb", None, None,
                       None])
        r = r1 + 1
    for ring, taetigkeit, anzahl, grund, minuten in STILLSTAENDE:
        a = _ring_beginn(ring) + timedelta(minutes=MINUTEN_JE_RING)
        zeilen.append([a.date(), _schicht(a), a.strftime("%H:%M"), (a + timedelta(minutes=minuten)).strftime("%H:%M"),
                       ring, ring, taetigkeit, anzahl, grund, "synthetisch"])
    zeilen.sort(key=lambda z: (z[0], z[2]))
    mappe = Workbook()
    ws = mappe.active
    ws.title = "Schichtberichte"
    ws.append(["Schichtberichte Vortrieb – Beispielvortrieb (synthetisch)"])
    ws.append([])
    ws.append(["Datum", "Schicht", "von", "bis", "Ring von", "Ring bis", "Tätigkeit", "Anzahl Werkzeugwechsel",
               "Stillstandsgrund", "Bemerkung"])
    for z in zeilen:
        ws.append(z)
    puffer = io.BytesIO()
    mappe.save(puffer)
    return puffer.getvalue()


# Meldungen der Steuerung (GT34): zu Werkzeugwechsel, Wartung und Stillstand, dazu Brecher in Steinen und ein Hinweis
# des Bedieners zur Logistik; jede Meldung hat eine Klasse. Codes wie bei vielen Herstellern: M Maschine, S Sicherheit, L Logistik.
EREIGNIS_PROFIL = {"profil": "groundtunnel-ereignisklassen/0.1",
                   "regeln": [{"code": "^M", "klasse": "maschine"}, {"code": "^S", "klasse": "sicherheit"},
                              {"code": "^L", "klasse": "logistik"}]}


def ereignisse_csv() -> bytes:
    """Alarmprotokoll der Steuerung: Beginn, Ende, Meldungsnummer, Meldung (Text bleibt im Arbeitsplatz) und der
    Berichtszeitraum (GT46): das Protokoll deckt den ganzen Vortrieb, jeder Ring hat ereignis_deckung ja."""
    f = "%d.%m.%Y %H:%M:%S"
    zeitraum = {"Berichtsbeginn": (T0 - timedelta(hours=1)).strftime(f),
                "Berichtsende": (_ring_beginn(RINGE + 1) + timedelta(days=1)).strftime(f)}
    meldungen = [(WERKZEUGWECHSEL, 5, 30, "M120", "Verschleiß Abbauwerkzeug Grenzwert"),
                 (WARTUNG, 2, 15, "M110", "Wartungsintervall Hauptantrieb erreicht"),
                 (STILLSTAND, 1, 470, "L305", "Förderpumpe P2 Störung"),
                 (STILLSTAND, 3, 2, "S210", "Not-Halt Nachläufer quittiert"),
                 (RINGE // 3, -30, 4, "M101", "Brecher Überdruck"),
                 (RINGE // 3 + 1, -25, 3, "M101", "Brecher Überdruck"),
                 (RINGE // 2, -20, 1, "L310", "Hinweis Bediener: Tübbingzufuhr verzögert")]
    zeilen = []
    for ring, minute, dauer, code, text in meldungen:
        a = _ring_beginn(ring) + timedelta(minutes=MINUTEN_JE_RING + minute)
        zeilen.append({"Beginn": a.strftime("%d.%m.%Y %H:%M:%S"),
                       "Ende": (a + timedelta(minutes=dauer)).strftime("%d.%m.%Y %H:%M:%S"),
                       "Meldungsnummer": code, "Meldung": text} | zeitraum)
    return _csv(pd.DataFrame(zeilen))


def dateien() -> dict[str, tuple[str, bytes]]:
    """Die Eingaben von GroundTunnel: Thema → (Dateiname, Inhalt). Bohrungen und Profile kommen aus GroundModel."""
    return {"laengsschnitt": ("Beispielvortrieb_Laengsschnitt.csv", laengsschnitt_csv()),
            "trasse": ("Beispielvortrieb_Trasse.csv", trasse_csv()),
            "ringbau": ("Beispielvortrieb_Ringvermessung.csv", ringbau_csv()),
            "tbm_sensoren": ("Beispielvortrieb_Datenlogger.csv", tbm_csv()),
            "schichtberichte": ("Beispielvortrieb_Schichtberichte.xlsx", schichtberichte_xlsx()),
            "ereignisse": ("Beispielvortrieb_Alarmprotokoll.csv", ereignisse_csv())}


def wahr_je_ring() -> list[str]:
    """Wahre Klasse an der Ortsbrust je Ring (≥ 75 % eine Einheit, sonst gemischt): nur hier bekannt, fuer Tests."""
    out = []
    for s in ringe_mitte() + ABSTAND_RINGBAU:
        a = ortsbrust_wahr(float(s))
        k = max(a, key=a.get)
        out.append(k if a[k] >= 0.75 else "gemischt")
    return out


ZEILENENDEN = ("die Zeilenenden der Dateien hat Git umgewandelt (core.autocrlf, Windows): den Ordner beispiel löschen "
               "und 'git checkout -- beispiel' ausführen (.gitattributes verhindert es danach)")


def groundmodel_paket_dateien() -> dict[str, bytes]:
    """Das abgelegte Paket von GroundModel (Pfad → Inhalt), wie GroundModel es fuer das Beispiel schrieb; geprueft wie
    jedes Paket (sha256), bevor irgendetwas angelegt wird."""
    if not (GROUNDMODEL_PAKET / "ground-package.json").is_file():
        raise FileNotFoundError("Paket aus GroundModel fehlt: werkzeuge/beispiel_kette.py ausfuehren")
    m = json.loads((GROUNDMODEL_PAKET / "ground-package.json").read_text(encoding="utf-8"))
    pfade = ["ground-package.json"] + [f["path"] for f in m["files"]]
    dateien_ = {p: (GROUNDMODEL_PAKET / p).read_bytes() for p in pfade if (GROUNDMODEL_PAKET / p).is_file()}
    befunde = pk.pruefen(m, GROUNDMODEL_PAKET)
    if befunde:
        crlf = any(b"\r\n" in v for v in dateien_.values())
        raise ValueError("Paket aus GroundModel im Repository ungültig: " + "; ".join(befunde)
                         + (f" – {ZEILENENDEN}" if crlf else ""))
    return dateien_


def zustand(wurzel: Path | str) -> str:
    """'leer' (weder Projekt noch Eingaben noch Paket), 'beispiel' (der Arbeitsplatz haelt den Beispielvortrieb) oder
    'anderes': das Beispiel kommt nur in einen leeren Arbeitsplatz, nie ueber die Daten eines Projekts."""
    wurzel = Path(wurzel)
    projekt = wurzel / "projekt.json"
    if projekt.is_file():
        try:
            code = (json.loads(projekt.read_text(encoding="utf-8")).get("werte") or {}).get("projekt_code")
        except (OSError, ValueError) as e:
            raise ValueError(f"projekt.json nicht lesbar: {e}") from e
        return "beispiel" if code == NAME else "anderes"
    belegt = [d for d in ("eingaben", "baugrundmodell", "auswertung") if (wurzel / d).is_dir() and any((wurzel / d).iterdir())]
    return "anderes" if belegt else "leer"


def veraltet(wurzel: Path | str, w=None) -> bool:
    """Haelt der Arbeitsplatz den Beispielvortrieb, aber gerechnet mit einem anderen Data Dictionary (oder gar nicht)?
    Dann ist er nicht mehr dasselbe Beispiel wie in GroundModel und GroundML (GT43) und wird neu angelegt."""
    from .woerterbuch import standard
    wurzel = Path(wurzel)
    if zustand(wurzel) != "beispiel":
        return False
    w = w or standard()
    try:
        b = json.loads((wurzel / "auswertung" / "bericht.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    return b.get("woerterbuch") != w.kennung


def erneuern(arbeit: Path | str, w=None):
    """Den Beispielvortrieb neu anlegen, wenn er veraltet ist; nur der Arbeitsordner des Beispiels, nie ein Projekt."""
    import shutil
    arbeit = Path(arbeit)
    if zustand(arbeit) != "beispiel":
        raise ValueError(f"{arbeit} hält nicht den {NAME}")
    for kind in arbeit.iterdir():
        shutil.rmtree(kind) if kind.is_dir() else kind.unlink()
    return anlegen(arbeit, w)


def anlegen(arbeit: Path | str, w=None, *, rechnen: bool = True):
    """Den Beispielvortrieb in einem Arbeitsplatz anlegen: Projekt, Eingaben wie vorgeschlagen uebernommen, das Paket
    aus GroundModel als Eingabe der Themen bohrungen und bohrprofile, und (rechnen) Ringtabelle, Fenster, Modell."""
    import zipfile

    from . import ablauf
    from . import projekt as pj
    from .arbeitsplatz import Arbeitsplatz
    from .demo import vorschlag_uebernehmen
    from .woerterbuch import standard
    w = w or standard()
    paket_dateien = groundmodel_paket_dateien()          # zuerst pruefen: ein ungueltiges Paket legt nichts an
    ap = Arbeitsplatz(arbeit, w)
    pj.speichern(ap.wurzel, pj.pruefen(PROJEKT, AUSWERTUNG, w), w)
    for thema, (name, daten) in dateien().items():
        vorschlag_uebernehmen(ap, thema, name, daten)
    from .ereignisse import profil_speichern
    profil_speichern(ap.wurzel, EREIGNIS_PROFIL)
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
        for pfad, inhalt in paket_dateien.items():
            z.writestr(pfad, inhalt)
    pruefung = ap.paket_uebernehmen("ground-package.zip", puffer.getvalue(), "Beispiel (GroundModel)")
    if not pruefung["gueltig"]:
        raise ValueError("Paket aus GroundModel ungueltig: " + "; ".join(pruefung.get("befunde") or []))
    ablauf.paket_themen_uebernehmen(ap, pruefung)
    if rechnen:
        ablauf.auswerten(ap)
    return ap
