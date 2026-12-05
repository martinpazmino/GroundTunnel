# Third-party licenses

GroundTunnel is licensed AGPL-3.0-or-later ([LICENSE](LICENSE)). It uses:

| Component | License | Where | Note |
|---|---|---|---|
| [three.js](https://github.com/mrdoob/three.js) 0.170.0 (`three.module.min.js`, `OrbitControls.js`) | MIT | `groundtunnel/web/vendor/` (copy of the npm package, license in `LICENSE-three.txt`) | 3D view of the model on the page |
| [PyMuPDF](https://github.com/pymupdf/PyMuPDF) | AGPL-3.0 (or Artifex commercial) | Python package | reading vectorised Längsschnitt PDFs |
| [IfcOpenShell](https://github.com/IfcOpenShell/IfcOpenShell) | LGPL-3.0-or-later | Python package | writing IFC 4.3 |
| pandas, NumPy, pyarrow, openpyxl, FastAPI, Starlette, Uvicorn, jsonschema, httpx, pytest | BSD / Apache-2.0 / MIT | Python packages | see `requirements.txt` and `constraints.txt` |
