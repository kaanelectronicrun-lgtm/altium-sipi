"""Geometri yardimcilari: segment gruplama, paralel kosu (diff pair / crosstalk) tespiti."""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

from .model import Board, Track


@dataclass
class SegmentGroup:
    layer: str
    width: float
    length: float


@dataclass
class ParallelRun:
    layer: str
    width: float          # iki izin ortalama genisligi
    spacing: float        # kenar-kenar aralik
    length: float         # ortusen (birlikte giden) uzunluk


def group_segments(board: Board, net: str, round_to: float = 0.001) -> list[SegmentGroup]:
    """Bir netin izlerini (katman, genislik) bazinda toplar. Arc'lar da eklenir."""
    acc: dict[tuple[str, float], float] = defaultdict(float)
    for t in board.tracks_of(net):
        acc[(t.layer, round(t.width / round_to) * round_to)] += t.length
    for a in board.arcs:
        if a.net == net:
            acc[(a.layer, round(a.width / round_to) * round_to)] += a.length
    return [SegmentGroup(layer=k[0], width=k[1], length=v) for k, v in acc.items() if v > 0]


def _project(t: Track, ux: float, uy: float) -> tuple[float, float]:
    a = t.x1 * ux + t.y1 * uy
    b = t.x2 * ux + t.y2 * uy
    return (a, b) if a <= b else (b, a)


def parallel_runs(a_tracks: list[Track], b_tracks: list[Track],
                  max_spacing: float, angle_tol_deg: float = 3.0) -> list[ParallelRun]:
    runs: list[ParallelRun] = []
    for ta in a_tracks:
        if ta.length < 1e-6:
            continue
        ux, uy = (ta.x2 - ta.x1) / ta.length, (ta.y2 - ta.y1) / ta.length
        nx, ny = -uy, ux
        pa = _project(ta, ux, uy)
        for tb in b_tracks:
            if tb.layer != ta.layer or tb.length < 1e-6:
                continue
            d_ang = abs(ta.angle - tb.angle)
            d_ang = min(d_ang, 180.0 - d_ang)
            if d_ang > angle_tol_deg:
                continue
            mx, my = (tb.x1 + tb.x2) / 2 - ta.x1, (tb.y1 + tb.y2) / 2 - ta.y1
            center = abs(mx * nx + my * ny)
            spacing = center - (ta.width + tb.width) / 2
            if spacing <= 0 or spacing > max_spacing:
                continue
            pb = _project(tb, ux, uy)
            overlap = min(pa[1], pb[1]) - max(pa[0], pb[0])
            if overlap <= 0:
                continue
            runs.append(ParallelRun(layer=ta.layer, width=(ta.width + tb.width) / 2,
                                    spacing=spacing, length=overlap))
    return runs


def dominant_run(runs: list[ParallelRun], round_to: float = 0.005) -> ParallelRun | None:
    """En uzun toplam kosuya sahip (katman, genislik, aralik) grubunu dondurur."""
    if not runs:
        return None
    acc: dict[tuple[str, float, float], float] = defaultdict(float)
    for r in runs:
        key = (r.layer, round(r.width / 0.001) * 0.001, round(r.spacing / round_to) * round_to)
        acc[key] += r.length
    (layer, w, s), length = max(acc.items(), key=lambda kv: kv[1])
    return ParallelRun(layer=layer, width=w, spacing=s, length=length)


def worst_coupling_run(runs: list[ParallelRun], round_to: float = 0.005) -> ParallelRun | None:
    """En yakin araliktaki grubu (toplam uzunluguyla) dondurur."""
    if not runs:
        return None
    acc: dict[tuple[str, float, float], float] = defaultdict(float)
    for r in runs:
        key = (r.layer, round(r.width / 0.001) * 0.001, round(r.spacing / round_to) * round_to)
        acc[key] += r.length
    (layer, w, s), length = min(acc.items(), key=lambda kv: (kv[0][2], -kv[1]))
    return ParallelRun(layer=layer, width=w, spacing=max(s, round_to), length=length)


def total_length(board: Board, net: str) -> float:
    return sum(t.length for t in board.tracks_of(net)) + sum(a.length for a in board.arcs if a.net == net)


def via_count(board: Board, net: str) -> int:
    return sum(1 for v in board.vias if v.net == net)


def hypot(a: float, b: float) -> float:
    return math.hypot(a, b)
