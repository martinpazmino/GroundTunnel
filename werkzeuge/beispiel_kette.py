"""Die Kette des Beispielvortriebs neu erzeugen (docs/08): GroundModel → GroundTunnel → GroundML.

    python werkzeuge/beispiel_kette.py --groundmodel ../GroundModel --groundmodel-python <python mit dessen
                                       Abhaengigkeiten> --groundml ../GroundML

1. `groundtunnel.beispiel.groundmodel_json()` → GroundModel `data/beispiele/beispielvortrieb.json`
2. GroundModel `scripts/beispiel_paket.py` (dessen Python) → hier `beispiel/groundmodel/` (das Paket, das *Weiter in
   GroundTunnel* uebergaebe)
3. `beispiel.anlegen()` in einem leeren Arbeitsordner, rechnen → GroundML `beispiel/paket/` (das Paket, das *Weiter in
   GroundML* uebergaebe)

Danach die drei Repositorien pruefen und gemeinsam einreichen: jede App zeigt dieselben Bohrungen und denselben
Vortrieb. Die Ergebnisse sind synthetisch (GT7); nichts davon kommt aus einem Projekt.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))

from groundtunnel import beispiel, paket_ml  # noqa: E402  (Suchpfad oben)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def main(argv: list[str] | None = None) -> int:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--groundmodel", type=Path, required=True, help="Repository von GroundModel")
    a.add_argument("--groundmodel-python", default=sys.executable, help="Python mit den Abhaengigkeiten von GroundModel")
    a.add_argument("--groundml", type=Path, required=True, help="Repository von GroundML")
    args = a.parse_args(argv)

    gm_json = args.groundmodel / "data" / "beispiele" / "beispielvortrieb.json"
    gm_json.write_bytes(beispiel.groundmodel_json())
    print(f"1 GroundModel-Beispiel  {gm_json}  {_sha(gm_json)}")

    with tempfile.TemporaryDirectory(prefix="beispiel-kette-") as tmp:
        roh = Path(tmp) / "groundmodel"
        subprocess.run([args.groundmodel_python, str(args.groundmodel / "scripts" / "beispiel_paket.py"),
                        "--ziel", str(roh), "--beispiel", str(gm_json)], check=True, stdout=subprocess.DEVNULL)
        shutil.rmtree(beispiel.GROUNDMODEL_PAKET, ignore_errors=True)
        shutil.copytree(roh, beispiel.GROUNDMODEL_PAKET)
        print(f"2 Paket aus GroundModel {beispiel.GROUNDMODEL_PAKET}  "
              f"{_sha(beispiel.GROUNDMODEL_PAKET / 'ground-package.json')}")

        ap = beispiel.anlegen(Path(tmp) / "arbeit")
        ziel = args.groundml / "beispiel" / "paket"
        shutil.rmtree(ziel, ignore_errors=True)
        e = paket_ml.schreiben(ap, ziel)
        print(f"3 Paket fuer GroundML  {ziel}  {_sha(ziel / 'ground-package.json')}"
              + (f"  Hinweise: {'; '.join(e['hinweise'])}" if e["hinweise"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
