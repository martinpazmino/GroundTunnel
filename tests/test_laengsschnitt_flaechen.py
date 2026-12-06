"""Laengsschnitt mit farbigen Flaechen (docs/06 §2.3) am synthetischen P00 (erzeugt zur Laufzeit, GT7)."""
import numpy as np
import pandas as pd
import pytest

from groundtunnel import ablauf, demo, p00
from groundtunnel import laengsschnitt_flaechen as lf
from groundtunnel import laengsschnitt_pdf as lp
from groundtunnel.laengsschnitt import kreisanteil

DURCHMESSER = [p00.DURCHMESSER, p00.PROJEKT["ring_aussendurchmesser"], p00.PROJEKT["ring_innendurchmesser"]]
NAMEN = [n for n, *_ in p00.SCHICHTEN]


@pytest.fixture(scope="module")
def analyse():
    return lp.analysieren(p00.laengsschnitt_flaechen_pdf())


def test_legende_gibt_die_namen(analyse):
    fs = analyse.flaechen
    assert fs is not None and fs.namen == NAMEN
    assert all(len(fs.legende[f]) == 1 for f in fs.farben)
    # Tuebbing (grau, ohne Legende) unter den Schichten gezeichnet und ganz verdeckt: genannt, aber keine Farbe;
    # das Kaestchen im Schriftfeld weder Legende noch Schicht
    assert any("#bababa" in h for h in fs.hinweise) and "#bababa" not in fs.farben
    assert "Freigabe" not in str(fs.legende) and not any("#e0ffff" in h for h in fs.hinweise)


def test_flaechen_treffen_die_zeichnung(analyse):
    fs = analyse.flaechen
    for s in (1020.0, 1333.0, 1500.0, 1777.0, 1990.0):
        profil = fs.profil(s)
        assert [n for n, _, _ in profil] == NAMEN, s
        erwartet = [float(b) for b in p00.basen(s)]
        oben = float(p00.gelaende(s))
        assert profil[0][1] == pytest.approx(oben, abs=0.1)
        for (_, o, u), b in zip(profil, erwartet):
            assert u == pytest.approx(b, abs=0.1), s                # Raster 5 cm je Zelle


def test_ortsbrust_aus_flaechen(analyse):
    fs = analyse.flaechen
    r = p00.DURCHMESSER / 2
    for s in (1100.0, 1450.0, 1800.0):
        z = float(p00.achse(s))
        a = fs.ortsbrust(s, z, r)
        b = [float(v) for v in p00.basen(s)]
        oben = [float(p00.gelaende(s))] + b[:3]
        for i, n in enumerate(NAMEN):
            soll = kreisanteil(b[i] - z, oben[i] - z, r)
            assert a.get(n, 0.0) == pytest.approx(soll, abs=0.01), (s, n)
        assert sum(a.values()) == pytest.approx(1.0, abs=1e-6)
    # ausserhalb der Zeichnung: nichts, und ein Kreis ueber den Flaechen ist "ohne Farbe"
    assert fs.ortsbrust(fs.bereich[1] + 50, 20.0, r) == {}
    assert fs.ortsbrust(1500.0, 80.0, r) == {}
    a = fs.ortsbrust(1500.0, float(p00.gelaende(1500.0)) + 2.0, r)
    assert a[lf.OHNE] > 0.5


def test_mehrdeutige_farbe_bleibt_markiert():
    fs = lp.analysieren(p00.laengsschnitt_flaechen_pdf(mehrdeutig=True)).flaechen
    sand = next(f for f in fs.farben if "Quartärer Sand" in fs.legende[f])
    assert fs.legende[sand] == ["Quartärer Sand", "Sand, kiesig"]
    assert fs.name_der_farbe(sand) == f"{sand} (mehrdeutig)"
    assert any("mehrere Legendeneinträge" in h for h in fs.hinweise)
    assert fs.als_dict()["farben"][NAMEN.index("Quartärer Sand")]["mehrdeutig"] is True
    fs.benennung = {sand: "Quartärer Sand"}                        # erst ein bestaetigter Name loest sie auf
    assert fs.name_der_farbe(sand) == "Quartärer Sand"


def test_weiss_und_schwarz_sind_keine_schicht():
    assert lf.keine_schichtfarbe((1, 1, 1)) and lf.keine_schichtfarbe((0, 0, 0)) and lf.keine_schichtfarbe((0.1, 0.1, 0.12))
    assert not lf.keine_schichtfarbe((0.73, 0.73, 0.73)) and not lf.keine_schichtfarbe((1.0, 0.75, 0.0))


def test_ohne_legende_alle_farben_unbenannt():
    """Fehlt die Legende, wird jede Farbe gezeichnet und als 'ohne Legende' markiert, nie benannt."""
    import pymupdf
    doc = pymupdf.open(stream=p00.laengsschnitt_flaechen_pdf(), filetype="pdf")
    page = doc[0]
    for w in page.get_text("words"):
        if w[0] > 1060 and w[1] < 300:                              # Legendentexte schwaerzen
            page.add_redact_annot(pymupdf.Rect(w[:4]))
    page.apply_redactions(images=0, graphics=0)
    fs = lp.analysieren(doc.tobytes()).flaechen
    assert fs is not None and not fs.legende
    assert all(n.endswith("(ohne Legende)") for n in fs.namen)
    assert any("keine Legende" in h for h in fs.hinweise)


def test_speichern_laden_und_streifen(analyse):
    fs = analyse.flaechen
    fs.benennung = {fs.farben[0]: "Auffüllung (bestätigt)"}
    zurueck = lf.Flaechenschnitt.laden(fs.speichern())
    assert zurueck.namen[0] == "Auffüllung (bestätigt)" and zurueck.legende == fs.legende
    assert np.array_equal(zurueck.raster, fs.raster) and zurueck.hinweise == fs.hinweise
    fs.benennung = {}
    streifen = fs.streifen(1000.0, 1200.0, 100)
    assert {z["name"] for z in streifen} == set(NAMEN)
    assert all(np.all(np.array(z["oben"]) > np.array(z["unten"])) for z in streifen)
    assert all(1000.0 <= z["s"][0] < z["s"][-1] <= 1200.0 for z in streifen)


def test_bohrungen_aus_den_beschriftungen(analyse):
    b = {x["bohrung_id"]: x for x in analyse.bohrungen}
    assert set(b) == {bid for bid, _, _ in p00.BOHRUNGEN}
    for bid, s, _ in p00.BOHRUNGEN:
        assert b[bid]["kuerzel"] == "B"
        assert abs(b[bid]["station"] - s) <= b[bid]["unsicherheit"]
        assert 1.0 < b[bid]["unsicherheit"] < 20.0                  # halbe Breite der Beschriftung, in Metern


def test_tunnel_aus_ringdurchmesser_und_achse_in_strichen(analyse):
    """Firste/Sohle als Ring aussen (nicht der Ausbruch), die Achse aus einzeln gezeichneten Strichen, Raster erkannt,
    die graue Tuebbingflaeche nicht als Schicht vorgeschlagen."""
    d = analyse.als_dict(DURCHMESSER)
    v = {k["id"]: k for k in d["kandidaten"]}
    rollen = [k["vorschlag"]["rolle"] for k in d["kandidaten"]]
    assert rollen.count("firste") == 1 and rollen.count("sohle") == 1 and rollen.count("achse") == 1
    firste = next(k for k in d["kandidaten"] if k["vorschlag"]["rolle"] == "firste")
    assert "9.2" in firste["vorschlag"]["grund"]
    achse = next(k for k in d["kandidaten"] if k["vorschlag"]["rolle"] == "achse")
    linie = lp.in_station(achse["pdf"], analyse.station, analyse.hoehe_g)
    s = np.linspace(1000, 1990, 50)
    assert np.nanmax(np.abs(linie.bei(s) - p00.achse(s))) < 0.15
    assert "schichtgrenze" not in rollen                             # Rasterlinien nicht als Grenze
    assert all(k["vorschlag"]["rolle"] == "ignorieren" for k in v.values() if k["art"] == "flaeche")


def test_raster_trotz_verschiedener_laengen():
    kand = [lp.Kandidat(f"K{i}", "linie", "#999999", 0.3, False, [[100.0 + 10 * i, y], [900.0 - 7 * i, y]])
            for i, y in enumerate((100.0, 150.0, 200.0, 250.0))]
    kand.append(lp.Kandidat("K9", "linie", "#999999", 0.3, False, [[100.0, 222.0], [900.0, 222.0]]))
    kand.append(lp.Kandidat("K8", "linie", "#999999", 0.3, False, [[80.0, 37.0], [920.0, 37.0]]))   # Rahmen oben
    lp.raster_markieren(kand)
    assert [k.raster for k in kand] == [True, True, True, True, False, False]


def test_luecken_schliessen():
    striche = [[(x, 10.0 + 0.1 * x), (x + 14, 10.0 + 0.1 * (x + 14))] for x in range(0, 200, 20)]
    zuege = lp._luecken_schliessen(striche, 8.0)
    assert len(zuege) == 1 and zuege[0][1] == 9
    assert len(lp._luecken_schliessen(striche, 5.0)) == 10           # Luecke groesser als erlaubt
    versetzt = striche[:3] + [[(60.0, 30.0), (74.0, 31.4)]]          # springt in der Hoehe: nicht verbinden
    assert len(lp._luecken_schliessen(versetzt, 8.0)) == 2


# --- Arbeitsplatz: uebernehmen und rechnen -------------------------------------------------------------------------
@pytest.fixture(scope="module")
def ap_flaechen(tmp_path_factory):
    """P00 ohne Bohrungstabelle und ohne Laengsschnitt-Tabelle: Boden aus den Flaechen, Achse aus der Trasse,
    Bohrungen aus den Beschriftungen, Profile aus der Tabelle."""
    from groundtunnel.arbeitsplatz import Arbeitsplatz
    from groundtunnel import projekt as pj
    from groundtunnel.woerterbuch import standard
    w = standard()
    ap = Arbeitsplatz(tmp_path_factory.mktemp("flaechen"), w)
    pj.speichern(ap.wurzel, pj.pruefen(p00.PROJEKT, p00.AUSWERTUNG, w), w)
    for thema, (name, daten) in p00.dateien().items():
        if thema in ("laengsschnitt", "bohrungen"):
            continue
        demo.vorschlag_uebernehmen(ap, thema, name, p00.tbm_csv(je_ring=3) if thema == "tbm_sensoren" else daten)
    id = ap.eingabe_speichern("laengsschnitt", "P00_flaechen.pdf", p00.laengsschnitt_flaechen_pdf(mehrdeutig=True))
    return ap, id


def test_flaechen_und_bohrungen_uebernehmen(ap_flaechen):
    ap, id = ap_flaechen
    a = ablauf.pdf_ansicht(ap, id)
    assert a["flaechen"] and len(a["bohrungen"]) == 10
    sand = next(f["farbe"] for f in a["flaechen"]["farben"] if f["mehrdeutig"])
    with pytest.raises(lp.PdfFehler):
        ablauf.flaechen_uebernehmen(ap, id, 0, {"#123456": "x"})
    r = ablauf.flaechen_uebernehmen(ap, id, 0, {sand: "Quartärer Sand"})
    assert r["namen"] == NAMEN and r["offen"] == [] and r["quelle"]["datei"] == "P00_flaechen.pdf"
    b = ablauf.bohrungen_uebernehmen(ap, id, 0, ["B1", "B5", "B8"])
    assert b["zeilen"]["uebernommen"] == 3 and b["markierungen"]["unsicher"]["station"] == 3
    with pytest.raises(lp.PdfFehler):
        ablauf.bohrungen_uebernehmen(ap, id, 0, ["B99"])
    stand = ap.stand()["bohrungen"]
    assert len(stand) == 1 and stand[0]["abgeleitet"]["art"] == "pdf-beschriftung"


def test_auswertung_mit_flaechen(ap_flaechen):
    ap, id = ap_flaechen
    if not list((ap.wurzel / "eingaben" / "laengsschnitt").glob("*.boden.npz")):
        test_flaechen_und_bohrungen_uebernehmen(ap_flaechen)
    bericht = ablauf.auswerten(ap)
    assert bericht["boden"] == "pdf-flaechen" and bericht["schichten"] == NAMEN
    assert any("farbigen Flächen" in h for h in bericht["hinweise"])
    ringe = pd.read_parquet(ap.wurzel / "auswertung" / "ringtabelle.parquet")
    spalten = [c for c in ringe.columns if c.startswith("ortsbrust_anteil[")]
    assert spalten and all(c[17:-1] in NAMEN + [lf.OHNE] for c in spalten)
    assert (ringe[spalten].sum(axis=1) - 100).abs().max() < 0.1
    # Stationen aus Beschriftungen sind unsicher: ein Fenster schmaler als die Unsicherheit ist ausgeschlossen
    f = pd.read_parquet(ap.wurzel / "auswertung" / "fenster.parquet")
    for _, z in f.iterrows():
        assert z["station_unsicher"] > 0
        assert ("Station unsicher" in z["ausschluss"]) == (z["station_unsicher"] > z["halbbreite"])
    bohr = pd.read_csv(ap.wurzel / "auswertung" / "bohrungen.csv")
    assert bohr["quelle_station"].str.startswith("ungefähr").sum() == 3
    # Modell: Schichtkoerper aus den Farbstreifen in der Farbe der Zeichnung
    vorschau = (ap.wurzel / "modell" / "vorschau.json").read_text(encoding="utf-8")
    assert "Farbe_Zeichnung" in vorschau or "Quartärer Sand" in vorschau
    ansicht = ablauf.gespeicherte_ansicht(ap)
    assert ansicht["schichten"] and all("s" in z for z in ansicht["schichten"])


def test_pdf_entfernen_nimmt_abgeleitetes_mit(ap_flaechen, tmp_path):
    from groundtunnel.arbeitsplatz import Arbeitsplatz
    ap0, _ = ap_flaechen
    ap = Arbeitsplatz(tmp_path / "x", ap0.w)
    id = ap.eingabe_speichern("laengsschnitt", "f.pdf", p00.laengsschnitt_flaechen_pdf())
    ablauf.flaechen_uebernehmen(ap, id, 0)
    ablauf.bohrungen_uebernehmen(ap, id, 0)
    assert ap.ergebnisse("bohrungen") and list((ap.wurzel / "eingaben" / "laengsschnitt").glob("*.boden.npz"))
    ap.entfernen("laengsschnitt", id)
    assert not ap.ergebnisse("bohrungen") and not list((ap.wurzel / "eingaben" / "laengsschnitt").glob("*"))
    # ein abgeleitetes Ergebnis laesst sich allein entfernen
    id = ap.eingabe_speichern("laengsschnitt", "f.pdf", p00.laengsschnitt_flaechen_pdf())
    ablauf.bohrungen_uebernehmen(ap, id, 0)
    ap.entfernen("bohrungen", id)
    assert not ap.ergebnisse("bohrungen") and ap.eingabe_meta("laengsschnitt", id)


def _schnitt(spalte: list[int], farben=("#aa0000", "#00aa00", "#0000aa"), dz=0.25) -> lf.Flaechenschnitt:
    r = np.array(spalte, dtype=np.int16)[:, None].repeat(3, axis=1)
    h = 10.0 - dz * (np.arange(len(spalte)) + 0.5)
    return lf.Flaechenschnitt(np.array([0.0, 1.0, 2.0]), h, r, list(farben),
                              legende={"#aa0000": ["Sand"], "#0000aa": ["Ton"]})


def test_farbe_ohne_legende_bleibt_schicht_und_markiert():
    """Eine Schicht, die die Legende vergisst, wird gezeichnet und heisst 'ohne Legende' (nie verworfen)."""
    fs = _schnitt([0, 0, 1, 1, 1, 1, 1, 1, 2, 2])
    assert fs.namen == ["Sand", "#00aa00 (ohne Legende)", "Ton"]
    assert [n for n, _, _ in fs.profil(1.0)] == fs.namen


def test_keine_schicht_bekommt_die_naechste_farbe():
    """Tuebbing oder Symbol (vom Nutzer als keine Schicht markiert): die Zellen bekommen die naechste Schichtfarbe
    der Station, hoechstens 1 m weit; weiter weg bleibt 'ohne Farbe'."""
    fs = _schnitt([0, 0, 1, 1, 2, 2])                      # 0,5 m gruen zwischen Sand und Ton: je zur Haelfte
    fs.ignoriert = ["#00aa00"]
    assert [(n, round(o, 2), round(u, 2)) for n, o, u in fs.profil(0.0)] == [("Sand", 10.0, 9.25), ("Ton", 9.25, 8.5)]
    assert fs.namen == ["Sand", "Ton"]
    breit = _schnitt([0] + [1] * 12 + [2])                  # 3 m gruen: die Mitte ist weiter als 1 m von Sand und Ton
    breit.ignoriert = ["#00aa00"]
    profil = breit.profil(0.0)
    assert [n for n, _, _ in profil] == ["Sand", "Ton"]
    assert profil[0][2] == pytest.approx(8.75, abs=1e-6) and profil[1][1] == pytest.approx(7.75, abs=1e-6)
    a = breit.ortsbrust(0.0, 8.25, 1.2)
    assert a[lf.OHNE] == pytest.approx(kreisanteil(-0.5, 0.5, 1.2), abs=1e-6)
    fs.ignoriert = []                                       # zuruecknehmen wirkt sofort
    assert len(fs.profil(0.0)) == 3


# --- CAD-Ebenen (docs/06 §2.3, GT20) -------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def mit_ebenen():
    return lp.analysieren(p00.laengsschnitt_flaechen_pdf(ebenen=True, mehrdeutig=True)).flaechen


def test_ebenen_trennen_gleiche_farbe(mit_ebenen):
    """Ton und Sand in derselben Farbe, aber auf verschiedenen CAD-Ebenen: zwei Klassen mit ihren Legendennamen;
    die Legende in leicht anderem Ton wird ueber die Ebene zugeordnet, nicht ueber die Farbe."""
    fs = mit_ebenen
    assert fs.namen == NAMEN + ["Kalkstein (Ebene)"]
    sand, ton = (next(k for k in fs.farben if k.endswith(n)) for n in ("Quartärer Sand", "Tertiärer Ton"))
    assert lf.farbe_von(sand) == lf.farbe_von(ton) and sand != ton
    assert fs.zustand(sand) == "legende"                       # "Sand, kiesig" liegt auf einer eigenen Ebene
    profil = fs.profil(1250.0)
    assert [n for n, _, _ in profil] == NAMEN + ["Kalkstein (Ebene)"]
    assert profil[-1][1] == pytest.approx(2.0, abs=0.1) and profil[-1][2] == pytest.approx(-0.5, abs=0.1)


def test_ebene_ohne_legende_bleibt_offen(mit_ebenen):
    fs = mit_ebenen
    kalk = next(k for k in fs.farben if "Kalkstein" in k)
    assert fs.zustand(kalk) == "ebene" and fs.offen() == [kalk] and fs.vorschlag(kalk) == "Kalkstein"
    fs.benennung = {kalk: "Kalkstein"}
    assert fs.zustand(kalk) == "bestaetigt" and fs.offen() == []
    fs.benennung = {}


def test_legende_zusatz_beschriftungen_kuerzel(mit_ebenen):
    fs = mit_ebenen
    sand = next(k for k in fs.farben if k.endswith("Quartärer Sand"))
    assert fs.zusatz[sand] == ["Homogenbereich H3"]
    assert fs.abkuerzungen.get("qp") == "Quartär, pleistozän"
    assert ["qp", 1] in fs.beschriftungen[sand]
    d = fs.als_dict()["farben"]
    assert {f["ebene"] for f in d} >= {"0-boden-03-Quartärer Sand", "0-boden-09-Kalkstein"}


@pytest.mark.parametrize("ebene, name", [("0-boden-03-Quartärer Sand", "Quartärer Sand"),
                                         ("0-stein-06-Weichselz-Fluss-u-Schmelzwassersande",
                                          "Weichselz-Fluss-u-Schmelzwassersande"),
                                         ("Fillings_Schraffur_Muster", "Fillings_Schraffur_Muster"),
                                         ("STANDARD", "STANDARD")])
def test_ebenenname(ebene, name):
    assert lf.ebenenname(ebene) == name
