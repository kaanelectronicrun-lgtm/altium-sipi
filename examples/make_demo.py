"""Ornek 6 katmanli kart icin altium-sipi/1 JSON uretir (Altium olmadan denemek icin).

Bilerek konmus sorunlar:
  - DDR_DQ1 ustte 0.08 mm'lik daralma -> empedans ihlali
  - CLK_25M ile SPI_MOSI 0.15 mm aralikla 30 mm paralel -> crosstalk ihlali
"""
import json
from pathlib import Path

L = lambda i, n, k, cu, diel=None: {"id": i, "name": n, "kind": k, "copper_mm": cu, "diel": diel}
D = lambda n, m, ty, h, er: {"name": n, "material": m, "type": ty, "height_mm": h, "er": er}

layers = [
    L("Top Layer", "TOP", "signal", 0.035, D("PP-1080", "FR-4 Prepreg", "prepreg", 0.10, 4.1)),
    L("Internal Plane 1", "GND", "plane", 0.035, D("Core-1", "FR-4 Core", "core", 0.20, 4.4)),
    L("Mid-Layer 1", "SIG3", "signal", 0.018, D("PP-2116", "FR-4 Prepreg", "prepreg", 0.20, 4.1)),
    L("Internal Plane 2", "GND2", "plane", 0.035, D("Core-2", "FR-4 Core", "core", 0.70, 4.4)),
    L("Internal Plane 3", "PWR", "plane", 0.035, D("PP-1080", "FR-4 Prepreg", "prepreg", 0.10, 4.1)),
    L("Bottom Layer", "BOT", "signal", 0.035, None),
]

tracks, vias = [], []
def tr(net, layer, x1, y1, x2, y2, w):
    tracks.append({"net": net, "layer": layer, "x1": x1, "y1": y1, "x2": x2, "y2": y2, "w": w})

# USB diferansiyel cift, ust katman, w=0.15 s=0.12 (merkezler arasi 0.27)
tr("USB_D_P", "Top Layer", 0, 10.0, 25, 10.0, 0.15)
tr("USB_D_P", "Top Layer", 25, 10.0, 28, 13.0, 0.15)
tr("USB_D_N", "Top Layer", 0, 9.73, 25.3, 9.73, 0.15)
tr("USB_D_N", "Top Layer", 25.3, 9.73, 28.5, 12.93, 0.15)

# DDR_DQ0: ustte 4 mm, via, ic katmanda 30 mm stripline
tr("DDR_DQ0", "Top Layer", 0, 20, 4, 20, 0.17)
vias.append({"net": "DDR_DQ0", "x": 4, "y": 20, "hole": 0.2, "d": 0.45, "from": "Top Layer", "to": "Mid-Layer 1"})
tr("DDR_DQ0", "Mid-Layer 1", 4, 20, 34, 20, 0.16)

# DDR_DQ1: ayni yapi ama ustte 3 mm'lik 0.08 mm daralma (pin cikisi)
tr("DDR_DQ1", "Top Layer", 0, 22, 1, 22, 0.08)
tr("DDR_DQ1", "Top Layer", 1, 22, 4, 22, 0.17)
vias.append({"net": "DDR_DQ1", "x": 4, "y": 22, "hole": 0.2, "d": 0.45, "from": "Top Layer", "to": "Mid-Layer 1"})
tr("DDR_DQ1", "Mid-Layer 1", 4, 22, 34, 22, 0.16)

# CLK_25M ve SPI_MOSI: ustte 30 mm boyunca 0.15 mm aralik (merkezler 0.32)
tr("CLK_25M", "Top Layer", 0, 30, 40, 30, 0.17)
tr("SPI_MOSI", "Top Layer", 5, 30.32, 35, 30.32, 0.17)
tr("SPI_MOSI", "Top Layer", 35, 30.32, 38, 33.32, 0.17)

nets = sorted({t["net"] for t in tracks} | {"GND", "+3V3"})
board = {"format": "altium-sipi/1", "source": "demo_6L.PcbDoc", "units": "mm",
         "layers": layers, "nets": [{"name": n} for n in nets], "tracks": tracks, "arcs": [], "vias": vias}

here = Path(__file__).parent
(here / "demo_6L.sipi.json").write_text(json.dumps(board, indent=1), encoding="utf-8")
print("yazildi:", here / "demo_6L.sipi.json")
