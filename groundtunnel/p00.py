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

from .woerterbuch import standard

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


# Drucksondierungen (CPT): (Kennung, Station, Versatz in m, Endteufe in m). DS 1 neben B5 (im ±10-m-Fenster), DS 2
# neben B2 (im ±5-m-Fenster), DS 3 mit 31 m Versatz (ausserhalb der Grenze), DS 4 endet ueber der Firste.
SONDIERUNGEN = [("DS 1", 1452.0, -14.0, 32.0), ("DS 2", 1152.0, 6.0, 32.0), ("DS 3", 1700.0, 31.0, 32.0),
                ("DS 4", 1600.0, 3.0, 6.0)]
# q_c (MN/m²) und R_f (%) je Schicht, grobe Lehrbuchwerte (synthetisch)
CPT_SCHICHT = {"Auffüllung": (3.0, 1.5), "Geschiebemergel": (6.0, 3.0), "Quartärer Sand": (15.0, 0.8),
               "Tertiärer Ton": (2.5, 5.0)}


def sondierung_werte(s: float, endteufe: float, schritt: float = 0.2) -> list[tuple[float, float, float, float]]:
    """(Tiefe, q_c, f_s, R_f) einer Drucksondierung an der Station s im angetroffenen Boden (wahre_basen)."""
    gok = float(gelaende(s))
    b = [float(x) for x in wahre_basen(s)]
    out = []
    for k in range(1, int(round(endteufe / schritt)) + 1):
        t = round(k * schritt, 2)
        z = gok - t
        name = next((n for (n, *_), uk in zip(SCHICHTEN, b) if z > uk), SCHICHTEN[-1][0])
        qc0, rf0 = CPT_SCHICHT[name]
        qc = round(qc0 * (1 + 0.1 * math.sin(5.0 * t + s)), 3)
        rf = round(rf0 * (1 + 0.08 * math.cos(3.0 * t)), 3)
        out.append((t, qc, round(qc * rf / 100, 4), rf))
    return out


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


def sondierungen_csv() -> bytes:
    """Thema sondierungen: ein Messwert je Zeile (wie aus GroundModel gelesen)."""
    zeilen = [{"Sondierung": sid, "Tiefe [m]": t, "qc [MN/m²]": qc, "fs [MN/m²]": fs, "Rf [%]": rf}
              for sid, s, _, ende in SONDIERUNGEN for t, qc, fs, rf in sondierung_werte(s, ende)]
    return _csv(pd.DataFrame(zeilen))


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
    for sid, st, v, ende in SONDIERUNGEN:
        x, y = lage(st)
        x2, y2 = lage(st + 1.0)
        dx, dy = float(x2[0] - x[0]), float(y2[0] - y[0])
        n = math.hypot(dx, dy)
        zeilen.append({"Bohrung": sid, "Rechtswert": round(float(x[0]) + v * dy / n, 2),
                       "Hochwert": round(float(y[0]) - v * dx / n, 2), "Ansatzhöhe [m NN]": round(float(gelaende(st)), 2),
                       "Endteufe [m]": ende, "Art": "Drucksondierung"})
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


# --- Datenlogger nur mit Zeit (docs/06 §6) ----------------------------------------------------------------------
# Wie viele echte Exporte: keine Ringnummer, keine Station, keine Betriebsart, nur die Signale der Steuerung. Was eine
# Auswertung damit koennen muss, steht als Stoerung im Datensatz; die Wahrheit liegt in den Spalten mit `_`.
T0 = datetime(2026, 1, 5, 7, 0)       # Beginn des ersten Rings, wie in ringbau_csv (Ortszeit)
ZONE = "Europe/Berlin"
SCHRITTE = (1.0,) * 7 + (1 / 3, 2 / 3, 10 / 3)   # Abstand zweier Datensaetze, relativ: meist gleich, manchmal anders
STOERUNGEN = {
    "vortrieb_unterbrochen": 10,      # jeder 50. Ring ab 10: Halt mitten im Vortrieb (beide Signale aus), dann weiter
    "stillstand": 25,                 # jeder 50. Ring ab 25: Stillstand nach dem Ringbau
    "widerspruch": 77,                # ein Datensatz mit Vortrieb und Ringbau zugleich aktiv
    "doppelt": 120,                   # fuenf Datensaetze doppelt geschrieben
    "fehlwert": 150,                  # Stuetzdruck -1 (Fehlwert der Steuerung) in drei Datensaetzen
    "vertauscht": 200,                # zwei Datensaetze in falscher Reihenfolge
    "luecke": (300, 302),             # Datenlogger aus: von der Mitte des Vortriebs von Ring 300 bis Ring 302
}


def tbm_nur_zeit(je_ring: int = 20, ringe: int = RINGE, *, beginn: datetime = T0, seed: int = 11) -> pd.DataFrame:
    """Datenlogger ohne Ring und Station, mit der Wahrheit (`_ring`, `_zustand`, `_zeit_utc`) fuer Tests.

    Je Ring 90 min wie in ringbau_csv: 60 min Vortrieb mit `je_ring` Datensaetzen, 30 min Ringbau mit drei; der Abstand
    der Datensaetze wechselt (SCHRITTE). Die Zeit laeuft in UTC und wird als Ortszeit ohne Zone geschrieben, wie es
    Datenlogger tun: ueber die Zeitumstellung im Oktober wiederholt sich eine Stunde (beginn z. B. 24.10.2026). Dazu
    die Stoerungen in STOERUNGEN. Messwerte wie tbm_csv (Drehmoment und Vorschubkraft je Penetration aus dem Boden).
    """
    from zoneinfo import ZoneInfo
    zone = ZoneInfo(ZONE)
    rng = np.random.default_rng(seed)
    t_utc = pd.Timestamp(beginn, tz=zone).tz_convert("UTC")
    basis = 60.0 / je_ring                                  # min zwischen zwei Datensaetzen im Vortrieb
    zeilen: list[dict] = []

    def schreiben(t: pd.Timestamp, ring: int, zustand: str, **werte) -> None:
        v_an, r_an = {"vortrieb": (1, 0), "ringbau": (0, 1), "stillstand": (0, 0), "widerspruch": (1, 1)}[zustand]
        zeilen.append({"_zeit_utc": t, "_ring": ring, "_zustand": zustand, "Vortrieb aktiv": v_an,
                       "Ringbau aktiv": r_an, **werte})

    luecke_von, luecke_bis = STOERUNGEN["luecke"]
    for r in range(1, ringe + 1):
        start = t_utc + pd.Timedelta(minutes=90 * (r - 1))
        s_ring = S0 + (r - 0.5) * RINGBREITE - ABSTAND_RINGBAU
        anteile = ortsbrust_wahr(s_ring + ABSTAND_RINGBAU)
        tpi = sum(anteile[n] * t for n, _, t, _, _ in SCHICHTEN)
        fpi = sum(anteile[n] * f for n, _, _, f, _ in SCHICHTEN)
        p_soll = sum(anteile[n] * p for n, _, _, _, p in SCHICHTEN)
        n_soll = 1.6 + 0.4 * (r % 37) / 37
        # Abstaende wechseln, der Vortrieb bleibt in seinen 60 min (der letzte Datensatz vor Minute 57)
        f = np.array([SCHRITTE[int(k)] for k in rng.integers(len(SCHRITTE), size=je_ring)])
        versatz = np.concatenate([[0.0], np.cumsum(f)[:-1]]) / f.sum() * 57.0
        for i in range(je_ring):
            t = start + pd.Timedelta(minutes=float(versatz[i]))
            if r % 50 == STOERUNGEN["vortrieb_unterbrochen"] % 50 and i == je_ring // 2:
                halt = (versatz[i] - versatz[i - 1]) if i else basis
                for k in (1, 2):                             # Halt mitten im Vortrieb, zwischen zwei Datensaetzen
                    schreiben(t - pd.Timedelta(minutes=float(halt) * k / 3), r, "stillstand",
                              **_ruhe(rng, druck=_stuetzdruck(s_ring + ABSTAND_RINGBAU, rng)))
            n = n_soll * rng.normal(1, 0.03)
            p = p_soll * rng.normal(1, 0.08)
            s_cutter = s_ring + ABSTAND_RINGBAU - RINGBREITE / 2 + RINGBREITE * (i + 0.5) / je_ring
            zustand = "widerspruch" if r == STOERUNGEN["widerspruch"] and i == 3 else "vortrieb"
            schreiben(t, r, zustand, **{
                "Vorschubgeschwindigkeit [mm/min]": round(p * n, 2), "Drehzahl Schneidrad [U/min]": round(n, 3),
                "Drehmoment Schneidrad [MNm]": round(tpi * p * rng.normal(1, 0.06) / 1000, 4),
                "Vorschubkraft [kN]": round(fpi * p * rng.normal(1, 0.06), 1),
                "Stützdruck Firste [bar]": _stuetzdruck(s_cutter, rng)})
        ende_vortrieb = start + pd.Timedelta(minutes=60)
        for i in range(3):
            schreiben(ende_vortrieb + pd.Timedelta(minutes=2 + 9 * i), r, "ringbau",
                      **_ruhe(rng, druck=2.0, kraft=round(rng.normal(9000, 300), 1)))
        if r % 50 == STOERUNGEN["stillstand"] % 50:
            schreiben(start + pd.Timedelta(minutes=88), r, "stillstand", **_ruhe(rng, druck=2.0))

    df = pd.DataFrame(zeilen)
    # Datenlogger aus: alles zwischen der Mitte des Vortriebs von Ring 300 und der von Ring 302 fehlt
    aus_von = t_utc + pd.Timedelta(minutes=90 * (luecke_von - 1) + 30)
    aus_bis = t_utc + pd.Timedelta(minutes=90 * (luecke_bis - 1) + 30)
    df = df[(df["_zeit_utc"] < aus_von) | (df["_zeit_utc"] >= aus_bis)]
    fehl = df.index[(df["_ring"] == STOERUNGEN["fehlwert"]) & (df["_zustand"] == "vortrieb")][:3]
    df.loc[fehl, "Stützdruck Firste [bar]"] = -1.0
    doppelt = df[(df["_ring"] == STOERUNGEN["doppelt"]) & (df["_zustand"] == "vortrieb")].iloc[:5]
    df = pd.concat([df, doppelt]).sort_values("_zeit_utc", kind="stable").reset_index(drop=True)
    tausch = df.index[(df["_ring"] == STOERUNGEN["vertauscht"]) & (df["_zustand"] == "vortrieb")]
    if len(tausch) > 5:                                     # nur, wenn der Ring im Datensatz ist
        i = int(tausch[4])
        df.iloc[[i, i + 1]] = df.iloc[[i + 1, i]].to_numpy()
    lokal = df["_zeit_utc"].dt.tz_convert(zone).dt.tz_localize(None)
    df.insert(0, "Datum/Uhrzeit", lokal.dt.strftime("%d.%m.%Y %H:%M:%S"))
    return df


def _stuetzdruck(s: float, rng) -> float:
    return round(1.0 + 0.1 * (35.0 - float(achse(s)) + DURCHMESSER / 2) + rng.normal(0, 0.03), 3)


def _ruhe(rng, *, druck: float, kraft: float | None = None) -> dict:
    """Messwerte, wenn das Schneidrad steht."""
    return {"Vorschubgeschwindigkeit [mm/min]": 0.0, "Drehzahl Schneidrad [U/min]": 0.0,
            "Drehmoment Schneidrad [MNm]": 0.0,
            "Vorschubkraft [kN]": kraft if kraft is not None else round(rng.normal(6000, 300), 1),
            "Stützdruck Firste [bar]": druck}


def tbm_csv_nur_zeit(je_ring: int = 20, ringe: int = RINGE, **kw) -> bytes:
    """Der Datenlogger nur mit Zeit als CSV, ohne die Wahrheit."""
    df = tbm_nur_zeit(je_ring, ringe, **kw)
    return _csv(df[[c for c in df.columns if not c.startswith("_")]])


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


# --- Lageplan als PDF (docs/06 §2.5) -------------------------------------------------------------------------------
LAGEPLAN_PT_JE_M = 1.134                     # M 1:2500
LAGEPLAN_ALT = -6.0                          # alte Stationierung: 6 m gegen die neue verschoben
LAGEPLAN_EXTRA = [SONDIERUNGEN[0][:3]]       # blaue Sondierung DS 1 (dieselbe wie im Thema Sondierungen)
LAGEPLAN_NUR_ANSICHT = "B 11"                # steht nur im Ausschnitt weit neben der Achse


def _rechts(s: float) -> tuple[float, float]:
    """Einheitsvektor rechts der Richtung steigender Station (im Grundriss, Hochwert nach Norden)."""
    x, y = lage([s, s + 1.0])
    dx, dy = float(x[1] - x[0]), float(y[1] - y[0])
    n = math.hypot(dx, dy)
    return dy / n, -dx / n


def lageplan_wahr() -> dict[str, tuple[float, float]]:
    """Station und Versatz jedes Aufschlusses im synthetischen Lageplan."""
    return {bid: (s, v) for bid, s, v in BOHRUNGEN + LAGEPLAN_EXTRA}


def lageplan_pdf() -> bytes:
    """Ein Lageplan wie aus dem CAD (docs/06 §2.5): die Achse der Trasse mit Bogen (R = 800 m), daneben die Roehre;
    ein Stueck einer zweiten Linie im Stil der Achse 1,2 m daneben; Stationsstriche je 100 m mit gedrehter
    Beschriftung auf der Ebene `Stationierung` (eine davon, 1+050, 10 m falsch gesetzt) und eine alte Stationierung (6 m verschoben, bis 1+900) auf einer
    anderen Ebene mit ihren eigenen Strichen fast an derselben Stelle; ein Band mit Stationen ohne Achse (wie im
    Hoehenplan). Die Bohrungen als Kreis mit Fadenkreuz (halb gefuellt, violett), Kennung daneben; B4 mit einer
    Bezugslinie mit Knick, B6 mit einer Bezugslinie als schmale Flaeche an der zweiten Zeile "+ GWM", B5 als Dreieck
    nur im Umriss, B7 "(entfallen)", B8 als schwarzer Kreis neben der blauen Sondierung DS 1, eine weisse Maske hinter
    einer Kennung, B9 ein zweites Mal und B 11 nur in einem Ausschnitt weit neben der Achse."""
    import pymupdf
    k = LAGEPLAN_PT_JE_M
    sa, sb = S0 - RAND, S1 + RAND
    ss = np.arange(sa, sb + 0.1, 5.0)
    X, Y = lage(ss)
    x_min, y_max = float(X.min()), float(Y.max())
    breite = (float(X.max()) - x_min) * k + 300
    hoehe = (y_max - float(Y.min())) * k + 700
    doc = pymupdf.open()
    page = doc.new_page(width=breite, height=hoehe)

    def pdf(x, y) -> pymupdf.Point:
        return pymupdf.Point(150 + (float(x) - x_min) * k, 150 + (y_max - float(y)) * k)

    def punkt(s: float, v: float = 0.0) -> pymupdf.Point:
        x, y = lage([s])
        r = _rechts(s)
        return pdf(float(x[0]) + v * r[0], float(y[0]) + v * r[1])

    def links_pdf(s: float) -> tuple[float, float]:     # Einheitsvektor links der Achse in PDF-Koordinaten
        a, b = punkt(s), punkt(s + 1.0)
        t = (b.x - a.x, b.y - a.y)
        n = math.hypot(*t)
        return t[1] / n, -t[0] / n

    ebene_achse, ebene_st, ebene_alt = doc.add_ocg("Achse"), doc.add_ocg("Stationierung"), doc.add_ocg("Stationierung 2019")
    ebene_band, ebene_bohr = doc.add_ocg("Hoehenplan Band"), doc.add_ocg("Aufschluesse")
    schwarz, violett, blau = (0, 0, 0), (0.75, 0.0, 1.0), (0.0, 0.0, 1.0)
    page.draw_rect(pymupdf.Rect(20, 20, breite - 20, hoehe - 20), color=schwarz, width=1.0)
    # Achse, Roehre (gleicher Stil und Ebene wie die Achse) und ein Stueck einer zweiten Linie 1,2 m daneben
    page.draw_polyline([punkt(s) for s in ss], color=schwarz, width=0.72, oc=ebene_achse)
    for v in (DURCHMESSER / 2, -DURCHMESSER / 2):
        page.draw_polyline([punkt(s, v) for s in ss], color=schwarz, width=0.48, oc=ebene_achse)
    page.draw_polyline([punkt(s, 1.2) for s in np.arange(1350.0, 1650.1, 5.0)], color=schwarz, width=0.72, oc=ebene_achse)

    def stationsstrich(s: float, wert: float, oc, groesse: float = 8.0) -> None:
        n = links_pdf(s)
        p0 = punkt(s)
        a = pymupdf.Point(p0.x - 4 * n[0], p0.y - 4 * n[1])
        b = pymupdf.Point(p0.x + 40 * n[0], p0.y + 40 * n[1])
        page.draw_line(a, b, color=schwarz, width=0.72, oc=oc)
        text = f"{int(wert) // 1000}+{wert % 1000:07.3f}"
        # Schrift laeuft vom Strich weg nach aussen, etwas neben seiner Verlaengerung
        winkel = math.degrees(math.atan2(-n[1], n[0]))
        q = pymupdf.Point(b.x + 4 * n[0] + 3 * -n[1] * -1, b.y + 4 * n[1] + 3 * n[0] * -1)
        page.insert_text(q, text, fontsize=groesse, morph=(q, pymupdf.Matrix(winkel)), oc=oc)

    for st in range(1000, 2001, 100):
        stationsstrich(float(st), float(st), ebene_st)
    stationsstrich(1040.0, 1050.0, ebene_st)             # falsch gesetzte Beschriftung: passt nicht zum Abstand
    for st in range(1000, 1901, 100):                   # alte Stationierung: Wert st an der Stelle st + 6 m
        stationsstrich(st + LAGEPLAN_ALT, float(st), ebene_alt)
    # Band wie im Hoehenplan: Stationen auf einer Geraden im Massstab, ohne Striche
    for st in range(1000, 2001, 100):
        text = f"{st // 1000}+{st % 1000:03d}.000"
        page.insert_text((150 + (st - sa) * k, hoehe - 260), text, fontsize=5, oc=ebene_band)

    def kreis(c: pymupdf.Point, farbe, gefuellt: bool = True) -> None:
        r = 6.0
        page.draw_circle(c, r, color=farbe, width=0.72, oc=ebene_bohr)
        if gefuellt:            # gefuellter Viertelkreis rechts oben, wie oft fuer Bohrungen
            pts = [c] + [pymupdf.Point(c.x + r * math.cos(t), c.y - r * math.sin(t)) for t in np.linspace(0, math.pi / 2, 8)]
            page.draw_polyline(pts + [c], color=None, fill=farbe, closePath=True, oc=ebene_bohr)
        page.draw_line((c.x - 1.6 * r, c.y), (c.x + 1.6 * r, c.y), color=farbe, width=0.72, oc=ebene_bohr)
        page.draw_line((c.x, c.y - 1.6 * r), (c.x, c.y + 1.6 * r), color=farbe, width=0.72, oc=ebene_bohr)

    def dreieck(c: pymupdf.Point, farbe) -> None:
        h = 11.0
        ecken = [pymupdf.Point(c.x, c.y - 2 * h / 3), pymupdf.Point(c.x + h * 0.58, c.y + h / 3),
                 pymupdf.Point(c.x - h * 0.58, c.y + h / 3)]
        page.draw_polyline(ecken + [ecken[0]], color=farbe, width=0.72, oc=ebene_bohr)       # nur Umriss
        page.draw_polyline([ecken[0], pymupdf.Point(c.x, c.y), pymupdf.Point(c.x, c.y + h / 3), ecken[2], ecken[0]][:3]
                           + [ecken[0]], color=None, fill=farbe, closePath=True, oc=ebene_bohr)
        page.draw_line((c.x - 9, c.y), (c.x + 9, c.y), color=farbe, width=0.72, oc=ebene_bohr)
        page.draw_line((c.x, c.y - 10), (c.x, c.y + 8), color=farbe, width=0.72, oc=ebene_bohr)

    def kennung(p_: pymupdf.Point, text: str, farbe, zeile2: str | None = None, maske: bool = False) -> pymupdf.Rect:
        breite_t = pymupdf.get_text_length(text, fontsize=8)
        if maske:
            page.draw_rect(pymupdf.Rect(p_.x - 2, p_.y - 8, p_.x + breite_t + 2, p_.y + 3), color=None, fill=(1, 1, 1))
        page.insert_text(p_, text, fontsize=8, color=farbe, oc=ebene_bohr)
        if zeile2:
            page.insert_text((p_.x, p_.y + 10), zeile2, fontsize=8, color=farbe, oc=ebene_bohr)
        return pymupdf.Rect(p_.x, p_.y - 7, p_.x + breite_t, p_.y + (11 if zeile2 else 1))

    for bid, s, v in BOHRUNGEN:
        c = punkt(s, v)
        if bid == "B4":                                 # Bezugslinie mit Knick zu einer entfernten Kennung
            kreis(c, violett)
            r = kennung(pymupdf.Point(c.x + 40, c.y - 40), bid, violett)
            page.draw_polyline([pymupdf.Point(r.x1, r.y1 + 1.5), pymupdf.Point(r.x0, r.y1 + 1.5),
                                pymupdf.Point(c.x + 5, c.y - 5)], color=violett, width=0.72, oc=ebene_bohr)
        elif bid == "B5":
            dreieck(c, violett)
            kennung(pymupdf.Point(c.x + 12, c.y - 6), bid, violett)
        elif bid == "B6":                               # Bezugslinie als schmale Flaeche an der zweiten Zeile
            kreis(c, violett)
            r = kennung(pymupdf.Point(c.x + 30, c.y + 34), bid, violett, zeile2="+ GWM")
            a, b = pymupdf.Point(r.x0, r.y1 + 1.5), pymupdf.Point(c.x + 6, c.y + 6)
            page.draw_polyline([a, b, pymupdf.Point(b.x + 0.5, b.y + 0.3), pymupdf.Point(a.x + 0.5, a.y + 0.3), a],
                               color=None, fill=violett, closePath=True, oc=ebene_bohr)
            page.draw_polyline([pymupdf.Point(r.x0, r.y1 + 1.5), pymupdf.Point(r.x1, r.y1 + 1.5),
                                pymupdf.Point(r.x1, r.y1 + 2.0), pymupdf.Point(r.x0, r.y1 + 2.0)],
                               color=None, fill=violett, closePath=True, oc=ebene_bohr)
        elif bid == "B7":
            kreis(c, violett)
            kennung(pymupdf.Point(c.x + 12, c.y - 4), bid, violett, zeile2="(entfallen)")
        elif bid == "B8":                               # schwarzer Kreis, links daneben die blaue Sondierung DS 1
            kreis(c, schwarz)
            kennung(pymupdf.Point(c.x + 11, c.y + 3), bid, schwarz)
        elif bid == "B3":
            kreis(c, violett)
            kennung(pymupdf.Point(c.x + 12, c.y - 4), bid, violett, maske=True)
        else:
            kreis(c, violett)
            kennung(pymupdf.Point(c.x + 12, c.y - 4), bid, violett)
    for bid, s, v in LAGEPLAN_EXTRA:
        c = punkt(s, v)
        dreieck(c, blau)
        kennung(pymupdf.Point(c.x - 40, c.y + 16), bid, blau)
    # Ausschnitt weit neben der Achse (wie eine zweite Ansicht): B9 noch einmal und B 11 nur dort
    y_aus = hoehe - 70
    page.draw_rect(pymupdf.Rect(60, y_aus - 40, 360, y_aus + 30), color=schwarz, width=0.5)
    for i, bid in enumerate(("B9", LAGEPLAN_NUR_ANSICHT)):
        c = pymupdf.Point(110 + 120 * i, y_aus)
        kreis(c, violett)
        kennung(pymupdf.Point(c.x + 12, c.y - 4), bid, violett)
    page.insert_text((breite - 420, hoehe - 30), "Lageplan P00 (synthetisch) – M 1:2500", fontsize=10)
    puffer = io.BytesIO()
    doc.save(puffer)
    doc.close()
    return puffer.getvalue()


def groundmodel_paket(crs: str | None = "EPSG:25832", erstellt: str = "2026-12-07T12:00:00+00:00",
                      ungeprueft: tuple[str, ...] = ("B2",), ruecklink: str = "http://localhost:8500/#/p00/modell"
                      ) -> dict[str, bytes]:
    """Das Paket, das Ground Model fuer P00 schriebe (Form wie geodaten/groundpackage.py dort): Bohrungen mit
    Koordinaten, Bohrprofile mit der Einheit als Homogenbereich, Sondierungen, herkunft.json und das Manifest."""
    import hashlib
    import json

    def tabelle(daten: bytes, spalten: dict[str, str]) -> bytes:
        df = pd.read_csv(io.BytesIO(daten), sep=";", decimal=",")
        return df.rename(columns=spalten)[list(spalten.values())].to_csv(index=False).encode("utf-8")

    bohr = tabelle(bohrungen_csv(), {"Bohrung": "bohrung_id", "Rechtswert": "rechtswert", "Hochwert": "hochwert",
                                     "Ansatzhöhe [m NN]": "gok_hoehe", "Endteufe [m]": "endteufe",
                                     "Art": "aufschlussart"})
    if crs is None:                                      # lokales System: ohne Koordinaten
        df = pd.read_csv(io.BytesIO(bohr))
        bohr = df.drop(columns=["rechtswert", "hochwert"]).to_csv(index=False).encode("utf-8")
    profil = tabelle(bohrprofile_csv(), {"Bohrung": "bohrung_id", "von [m]": "tiefe_von", "bis [m]": "tiefe_bis",
                                         "Benennung": "schicht_bezeichnung", "Homogenbereich": "homogenbereich",
                                         "Bodenklasse": "bodenklasse"})
    sond = tabelle(sondierungen_csv(), {"Sondierung": "bohrung_id", "Tiefe [m]": "tiefe", "qc [MN/m²]": "spitzenwiderstand",
                                        "fs [MN/m²]": "mantelreibung", "Rf [%]": "reibungsverhaeltnis"})
    ids = [b for b, *_ in BOHRUNGEN]
    herkunft = {"app": "ground-model", "version": "P00", "projekt": "P00", "signatur": "p00", "ruecklink": ruecklink,
                "erstellt": erstellt, "uebersicht": {"hinweise": []},
                "bohrungen": {b: {"geprueft": b not in ungeprueft} for b in ids},
                "sondierungen": {s: {"geprueft": True} for s, *_ in SONDIERUNGEN}}
    dateien_ = {"themen/bohrungen.csv": bohr, "themen/bohrprofile.csv": profil, "themen/sondierungen.csv": sond,
                "modell/baugrundmodell.ifc": b"ISO-10303-21;\nEND-ISO-10303-21;\n",
                "herkunft.json": json.dumps(herkunft, ensure_ascii=False).encode("utf-8")}
    files = []
    for pfad, inhalt in dateien_.items():
        f = {"path": pfad, "type": {"csv": "Thema", "ifc": "IFC4X3", "json": "Herkunft"}[pfad.rsplit(".", 1)[1]],
             "sha256": hashlib.sha256(inhalt).hexdigest()}
        if pfad.startswith("themen/"):
            f["thema"] = pfad[7:-4]
            f["rows"] = inhalt.decode("utf-8").count("\n") - 1
        files.append(f)
    manifest = {"package": "ground-package/0.1", "project": "p00", "from": "ground-model", "next": "ground-tunnel",
                "dictionary": standard().kennung, "crs": crs, "created": erstellt, "files": files, "inherits": []}
    return {**dateien_, "ground-package.json": json.dumps(manifest, ensure_ascii=False).encode("utf-8")}


WERKZEUGWECHSEL_RING = 210           # Schichtberichte von P00: Werkzeugwechsel, Wartung und ein Stillstand
WARTUNG_RING = 320
STILLSTAND_RING = 400


def schichtberichte_csv(ringe: int = RINGE) -> bytes:
    """Schichtberichte zum Datenlogger von tbm_csv (ein Ring alle 90 Minuten ab dem 5.1.2026, 7 Uhr): Vortrieb in
    Bloecken von fuenf Ringen, dazu Werkzeugwechsel, Wartung und ein Stillstand. Schicht, Stillstandsgrund und
    Bemerkung stehen drin, damit sich pruefen laesst, dass sie den Arbeitsplatz nicht verlassen."""
    t0 = datetime(2026, 1, 5, 7, 0)

    def schicht(t: datetime) -> str:
        return "Früh" if 6 <= t.hour < 14 else "Spät" if 14 <= t.hour < 22 else "Nacht"

    zeilen = []
    for r0 in range(1, ringe + 1, 5):
        r1 = min(ringe, r0 + 4)
        a, b = t0 + timedelta(minutes=90 * (r0 - 1)), t0 + timedelta(minutes=90 * r1 - 30)
        zeilen.append({"Datum": a.strftime("%d.%m.%Y"), "Schicht": schicht(a), "von": a.strftime("%H:%M"),
                       "bis": b.strftime("%H:%M"), "Ring von": r0, "Ring bis": r1, "Tätigkeit": "Vortrieb",
                       "Anzahl Werkzeugwechsel": "", "Stillstandsgrund": "", "Bemerkung": "synthetisch"})
    for ring, taetigkeit, grund, anzahl in ((WERKZEUGWECHSEL_RING, "Werkzeugwechsel", "", 6),
                                            (WARTUNG_RING, "Wartung", "", ""),
                                            (STILLSTAND_RING, "Stillstand", "Förderband", "")):
        a = t0 + timedelta(minutes=90 * (ring - 1) + 60)
        zeilen.append({"Datum": a.strftime("%d.%m.%Y"), "Schicht": schicht(a), "von": a.strftime("%H:%M"),
                       "bis": (a + timedelta(minutes=25)).strftime("%H:%M"), "Ring von": ring, "Ring bis": ring,
                       "Tätigkeit": taetigkeit, "Anzahl Werkzeugwechsel": anzahl, "Stillstandsgrund": grund,
                       "Bemerkung": "synthetisch"})
    return _csv(pd.DataFrame(zeilen))


# Meldungen der Steuerung (Thema ereignisse): Ring, Minute im Zyklus, Dauer [min], Code, Text
EREIGNISSE = ((STILLSTAND_RING, 60, 25, "L301", "Förderband Stillstand"),
              (WARTUNG_RING, 62, 20, "M110", "Wartungsintervall Hauptantrieb erreicht"),
              (WERKZEUGWECHSEL_RING, 61, 22, "M120", "Verschleiß Abbauwerkzeug Grenzwert"),
              (130, 20, 3, "M101", "Brecher Überdruck"),
              (131, 25, 2, "M101", "Brecher Überdruck"),
              (250, 40, 1, "S201", "Gaswarnung Stufe 1"),
              (450, 10, 5, "X999", "Hinweis Bediener"))
# Klassifikationsprofil von P00: Codes → Klassen (X999 bleibt unklassifiziert)
EREIGNIS_PROFIL = {"profil": "groundtunnel-ereignisklassen/0.1",
                   "regeln": [{"code": "^M", "klasse": "maschine"}, {"code": "^S", "klasse": "sicherheit"},
                              {"code": "^L", "klasse": "logistik"}]}


EREIGNIS_BERICHT_BIS_RING = 460      # das Alarmprotokoll endet mit Ring 460: die Ringe danach sind nicht berichtet (GT46)


def ereignisse_csv() -> bytes:
    """Thema ereignisse: Alarmprotokoll zum Datenlogger von tbm_csv (ein Ring alle 90 min ab dem 5.1.2026, 7 Uhr) mit
    seinem Berichtszeitraum: vom Beginn des Vortriebs bis zum Ende von Ring EREIGNIS_BERICHT_BIS_RING."""
    t0 = datetime(2026, 1, 5, 7, 0)
    f = "%d.%m.%Y %H:%M:%S"
    zeitraum = {"Berichtsbeginn": t0.strftime(f),
                "Berichtsende": (t0 + timedelta(minutes=90 * EREIGNIS_BERICHT_BIS_RING)).strftime(f)}
    zeilen = []
    for ring, minute, dauer, code, text in EREIGNISSE:
        a = t0 + timedelta(minutes=90 * (ring - 1) + minute)
        zeilen.append({"Beginn": a.strftime(f), "Ende": (a + timedelta(minutes=dauer)).strftime(f),
                       "Meldungsnummer": code, "Meldung": text} | zeitraum)
    return _csv(pd.DataFrame(zeilen))


def alarmbericht_pdf() -> bytes:
    """Die Meldungen von ereignisse_csv als Alarmbericht (PDF mit Textebene, GT39), zur Laufzeit erzeugt: Kopf und
    Fuss je Seite, eine Meldung ohne Ende (---), ein umbrochener Text, eine Zeile mit Zeit, aber ohne Code."""
    import fitz
    t0 = datetime(2026, 1, 5, 7, 0)
    f = "%d.%m.%Y %H:%M:%S"
    zeilen = []
    for k, (ring, minute, dauer, code, text) in enumerate(EREIGNISSE):
        a = t0 + timedelta(minutes=90 * (ring - 1) + minute)
        ende = "---" if k == 3 else (a + timedelta(minutes=dauer)).strftime(f)
        if k == 1:
            zeilen += [f"{a.strftime(f)}  {ende}  {code}  Wartungsintervall", "Hauptantrieb erreicht"]
        else:
            zeilen.append(f"{a.strftime(f)}  {ende}  {code}  {text}")
    zeilen.insert(5, "06.01.2026 09:00:00  Bediener abgemeldet")
    doc = fitz.open()
    for n, teil in enumerate((zeilen[:4], zeilen[4:]), 1):
        s = doc.new_page(width=842, height=595)
        kopf = ["P00 slurry shield (synthetic)", "ALARM REPORT", "Start  End  Code  Message"]
        for i, z in enumerate(kopf + teil + [f"Page {n}/2"]):
            s.insert_text((40, 60 + 16 * i), z, fontsize=10)
    daten = doc.tobytes()
    doc.close()
    return daten


BERICHT_NUMMER_VERSATZ = 1000         # Maschinenberichte von P00: Nummer = Ring + 1000 (nicht der Ring)
BERICHT_STILLSTAND = {12: 45, 13: -1}  # Stillstand [min] laut Bericht (GT42); sonst 3 min; −1 = kein Wert


def maschinenbericht_pdf(ring: int, *, beginn: datetime | None = None, dauer_vortrieb: object = 57,
                         dauer_ringbau: object = 30, dauer_stillstand: object = 3, test: bool = False) -> bytes:
    """Ein Vortriebsbericht (Gestalt advance-report-en, GT36) als PDF mit Textebene, zur Laufzeit erzeugt: drei Seiten
    wie viele Steuerungen sie schreiben (Kopf, Dauern, Werte). Nichts davon stammt aus einem Projekt."""
    import fitz
    t0 = beginn or (T0 + timedelta(minutes=90 * (ring - 1)))
    ende = t0 + (timedelta(seconds=20) if test else timedelta(minutes=90))
    f = "%d.%m.%Y %H:%M:%S"
    seiten = [
        ["P00 slurry shield (synthetic)", "ADVANCE REPORT", "", f"Advance No.: {ring + BERICHT_NUMMER_VERSATZ}",
         f"Advance start: {t0.strftime(f)}", f"Advance end: {ende.strftime(f)}"],
        ["Durations", f"Excavation time [min]: {dauer_vortrieb}", f"Ring build time [min]: {dauer_ringbau}",
         f"Standstill time [min]: {dauer_stillstand}"],
        ["Values", f"Average penetration [mm/rev]: {12 + ring % 7}", "Advance length [mm]: 2000"],
    ]
    doc = fitz.open()
    for zeilen in seiten:
        s = doc.new_page(width=595, height=842)
        for i, z in enumerate(zeilen):
            s.insert_text((60, 80 + 18 * i), z, fontsize=11)
    daten = doc.tobytes()
    doc.close()
    return daten


def maschinenberichte(ringe: int = 60) -> dict[str, bytes]:
    """Ein Ordner Maschinenberichte zu ringbau_csv: je Ring einer, dazu ein Test der Steuerung (20 s), ein Bericht mit
    Fehlwert −1 und ein fremdes PDF ohne Berichtsgestalt."""
    import fitz
    out = {f"advance_report_{r + BERICHT_NUMMER_VERSATZ:05d}.pdf": maschinenbericht_pdf(
        r, dauer_ringbau=-1 if r == 7 else 30, dauer_stillstand=BERICHT_STILLSTAND.get(r, 3))
        for r in range(1, ringe + 1)}
    out["advance_report_09999.pdf"] = maschinenbericht_pdf(8999, beginn=T0 + timedelta(days=200), test=True)
    doc = fitz.open()
    doc.new_page().insert_text((60, 80), "Lieferschein Tübbinge (kein Vortriebsbericht)", fontsize=11)
    out["lieferschein.pdf"] = doc.tobytes()
    doc.close()
    return out


def dateien() -> dict[str, tuple[str, bytes]]:
    """Alle Eingaben von P00: Thema → (Dateiname, Inhalt)."""
    return {"laengsschnitt": ("P00_laengsschnitt.csv", laengsschnitt_csv()),
            "trasse": ("P00_trasse.csv", trasse_csv()),
            "bohrungen": ("P00_bohrungen.csv", bohrungen_csv()),
            "bohrprofile": ("P00_bohrprofile.csv", bohrprofile_csv()),
            "sondierungen": ("P00_sondierungen.csv", sondierungen_csv()),
            "ringbau": ("P00_ringe.csv", ringbau_csv()),
            "tbm_sensoren": ("P00_tbm.csv", tbm_csv()),
            "schichtberichte": ("P00_schichtberichte.csv", schichtberichte_csv()),
            "ereignisse": ("P00_ereignisse.csv", ereignisse_csv())}


# --- Stuetzdruck an der Firste (GT41) -----------------------------------------------------------------------------
# P00 hat einen Sensor an der Firste (h = R): der Stuetzdruck an der Firste ist der gemessene. Das Band smin–smax ist
# erfunden und so gelegt, dass im zweiten Abschnitt ein Teil der Datensaetze darunter liegt. Das Soll (GT47) ist der
# mittlere Druck des Abschnitts; der gemessene folgt der Tiefe der Achse (±0,1 bar), so ist er nicht immer gehalten.
STUETZDRUCK = {"profil": "groundtunnel-stuetzdruck/0.1", "dichte": 1.15, "dichte_fehler": 0.05,
               "sensoren": {"": DURCHMESSER / 2},
               "band": [{"station_von": S0, "station_bis": 1500.0, "smin": 1.0, "smax": 4.0, "soll": 2.5},
                        {"station_von": 1500.0, "station_bis": S1, "smin": 2.6, "smax": 4.0, "soll": 2.7}]}
SENSOR_HOEHEN = {"oben": 3.0, "unten": -3.0}       # m ueber der Achse
DICHTE_WAHR = 1.17                                  # t/m³: die Suspension im Datensatz (angegeben wird 1.15 ± 0.05)


def tbm_zwei_sensoren(ringe: int = 40, je_ring: int = 10, seed: int = 5) -> pd.DataFrame:
    """Datenlogger mit Ring und zwei Sensoren des Stuetzdrucks (oben, unten) in bekannter Hoehe; die Wahrheit ist der
    Druck an der Firste (`_firste`), die Sensoren messen ihn hydrostatisch tiefer (Dichte DICHTE_WAHR) mit Rauschen."""
    rng = np.random.default_rng(seed)
    r_aus = DURCHMESSER / 2
    zeilen = []
    for r in range(1, ringe + 1):
        s_ring = S0 + (r - 0.5) * RINGBREITE
        for i in range(je_ring):
            firste = _stuetzdruck(s_ring, rng)
            zeile = {"ring": r, "station": round(s_ring + RINGBREITE * (i + 0.5) / je_ring - RINGBREITE / 2, 3),
                     "vortriebsgeschwindigkeit": 40.0, "schneidraddrehzahl": 2.0, "_firste": firste}
            for pos, h in SENSOR_HOEHEN.items():
                zeile[f"stuetzdruck[{pos}]"] = round(firste + DICHTE_WAHR * 0.0981 * (r_aus - h)
                                                     + rng.normal(0, 0.01), 3)
            zeilen.append(zeile)
    return pd.DataFrame(zeilen)

