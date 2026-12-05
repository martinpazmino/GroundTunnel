"""Vorschlag der Zuordnung (docs/02 §5): Namen, Einheiten, Werte; lieber kein Vorschlag als ein falscher."""
from __future__ import annotations

import pytest

import synth
from groundtunnel import einlesen as el, zuordnung as zo
from groundtunnel.woerterbuch import standard

W = standard()


def _vorschlag(daten: bytes, name: str, thema: str) -> dict[str, zo.Vorschlag]:
    t = el.lesen(daten, name, W)
    return {v.kopf: v for v in zo.vorschlagen(t, thema, W)}


def _csv(text: str) -> bytes:
    return text.encode("utf-8")


def test_tbm_export_wird_vorgeschlagen():
    v = _vorschlag(synth.tbm_excel(), "tbm.xlsx", "tbm_sensoren")
    erwartet = {
        "Datum/Uhrzeit": ("zeit", None, None), "Ring Nr": ("ring", None, None),
        "Vorschubgeschwindigkeit [m/h]": ("vortriebsgeschwindigkeit", "m/h", None),
        "Penetration [mm/U]": ("penetration", "mm/U", None),
        "Drehzahl Schneidrad [U/min]": ("schneidraddrehzahl", "U/min", None),
        "Schneidrad-Drehmoment [kNm]": ("schneidraddrehmoment", "kNm", None),
        "Total thrust [MN]": ("vorschubkraft", "MN", None),
        "Stützdruck oben [bar]": ("stuetzdruck", "bar", "oben"),
        "Stützdruck mitte [bar]": ("stuetzdruck", "bar", "mitte"),
        "Stützdruck unten [bar]": ("stuetzdruck", "bar", "unten"),
    }
    for kopf, (g, e, i) in erwartet.items():
        assert (v[kopf].groesse, v[kopf].einheit, v[kopf].instanz) == (g, e, i), kopf
        assert v[kopf].sicherheit == "hoch", kopf


def test_sollwert_und_unklare_spalten_bleiben_offen():
    v = _vorschlag(synth.tbm_excel(), "tbm.xlsx", "tbm_sensoren")
    soll = v["Drehmoment Schneidrad Soll [kNm]"]
    assert soll.groesse is None and soll.alternativen == ["schneidraddrehmoment"]
    assert v["X"].groesse is None and v["Temperatur Hydrauliköl [°C]"].groesse is None


def test_sollwert_allein_wird_gesenkt():
    v = _vorschlag(_csv("Zeit;Drehmoment Schneidrad Soll [MNm]\n2026-11-05 06:00;5\n"), "x.csv", "tbm_sensoren")
    s = v["Drehmoment Schneidrad Soll [MNm]"]
    assert s.groesse == "schneidraddrehmoment" and s.sicherheit != "hoch"
    assert any("Soll" in h for h in s.hinweise)


def test_einheit_einer_anderen_dimension_verhindert_den_vorschlag():
    v = _vorschlag(_csv("Zeit;Stützdruck [kN]\n2026-11-05 06:00;5\n"), "x.csv", "tbm_sensoren")
    assert v["Stützdruck [kN]"].groesse is None


def test_ohne_einheit_wird_angenommen_und_gesagt():
    v = _vorschlag(_csv("Zeit;Vorschubgeschwindigkeit\n2026-11-05 06:00;3,0\n2026-11-05 06:01;3,1\n"), "x.csv",
                   "tbm_sensoren")
    s = v["Vorschubgeschwindigkeit"]
    assert s.groesse == "vortriebsgeschwindigkeit" and s.einheit == "mm/min" and s.sicherheit == "mittel"
    assert any("angenommen" in h for h in s.hinweise)


def test_werte_ausserhalb_nennen_passende_einheiten():
    """4500 ohne Einheit liegt nicht im Bereich 0 … 100 MNm: Vorschlag gesenkt, passende Einheiten genannt, nichts
    umgerechnet (GT6)."""
    v = _vorschlag(_csv("Zeit;Schneidraddrehmoment\n2026-11-05 06:00;4500\n2026-11-05 06:01;4600\n"), "x.csv",
                   "tbm_sensoren")
    s = v["Schneidraddrehmoment"]
    assert (s.groesse, s.einheit, s.sicherheit) == ("schneidraddrehmoment", "MNm", "niedrig")
    hinweise = " ".join(s.hinweise)
    assert "außerhalb" in hinweise and "Werte passen zu:" in hinweise and "kNm" in hinweise


def test_unbekannte_einheit_wird_gemeldet():
    v = _vorschlag(_csv("Zeit;Vorschubkraft [Tonnen]\n2026-11-05 06:00;5\n"), "x.csv", "tbm_sensoren")
    s = v["Vorschubkraft [Tonnen]"]
    assert s.groesse == "vorschubkraft" and s.einheit is None
    assert any("unbekannt" in h for h in s.hinweise)


def test_textspalte_ist_kein_sensor():
    v = _vorschlag(_csv("Zeit;Stützdruck\n2026-11-05 06:00;hoch\n2026-11-05 06:01;niedrig\n"), "x.csv", "tbm_sensoren")
    assert v["Stützdruck"].groesse is None


def test_dauer_ist_kein_zeitpunkt():
    v = _vorschlag(_csv("Zeit [s];Ring\n0;1\n10;1\n"), "x.csv", "tbm_sensoren")
    assert v["Zeit [s]"].groesse is None


def test_kurze_namen_nur_genau():
    v = _vorschlag(_csv("Zeit;FIR;FIR Soll;Wert cf\n2026-11-05 06:00;40;45;2\n"), "x.csv", "tbm_sensoren")
    assert v["FIR"].groesse == "schaum_fir" and v["FIR Soll"].groesse is None and v["Wert cf"].groesse is None


def test_station_in_km_schreibweise_ist_meter():
    v = _vorschlag(synth.ringbau_csv(), "ringe.csv", "ringbau")
    s = v["Station"]
    assert s.groesse == "station" and s.einheit == "m" and s.sicherheit == "hoch" and not s.hinweise


def test_mehrdeutig_ohne_vorschlag(monkeypatch):
    """Passt eine Spalte zwei Groessen gleich gut, wird nicht geraten."""
    t = el.lesen(_csv("Zeit;Druck\n2026-11-05 06:00;2\n"), "x.csv", W)
    original = zo.namenspunkte

    def gleich(name, g):
        return (0.9, "test") if name == "Druck" and g.id in ("stuetzdruck", "pressendruck") else original(name, g)
    monkeypatch.setattr(zo, "namenspunkte", gleich)
    v = {x.kopf: x for x in zo.vorschlagen(t, "tbm_sensoren", W)}["Druck"]
    assert v.groesse is None and set(v.alternativen) == {"stuetzdruck", "pressendruck"} and "mehrdeutig" in v.grund


def test_xy_sind_keine_aliase_die_pflicht_fehlt():
    t = el.lesen(synth.trasse_csv(), "trasse.csv", W)
    v = {x.kopf: x for x in zo.vorschlagen(t, "trasse", W)}
    assert v["X"].groesse is None and v["Y"].groesse is None and v["Z"].groesse == "hoehe"
    zs = [zo.Zuordnung(x.spalte, x.groesse, x.einheit) for x in v.values() if x.groesse]
    assert any("Pflicht fehlt" in b for b in zo.pruefen(t, "trasse", zs, W))


def test_pruefen_befunde():
    t = el.lesen(synth.tbm_excel(), "tbm.xlsx", W)
    z = [zo.Zuordnung(0, "zeit")]
    assert zo.pruefen(t, "tbm_sensoren", z, W) == []
    assert any("gibt es nicht" in b for b in zo.pruefen(t, "tbm_sensoren", z + [zo.Zuordnung(99, "ring")], W))
    assert any("gehört nicht" in b for b in zo.pruefen(t, "tbm_sensoren", z + [zo.Zuordnung(1, "ringbreite")], W))
    assert any("zweimal" in b for b in zo.pruefen(t, "tbm_sensoren", z + [zo.Zuordnung(1, "zeit")], W))
    assert any("passt nicht" in b for b in zo.pruefen(t, "tbm_sensoren", z + [zo.Zuordnung(2, "vortriebsgeschwindigkeit", "kN")], W))
    assert any("Instanz" in b for b in zo.pruefen(t, "tbm_sensoren", z + [zo.Zuordnung(7, "stuetzdruck", "bar"),
                                                                          zo.Zuordnung(8, "stuetzdruck", "bar")], W))
    assert any("Pflicht fehlt" in b for b in zo.pruefen(t, "tbm_sensoren", [zo.Zuordnung(2, "vortriebsgeschwindigkeit")], W))
    assert zo.pruefen(t, "baugrundmodell", z, W) == ["Baugrundmodell wird nicht zugeordnet"]


def test_profil_ersetzt_den_vorschlag():
    t = el.lesen(synth.tbm_excel(), "tbm.xlsx", W)
    profil = {"erstellt": "2026-12-05T10:00:00Z", "zuordnung": [{"spalte": 0, "groesse": "zeit", "einheit": None,
                                                                  "instanz": None}]}
    v = zo.vorschlagen(t, "tbm_sensoren", W, profil)
    assert v[0].groesse == "zeit" and v[0].sicherheit == "profil" and all(x.groesse is None for x in v[1:])
    assert zo.signatur(t) == zo.signatur(el.lesen(synth.tbm_excel(), "anders.xlsx", W))
    assert zo.signatur(t) != zo.signatur(el.lesen(synth.ringbau_csv(), "r.csv", W))


@pytest.mark.parametrize("name,groesse,mindestens", [
    ("Schneidraddrehmoment", "schneidraddrehmoment", 1.0),
    ("Schneidrad Drehmoment", "schneidraddrehmoment", 0.95),
    ("Drehmoment Schneidrad Ist", "schneidraddrehmoment", 0.85),
    ("Vortriebsgeschwindigkiet", "vortriebsgeschwindigkeit", 0.6),
])
def test_namenspunkte(name, groesse, mindestens):
    assert zo.namenspunkte(name, W.groesse(groesse))[0] >= mindestens
