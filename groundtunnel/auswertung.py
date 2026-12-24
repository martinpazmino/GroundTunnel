"""Ringtabelle und Bohrungsfenster (docs/07): eine Zeile je Ring, eine Zeile je Bohrung und Fensterbreite.

Ringtabelle: Lage (Ring, Station des Rings, Station des Schneidrads), Maschinenwerte nur aus dem Vortrieb (Median und
Interquartilsabstand je Ring), Kennzahlen je Datensatz und dann je Ring (Penetration, FPI, TPI, spezifische Energie),
der Boden an der Ortsbrust aus dem Laengsschnitt (Flaechenanteile, vorherrschende Schicht), Abstand zur naechsten
Schichtgrenze und Bohrung, das Bohrungsfenster des Rings.

Bohrungsfenster (Vorgehensplan der Bachelorarbeit, D3.2 und D4.1–D4.4): alle Ringe, deren Schneidradstation hoechstens
±w von der Bohrung liegt; nicht zur Referenz gehoeren Fenster mit einer Bohrung weiter als der erlaubte Versatz von
der Achse, Fenster, in denen der Laengsschnitt eine Schichtgrenze an der Ortsbrust zeigt, und Fenster mit zu wenigen
gueltigen Ringen (Ringe der Anlaufphase und Ringe ohne Maschinendaten zaehlen nicht). Kennwerte eines Fensters sind
Median und IQR der Ring-Mediane (jeder Ring zaehlt gleich). Ausschluesse werden genannt, nie still angewandt.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd

from . import bohrungen as bh
from . import navigation as nv
from . import ringuhr as ru
from . import sondierungen as sd
from .achse import Achse, achse_bauen, ringlage
from .laengsschnitt import Laengsschnitt, vorherrschend
from .laengsschnitt_flaechen import Flaechenschnitt
from .projekt import Projekt

P_MIN = 1.0           # mm/U: darunter keine Kennzahlen je Penetration (Division durch fast null)


@dataclass
class Daten:
    """Die uebernommenen Eingaben eines Projekts (je Thema die zusammengefuehrten Tabellen)."""
    laengsschnitt: Laengsschnitt | None = None
    flaechen: Flaechenschnitt | None = None        # Boden aus den farbigen Flaechen des Laengsschnitts
    trasse: pd.DataFrame | None = None
    ringbau: pd.DataFrame | None = None
    tbm: pd.DataFrame | None = None
    bohrungen: pd.DataFrame | None = None
    bohrprofile: pd.DataFrame | None = None
    sondierungen: pd.DataFrame | None = None
    stuetzdruck: dict | None = None                 # Sensorhoehen, Dichte, Band smin–smax (GT41)


def flaechen_laden(ap) -> Flaechenschnitt | None:
    """Die zuletzt uebernommenen farbigen Flaechen eines Laengsschnitt-PDF (docs/06 §2.3)."""
    ordner = ap.wurzel / "eingaben" / "laengsschnitt"
    alle = [Flaechenschnitt.laden(p.read_bytes()) for p in sorted(ordner.glob("*.boden.npz"))] if ordner.is_dir() else []
    return max(alle, key=lambda f: f.quelle.get("uebernommen", "")) if alle else None


def daten_laden(ap) -> Daten:
    """Die uebernommenen Eingaben des Arbeitsplatzes; mehrere Dateien eines Themas werden aneinandergehaengt,
    vom Laengsschnitt und von der Trasse gilt die zuletzt uebernommene."""
    from .laengsschnitt import aus_tabelle

    def alle(thema: str) -> pd.DataFrame | None:
        """Alle Eingaben eines Themas; _quelle nennt die Eingabe (Name), aus der eine Zeile kommt."""
        teile = [pd.read_parquet(p).assign(_quelle=b.get("datei") or id) for id, b, p in ap.ergebnisse(thema)]
        return pd.concat(teile, ignore_index=True) if teile else None

    def letzte(thema: str) -> tuple[pd.DataFrame, dict] | None:
        e = ap.ergebnisse(thema)
        return (pd.read_parquet(e[-1][2]), e[-1][1]) if e else None

    d = Daten(trasse=(letzte("trasse") or (None,))[0], ringbau=alle("ringbau"), tbm=alle("tbm_sensoren"),
              bohrungen=alle("bohrungen"), bohrprofile=alle("bohrprofile"), sondierungen=alle("sondierungen"))
    d.flaechen = flaechen_laden(ap)
    from . import stuetzdruck as stz
    d.stuetzdruck = stz.laden(ap.wurzel)
    ls = letzte("laengsschnitt")
    if ls is not None:
        df, bericht = ls
        d.laengsschnitt = aus_tabelle(df, bericht.get("quelle_pdf") or {"art": "tabelle", "datei": bericht.get("datei")})
        unterste = d.laengsschnitt.quelle.get("unterste")
        if unterste and unterste not in d.laengsschnitt.namen:          # PDF: die Schicht unter der tiefsten Grenze
            from .laengsschnitt import Schicht
            d.laengsschnitt.schichten.append(Schicht(unterste, None))
    return d


@dataclass
class Auswertung:
    ringe: pd.DataFrame
    fenster: pd.DataFrame
    bohrungen: pd.DataFrame
    achse: Achse
    laengsschnitt: Laengsschnitt | Flaechenschnitt | None      # woher der Boden kommt (Linien, Flaechen, Bohrungen)
    unterkante: float | None
    bericht: dict = field(default_factory=dict)
    bohr: list = field(default_factory=list)          # die Bohrungen mit Schichten (fuer das Modell)
    sondierungen: pd.DataFrame = field(default_factory=pd.DataFrame)   # je Sondierung die Werte an der Ortsbrust
    sond: list = field(default_factory=list)          # die Sondierungen (fuer das Modell)


def _iqr(x: pd.Series) -> float:
    x = x.dropna()
    return float(x.quantile(0.75) - x.quantile(0.25)) if len(x) else math.nan


SIGNALE = ("vortrieb_aktiv", "ringbau_aktiv")


def _signal(tbm: pd.DataFrame, spalte: str) -> pd.Series | None:
    """Ein Zustandssignal als ja/nein/<NA>; None, wenn die Spalte fehlt oder leer ist."""
    if spalte not in tbm.columns or not tbm[spalte].notna().any():
        return None
    return tbm[spalte].astype("string")


def betriebsart_aus_signalen(tbm: pd.DataFrame) -> pd.Series | None:
    """Betriebsart je Datensatz aus den Signalen der Steuerung (docs/07 §1).

    Vortrieb aktiv und Ringbau nicht → vortrieb; Ringbau aktiv und Vortrieb nicht → ringbau; beide nicht → stillstand;
    beide aktiv → widerspruch (markiert, zaehlt nirgends). Fehlt ein Signal, gilt es als unbekannt: aus dem anderen
    allein folgt nur sein eigener Zustand, nie ein Stillstand. None ohne jedes Signal.
    """
    v, r = (_signal(tbm, s) for s in SIGNALE)
    if v is None and r is None:
        return None
    leer = pd.Series(pd.NA, index=tbm.index, dtype="string")
    v = leer if v is None else v
    r = leer if r is None else r
    art = leer.copy()
    art[(v == "ja") & (r != "ja").fillna(True)] = "vortrieb"
    art[(r == "ja") & (v != "ja").fillna(True)] = "ringbau"
    art[(v == "nein") & (r == "nein")] = "stillstand"
    art[(v == "ja") & (r == "ja")] = "widerspruch"
    return art


def _vortrieb(tbm: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """Nur die Datensaetze im Vortrieb (Regel genannt im Bericht).

    Reihenfolge: Spalte Betriebsart, sonst die Signale der Steuerung (Vortrieb aktiv / Ringbau aktiv), sonst
    Vortriebsgeschwindigkeit > 0. Datensaetze mit widerspruechlichen Signalen werden im Bericht gezaehlt, nicht genutzt.
    """
    if "betriebsart" in tbm.columns and tbm["betriebsart"].notna().any():
        return tbm[tbm["betriebsart"] == "vortrieb"], "Betriebsart = vortrieb"
    art = betriebsart_aus_signalen(tbm)
    if art is not None and (art == "vortrieb").any():
        regel = "Signal Vortrieb aktiv (und Ringbau nicht aktiv)"
        widerspruch = int((art == "widerspruch").sum())
        if widerspruch:
            regel += f"; {widerspruch} Datensätze mit Vortrieb und Ringbau zugleich aktiv nicht genutzt"
        return tbm[(art == "vortrieb").fillna(False).to_numpy()], regel
    if "vortriebsgeschwindigkeit" in tbm.columns:
        drin = pd.to_numeric(tbm["vortriebsgeschwindigkeit"], errors="coerce") > 0
        regel = "Vortriebsgeschwindigkeit > 0"
        if art is not None:                          # nur das Signal Ringbau: Ringbau zaehlt nie als Vortrieb
            drin &= (art != "ringbau").fillna(True).to_numpy()
            regel += " und Ringbau nicht aktiv"
        return tbm[drin], regel
    return tbm, "alle Datensätze (weder Betriebsart noch Vortriebsgeschwindigkeit)"


def kennzahlen(d: pd.DataFrame, flaeche: float | None) -> pd.DataFrame:
    """Kennzahlen je Datensatz: Penetration/Drehzahl abgeleitet, FPI, TPI, spezifische Energie der Rotation."""
    d = d.copy()
    v = pd.to_numeric(d.get("vortriebsgeschwindigkeit"), errors="coerce") if "vortriebsgeschwindigkeit" in d else None
    n = pd.to_numeric(d.get("schneidraddrehzahl"), errors="coerce") if "schneidraddrehzahl" in d else None
    p = pd.to_numeric(d.get("penetration"), errors="coerce") if "penetration" in d else None
    if p is None and v is not None and n is not None:
        p = (v / n.where(n > 0)).rename("penetration_abgeleitet")
        d["penetration_abgeleitet"] = p
    if n is None and v is not None and p is not None:
        d["drehzahl_abgeleitet"] = v / p.where(p > 0)
    if p is not None:
        pg = p.where(p >= P_MIN)
        if "vorschubkraft" in d:
            d["fpi"] = pd.to_numeric(d["vorschubkraft"], errors="coerce") / pg
        if "schneidraddrehmoment" in d:
            t = pd.to_numeric(d["schneidraddrehmoment"], errors="coerce")            # MNm
            d["tpi"] = t * 1000.0 / pg                                               # kNm/(mm/U)
            if flaeche:
                d["se_rot"] = 2 * math.pi * t / (flaeche * pg / 1000.0)               # MJ/m³
    return d


RING_REGELN = {"ring": "Spalte Ring der TBM-Daten", "station": "Station des Schneidrads",
               "zeit": "Zeit im Intervall Beginn Vortrieb – Ende Ringbau (Thema ringbau)"}


def _ohne_zone(t: pd.Series) -> pd.Series:
    """Zeit ohne Zone (Ortszeit), damit Logger und Ringliste vergleichbar sind."""
    t = pd.to_datetime(t, errors="coerce")
    return t.dt.tz_localize(None) if getattr(t.dt, "tz", None) is not None else t


def ring_intervalle(ringbau: pd.DataFrame | None) -> tuple[pd.DataFrame, list[str]]:
    """Je Ring das Intervall [beginn, ende] aus dem Thema ringbau (GT29): Beginn = Beginn Vortrieb, sonst Beginn
    Ringbau; Ende = Ende Ringbau, sonst Ende Vortrieb, sonst der Beginn des naechsten Rings. Ringe ohne Beginn und
    Intervalle mit Ende vor Beginn werden genannt und nicht genutzt."""
    leer = pd.DataFrame(columns=["ring", "beginn", "ende"])
    if ringbau is None or "ring" not in ringbau or not len(ringbau):
        return leer, []
    def erste(*namen: str) -> pd.Series:
        s = pd.Series(pd.NaT, index=ringbau.index, dtype="datetime64[ns]")
        for n in namen:
            if n in ringbau:
                s = s.fillna(_ohne_zone(ringbau[n]))
        return s
    iv = pd.DataFrame({"ring": pd.to_numeric(ringbau["ring"], errors="coerce"),
                       "beginn": erste("vortrieb_beginn", "ringbau_beginn"),
                       "ende": erste("ringbau_ende", "vortrieb_ende")}).dropna(subset=["ring"])
    iv = iv.drop_duplicates().sort_values("ring").reset_index(drop=True)
    if iv["beginn"].isna().all():
        return leer, []
    hinweise = []
    naechster = iv["beginn"].shift(-1).where(iv["ring"].shift(-1) == iv["ring"] + 1)    # nur der direkt folgende Ring
    ergaenzt = iv["ende"].isna() & naechster.notna()
    if ergaenzt.any():
        hinweise.append(f"{int(ergaenzt.sum())} Ringe ohne Ende: bis zum Beginn des nächsten Rings")
    iv["ende"] = iv["ende"].fillna(naechster)
    ohne = iv["beginn"].isna() | iv["ende"].isna()
    verkehrt = ~ohne & (iv["ende"] < iv["beginn"])
    if ohne.any():
        hinweise.append(f"{int(ohne.sum())} Ringe ohne Beginn oder Ende: keine Zuordnung über die Zeit")
    if verkehrt.any():
        hinweise.append(f"{int(verkehrt.sum())} Ringe mit Ende vor Beginn nicht genutzt: "
                        f"{iv.loc[verkehrt, 'ring'].astype(int).tolist()[:5]}")
    return iv[~ohne & ~verkehrt].reset_index(drop=True), hinweise


def _ring_nach_zeit(zeit: pd.Series, iv: pd.DataFrame) -> tuple[pd.Series, int, int]:
    """Ring je Datensatz ueber die Zeit. Liegt ein Datensatz in zwei Intervallen (ueberlappende Ringe), bleibt er ohne
    Ring; ebenso ausserhalb jedes Intervalls. Gibt (Ring, ausserhalb, in Ueberlappung) zurueck."""
    t = _ohne_zone(zeit).to_numpy("datetime64[ns]")
    iv = iv.sort_values(["beginn", "ende"]).reset_index(drop=True)
    b = iv["beginn"].to_numpy("datetime64[ns]")
    e = iv["ende"].to_numpy("datetime64[ns]")
    idx = np.searchsorted(b, t, side="right") - 1
    gueltig = (idx >= 0) & ~np.isnat(t)
    j = np.clip(idx, 0, max(len(iv) - 1, 0))
    drin = gueltig & (t <= e[j])
    # ein frueheres Intervall reicht ueber den Beginn dieses Rings hinaus und enthaelt t
    vorher = np.concatenate([[np.datetime64("NaT")], np.maximum.accumulate(e)[:-1]]) if len(e) else e
    doppelt = gueltig & (j > 0) & (t < vorher[j])
    ring = np.where(drin & ~doppelt, iv["ring"].to_numpy(float)[j], np.nan)
    return pd.Series(ring, index=zeit.index), int((~np.isnat(t) & ~drin).sum()), int(doppelt.sum())


def _ring_zuordnen(tbm: pd.DataFrame, ringe: pd.DataFrame, iv: pd.DataFrame | None = None, versatz: float = 0.0
                   ) -> pd.Series:
    """Ring je Datensatz: die Spalte Ring, sonst ueber die Station (Schneidrad im Bereich des Rings, ausserhalb ohne
    Ring), sonst ueber die Zeit in den Intervallen der Ringliste (iv aus ring_intervalle). versatz: vom Bezugspunkt der
    Station des Loggers zum Schneidrad, mit dem Vorzeichen der Richtung (GT49)."""
    if "ring" in tbm.columns and tbm["ring"].notna().any():
        return pd.to_numeric(tbm["ring"], errors="coerce")
    if "station" not in tbm.columns and iv is not None and "zeit" in tbm.columns:
        return _ring_nach_zeit(tbm["zeit"], iv)[0]
    s = pd.to_numeric(tbm.get("station"), errors="coerce").to_numpy()
    s = s + versatz                                                 # Bezugspunkt des Loggers → Schneidrad
    r = ringe.sort_values("station_schneidrad")
    mitte = r["station_schneidrad"].to_numpy()
    idx = np.searchsorted((mitte[1:] + mitte[:-1]) / 2, s)          # die naechste Ringmitte
    halb = (r["station_bis"] - r["station_von"]).to_numpy()[idx] / 2
    if not np.all(halb > 0):
        halb = np.full(len(s), np.median(np.diff(mitte)) / 2 if len(mitte) > 1 else np.inf)
    drin = np.isfinite(s) & (np.abs(s - mitte[idx]) <= 1.2 * halb)  # etwas Spiel zwischen vermessenen Ringmitten
    return pd.Series(r["ring"].to_numpy()[idx], index=tbm.index).where(drin)


def _wechsel(ls: Laengsschnitt, achse: Achse, radius: float, unterkante: float, schwelle: float,
             von: float, bis: float) -> tuple[np.ndarray, np.ndarray]:
    """Stationen, an denen die vorherrschende Schicht an der Ortsbrust wechselt (Raster 0,5 m)."""
    s = np.arange(von, bis + 0.5, 0.5)
    z = achse.hoehe(s)
    einheiten = np.array([vorherrschend(ls.ortsbrust(si, zi, radius, unterkante), schwelle) if np.isfinite(zi) else ""
                          for si, zi in zip(s, z)])
    wechsel = s[1:][einheiten[1:] != einheiten[:-1]] - 0.25
    return wechsel, einheiten


def _interpolation_bericht(fenster: pd.DataFrame, haupt: float, korridor: float | None) -> dict:
    """Wie oft die Interpolation ohne die Bohrung die beobachtete Schicht trifft (Referenzfenster der Hauptbreite);
    korridor_m None: zwischen allen Bohrungen."""
    if not len(fenster) or "interpolation_einheit" not in fenster:
        return {"korridor_m": korridor, "fenster": 0}
    f = fenster[(fenster["halbbreite"] == haupt) & (fenster["ausschluss"] == "") & (fenster["interpolation_einheit"] != "")]
    gleich = int((f["interpolation_einheit"] == f["ortsbrust_einheit"]).sum())
    return {"korridor_m": korridor, "regel": "linear zwischen den beiden Nachbarbohrungen ohne die Bohrung",
            "fenster": int(len(f)), "gleich_beobachtung": gleich}


def _guete(tbm: pd.DataFrame, vt: pd.DataFrame) -> list[str]:
    """Was in den TBM-Daten zweifelhaft ist und trotzdem in die Ringwerte eingeht, mit Anzahl (GT50)."""
    out = []
    if "_pruefung" in vt:
        marken = vt["_pruefung"].dropna().astype(str)
        marken = marken[marken.str.strip() != ""]
        je = Counter(m.split("=")[0].strip() for t in marken for m in t.split(";") if m.strip())
        je.pop("zeitzone:zeit", None)
        if je:
            betroffen = int(sum(any(m.split("=")[0].strip() in je for m in t.split(";")) for t in marken))
            out.append(f"{betroffen} Datensätze im Vortrieb mit Markierung ({', '.join(f'{k} {n}×' for k, n in je.most_common(5))}): "
                       "Werte außerhalb des Bereichs gehen in die Ringwerte ein, nicht lesbare fehlen")
    if {"zeit", "_quelle"} <= set(tbm.columns):
        t = tbm.dropna(subset=["zeit"])
        je_zeit = t.groupby("zeit")["_quelle"].nunique()
        doppelt = je_zeit.index[je_zeit > 1]
        if len(doppelt):
            namen = ", ".join(map(str, t.loc[t["zeit"].isin(doppelt), "_quelle"].unique()[:4]))
            out.append(f"{len(doppelt)} Zeitpunkte der TBM-Daten stehen in mehreren Dateien ({namen}): sie zählen mehrfach")
        if "_pruefung" in t:
            zone = t["_pruefung"].astype("string").str.contains("zeitzone:zeit", regex=False).fillna(False).astype(bool)
            je_datei = zone.groupby(t["_quelle"]).mean()
            mit, ohne = je_datei.index[je_datei > 0], je_datei.index[je_datei == 0]
            if len(mit) and len(ohne):
                out.append(f"TBM-Daten mit Zeitzone (als UTC geführt: {', '.join(map(str, mit[:3]))}) neben Dateien ohne "
                           f"Zeitzone ({', '.join(map(str, ohne[:3]))}): die Zeiten können um 1–2 h versetzt sein")
    return out


def _fuer_lage(tbm: pd.DataFrame | None) -> pd.DataFrame | None:
    """Datensaetze, aus denen die Lage der Ringe folgt: die im Vortrieb, ihr Median ist die Mitte des gefahrenen Rings.
    Im Stillstand danach steht die Maschine am Ende des Rings. Ringe ohne Vortrieb behalten alle ihre Datensaetze."""
    if tbm is None or not len(tbm) or "ring" not in tbm.columns:
        return tbm
    vt = _vortrieb(tbm)[0]
    return pd.concat([vt, tbm[~tbm["ring"].isin(vt["ring"].dropna().unique())]]) if len(vt) else tbm


def _geo_quelle(ringe: pd.DataFrame, fenster: pd.DataFrame) -> pd.Series:
    """Die Einheit eines Rings kommt aus dem Laengsschnitt. Beobachtet ist sie nur im Referenzfenster einer Bohrung, die
    dieselbe Einheit zeigt; sonst bliebe eine Prognose als Beobachtung stehen (GT17, GT49)."""
    je = fenster.drop_duplicates("fenster_id").set_index("fenster_id")["ortsbrust_einheit"] if len(fenster) else pd.Series(dtype=object)
    gleich = (ringe["fenster_id"] != "") & (ringe["fenster_id"].map(je) == ringe["ortsbrust_einheit"])
    return ringe["geo_quelle"].mask(gleich, "beobachtung")


def _unter_endteufe(ringe: pd.DataFrame, bohr: list, radius: float) -> int | None:
    """Ringe, deren Sohle unter den Endteufen der Bohrungen liegt: dort hat keine Bohrung den ganzen Boden der
    Ortsbrust gesehen (GT51). None ohne Bohrprofil."""
    enden = bh.endteufenlinie(bohr)
    if enden is None:
        return None
    sohle = ringe["achse_hoehe"].to_numpy(dtype=float) - radius
    return int(np.sum(sohle < np.interp(ringe["station_schneidrad"].to_numpy(dtype=float), enden.station, enden.hoehe) - 1e-6))


def auswerten(projekt: Projekt, d: Daten) -> Auswertung:
    hinweise: list[str] = []
    radius = projekt.radius
    if not radius:
        raise ValueError("im Projekt fehlt der Ausbruchdurchmesser")
    schwelle = float(projekt.param("dominanz")) / 100
    # --- Ringnummer und Tunnelmeter der TBM-Daten gegen den gefahrenen Weg (GT47d) ----------------------------------
    tbm, uhr_bericht = d.tbm, None
    if tbm is not None and len(tbm) and projekt.param("ringnummer_pruefen") == "ja":
        tbm, uhr_bericht, h = ru.pruefen(tbm, projekt.wert("ringbreite"), projekt.richtung)
        hinweise += h
    d = replace(d, tbm=tbm)
    # --- Lage der Ringe und Achse ---------------------------------------------------------------------------------
    from .achse import grundriss_aus_ringen, grundriss_aus_trasse
    ringe, ringquelle, h = ringlage(projekt, d.ringbau, _fuer_lage(d.tbm), grundriss_aus_trasse(d.trasse))
    hinweise += h
    achse = achse_bauen(projekt, d.laengsschnitt, d.trasse, ringe, ringquelle)
    hinweise += achse.hinweise
    if achse.grundriss is None:                    # keine Trasse: Bohrungen auf die vermessenen Ringmitten (GT47c)
        achse.grundriss, h = grundriss_aus_ringen(d.ringbau, ringe)
        hinweise += h
    ringe = ringe.copy()
    ringe["ring"] = ringe["ring"].astype(int)
    b = float(projekt.wert("ringbreite", 0.0) or 0.0)
    ab = float(projekt.wert("abstand_schneidrad_ringbau", 0.0) or 0.0)
    ringe["station_von"] = ringe["station_ring"] - b / 2
    ringe["station_bis"] = ringe["station_ring"] + b / 2
    ringe["station_schneidrad"] = ringe["station_ring"] + projekt.richtung * ab
    if not ab:
        hinweise.append("Abstand Schneidrad–Ringbau nicht angegeben: Boden an der Station des Rings bestimmt")
    erster = int(ringe["ring"].min())
    anlauf = int(projekt.param("anlaufphase_ringe"))
    ringe["anlaufphase"] = np.where(ringe["ring"] < erster + anlauf, "ja", "nein")
    # --- Maschinenwerte -------------------------------------------------------------------------------------------
    regel = "keine TBM-Daten"
    ring_regel = None
    werte_spalten: list[str] = []
    iv = None
    stuetz_bericht = None
    vt = None
    if d.tbm is not None and len(d.tbm):
        spalten = set(d.tbm.columns)
        if "ring" in spalten and d.tbm["ring"].notna().any():
            ring_regel = "ring"
        elif "station" in spalten:
            ring_regel = "station"
        elif "zeit" in spalten:
            iv, h = ring_intervalle(d.ringbau)
            hinweise += h
            ring_regel = "zeit" if len(iv) else None
    if d.tbm is not None and len(d.tbm) and ring_regel is None:
        hinweise.append("TBM-Daten ohne Ring und ohne Station und keine Ringliste mit Zeiten: keinem Ring zuzuordnen")
    elif d.tbm is not None and len(d.tbm):
        vt, regel = _vortrieb(d.tbm)
        hinweise += _guete(d.tbm, vt)
        vt = kennzahlen(vt, projekt.ortsbrustflaeche)
        if ring_regel == "zeit":
            zr, ausserhalb, doppelt = _ring_nach_zeit(vt["zeit"], iv)
            vt = vt.assign(_ring=zr)
            if ausserhalb:
                hinweise.append(f"{ausserhalb} Datensätze im Vortrieb außerhalb jedes Ringintervalls: ohne Ring")
            if doppelt:
                hinweise.append(f"{doppelt} Datensätze im Vortrieb in überlappenden Ringintervallen: ohne Ring")
        else:
            vt = vt.assign(_ring=_ring_zuordnen(vt, ringe, versatz=projekt.richtung * float(
                projekt.wert("abstand_schneidrad_station", 0.0) or 0.0)))
            ohne_ring = int(vt["_ring"].isna().sum())
            if ohne_ring:
                hinweise.append(f"{ohne_ring} Datensätze im Vortrieb ohne Ring: " + (
                    "der Logger hat dort keine Ringnummer" if ring_regel == "ring" else
                    "Station fehlt oder liegt außerhalb der Ringe") + ", nicht ausgewertet")
        vt = vt.dropna(subset=["_ring"])
        if d.stuetzdruck:                                  # Stuetzdruck an der Firste je Datensatz (GT41)
            from . import stuetzdruck as stz
            vt, h, stuetz_bericht = stz.firste(vt, d.stuetzdruck, radius)
            hinweise += h
            vt, h, haltung = stz.abweichung(vt, ringe, d.stuetzdruck, radius)     # Haltung des Drucks (GT47)
            hinweise += h
            stuetz_bericht["haltung"] = haltung
        zahlen = [c for c in vt.columns if not c.startswith("_") and c not in ("ring", "station", "zeit")
                  and pd.api.types.is_numeric_dtype(vt[c])]
        g = vt.groupby(vt["_ring"].astype(int))
        agg = pd.DataFrame({"datensaetze_vortrieb": g.size()})
        for c in zahlen:
            agg[f"{c}_median"] = g[c].median()
            agg[f"{c}_iqr"] = g[c].agg(_iqr)
            werte_spalten.append(c)
        if "zeit" in vt.columns:
            agg["vortrieb_beginn"] = g["zeit"].min()
            agg["vortrieb_ende"] = g["zeit"].max()
        ringe = ringe.merge(agg, left_on="ring", right_index=True, how="left")
        if d.stuetzdruck:
            band = stz.band_je_ring(vt, ringe, d.stuetzdruck)
            if len(band.columns):
                ringe = ringe.merge(band, left_on="ring", right_index=True, how="left")
                stuetz_bericht["band_bereiche"] = len(d.stuetzdruck["band"])
            haltung = stz.haltung_je_ring(vt, ringe, d.stuetzdruck)
            if len(haltung.columns):
                ringe = ringe.merge(haltung, left_on="ring", right_index=True, how="left")
        ohne = sorted(set(agg.index) - set(ringe["ring"]))
        if ohne:
            hinweise.append(f"{len(ohne)} Ringe nur in den TBM-Daten (nicht in der Lage der Ringe): {ohne[:5]}…")
    if "datensaetze_vortrieb" not in ringe:
        ringe["datensaetze_vortrieb"] = 0
    ringe["datensaetze_vortrieb"] = ringe["datensaetze_vortrieb"].fillna(0).astype(int)
    # --- Boden an der Ortsbrust -----------------------------------------------------------------------------------
    ls = d.laengsschnitt
    if d.flaechen is not None:                     # Flaechen uebernommen: sie geben den Boden, die Linien die Achse
        ls = d.flaechen
        hinweise.append("Boden aus den farbigen Flächen des Längsschnitts" + (
            f" ({d.flaechen.quelle.get('datei')}, Seite {d.flaechen.quelle.get('seite')})"
            if d.flaechen.quelle.get("datei") else ""))
        offen = [ls.name_der_farbe(k) for k in ls.offen()]
        if offen:
            hinweise.append(f"Flächen ohne bestätigten Namen aus der Legende: {', '.join(offen)}")
    bohr = bh.lesen(d.bohrungen, d.bohrprofile, achse)
    lagen = [achse.grundriss.lage(*x.koordinaten) for x in bohr if x.koordinaten and achse.grundriss is not None]
    weit = [abs(x[1]) for x in lagen if x is not None]
    if len(weit) >= 3 and min(weit) > 200:
        hinweise.append(f"alle {len(weit)} Bohrungen mit Koordinaten liegen über {min(weit):.0f} m neben der Achse: "
                        "Bezugssystem der Koordinaten prüfen (z. B. UTM gegen Gauß-Krüger)")
    if ls is None and bohr:
        s_min = float(ringe["station_schneidrad"].min()) - 50
        s_max = float(ringe["station_schneidrad"].max()) + 50
        ls = bh.laengsschnitt_aus_bohrungen(bohr, (s_min, s_max))
        if ls is not None:
            hinweise += ls.hinweise
            weit_weg = [x for x in bohr if x.schichten and x.versatz is not None
                        and abs(x.versatz) > float(projekt.param("max_versatz"))]
            if weit_weg:                       # sie bauen den Schnitt mit, sind aber keine Referenz (GT17, GT50)
                hinweise.append(f"{len(weit_weg)} Bohrungen über {float(projekt.param('max_versatz')):g} m neben der Achse bauen "
                                "den Längsschnitt mit auf (sie sind keine Referenz): "
                                + ", ".join(f"{x.id} {abs(x.versatz):.0f} m" for x in sorted(weit_weg, key=lambda x: -abs(x.versatz))[:4]))
    # Gefahrene Lage (GT47): Achshoehe und Versatz der Bohrungen an der wirklichen statt an der geplanten Achse. Die
    # Sondierungen uebernehmen den Versatz ihrer Bohrung und sind damit schon korrigiert.
    nav, nav_bericht = None, None
    if projekt.param("navigation") == "ja":
        nav = nv.bestimmen(ringe, d.ringbau, projekt.richtung,
                           vorzeichen_h=float(projekt.param("navigation_vorzeichen_h")),
                           vorzeichen_v=float(projekt.param("navigation_vorzeichen_v")))
    if nav is not None:
        hinweise += nav.hinweise
        hoehe = nv.auf_achse(nav, achse)
        nav_bericht = nv.bericht(nav, nv.auf_objekte(nav, bohr), hoehe)
    s_c = ringe["station_schneidrad"].to_numpy()
    z_c = achse.hoehe(s_c)
    unterkante = None
    if ls is not None and ls.klasse == "interpretation":       # aus Bohrungen gebaut: der Schnitt kennt die Achse nicht
        unterkante = ls.unterkante_vorschlag(radius, float(np.nanmin(z_c)) if np.isfinite(z_c).any() else None)
    elif ls is not None:
        unterkante = ls.unterkante_vorschlag(radius)
    ringe["achse_hoehe"] = np.round(z_c, 3)
    wechsel = np.array([])
    if ls is not None:
        anteile = [ls.ortsbrust(s, z, radius, unterkante) if np.isfinite(z) else {} for s, z in zip(s_c, z_c)]
        namen = list(dict.fromkeys(n for a in anteile for n in a))
        for n in namen:
            ringe[f"ortsbrust_anteil[{n}]"] = [round(100 * a.get(n, 0.0), 2) for a in anteile]
        ringe["ortsbrust_einheit"] = [vorherrschend(a, schwelle) for a in anteile]
        wechsel, _ = _wechsel(ls, achse, radius, unterkante, schwelle, float(s_c.min()) - 20, float(s_c.max()) + 20)
        ringe["abstand_grenze"] = [round(float(np.min(np.abs(wechsel - s))), 2) if len(wechsel) else math.nan
                                   for s in s_c]
        ringe["geo_quelle"] = ls.klasse
    else:
        hinweise.append("kein Längsschnitt und keine Bohrprofile: kein Boden an der Ortsbrust")
    # --- Bohrungen und Fenster ------------------------------------------------------------------------------------
    bh.ortsbrust(bohr, achse, radius, schwelle, ls, unterkante)
    # Sondierungen (docs/07 §5): Messwerte an der Ortsbrust; ohne Schichten keine Bohrung, also kein Fenster
    sond = sd.lesen(d.sondierungen, bohr)
    sd.ortsbrust(sond, achse, radius)
    nur_sondierung = {s.id for s in sond} - {x.id for x in bohr if x.schichten}
    if nur_sondierung:
        hinweise.append(f"{len(nur_sondierung)} Sondierungen ohne Schichten: kein Bohrungsfenster, als Kontext ausgewertet")
    mit_station = [x for x in bohr if x.station is not None and x.id not in nur_sondierung]
    if mit_station:
        st = np.array([x.station for x in mit_station])
        idx = np.argmin(np.abs(s_c[:, None] - st[None, :]), axis=1)
        ringe["naechste_bohrung"] = [mit_station[i].id for i in idx]
        ringe["abstand_bohrung"] = np.round(np.abs(s_c - st[idx]), 2)
    fenster_zeilen = []
    breiten = [float(projekt.param("fenster_halbbreite"))] + [float(x) for x in projekt.param("fenster_kontrolle")]
    haupt = breiten[0]
    ringe["fenster_id"] = ""
    max_versatz = float(projekt.param("max_versatz"))
    min_ringe = int(projekt.param("min_ringe"))
    # Interpolation ohne die Bohrung (GT47): die Schichten linear zwischen ihren beiden Nachbarn, wie eine statische
    # Berechnung zwischen Bohrungen interpoliert; unabhaengige Baseline fuer GroundML. Standard: alle Bohrungen, wie im
    # Laengsschnitt, damit die Baseline nicht vom Grenzwert des Versatzes der Referenz abhaengt
    breite_ip = float(projekt.param("interpolation_korridor")) or math.inf
    korridor = [x for x in mit_station if x.schichten and (x.versatz is None or abs(x.versatz) <= breite_ip)]
    interpolation = {x.id: bh.interpolation_ohne(x, korridor, radius, schwelle) for x in mit_station if x.anteile}
    # Ring: naechste Sondierung (Versatz in der Grenze) und ihr q_c an der Ortsbrust, wenn sie im Fenster liegt
    nah = [x for x in sond if x.station is not None and (x.versatz is None or abs(x.versatz) <= max_versatz)]
    if nah:
        st_s = np.array([x.station for x in nah])
        i_s = np.argmin(np.abs(s_c[:, None] - st_s[None, :]), axis=1)
        ringe["sondierung_naechste"] = [nah[i].id for i in i_s]
        ringe["abstand_sondierung"] = np.round(np.abs(s_c - st_s[i_s]), 2)
        ringe["spitzenwiderstand_ortsbrust"] = [
            nah[i].ortsbrust["spitzenwiderstand"][0] if abs(s - nah[i].station) <= haupt + 1e-9
            and "spitzenwiderstand" in nah[i].ortsbrust else math.nan for s, i in zip(s_c, i_s)]
    for x in mit_station:
        for w in dict.fromkeys(breiten):
            fid = f"{x.id}±{w:g}"
            drin = ringe[np.abs(ringe["station_schneidrad"] - x.station) <= w + 1e-9]
            gueltig = drin[(drin["anlaufphase"] == "nein") & (drin["datensaetze_vortrieb"] > 0)]
            gruende = []
            versatz_grund = []
            if x.versatz is not None and abs(x.versatz) > max_versatz:
                versatz_grund.append(f"Versatz {abs(x.versatz):.1f} m > {max_versatz:g} m")
            if x.station_unsicher is not None and x.station_unsicher > w:
                gruende.append(f"Station unsicher (±{x.station_unsicher:g} m > {w:g} m)")
            if len(wechsel) and np.any(np.abs(wechsel - x.station) <= w):
                gruende.append("Schichtgrenze im Fenster")
            if not x.anteile:
                gruende.append("kein Boden an der Ortsbrust der Bohrung")
            elif x.ueberlappung and sum(x.anteile.values()) > 1.001:       # zwei Schichten am selben Ort: kein Befund
                gruende.append("Schichten der Bohrung überlappen sich an der Ortsbrust")
            elif not bh.beschreibt_ortsbrust(x, schwelle):
                # endet die Bohrung ueber der Sohle, beobachtet sie nur einen Teil der Ortsbrust: reicht der Teil
                # nicht fuer die Vorherrschaft, waere die Bezugseinheit kein Befund
                gruende.append(f"Bohrung erfasst nur {max(0.0, 100 * (1 - x.anteile['unter Endteufe'])):.0f} % der Ortsbrust")
            if len(drin) and (drin["anlaufphase"] == "ja").all():
                gruende.append("Anlaufphase")
            if len(gueltig) < min_ringe:
                gruende.append(f"{len(gueltig)} gültige Ringe < {min_ringe}")
            ohne_versatz = list(gruende)                  # fuer die Versatzstudie (GroundML ML29): alles ausser Versatz
            gruende = versatz_grund + gruende
            ip_einheit, ip_ids, ip_abstand = interpolation.get(x.id, ("", [], None))
            zeile = {"fenster_id": fid, "bohrung_id": x.id, "station": x.station, "station_unsicher": x.station_unsicher,
                     "versatz": x.versatz,
                     "halbbreite": w, "ringe": ", ".join(str(r) for r in drin["ring"]),
                     "ringe_gueltig": len(gueltig), "ausschluss": "; ".join(gruende),
                     "ausschluss_ohne_versatz": "; ".join(ohne_versatz),
                     "interpolation_einheit": ip_einheit, "interpolation_bohrungen": " | ".join(ip_ids),
                     "interpolation_abstand": ip_abstand if ip_abstand is not None else math.nan,
                     "versatz_bekannt": "ja" if x.versatz is not None else "nein",
                     "ortsbrust_einheit": x.einheit, "laengsschnitt_einheit": x.laengsschnitt_einheit,
                     **{f"ortsbrust_anteil[{k}]": round(100 * v, 2) for k, v in x.anteile.items()}}
            if sond:                                  # Kontext: Sondierungen im Fenster, aendern die Referenz nicht
                kontext = sd.im_bereich(sond, x.station, w, max_versatz)
                qc = [k.ortsbrust["spitzenwiderstand"][0] for k in kontext if "spitzenwiderstand" in k.ortsbrust]
                zeile["sondierungen_kontext"] = ", ".join(k.id for k in kontext)
                zeile["spitzenwiderstand_ortsbrust"] = float(np.median(qc)) if qc else math.nan
            for c in werte_spalten:
                m = gueltig[f"{c}_median"].dropna() if f"{c}_median" in gueltig else pd.Series(dtype=float)
                zeile[f"{c}_median"] = float(m.median()) if len(m) else math.nan
                zeile[f"{c}_iqr"] = _iqr(m)
            fenster_zeilen.append(zeile)
            if w == haupt and not gruende:
                ringe.loc[gueltig.index, "fenster_id"] = fid
    fenster = pd.DataFrame(fenster_zeilen)
    if "geo_quelle" in ringe:
        ringe["geo_quelle"] = _geo_quelle(ringe, fenster)
        anders = ringe.loc[(ringe["fenster_id"] != "") & (ringe["geo_quelle"] != "beobachtung"), "fenster_id"].unique()
        if len(anders):
            hinweise.append(f"{len(anders)} Referenzfenster, in denen Längsschnitt und Bohrung nicht dieselbe Einheit zeigen: "
                            f"dort bleibt die Einheit der Ringe die des Längsschnitts ({', '.join(anders[:5])})")
    if not mit_station:
        hinweise.append("keine Bohrung mit Station: keine Bohrungsfenster")
    ringe = ringe.sort_values("ring").reset_index(drop=True)
    bericht = {
        "profil": "groundtunnel-auswertung/0.1",
        "ringe": int(len(ringe)), "lage_der_ringe": ringquelle, "achshoehe": achse.quelle_hoehe,
        "vortrieb_regel": regel, "ring_regel": RING_REGELN.get(ring_regel) if ring_regel else None, "boden": (ls.quelle.get("art", "tabelle") if ls else None),
        "boden_legende": ls.legende if isinstance(ls, Flaechenschnitt) else None,
        "boden_klasse": ls.klasse if ls else None, "schichten": ls.namen if ls else [],
        "unterkante": unterkante, "bohrungen": len(bohr) - len(nur_sondierung), "bohrungen_mit_station": len(mit_station),
        "sondierungen": len(sond),
        "sondierungen_an_der_ortsbrust": sum(1 for x in sond if x.ortsbrust),
        "fenster": {f"±{w:g}": {"gesamt": int((fenster["halbbreite"] == w).sum()) if len(fenster) else 0,
                                "referenz": int(((fenster["halbbreite"] == w) & (fenster["ausschluss"] == "")).sum())
                                if len(fenster) else 0,
                                # ohne die Versatzgrenze waeren so viele Referenz (Versatzstudie, GroundML ML29)
                                "ohne_versatzgrenze": int(((fenster["halbbreite"] == w)
                                                           & (fenster["ausschluss_ohne_versatz"] == "")).sum())
                                if len(fenster) else 0} for w in dict.fromkeys(breiten)},
        "interpolation": _interpolation_bericht(fenster, haupt, breite_ip if math.isfinite(breite_ip) else None),
        "navigation": nav_bericht,
        "ringuhr": uhr_bericht,
        "ringe_unter_endteufe": _unter_endteufe(ringe, bohr, radius),
        "ringe_im_fenster": int((ringe["fenster_id"] != "").sum()),
        "parameter": {k: projekt.param(k) for k in ("fenster_halbbreite", "fenster_kontrolle", "max_versatz",
                                                    "min_ringe", "dominanz", "anlaufphase_ringe",
                                                    "interpolation_korridor", "navigation",
                                                    "navigation_vorzeichen_h", "navigation_vorzeichen_v",
                                                    "ringnummer_pruefen")},
        "hinweise": hinweise,
    }
    if stuetz_bericht is not None:
        bericht["stuetzdruck"] = stuetz_bericht
    return Auswertung(ringe, fenster, bh.tabelle(bohr), achse, ls, unterkante, bericht, bohr, sd.tabelle(sond), sond)
