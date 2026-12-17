"""Altium koprusunun JSON ciktisini ortak modele cevirir.

Beklenen bicim (altium/ExportSIPI.pas uretir), tum uzunluklar mm:

{
  "format": "altium-sipi/1",
  "source": "C:/.../Kart.PcbDoc",
  "layers": [   // ustten alta, yalnizca bakir katmanlar
    {"id": "Top Layer", "name": "Top", "kind": "signal", "copper_mm": 0.035,
     "diel": {"name": "Prepreg", "material": "FR-4", "type": "prepreg",
              "height_mm": 0.1, "er": 4.2}},          // bu katmanin ALTINDAKI dielektrik
    ...
  ],
  "nets":   [{"name": "USB_D_P"}],
  "tracks": [{"net": "USB_D_P", "layer": "Top Layer", "x1": 0, "y1": 0, "x2": 10, "y2": 0, "w": 0.15}],
  "arcs":   [{"net": "...", "layer": "...", "xc": 0, "yc": 0, "r": 1, "a0": 0, "a1": 90, "w": 0.15}],
  "vias":   [{"net": "...", "x": 0, "y": 0, "hole": 0.3, "d": 0.6, "from": "Top Layer", "to": "Bottom Layer"}]
}
"""
from __future__ import annotations

import json
from pathlib import Path

from .model import Arc, Board, CopperLayer, Dielectric, Net, Rules, Stackup, Track, Via


def load_altium_json(path: str | Path, rules: Rules | None = None) -> Board:
    data = Path(path).read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        # Altium TStringList.SaveToFile ANSI yazar; Turkce Windows'ta cp1254
        text = data.decode("cp1254")
    return board_from_altium(json.loads(text), rules)


def board_from_altium(raw: dict, rules: Rules | None = None) -> Board:
    rules = rules or Rules()
    fmt = raw.get("format", "")
    if not fmt.startswith("altium-sipi/"):
        raise ValueError(f"Bilinmeyen bicim: {fmt!r} (altium-sipi/1 bekleniyordu)")

    layers = raw["layers"]
    copper = [CopperLayer(id=l["id"], name=l.get("name", l["id"]),
                          kind="plane" if l.get("kind") == "plane" else "signal",
                          thickness_mm=max(float(l.get("copper_mm", 0.035)), 1e-4))
              for l in layers]
    diels = []
    for l in layers[:-1]:
        d = l.get("diel") or {}
        mat = d.get("material", "")
        tan_d = d.get("tan_d")
        if tan_d is None:
            tan_d = rules.materials_tan_d.get(mat, rules.default_tan_d)
        diels.append(Dielectric(name=d.get("name", ""), material=mat,
                                thickness_mm=float(d["height_mm"]), er=float(d["er"]), tan_d=tan_d))

    # Bakir disi katmanlardaki (silk, mekanik) cizgiler ve sifir genislikli izler atlanir
    copper_ids = {c.id for c in copper}
    tracks = [Track(net=t.get("net", ""), layer=t["layer"], x1=t["x1"], y1=t["y1"],
                    x2=t["x2"], y2=t["y2"], width=t["w"])
              for t in raw.get("tracks", []) if t["layer"] in copper_ids and t["w"] > 0]
    arcs = [Arc(net=a.get("net", ""), layer=a["layer"], xc=a["xc"], yc=a["yc"], radius=a["r"],
                start_deg=a["a0"], end_deg=a["a1"], width=a["w"])
            for a in raw.get("arcs", []) if a["layer"] in copper_ids and a["w"] > 0]
    vias = [Via(net=v.get("net", ""), x=v["x"], y=v["y"], hole=v["hole"], diameter=v["d"],
                from_layer=v.get("from", ""), to_layer=v.get("to", "")) for v in raw.get("vias", [])]
    nets = [Net(name=n["name"], net_class=n.get("class")) for n in raw.get("nets", [])]
    sm = raw.get("soldermask") or {}
    sm_mm = rules.soldermask_mm if rules.soldermask_mm is not None else sm.get("thickness_mm", 0.01)
    sm_er = rules.soldermask_er if rules.soldermask_er is not None else sm.get("er", 3.5)
    stackup = Stackup(copper=copper, dielectrics=diels, soldermask_mm=float(sm_mm), soldermask_er=float(sm_er))
    return Board(source=raw.get("source", ""), stackup=stackup,
                 nets=nets, tracks=tracks, arcs=arcs, vias=vias)


def load_rules(path: str | Path | None) -> Rules:
    if not path:
        return Rules()
    return Rules.model_validate_json(Path(path).read_text(encoding="utf-8-sig"))
