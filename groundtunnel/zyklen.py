"""Ringe aus den Zyklen der Maschine (GT31) und der Vergleich abgeleiteter Ringe mit einer Referenz (GT32).

Ohne Ringliste und ohne Ring oder Station im Logger bleibt der Takt der Maschine: Vortrieb, dann Ringbau. Ein Zyklus
beginnt mit dem ersten Vortrieb nach einem Ringbau und endet mit dem letzten Ringbau vor dem naechsten Vortrieb; ein
Halt im Vortrieb beginnt keinen neuen Ring. Faellt der Logger aus, wird die Zahl der verpassten Zyklen aus der Dauer
der Luecke und der ueblichen Zyklusdauer geschaetzt und der Zyklus markiert. Ein Anker (Ring n zu einer Zeit) gibt die
absolute Nummer; mehrere Anker pruefen einander. Zweifelhafte Zyklen werden markiert, nie entfernt (GT9).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

LUECKE_S = 3600.0        # ab dieser Pause ohne Datensatz gilt der Logger als ausgefallen (P00 ringbau: bis 33 min)


def zustand(tbm: pd.DataFrame) -> pd.Series:
    """Betriebsart je Datensatz: die Spalte betriebsart, sonst aus den Signalen der Steuerung (GT28)."""
    if "betriebsart" in tbm and tbm["betriebsart"].notna().any():
        return tbm["betriebsart"].astype("string")
    from .auswertung import betriebsart_aus_signalen
    art = betriebsart_aus_signalen(tbm)
    if art is None:
        raise ValueError("weder Betriebsart noch Signale Vortrieb/Ringbau aktiv: keine Zyklen")
    return art


def zyklen(tbm: pd.DataFrame, *, luecke_s: float = LUECKE_S) -> pd.DataFrame:
    """Eine Zeile je Zyklus: zyklus (fortlaufend, mit geschaetzten verpassten Zyklen), vortrieb_beginn/-ende,
    ringbau_beginn/-ende, datensaetze_vortrieb/_ringbau, widersprueche, verpasst (geschaetzt vor diesem Zyklus) und
    zweifel (Markierungen, durch `; ` getrennt)."""
    t = pd.to_datetime(tbm["zeit"], errors="coerce")
    t = t.dt.tz_localize(None) if getattr(t.dt, "tz", None) is not None else t
    df = pd.DataFrame({"zeit": t, "art": zustand(tbm)}).dropna(subset=["zeit"])
    df = df.sort_values("zeit", kind="stable").reset_index(drop=True)
    zeit = df["zeit"].to_numpy()
    art = df["art"].fillna("").to_numpy()
    pause = np.concatenate([[0.0], np.diff(zeit) / np.timedelta64(1, "s")])
    zeilen: list[dict] = []
    akt: dict | None = None

    def neu(i: int) -> dict:
        return {"vortrieb_beginn": zeit[i], "vortrieb_ende": zeit[i], "ringbau_beginn": pd.NaT, "ringbau_ende": pd.NaT,
                "datensaetze_vortrieb": 0, "datensaetze_ringbau": 0, "widersprueche": 0, "_luecke_s": 0.0}

    for i in range(len(df)):
        a = art[i]
        if pause[i] > luecke_s and akt is not None:
            akt["_luecke_s"] += pause[i]          # die Luecke liegt vor dem Beginn des naechsten Zyklus
        if a == "vortrieb":
            if akt is None or akt["datensaetze_ringbau"]:
                if akt is not None:
                    zeilen.append(akt)
                akt = neu(i)
            akt["vortrieb_ende"] = zeit[i]
            akt["datensaetze_vortrieb"] += 1
        elif a == "ringbau":
            if akt is None:
                akt = neu(i)
                akt["vortrieb_beginn"] = akt["vortrieb_ende"] = pd.NaT
            if not akt["datensaetze_ringbau"]:
                akt["ringbau_beginn"] = zeit[i]
            akt["ringbau_ende"] = zeit[i]
            akt["datensaetze_ringbau"] += 1
        elif a == "widerspruch" and akt is not None:
            akt["widersprueche"] += 1
    if akt is not None:
        zeilen.append(akt)
    if not zeilen:
        return pd.DataFrame(columns=["zyklus", "vortrieb_beginn", "vortrieb_ende", "ringbau_beginn", "ringbau_ende",
                                     "datensaetze_vortrieb", "datensaetze_ringbau", "widersprueche", "verpasst",
                                     "zweifel"])
    z = pd.DataFrame(zeilen)
    beginn = z["vortrieb_beginn"].fillna(z["ringbau_beginn"])
    dauer = (beginn.shift(-1) - beginn).dt.total_seconds()
    sauber = (z["_luecke_s"] == 0) & (z["datensaetze_vortrieb"] > 0) & (z["datensaetze_ringbau"] > 0)
    ueblich = float(dauer[sauber].median()) if dauer[sauber].notna().any() else np.nan
    verpasst = np.zeros(len(z), dtype=int)
    zweifel: list[list[str]] = [[] for _ in range(len(z))]
    for k in range(len(z)):
        luecke = z.at[k, "_luecke_s"]
        if luecke:
            zweifel[k].append(f"luecke:{luecke / 60:.0f}min")
            if k + 1 < len(z) and np.isfinite(ueblich) and ueblich > 0:
                verpasst[k + 1] = max(int(round(dauer.iat[k] / ueblich)) - 1, 0)
        if not z.at[k, "datensaetze_vortrieb"]:
            zweifel[k].append("ringbau_ohne_vortrieb")
        if not z.at[k, "datensaetze_ringbau"]:
            zweifel[k].append("vortrieb_ohne_ringbau" if k + 1 < len(z) else "ohne_ringbau_am_ende")
        if z.at[k, "widersprueche"]:
            zweifel[k].append(f"widerspruch:{z.at[k, 'widersprueche']}")
        if not luecke and np.isfinite(ueblich) and np.isfinite(dauer.iat[k]) and dauer.iat[k] > 1.75 * ueblich:
            zweifel[k].append("lang")
    z["_zweifel"] = zweifel
    z["verpasst"] = verpasst
    z["zyklus"] = np.cumsum(1 + verpasst)
    z["zweifel"] = z["_zweifel"].map("; ".join)
    return z[["zyklus", "vortrieb_beginn", "vortrieb_ende", "ringbau_beginn", "ringbau_ende", "datensaetze_vortrieb",
              "datensaetze_ringbau", "widersprueche", "verpasst", "zweifel"]]


def ringe_aus_zyklen(z: pd.DataFrame, anker: list[tuple[int, object]]) -> tuple[pd.DataFrame, list[str]]:
    """Ringnummer je Zyklus aus Ankern (Ring, Zeit): der Zyklus, der die Zeit enthaelt (sonst der naechste danach),
    ist dieser Ring. Zwischen Ankern gilt der vorhergehende, vor dem ersten der erste. Widersprechen sich zwei Anker,
    wird es gemeldet. Gibt die Zyklen mit `ring` (wie Thema ringbau) und die Hinweise zurueck."""
    if not anker:
        raise ValueError("ohne Anker keine Ringnummer: Ring n zu einer Zeit angeben")
    z = z.copy()
    beginn = z["vortrieb_beginn"].fillna(z["ringbau_beginn"]).to_numpy("datetime64[ns]")
    ende = z["ringbau_ende"].fillna(z["vortrieb_ende"]).to_numpy("datetime64[ns]")
    hinweise: list[str] = []
    feste: list[tuple[int, int]] = []               # (Position des Zyklus, Versatz Ring − Zyklus)
    for ring, zeit in anker:
        tz = np.datetime64(pd.Timestamp(zeit).tz_localize(None) if pd.Timestamp(zeit).tzinfo else pd.Timestamp(zeit),
                           "ns")
        k = int(np.searchsorted(ende, tz, side="left"))
        if k >= len(z):
            hinweise.append(f"Anker Ring {ring} liegt nach dem letzten Zyklus: nicht genutzt")
            continue
        if beginn[k] > tz:
            hinweise.append(f"Anker Ring {ring} liegt zwischen zwei Zyklen: der folgende ist Ring {ring}")
        feste.append((k, int(ring) - int(z["zyklus"].iat[k])))
    if not feste:
        raise ValueError("kein Anker trifft einen Zyklus")
    feste.sort()
    for (k1, v1), (k2, v2) in zip(feste, feste[1:]):
        if v1 != v2:
            hinweise.append(f"Anker widersprechen sich um {v2 - v1:+d} Ringe zwischen Zyklus {k1 + 1} und {k2 + 1}: "
                            "ab dem zweiten gilt er")
    versatz = np.full(len(z), feste[0][1])
    for k, v in feste:
        versatz[k:] = v
    z["ring"] = z["zyklus"].to_numpy() + versatz
    return z, hinweise


def vergleich(abgeleitet: pd.Series, referenz: pd.Series) -> dict:
    """Uebereinstimmung abgeleiteter Ringe mit einer Referenz (je Datensatz oder je Zyklus, gleicher Index):
    Anteil gleich, haeufigster Versatz, Drift (Versatz am Anfang und am Ende) und die Abschnitte mit anderem Versatz."""
    a = pd.to_numeric(abgeleitet, errors="coerce")
    r = pd.to_numeric(referenz, errors="coerce")
    beide = a.notna() & r.notna()
    if not beide.any():
        return {"verglichen": 0}
    v = (a[beide] - r[beide]).astype(int)
    modus = int(v.mode().iat[0])
    wechsel = v.ne(v.shift()).cumsum()
    abschnitte = [{"von_ref": int(r[beide][g.index].min()), "bis_ref": int(r[beide][g.index].max()),
                   "versatz": int(g.iat[0]), "anzahl": int(len(g))}
                  for _, g in v.groupby(wechsel) if int(g.iat[0]) != 0]
    viertel = max(len(v) // 4, 1)
    return {
        "verglichen": int(beide.sum()), "nur_abgeleitet": int((a.notna() & r.isna()).sum()),
        "nur_referenz": int((a.isna() & r.notna()).sum()),
        "gleich": round(float((v == 0).mean()), 4), "versatz_haeufigster": modus,
        "drift": int(v.iloc[-viertel:].median() - v.iloc[:viertel].median()),
        "abschnitte_mit_versatz": abschnitte[:50],
    }
