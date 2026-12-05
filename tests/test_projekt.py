"""Projekt und TBM (docs/06 §1): Formular gegen das Woerterbuch, markieren statt ablehnen, Parameter der Auswertung."""
import pytest

from groundtunnel import projekt as pj
from groundtunnel.woerterbuch import standard


@pytest.fixture
def w():
    return standard()


def test_jede_groesse_des_projekts_steht_in_genau_einer_gruppe(w):
    felder = [g for _, _, gs in pj.GRUPPEN for g in gs]
    assert sorted(felder) == sorted(g.id for g in w.groessen("projekt")) and len(felder) == len(set(felder))


def test_werte_werden_gelesen_und_normalisiert(w):
    p = pj.pruefen({"projekt_code": "P00", "tbm_typ": "Mixschild", "baugrund_art": "Soft ground",
                    "ausbruchdurchmesser": "9,5", "ringbreite": 2, "segmente_je_ring": "7"}, {}, w)
    assert p.werte == {"projekt_code": "P00", "tbm_typ": "fluessigkeitsschild", "baugrund_art": "lockergestein",
                       "ausbruchdurchmesser": 9.5, "ringbreite": 2.0, "segmente_je_ring": 7}
    assert p.radius == 4.75 and round(p.ortsbrustflaeche, 3) == 70.882 and pj.vollstaendig(p, w) == []
    assert p.param("fenster_halbbreite") == 5.0 and p.param("fenster_kontrolle") == [2.0, 10.0]
    assert p.param("max_versatz") == 25.0 and p.param("min_ringe") == 3 and p.richtung == 1


def test_unlesbar_wird_abgelehnt_mit_allen_befunden(w):
    with pytest.raises(pj.ProjektFehler) as e:
        pj.pruefen({"tbm_typ": "Bagger", "ausbruchdurchmesser": "neun", "farbe": "rot"},
                   {"dominanz": 20, "modell_ringe": "bunt", "unbekannt": 1}, w)
    b = " | ".join(e.value.befunde)
    for teil in ("TBM-Typ: „Bagger“", "Ausbruchdurchmesser: „neun“", "'farbe' gehört nicht", "„20“ (erlaubt 50",
                 "„bunt“", "unbekannter Parameter"):
        assert teil in b, b


def test_ausserhalb_und_widerspruch_werden_markiert_nicht_abgelehnt(w):
    p = pj.pruefen({"ausbruchdurchmesser": 25, "ring_aussendurchmesser": 9.2, "ring_innendurchmesser": 9.4,
                    "vortriebsrichtung": "fallend", "vortrieb_station_start": 100, "vortrieb_station_ende": 900,
                    "ring_anzahl": 100, "ringbreite": 2}, {}, w)
    assert p.werte["ausbruchdurchmesser"] == 25.0
    h = " | ".join(p.hinweise)
    assert "außerhalb 1 … 20" in h and "Innendurchmesser" in h and "Vortriebsrichtung" in h and "Ringanzahl" in h
    assert p.richtung == -1
    assert set(pj.vollstaendig(p, w)) == {"Projektcode", "Baugrund", "TBM-Typ"}


def test_speichern_und_laden(tmp_path, w):
    assert pj.laden(tmp_path, w).werte == {}
    p = pj.pruefen({"projekt_code": "P00", "ausbruchdurchmesser": 6.0}, {"fenster_kontrolle": ["10", "2", 2]}, w)
    pj.speichern(tmp_path, p, w)
    q = pj.laden(tmp_path, w)
    assert q.werte == p.werte and q.param("fenster_kontrolle") == [2.0, 10.0] and q.geaendert.endswith("Z")
    assert (tmp_path / "projekt.json").read_text(encoding="utf-8").count("groundtunnel-projekt/0.1") == 1
