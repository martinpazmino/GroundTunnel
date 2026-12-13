"""Maschinenberichte je Vortrieb (PDF) lesen → Ringliste fuer das Thema ringbau (GT36).

Viele Steuerungen schreiben je Vortrieb (Hub) einen Bericht mit fester Gestalt: Nummer, Beginn und Ende, Dauern von
Vortrieb, Ringbau und Stillstand, dazu Werte je Ring. Genau das fehlt Datenloggern, die nur die Zeit haben. Ein Leser
kennt eine Gestalt: er erkennt sie an der ersten Seite und liest Feld fuer Feld mit Herkunft (Datei, Seite, Feld).

Gelesen wird die Textebene (kein OCR, wie E3 in GroundModel). Fehlwerte (−1, ---, n/a) bleiben leer und werden
markiert; ein Bericht von wenigen Sekunden (Test der Steuerung) wird markiert, nicht entfernt (GT9). Die Nummer des
Berichts ist nur dann der Ring, wenn das Projekt es sagt (`nummer_ist_ring`, sonst mit `versatz`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd

FEHLWERTE = {"-1", "-1.0", "-1,0", "---", "--", "n/a", "na", "nan", "-"}
KURZ_S = 300.0               # ein Vortrieb unter 5 min: vermutlich ein Test der Steuerung


@dataclass
class Gestalt:
    """Eine Berichtsgestalt: Erkennungsmerkmal und die Beschriftungen je Feld (die erste passende gilt)."""
    name: str
    erkennung: tuple[str, ...]                        # alle muessen auf Seite 1 stehen (ohne Gross/klein)
    felder: dict[str, tuple[str, ...]]
    zeitformate: tuple[str, ...] = ("%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M",
                                    "%d/%m/%Y %H:%M:%S", "%m/%d/%Y %H:%M:%S")
    dauern_in: str = "min"                             # min oder h:mm


VORTRIEBSBERICHT_EN = Gestalt(
    name="advance-report-en",
    erkennung=("advance report",),
    felder={
        "nummer": ("Advance No.", "Advance number", "Advance no", "Stroke No.", "Report No."),
        "ring": ("Ring No.", "Ring number", "Ring"),
        "beginn": ("Advance start", "Start of advance", "Start"),
        "ende": ("Advance end", "End of advance", "End"),
        "vortrieb_ende": ("Excavation end", "End of excavation"),
        "ringbau_beginn": ("Ring build start", "Start of ring build"),
        "dauer_vortrieb": ("Excavation time", "Duration excavation", "Boring time"),
        "dauer_ringbau": ("Ring build time", "Duration ring build", "Ring erection time"),
        "dauer_stillstand": ("Standstill time", "Stop time", "Downtime"),
        "penetration_mittel": ("Penetration (average)", "Average penetration", "Mean penetration"),
        "vortrieb_laenge": ("Advance length", "Stroke length"),
    })
GESTALTEN = [VORTRIEBSBERICHT_EN]


@dataclass
class Bericht:
    datei: str
    gestalt: str
    werte: dict[str, object] = field(default_factory=dict)
    herkunft: dict[str, str] = field(default_factory=dict)         # Feld → "Seite n: Beschriftung"
    zweifel: list[str] = field(default_factory=list)


def _seiten(daten: bytes) -> list[str]:
    import fitz
    with fitz.open(stream=daten, filetype="pdf") as doc:
        return [s.get_text("text") for s in doc]


def gestalt_erkennen(seite1: str) -> Gestalt | None:
    t = seite1.lower()
    return next((g for g in GESTALTEN if all(e in t for e in g.erkennung)), None)


def _zeile_suchen(seiten: list[str], beschriftungen: tuple[str, ...]) -> tuple[str, int, str] | None:
    """(Wert, Seite, Beschriftung): 'Beschriftung: Wert' oder 'Beschriftung  Wert' auf einer Zeile, sonst der Wert in
    der naechsten Zeile (Tabellen, die PyMuPDF zeilenweise ausgibt)."""
    for b in beschriftungen:
        # nach der Beschriftung (und einer Einheit in [ ]) ein ':' oder '=', oder ein Wert, der mit einer Ziffer oder
        # einem Strich beginnt, oder nichts (Wert in der naechsten Zeile): 'Ring' liest so nie 'Ring build time'
        muster = re.compile(rf"^\s*{re.escape(b)}\s*(?:\[[^\]]*\])?\s*(?:[:=]\s*(.*?)|\s([-\d].*?)|)\s*$", re.I)
        for n, text in enumerate(seiten, 1):
            zeilen = text.splitlines()
            for i, z in enumerate(zeilen):
                m = muster.match(z)
                if not m:
                    continue
                wert = m.group(1) or m.group(2) or ""
                if not wert and i + 1 < len(zeilen):
                    wert = zeilen[i + 1].strip()
                return wert, n, b
    return None


def _zeit(wert: str, g: Gestalt) -> datetime | None:
    for f in g.zeitformate:
        v = pd.to_datetime(wert.strip(), format=f, errors="coerce")
        if not pd.isna(v):
            return v.to_pydatetime()
    return None                                       # der Aufrufer markiert nicht_lesbar


def _zahl(wert: str) -> float | None:
    s = wert.strip().split()[0] if wert.strip() else ""
    s = s.replace(",", ".") if s.count(",") == 1 and "." not in s else s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def _dauer_min(wert: str, g: Gestalt) -> float | None:
    m = re.fullmatch(r"\s*(\d+):(\d{2})(?::(\d{2}))?\s*(?:h)?\s*", wert)
    if m:
        return int(m[1]) * 60 + int(m[2]) + (int(m[3]) / 60 if m[3] else 0)
    z = _zahl(wert)
    return None if z is None else (z * 60 if g.dauern_in == "h" else z)


def lesen(daten: bytes, datei: str) -> Bericht | None:
    """Einen Bericht lesen; None, wenn keine bekannte Gestalt (oder keine Textebene)."""
    seiten = _seiten(daten)
    if not seiten:
        return None
    g = gestalt_erkennen(seiten[0])
    if g is None:
        return None
    b = Bericht(datei=datei, gestalt=g.name)
    for feld, beschriftungen in g.felder.items():
        t = _zeile_suchen(seiten, beschriftungen)
        if t is None:
            continue
        roh, seite, beschriftung = t
        b.herkunft[feld] = f"Seite {seite}: {beschriftung}"
        if roh.strip().lower() in FEHLWERTE:
            b.zweifel.append(f"fehlwert:{feld}")
            continue
        if feld in ("beginn", "ende", "vortrieb_ende", "ringbau_beginn"):
            v = _zeit(roh, g)
        elif feld.startswith("dauer_"):
            v = _dauer_min(roh, g)
        elif feld in ("nummer", "ring"):
            z = _zahl(roh)
            v = int(z) if z is not None and float(z).is_integer() else None
        else:
            v = _zahl(roh)
        if v is None:
            b.zweifel.append(f"nicht_lesbar:{feld}={roh[:30]}")
        else:
            b.werte[feld] = v
    w = b.werte
    if "beginn" in w and "ende" in w:
        s = (w["ende"] - w["beginn"]).total_seconds()
        if s < 0:
            b.zweifel.append("ende_vor_beginn")
        elif s < KURZ_S:
            b.zweifel.append("kurz")
    for feld in ("nummer", "beginn", "ende"):
        if feld not in w and not any(z.endswith(feld) or f":{feld}" in z for z in b.zweifel):
            b.zweifel.append(f"fehlt:{feld}")
    return b


def ringliste(berichte: list[Bericht], *, nummer_ist_ring: bool = False, versatz: int | None = None) -> pd.DataFrame:
    """Eine Zeile je Bericht, sortiert nach Beginn: Ring (aus dem Feld Ring; sonst Nummer, wenn nummer_ist_ring, oder
    Nummer + versatz), Bericht Nr, Vortrieb Beginn, Vortrieb Ende, Ringbau Beginn, Ringbau Ende, Dauern [min], Werte,
    Datei, Herkunft, Zweifel. Vortrieb Ende und Ringbau Beginn nur, wenn der Bericht sie nennt (nie aus Dauern
    erfunden); doppelte Ringe werden markiert."""
    zeilen = []
    for b in berichte:
        w = b.werte
        ring = w.get("ring")
        if ring is None and "nummer" in w and (nummer_ist_ring or versatz is not None):
            ring = w["nummer"] + (versatz or 0)
        zeilen.append({"Ring": ring, "Bericht Nr": w.get("nummer"), "Vortrieb Beginn": w.get("beginn"),
                       "Vortrieb Ende": w.get("vortrieb_ende"), "Ringbau Beginn": w.get("ringbau_beginn"),
                       "Ringbau Ende": w.get("ende"), "Dauer Vortrieb [min]": w.get("dauer_vortrieb"),
                       "Dauer Ringbau [min]": w.get("dauer_ringbau"), "Dauer Stillstand [min]": w.get("dauer_stillstand"),
                       "Penetration Mittel [mm/U]": w.get("penetration_mittel"),
                       "Vortriebslänge [mm]": w.get("vortrieb_laenge"), "Datei": b.datei, "Gestalt": b.gestalt,
                       "Herkunft": "; ".join(f"{k}={v}" for k, v in b.herkunft.items()),
                       "Zweifel": list(b.zweifel)})
    df = pd.DataFrame(zeilen)
    if df.empty:
        return df
    df = df.sort_values("Vortrieb Beginn", kind="stable", na_position="last").reset_index(drop=True)
    doppelt = df["Ring"].notna() & df["Ring"].duplicated(keep=False)
    for i in df.index[doppelt]:
        df.at[i, "Zweifel"] = [*df.at[i, "Zweifel"], "doppelt:ring"]
    df["Zweifel"] = df["Zweifel"].map("; ".join)
    df["Ring"] = df["Ring"].astype("Int64")
    df["Bericht Nr"] = df["Bericht Nr"].astype("Int64")
    return df


def ordner_lesen(pfade: list[Path | str]) -> tuple[list[Bericht], list[str]]:
    """Alle PDF der Pfade (Ordner: *.pdf darin, nach Namen); gibt die gelesenen Berichte und die uebergangenen Dateien."""
    dateien: list[Path] = []
    for p in map(Path, pfade):
        dateien += sorted(p.glob("*.pdf")) if p.is_dir() else [p]
    berichte, uebergangen = [], []
    for d in dateien:
        b = lesen(d.read_bytes(), d.name)
        (berichte.append(b) if b is not None else uebergangen.append(d.name))
    return berichte, uebergangen
