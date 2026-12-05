"""Gemeinsame Hilfen der Tests: synthetische Daten (synth.py) und der Vortrieb P00."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))


@pytest.fixture(scope="session")
def p00(tmp_path_factory):
    """Der synthetische Vortrieb P00 in einem Arbeitsplatz, uebernommen und gerechnet (einmal je Testlauf)."""
    from groundtunnel import ablauf, demo
    ap = demo.anlegen(tmp_path_factory.mktemp("p00"), tbm_je_ring=6)
    ablauf.auswerten(ap)
    return ap
