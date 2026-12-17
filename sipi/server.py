"""Motorlar arasi iletisim icin HTTP API (FastAPI).

Altium tarafi (veya ileride bir C# eklentisi / PySide6 paneli) JSON gonderir,
sonuc JSON'u alir. Yalnizca yerel makinede (127.0.0.1) calistirin.

  POST /analyze?solver=fd2d     govde: {"board": <altium-sipi/1 JSON>, "rules": {...}}
  POST /xs                      govde: run_xs is tanimi
  GET  /health
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import FastAPI, HTTPException

from .controller import analyze, run_xs
from .loader import board_from_altium
from .model import Rules

app = FastAPI(title="altium-sipi", version="0.1.0")
WORK = Path(tempfile.gettempdir()) / "altium_sipi_api"


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/analyze")
def analyze_endpoint(payload: dict, solver: str = "fd2d") -> dict:
    try:
        rules = Rules.model_validate(payload.get("rules", {}))
        board = board_from_altium(payload["board"], rules)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    name = Path(board.source or "board").stem or "board"
    return analyze(board, rules, WORK / name, solver=solver, cache_dir=WORK / ".sipi_cache",
                   log=lambda *_: None)


@app.post("/xs")
def xs_endpoint(job: dict) -> dict:
    job.setdefault("v", 1)
    job.setdefault("solver", "fd2d")
    job.setdefault("s", None)
    return run_xs(job)
