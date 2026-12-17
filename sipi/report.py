"""Tek dosyalik HTML rapor (internet gerektirmez). Canli PySide6 paneli gelene kadar bunu kullanin."""
from __future__ import annotations

import html
import json
from pathlib import Path


def _svg_tdr(t: list[float], z: list[float], target: float | None) -> str:
    if not t:
        return ""
    w, h, pad = 360, 140, 28
    t_max = max(t) or 1.0
    z_lo = min(min(z), target or min(z)) - 5
    z_hi = max(max(z), target or max(z)) + 5
    sx = lambda v: pad + (w - 2 * pad) * v / t_max
    sy = lambda v: h - pad - (h - 2 * pad) * (v - z_lo) / (z_hi - z_lo)
    pts = " ".join(f"{sx(a):.1f},{sy(b):.1f}" for a, b in zip(t, z))
    tgt = ""
    if target:
        tgt = (f'<line x1="{pad}" x2="{w - pad}" y1="{sy(target):.1f}" y2="{sy(target):.1f}" '
               f'stroke="#999" stroke-dasharray="4 3"/>')
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<rect x="{pad}" y="{pad}" width="{w - 2 * pad}" height="{h - 2 * pad}" fill="none" stroke="#ccc"/>'
            f'{tgt}<polyline points="{pts}" fill="none" stroke="#2563eb" stroke-width="1.5"/>'
            f'<text x="{pad}" y="{h - 8}" font-size="10">0</text>'
            f'<text x="{w - pad - 30}" y="{h - 8}" font-size="10">{t_max:.2f} ns</text>'
            f'<text x="2" y="{pad + 4}" font-size="10">{z_hi:.0f}</text>'
            f'<text x="2" y="{h - pad}" font-size="10">{z_lo:.0f}</text></svg>')


def write_html(results: dict, path: Path) -> None:
    e = html.escape
    s = results["summary"]
    rows = []
    for v in results["violations"]:
        rows.append(f"<tr><td>{e(v['type'])}</td><td>{e(v['message'])}</td></tr>")
    viol = "".join(rows) or '<tr><td colspan="2">Ihlal yok</td></tr>'

    nets = []
    for n in results["nets"]:
        segs = "<br>".join(
            f"{e(g['layer'])} w={g['width_mm']} mm, {g['length_mm']} mm: <b>{g['z0']} ohm</b>"
            + (f" ({g['deviation_pct']:+.1f}%)" if "deviation_pct" in g else "")
            for g in n["segments"])
        nets.append(f"<tr><td>{e(n['net'])}</td><td>{n['length_mm']}</td><td>{n['delay_ps']}</td>"
                    f"<td>{n['il_db']} dB @ {n['il_freq_ghz']} GHz</td><td>{segs}</td>"
                    f"<td>{_svg_tdr(n['tdr']['t_ns'], n['tdr']['z'], n.get('target_z0'))}</td>"
                    f"<td><a href=\"{e(n['touchstone'])}\">s2p</a></td></tr>")

    pairs = "".join(
        f"<tr><td>{e(p['pos'])} / {e(p['neg'])}</td><td>{p.get('layer', '-')}</td>"
        f"<td>{p.get('width_mm', '-')} / {p.get('spacing_mm', '-')}</td><td><b>{p.get('z_diff', '-')}</b></td>"
        f"<td>{p['target_zdiff']}</td><td>{p['skew_mm']}</td><td>{p.get('delay_ps', '-')}</td></tr>"
        for p in results["diff_pairs"])
    xts = "".join(
        f"<tr><td>{e(x['net_a'])} / {e(x['net_b'])}</td><td>{e(x['layer'])}</td><td>{x['spacing_mm']}</td>"
        f"<td>{x['parallel_mm']}</td><td>{x.get('next_pct', '-')}</td><td>{x.get('fext_pct', '-')}</td></tr>"
        for x in results["crosstalk"])

    extra = ""
    if results.get("extra") or results.get("analyses"):
        from .analyses import extra_html
        extra = "<h2>Ek analizler</h2><p>" + extra_html(results) + "</p>"
    doc = f"""<!doctype html><html lang="tr"><meta charset="utf-8"><title>SI/PI raporu</title>
<style>body{{font-family:Segoe UI,Arial,sans-serif;margin:24px;color:#111}}table{{border-collapse:collapse;margin:8px 0 24px}}
td,th{{border:1px solid #ddd;padding:4px 8px;vertical-align:top;font-size:13px}}th{{background:#f3f4f6;text-align:left}}</style>
<h1>SI/PI raporu</h1><p>Kaynak: {e(results.get('source', ''))} &middot; cozucu: {e(results['solver'])}</p>
<p>{s['nets']} net, {s['diff_pairs']} diferansiyel cift, {s['crosstalk_pairs']} crosstalk cifti,
<b>{s['violations']} ihlal</b>. Kesit: {s['xs_solved']} cozuldu, {s['xs_cache_hits']} onbellekten. Sure {s['seconds']} s.</p>
<h2>Ihlaller</h2><table><tr><th>Tur</th><th>Aciklama</th></tr>{viol}</table>
<h2>Netler</h2><table><tr><th>Net</th><th>Uzunluk mm</th><th>Gecikme ps</th><th>Kayip</th><th>Segmentler</th><th>TDR</th><th></th></tr>{''.join(nets)}</table>
<h2>Diferansiyel ciftler</h2><table><tr><th>Cift</th><th>Katman</th><th>w / s mm</th><th>Zdiff</th><th>Hedef</th><th>Uzunluk farki mm</th><th>Gecikme ps (tek mod)</th></tr>{pairs}</table>
<h2>Crosstalk</h2><table><tr><th>Netler</th><th>Katman</th><th>Aralik mm</th><th>Paralel mm</th><th>NEXT %</th><th>FEXT %</th></tr>{xts}</table>
{extra}
<script type="application/json" id="data">{json.dumps(results["summary"])}</script></html>"""
    path.write_text(doc, encoding="utf-8")
