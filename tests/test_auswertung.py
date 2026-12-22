"""Ringtabelle und Bohrungsfenster (docs/07) am synthetischen Vortrieb P00."""
import math

import numpy as np
import pandas as pd
import pytest

from groundtunnel import auswertung as aw
from groundtunnel.woerterbuch import standard


@pytest.fixture(scope="module")
def ergebnis(p00):
    ringe = pd.read_parquet(p00.wurzel / "auswertung" / "ringtabelle.parquet")
    fenster = pd.read_parquet(p00.wurzel / "auswertung" / "fenster.parquet")
    return ringe, fenster


def test_kennzahlen_je_datensatz():
    d = pd.DataFrame({"vortriebsgeschwindigkeit": [30.0, 20.0], "schneidraddrehzahl": [2.0, 2.0],
                      "vorschubkraft": [15000.0, 9000.0], "schneidraddrehmoment": [6.0, 4.0]})
    k = aw.kennzahlen(d, flaeche=50.0)
    assert list(k["penetration_abgeleitet"]) == [15.0, 10.0]
    assert list(k["fpi"]) == [1000.0, 900.0] and list(k["tpi"]) == [400.0, 400.0]
    assert k["se_rot"].iloc[0] == pytest.approx(2 * math.pi * 6.0 / (50.0 * 0.015))
    langsam = aw.kennzahlen(pd.DataFrame({"penetration": [0.5], "vorschubkraft": [100.0]}), None)
    assert np.isnan(langsam["fpi"].iloc[0])                                    # unter 1 mm/U keine Kennzahl


def fremde_spalten(spalten, thema: str, w) -> list[str]:
    """Spalten, die keine Groesse dieses Themas sind (mit _median / _iqr je Ring und [Instanz] je Schicht)."""
    eigene = {g.id for g in w.groessen(thema)}
    fremd = []
    for c in spalten:
        basis = c.split("[")[0]
        if basis.endswith(("_median", "_iqr")):
            basis = basis.rsplit("_", 1)[0]
        if basis not in eigene:
            fremd.append(c)
    return fremd


def test_ergebnisspalten_stehen_im_woerterbuch_und_ihrem_thema(ergebnis):
    """Ringtabelle und Bohrungsfenster sind der Vertrag mit GroundML (Woerterbuch 0.4.0): jede Spalte ist eine Groesse
    ihres Themas, sonst liest GroundML sie nur als Meta (docs/03 §5)."""
    ringe, fenster = ergebnis
    w = standard()
    assert fremde_spalten(ringe.columns, "ringtabelle", w) == []
    assert fremde_spalten(fenster.columns, "bohrungsfenster", w) == []
    assert fremde_spalten(["tpi_median", "ortsbrust_anteil[Sand]", "erfunden", "station_ring"], "bohrungsfenster", w) == [
        "erfunden", "station_ring"]
    assert {"ring", "station_schneidrad", "tpi_median", "fpi_median", "se_rot_median", "ortsbrust_einheit",
            "fenster_id", "naechste_bohrung", "abstand_bohrung", "anlaufphase", "geo_quelle"} <= set(ringe.columns)


def test_ringtabelle_inhalt(ergebnis):
    ringe, _ = ergebnis
    assert len(ringe) == 500 and ringe["ring"].is_monotonic_increasing
    assert (ringe["datensaetze_vortrieb"] == 6).all()                            # Ringbau-Datensaetze nicht dabei
    assert (ringe.loc[ringe["ring"] <= 50, "anlaufphase"] == "ja").all()
    # P00: Ton- und Mergel-Ortsbrust mit hoeherem TPI als Sand (synthetische Wahrheit)
    tpi = ringe.groupby("ortsbrust_einheit")["tpi_median"].median()
    assert tpi["Geschiebemergel"] > 1.8 * tpi["Quartärer Sand"]
    im_fenster = ringe[ringe["fenster_id"] != ""]
    assert (im_fenster["geo_quelle"] == "beobachtung").all() and (im_fenster["anlaufphase"] == "nein").all()
    assert set(ringe.loc[ringe["fenster_id"] == "", "geo_quelle"]) == {"prognose"}


def test_fenster_ausschluesse(ergebnis):
    _, fenster = ergebnis
    f = fenster.set_index("fenster_id")
    assert "Anlaufphase" in f.loc["B1±5", "ausschluss"]
    assert f.loc["B4±5", "ausschluss"].startswith("Versatz 40.0 m > 25 m")
    assert f.loc["B5±5", "ausschluss"] == "" and f.loc["B5±5", "ringe_gueltig"] >= 3
    assert (f.loc[f["halbbreite"] == 2, "ausschluss"] != "").sum() >= 7        # ±2 m: meist zu wenige Ringe
    assert set(fenster["halbbreite"]) == {2.0, 5.0, 10.0}


def test_fensterwerte_sind_median_der_ringmediane(ergebnis):
    ringe, fenster = ergebnis
    f = fenster.set_index("fenster_id").loc["B5±5"]
    drin = ringe[(abs(ringe["station_schneidrad"] - f["station"]) <= 5) & (ringe["anlaufphase"] == "nein")]
    assert f["tpi_median"] == pytest.approx(drin["tpi_median"].median())
    assert f["ortsbrust_einheit"] == f["laengsschnitt_einheit"]


def test_bericht_nennt_quellen_und_regeln(p00):
    import json
    b = json.loads((p00.wurzel / "auswertung" / "bericht.json").read_text(encoding="utf-8"))
    assert b["lage_der_ringe"] == "Ringkoordinaten auf die Trasse projiziert" and b["vortrieb_regel"] == "Betriebsart = vortrieb"
    assert b["boden_klasse"] == "prognose" and b["fenster"]["±5"] == {"gesamt": 10, "referenz": 8, "ohne_versatzgrenze": 9}
    assert b["parameter"]["max_versatz"] == 25.0 and b["woerterbuch"] == "ground-dict@0.11"


def test_tbm_ohne_ring_und_station_wird_genannt():
    from groundtunnel import projekt as pj
    p = pj.pruefen({"ausbruchdurchmesser": 8.0, "ringbreite": 2.0, "ring_anzahl": 5, "vortrieb_station_start": 0.0},
                   {}, standard())
    a = aw.auswerten(p, aw.Daten(tbm=pd.DataFrame({"zeit": pd.to_datetime(["2026-01-01"]), "vorschubkraft": [1.0]})))
    assert len(a.ringe) == 5 and (a.ringe["datensaetze_vortrieb"] == 0).all()
    assert any("ohne Ring und ohne Station" in h for h in a.bericht["hinweise"])


def test_bohrung_ueber_der_sohle_ist_keine_referenz(p00):
    """Endet die Bohrung ueber dem Tunnel, beobachtet sie die Ortsbrust nicht: ihr Fenster ist keine Referenz (eine
    Bezugseinheit "unter Endteufe" waere kein Befund). B5 ist mit vollem Profil eine Referenz (test oben)."""
    from groundtunnel import projekt as pj
    d = aw.daten_laden(p00)
    p = pj.laden(p00.wurzel, p00.w)
    profile = d.bohrprofile.copy()
    b5 = profile.index[profile["bohrung_id"] == "B5"]
    profile = profile.drop(b5[1:])
    profile.loc[b5[0], "tiefe_bis"] = 3.0
    d.bohrprofile = profile
    f = aw.auswerten(p, d).fenster.set_index("fenster_id")
    assert "Bohrung erfasst nur 0 % der Ortsbrust" in f.loc["B5±5", "ausschluss"]
    assert "Ortsbrust" not in f.loc["B8±5", "ausschluss"]                       # andere Bohrungen unberuehrt


def test_fenster_fuer_versatzstudie_und_interpolation(ergebnis, p00):
    """GT47: ohne die Versatzgrenze waere B4 (40 m neben der Achse) eine Referenz; die Interpolation ohne die Bohrung
    nimmt alle Bohrungen als Nachbarn (auch B4), nie die Bohrung selbst, und steht in jedem Referenzfenster."""
    import json
    f = ergebnis[1].set_index("fenster_id")
    assert f.loc["B4±5", "ausschluss"].startswith("Versatz 40.0 m") and f.loc["B4±5", "ausschluss_ohne_versatz"] == ""
    ohne_versatz = f["ausschluss"].str.replace(r"^Versatz [0-9.]+ m > [0-9.]+ m(; )?", "", regex=True)
    assert (ohne_versatz == f["ausschluss_ohne_versatz"]).all()
    nachbarn = {i: str(z).split(" | ") for i, z in zip(f["bohrung_id"], f["interpolation_bohrungen"])}
    assert any("B4" in n for n in nachbarn.values()) and not any(i in n for i, n in nachbarn.items())
    ref = f[(f["ausschluss"] == "") & (f["halbbreite"] == 5)]
    assert (ref["interpolation_einheit"] != "").all() and (ref["interpolation_abstand"] > 0).all()
    b = json.loads((p00.wurzel / "auswertung" / "bericht.json").read_text(encoding="utf-8"))["interpolation"]
    assert b["fenster"] == len(ref) and 0 <= b["gleich_beobachtung"] <= len(ref) and b["korridor_m"] is None


def test_interpolation_korridor_begrenzt_die_nachbarn(p00):
    """Der Korridor der Interpolation ist ein eigener Parameter: mit 25 m ist B4 (40 m) kein Nachbar mehr."""
    from groundtunnel import projekt as pj
    p = pj.laden(p00.wurzel, p00.w)
    p.auswertung["interpolation_korridor"] = 25.0
    a = aw.auswerten(p, aw.daten_laden(p00))
    assert not a.fenster["interpolation_bohrungen"].str.contains("B4").any()
    assert a.bericht["interpolation"]["korridor_m"] == 25.0


def test_bohrungen_mit_nur_einer_schicht():
    """Ohne Laengsschnitt und mit nur einer Schicht hat der Schnitt aus Bohrungen keine Unterkante; er endete frueher
    mit einem Fehler. Die Ortsbrust liegt ganz in dieser Schicht."""
    from groundtunnel import projekt as pj
    p = pj.pruefen({"ausbruchdurchmesser": 8.0, "ringbreite": 2.0, "ring_anzahl": 20, "vortrieb_station_start": 0.0},
                   {}, standard())
    kopf = pd.DataFrame({"bohrung_id": ["B1", "B2"], "station": [10.0, 30.0], "versatz": [0.0, 0.0], "gok_hoehe": 0.0})
    profil = pd.DataFrame({"bohrung_id": ["B1", "B2"], "tiefe_von": 0.0, "tiefe_bis": 40.0, "homogenbereich": "Sand"})
    trasse = pd.DataFrame({"station": [0.0, 40.0], "hoehe": [-20.0, -20.0]})
    a = aw.auswerten(p, aw.Daten(trasse=trasse, bohrungen=kopf, bohrprofile=profil))
    assert (a.ringe["ortsbrust_einheit"] == "Sand").all() and (a.ringe["ortsbrust_anteil[Sand]"] == 100).all()
