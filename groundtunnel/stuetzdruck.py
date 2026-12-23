"""Stuetzdruck an der Firste und Band smin–smax (GT41).

Die Sensoren des Stuetzdrucks sitzen in verschiedenen Hoehen der Abbaukammer (``stuetzdruck[<pos>]``). Um Ringe zu
vergleichen, braucht es einen Wert in einer Bezugshoehe: die Firste (oberster Punkt des Ausbruchs, Achse + R).
Hydrostatisch in der Suspension (Dichte rho, als konstant angenommen):

    p_firste = p_sensor − rho · g · (R − h_sensor)          [bar = rho·g·dz / 1e5, rho in t/m³ → 0.0981 · rho · dz]

h_sensor ist die Hoehe des Sensors ueber der Achse (unten negativ), R der halbe Ausbruchdurchmesser. Je Datensatz
``stuetzdruck_firste[<pos>]`` je Sensor und ``stuetzdruck_firste`` als Mittel der Sensoren; die Ringtabelle bildet
daraus Median und IQR wie fuer jede Groesse. Liegen die Sensoren weiter auseinander, als der Fehler der Dichte erklaert
(``dichte_fehler`` · 0.0981 · Hoehenunterschied), steht ein Hinweis im Bericht: dann stimmt die Dichte oder eine Hoehe
nicht.

Das Band smin–smax kommt aus der Stuetzdruckberechnung je Stationsbereich (optional). Je Ring der Anteil der
Datensaetze im Vortrieb mit ``stuetzdruck_firste`` ausserhalb des Bands (``stuetzdruck_band_ausserhalb``, %) und das
Band selbst (``stuetzdruck_band[smin]``, ``stuetzdruck_band[smax]``) an der Station des Schneidrads.

Haltung des Stuetzdrucks (GT47, Hinweis aus der Zwischenpraesentation vom 16.12.2026): gelingt es dem Fahrer nicht,
den eingestellten Stuetzdruck zu halten, ist der Boden vermutlich anders als vorhergesagt. Je Datensatz im Vortrieb
``stuetzdruck_abweichung`` = Firste − Soll an der Firste; das Soll ist das der Maschine (``stuetzdruck_soll``, mit der
Bezugshoehe ``soll_hoehe`` auf die Firste umgerechnet), sonst der geplante Stuetzdruck des Regelvortriebs (``soll`` im
Band). Je Ring der Anteil der Datensaetze, die mehr als die Toleranz vom Bezug abweichen: ``stuetzdruck_haltung[soll]``
(vom Soll) und ``stuetzdruck_haltung[median]`` (vom Median des Rings, die Schwankung; braucht kein Soll). Ein Anteil
zeigt, dass der Druck schwer zu halten war, nicht warum.

Die Angaben liegen in <arbeit>/zuordnung/stuetzdruck.json (Projektangaben, kein Messwert):
    {"profil": PROFIL, "dichte": 1.15, "dichte_fehler": 0.05,
     "sensoren": {"oben": 3.2, "mitte": 0.0, "unten": -3.2},   # "" fuer eine Spalte ohne Instanz
     "band": [{"station_von": 1000, "station_bis": 1500, "smin": 1.8, "smax": 2.6, "soll": 2.0}],   # soll optional
     "soll_hoehe": 4.0,      # optional: Hoehe ueber der Achse, auf die sich stuetzdruck_soll der Maschine bezieht
     "toleranz": 0.1}        # optional, bar: Abweichung, ab der ein Datensatz als nicht gehalten zaehlt
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

PROFIL = "groundtunnel-stuetzdruck/0.1"
G_BAR = 9.81 * 1000 / 1e5             # bar je (t/m³ · m)
DICHTE_BEREICH = (1.0, 2.0)           # t/m³: Suspension (Bentonit) liegt bei 1.03–1.3
TOLERANZ = 0.1                        # bar: uebliche Regelgenauigkeit eines Mixschilds mit Druckluftpolster (Annahme,
                                      # im Projekt anzugeben und an der DAUB-Empfehlung zu pruefen)


def pruefen(angaben: dict) -> dict:
    if angaben.get("profil") != PROFIL:
        raise ValueError(f"keine Stützdruckangaben ({PROFIL})")
    rho = angaben.get("dichte")
    if not isinstance(rho, (int, float)) or not DICHTE_BEREICH[0] <= rho <= DICHTE_BEREICH[1]:
        raise ValueError(f"Dichte der Suspension in t/m³ zwischen {DICHTE_BEREICH[0]} und {DICHTE_BEREICH[1]} nötig")
    fehler = angaben.get("dichte_fehler", 0.05)
    if not isinstance(fehler, (int, float)) or not 0 <= fehler <= 0.5:
        raise ValueError("dichte_fehler in t/m³ zwischen 0 und 0.5")
    sensoren = angaben.get("sensoren") or {}
    if not sensoren:
        raise ValueError("je Sensor die Höhe über der Achse in m nötig (sensoren)")
    for pos, h in sensoren.items():
        if not isinstance(h, (int, float)) or abs(h) > 10:
            raise ValueError(f"Sensor {pos!r}: Höhe über der Achse in m (|h| ≤ 10)")
    for n, b in enumerate(angaben.get("band") or [], 1):
        try:
            von, bis, lo, hi = (float(b[k]) for k in ("station_von", "station_bis", "smin", "smax"))
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError(f"Band {n}: station_von, station_bis, smin, smax als Zahlen nötig") from e
        if bis < von or hi < lo:
            raise ValueError(f"Band {n}: station_bis ≥ station_von und smax ≥ smin nötig")
        if b.get("soll") is not None and not isinstance(b["soll"], (int, float)):
            raise ValueError(f"Band {n}: soll (geplanter Stützdruck des Regelvortriebs) als Zahl in bar")
    h = angaben.get("soll_hoehe")
    if h is not None and (not isinstance(h, (int, float)) or abs(h) > 10):
        raise ValueError("soll_hoehe: Höhe über der Achse in m (|h| ≤ 10), auf die sich das Soll der Maschine bezieht")
    t = angaben.get("toleranz", TOLERANZ)
    if not isinstance(t, (int, float)) or not 0 < t <= 2:
        raise ValueError("toleranz in bar zwischen 0 und 2")
    return angaben


def pfad(wurzel: Path) -> Path:
    return Path(wurzel) / "zuordnung" / "stuetzdruck.json"


def laden(wurzel: Path) -> dict | None:
    p = pfad(wurzel)
    return pruefen(json.loads(p.read_text(encoding="utf-8"))) if p.is_file() else None


def speichern(wurzel: Path, angaben: dict) -> Path:
    p = pfad(wurzel)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(pruefen(angaben), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p


AUSREISSER_BAR = 0.3                               # so weit liegen zwei Sensoren an der Firste nie auseinander


def _spalte(pos: str) -> str:
    return f"stuetzdruck[{pos}]" if pos else "stuetzdruck"


def firste(tbm: pd.DataFrame, angaben: dict, radius: float) -> tuple[pd.DataFrame, list[str], dict]:
    """Stuetzdruck an der Firste je Datensatz; gibt (tbm mit den neuen Spalten, Hinweise, Bericht)."""
    rho = float(angaben["dichte"])
    hinweise: list[str] = []
    out = tbm.copy()
    neu = []
    fehlt = []
    for pos, h in angaben["sensoren"].items():
        s = _spalte(pos)
        if s not in out:
            fehlt.append(s)
            continue
        ziel = f"stuetzdruck_firste[{pos}]" if pos else "stuetzdruck_firste[sensor]"
        out[ziel] = pd.to_numeric(out[s], errors="coerce") - rho * G_BAR * (radius - float(h))
        neu.append((ziel, float(h)))
    if fehlt:
        hinweise.append(f"Stützdruck: Sensoren ohne Spalte in den TBM-Daten: {', '.join(fehlt)}")
    bericht: dict = {"dichte": rho, "radius": radius, "sensoren": {z: h for z, h in neu},
                     "formel": "p_firste = p_sensor − ρ·g·(R − h_sensor)"}
    if not neu:
        return out, hinweise, bericht
    werte = out[[z for z, _ in neu]]
    out["stuetzdruck_firste"] = werte.mean(axis=1, skipna=True)
    if len(neu) == 1:                                       # ein Sensor: nur der Wert an der Firste, keine Kopie
        out = out.drop(columns=[neu[0][0]])
    if len(neu) > 1:
        hoehen = [h for _, h in neu]
        toleranz = float(angaben.get("dichte_fehler", 0.05)) * G_BAR * (max(hoehen) - min(hoehen))
        streuung = (werte.max(axis=1) - werte.min(axis=1)).dropna()
        median = float(streuung.median()) if len(streuung) else float("nan")
        bericht |= {"streuung_median": round(median, 4), "toleranz_dichte": round(toleranz, 4)}
        # Faellt ein Sensor zeitweise aus, zieht er den Mittelwert; der Median der Streuung merkt es nicht (GT50)
        weit = streuung[streuung > max(AUSREISSER_BAR, 3 * toleranz)]
        bericht["ausreisser"] = int(len(weit))
        if len(weit) and not (np.isfinite(median) and median > toleranz):
            w = werte.loc[weit.index]
            schuld = w.sub(w.median(axis=1), axis=0).abs().idxmax(axis=1).mode() if len(neu) > 2 else []
            hinweise.append(f"Stützdruck an der Firste: in {len(weit)} Datensätzen weichen die Sensoren über "
                            f"{max(AUSREISSER_BAR, 3 * toleranz):.2f} bar voneinander ab" + (
                                f", meist {_spalte(schuld.iloc[0].split('[')[1][:-1])}" if len(schuld) else "")
                            + ": ein ausgefallener Sensor verschiebt den Mittelwert")
        if np.isfinite(median) and median > toleranz:
            hinweise.append(f"Stützdruck an der Firste: Sensoren weichen im Median um {median:.3f} bar voneinander ab, "
                            f"mehr als der Fehler der Dichte erklärt ({toleranz:.3f} bar): Dichte oder Sensorhöhen "
                            "prüfen")
    return out, hinweise, bericht


def band_je_station(station: pd.Series, angaben: dict) -> tuple[pd.Series, pd.Series]:
    """smin und smax an jeder Station (der erste passende Bereich gilt); ohne Bereich NaN."""
    lo, hi, _ = _band_werte(station, angaben)
    return lo, hi


def _band_werte(station: pd.Series, angaben: dict) -> tuple[pd.Series, pd.Series, pd.Series]:
    """smin, smax und soll an jeder Station (der erste passende Bereich gilt); ohne Bereich oder Angabe NaN."""
    lo = pd.Series(np.nan, index=station.index)
    hi = pd.Series(np.nan, index=station.index)
    soll = pd.Series(np.nan, index=station.index)
    for b in reversed(angaben.get("band") or []):            # rueckwaerts: der erste Bereich gewinnt
        drin = (station >= float(b["station_von"])) & (station <= float(b["station_bis"]))
        lo[drin] = float(b["smin"])
        hi[drin] = float(b["smax"])
        soll[drin] = float(b["soll"]) if b.get("soll") is not None else np.nan
    return lo, hi, soll


def _soll_spalte(vt: pd.DataFrame) -> tuple[pd.Series | None, str]:
    """Soll der Maschine je Datensatz: stuetzdruck_soll, sonst das Mittel seiner Instanzen."""
    if "stuetzdruck_soll" in vt:
        return pd.to_numeric(vt["stuetzdruck_soll"], errors="coerce"), "stuetzdruck_soll"
    inst = [c for c in vt.columns if c.startswith("stuetzdruck_soll[")]
    if inst:
        return vt[inst].apply(pd.to_numeric, errors="coerce").mean(axis=1, skipna=True), " + ".join(inst)
    return None, ""


def abweichung(vt: pd.DataFrame, ringe: pd.DataFrame, angaben: dict,
               radius: float) -> tuple[pd.DataFrame, list[str], dict]:
    """Je Datensatz im Vortrieb ``stuetzdruck_abweichung`` = Firste − Soll an der Firste (GT47).

    Bezug: das Soll der Maschine, wenn die Projektangaben seine Bezugshoehe nennen (``soll_hoehe``); sonst der geplante
    Stuetzdruck des Regelvortriebs (``soll`` im Band) an der Station des Schneidrads. Ohne beides keine Spalte und ein
    Hinweis. Gibt (vt, Hinweise, Bericht)."""
    bericht: dict = {"toleranz": float(angaben.get("toleranz", TOLERANZ)), "bezug": None}
    if "stuetzdruck_firste" not in vt:
        return vt, [], bericht
    soll, quelle = _soll_spalte(vt)
    out = vt.copy()
    if soll is not None and angaben.get("soll_hoehe") is not None:
        h = float(angaben["soll_hoehe"])
        rho = float(angaben["dichte"])
        out["stuetzdruck_abweichung"] = out["stuetzdruck_firste"] - (soll - rho * G_BAR * (radius - h))
        bericht |= {"bezug": "maschine", "spalte": quelle, "soll_hoehe": h}
        return out, [], bericht
    hinweise = []
    if soll is not None:
        hinweise.append("Stützdruck: Soll der Maschine vorhanden, aber ohne Bezugshöhe (soll_hoehe) in den "
                        "Projektangaben nicht auf die Firste umzurechnen; Bezug ist das geplante Soll des Bands")
    if "station_schneidrad" not in ringe or not any(b.get("soll") is not None for b in angaben.get("band") or []):
        hinweise.append("Stützdruck: weder Soll der Maschine mit Bezugshöhe noch geplantes Soll im Band: keine "
                        "Abweichung vom Soll, nur die Schwankung im Ring (stuetzdruck_haltung[median])")
        return vt, hinweise, bericht
    _, _, plan = _band_werte(ringe.set_index(ringe["ring"].astype(int))["station_schneidrad"], angaben)
    out["stuetzdruck_abweichung"] = out["stuetzdruck_firste"] - out["_ring"].astype(int).map(plan)
    bericht["bezug"] = "plan"
    return out, hinweise, bericht


def band_je_ring(vt: pd.DataFrame, ringe: pd.DataFrame, angaben: dict) -> pd.DataFrame:
    """Je Ring das Band an der Station des Schneidrads und der Anteil (%) der Datensaetze im Vortrieb ausserhalb."""
    out = pd.DataFrame(index=pd.Index(ringe["ring"].astype(int), name="ring"))
    if not angaben.get("band") or "stuetzdruck_firste" not in vt or "station_schneidrad" not in ringe:
        return out
    lo, hi = band_je_station(ringe.set_index(ringe["ring"].astype(int))["station_schneidrad"], angaben)
    out["stuetzdruck_band[smin]"] = lo
    out["stuetzdruck_band[smax]"] = hi
    _, _, soll = _band_werte(ringe.set_index(ringe["ring"].astype(int))["station_schneidrad"], angaben)
    if soll.notna().any():
        out["stuetzdruck_band[soll]"] = soll
    p = vt["stuetzdruck_firste"]
    r = vt["_ring"].astype(int)
    lo_d, hi_d = r.map(lo), r.map(hi)
    ok = p.notna() & lo_d.notna()
    aussen = ((p < lo_d) | (p > hi_d)) & ok
    anteil = aussen.groupby(r).sum() / ok.groupby(r).sum().replace(0, np.nan) * 100
    out["stuetzdruck_band_ausserhalb"] = anteil.reindex(out.index).round(1)
    return out


def haltung_je_ring(vt: pd.DataFrame, ringe: pd.DataFrame, angaben: dict) -> pd.DataFrame:
    """Je Ring der Anteil (%) der Datensaetze im Vortrieb, die mehr als die Toleranz vom Bezug abweichen (GT47):
    Instanz soll vom Soll (``stuetzdruck_abweichung``), Instanz median vom Median des Rings."""
    out = pd.DataFrame(index=pd.Index(ringe["ring"].astype(int), name="ring"))
    if "stuetzdruck_firste" not in vt:
        return out
    t = float(angaben.get("toleranz", TOLERANZ))
    r = vt["_ring"].astype(int)
    p = vt["stuetzdruck_firste"]

    def anteil(x: pd.Series) -> pd.Series:
        ok = x.notna()
        a = ((x.abs() > t) & ok).groupby(r).sum() / ok.groupby(r).sum().replace(0, np.nan) * 100
        return a.reindex(out.index).round(1)

    if "stuetzdruck_abweichung" in vt:
        out["stuetzdruck_haltung[soll]"] = anteil(vt["stuetzdruck_abweichung"])
    out["stuetzdruck_haltung[median]"] = anteil(p - p.groupby(r).transform("median"))
    return out
