"""Altium'un ustunde duran saydam SI/PI paneli (PySide6).

  sipi overlay C:/Projeler/Kartim            # klasoru izler, analizi kendisi calistirir
  sipi overlay C:/Projeler/Kartim_sipi/results.json   # yalnizca sonuc dosyasini gosterir

Ozellikler
  - Cercevesiz, yari saydam, her zaman ustte. Basliktan surukleyerek tasinir.
  - Saydamlik kaydiricisi (%20-%100).
  - "Tiklamalar arkaya gecsin" modu: panel gorunur kalir ama fare Altium'a gider.
    Bu modda basligin yerine her zaman tiklanabilen kucuk bir serit cikar ("Geri al" ve x).
    Ayrica: Ctrl+Alt+S (yalnizca Windows) ya da sistem tepsisindeki SI simgesi.
  - Windows'ta varsayilan olarak yalnizca Altium (ya da panelin kendisi) ondeyken en ustte
    durur; baska bir programa gecince onun arkasina iner. Tepsi menusunden kapatilabilir.
  - results.json degisince kendiliginden yenilenir.
  - Altium'da bir net secilince (SIPILive.pas > StartLive) "Secili" sekmesi o netin
    empedansini, crosstalk'unu, TDR'ini ve diger analiz sonuclarini gosterir.
  - "Analiz" menusu: canli modda calisacak analizleri secer; agir analizleri istenince calistirir.
  - Bir ihlale/nete cift tiklayinca Altium'da o net secilir ve yakinlastirilir
    (Altium'da SIPIListener betigi acik olmali). Net adi panoya da kopyalanir.
"""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QAbstractNativeEventFilter, QFileSystemWatcher, QPoint, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QFont, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem,
                               QMenu, QPushButton, QSlider, QSystemTrayIcon, QTableWidget, QTableWidgetItem,
                               QTabWidget, QVBoxLayout, QWidget)

from . import analyses as A
from .bridge import focus_file_for, read_focus, select_file_for, write_selection

STYLE = """
QWidget#root { background: transparent; }
QLabel, QListWidget, QTableWidget, QTabBar::tab { color: #e5e7eb; font-size: 11px; }
QLabel#title { font-weight: 600; font-size: 12px; }
QLabel#ok { color: #86efac; } QLabel#bad { color: #fca5a5; }
QListWidget, QTableWidget { background: rgba(255,255,255,0.04); border: none; }
QTableWidget { gridline-color: rgba(255,255,255,0.08); }
QHeaderView { background: transparent; }
QTableCornerButton::section { background: #1f2937; border: none; }
QHeaderView::section { background: #1f2937; color: #cbd5e1; border: none; padding: 2px 4px; font-size: 10px; }
QTabWidget::pane { border: none; }
QTabBar::tab { background: transparent; padding: 3px 8px; }
QTabBar::tab:selected { border-bottom: 2px solid #60a5fa; }
QPushButton { color: #e5e7eb; background: rgba(255,255,255,0.08); border: none; border-radius: 4px; padding: 2px 6px; font-size: 11px; }
QPushButton:checked { background: #2563eb; }
QSlider::groove:horizontal { height: 3px; background: rgba(255,255,255,0.2); }
QSlider::handle:horizontal { width: 10px; margin: -4px 0; border-radius: 5px; background: #60a5fa; }
"""

HOTKEY_ID = 0x5150
HEADER_H = 34                       # baslik seridinin yuksekligi (surukleme ve kontrol seridi)
ALTIUM_EXES = {"x2.exe", "dxp.exe"}  # Altium Designer surecleri


class _WinHotkey(QAbstractNativeEventFilter):
    """Windows'ta Ctrl+Alt+S genel kisayolu (tiklama gecirgen modunu acip kapatir)."""

    def __init__(self, callback):
        super().__init__()
        self.callback = callback
        self.ok = False
        if sys.platform != "win32":
            return
        import ctypes
        MOD_ALT, MOD_CONTROL, VK_S = 0x0001, 0x0002, 0x53
        self.ok = bool(ctypes.windll.user32.RegisterHotKey(None, HOTKEY_ID, MOD_ALT | MOD_CONTROL, VK_S))
        self.error = 0 if self.ok else ctypes.GetLastError()

    def nativeEventFilter(self, event_type, message):
        if sys.platform == "win32" and event_type in (b"windows_generic_MSG", "windows_generic_MSG"):
            import ctypes.wintypes
            msg = ctypes.wintypes.MSG.from_address(int(message))
            if msg.message == 0x0312 and msg.wParam == HOTKEY_ID:  # WM_HOTKEY
                self.callback()
                return True, 0
        return False, 0


def _tray_icon() -> QIcon:
    pm = QPixmap(32, 32)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#2563eb"))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(2, 2, 28, 28, 6, 6)
    p.setPen(QColor("white"))
    p.setFont(QFont("Segoe UI", 9, QFont.Bold))
    p.drawText(pm.rect(), Qt.AlignCenter, "SI")
    p.end()
    return QIcon(pm)


def _paint_panel(w: QWidget, alpha: int) -> None:
    p = QPainter(w)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(17, 24, 39, alpha))
    p.setPen(QColor(255, 255, 255, 30))
    p.drawRoundedRect(w.rect().adjusted(0, 0, -1, -1), 10, 10)


class _ControlBar(QWidget):
    """Tiklama gecirgen modda panelin basligini orten kucuk pencere.

    Qt'de girdi gecirgenligi pencere basina bir bayrak oldugu icin baslik ayri bir ust
    pencere olarak durur; boylece panel arkaya gecirilmisken bile "Geri al" ve x tiklanabilir.
    """

    def __init__(self, overlay: "Overlay"):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.overlay = overlay
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 10, 4)
        lay.setSpacing(6)
        self.label = QLabel("SI/PI · tıklamalar arkada")
        self.label.setObjectName("title")
        lay.addWidget(self.label, 1)
        self.btn_back = QPushButton("Geri al")
        self.btn_back.setToolTip("Panel yeniden tıklanabilir olsun")
        self.btn_back.clicked.connect(lambda: overlay.set_click_through(False))
        lay.addWidget(self.btn_back)
        self.btn_close = QPushButton("x")
        self.btn_close.setFixedWidth(22)
        self.btn_close.setToolTip("Paneli kapat")
        self.btn_close.clicked.connect(lambda: QApplication.instance().quit())
        lay.addWidget(self.btn_close)

    def follow(self) -> None:
        g = self.overlay.frameGeometry()
        self.setFixedSize(g.width(), HEADER_H)
        self.move(g.topLeft())
        self.setWindowOpacity(max(self.overlay.windowOpacity(), 0.9))

    def paintEvent(self, _):
        _paint_panel(self, 235)


# ---------------------------------------------------------------- Windows: Altium ondeyken ustte
def _win32_api():
    import ctypes
    from ctypes import wintypes
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.SetWindowPos.argtypes = [wintypes.HWND, ctypes.c_ssize_t, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, ctypes.c_int, wintypes.UINT]
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                             ctypes.POINTER(wintypes.DWORD)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    return ctypes, wintypes, u, k


def _foreground() -> tuple[int, str]:
    """Doner: (on plandaki pencere, sureç adi kucuk harfle; kendi surecimizse '<self>')."""
    ctypes, wintypes, u, k = _win32_api()
    hwnd = u.GetForegroundWindow()
    if not hwnd:
        return 0, ""
    pid = wintypes.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == os.getpid():
        return int(hwnd), "<self>"
    h = k.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return int(hwnd), ""
    buf = ctypes.create_unicode_buffer(520)
    n = wintypes.DWORD(520)
    ok = k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
    k.CloseHandle(h)
    return int(hwnd), (Path(buf.value).name.lower() if ok else "")


def _set_topmost(widgets: list[QWidget], top: bool, behind: int = 0) -> None:
    """top: en uste al. Degilse pencereleri on plandaki pencerenin hemen arkasina koy
    (HWND_NOTOPMOST onlari yine tum normal pencerelerin ustune koyardi)."""
    _, _, u, _ = _win32_api()
    SWP = 0x0001 | 0x0002 | 0x0010   # NOSIZE | NOMOVE | NOACTIVATE
    for w in widgets:
        if w.isVisible():
            u.SetWindowPos(int(w.winId()), -1 if top else behind, 0, 0, 0, 0, SWP)


class _TdrPlot(QWidget):
    """Kucuk TDR cizimi: Z(t) ve hedef cizgisi."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(110)
        self.curves: list[tuple[str, list[float], list[float]]] = []
        self.target: float | None = None

    def set_data(self, curves, target=None) -> None:
        self.curves = [c for c in curves if c[1] and c[2]]
        self.target = target
        self.update()

    def paintEvent(self, _):
        if not self.curves:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(30, 6, -6, -16)
        ts = [x for _, t, _ in self.curves for x in t]
        zs = [x for _, _, z in self.curves for x in z] + ([self.target] if self.target else [])
        t0, t1 = min(ts), max(ts) or 1.0
        z0, z1 = min(zs) - 2, max(zs) + 2
        if z1 - z0 < 10:
            mid = (z0 + z1) / 2
            z0, z1 = mid - 5, mid + 5
        X = lambda t: r.left() + (t - t0) / ((t1 - t0) or 1) * r.width()
        Y = lambda z: r.bottom() - (z - z0) / ((z1 - z0) or 1) * r.height()
        p.setPen(QColor(255, 255, 255, 40))
        p.drawRect(r)
        p.setPen(QColor("#94a3b8"))
        p.setFont(QFont("Segoe UI", 7))
        p.drawText(2, int(Y(z1)) + 8, f"{z1:.0f}")
        p.drawText(2, int(Y(z0)), f"{z0:.0f}")
        p.drawText(r.left(), self.height() - 3, f"TDR (Ω), 0-{t1:.2f} ns")
        if self.target:
            p.setPen(QColor(134, 239, 172, 160))
            p.drawLine(r.left(), int(Y(self.target)), r.right(), int(Y(self.target)))
        colors = ["#60a5fa", "#f59e0b", "#a78bfa", "#f472b6"]
        for k, (_, t, z) in enumerate(self.curves):
            p.setPen(QColor(colors[k % len(colors)]))
            pts = [(X(a), Y(b)) for a, b in zip(t, z)]
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                p.drawLine(int(x1), int(y1), int(x2), int(y2))
        p.end()


def focus_html(results: dict, nets: list[str]) -> str:
    """Secili netler icin ozet (HTML)."""
    if not nets:
        return "Altium'da bir net ya da iz seçin."
    by = {n["net"]: n for n in results.get("nets", [])}
    ex = results.get("extra", {})
    rows = []
    for net in nets[:4]:
        n = by.get(net)
        if n is None:
            rows.append(f"<b>{net}</b>: analiz edilmedi (kural yok ya da izi yok)")
            continue
        z = f"{n['z_min']:.1f}" if abs(n["z_min"] - n["z_max"]) < 0.05 else f"{n['z_min']:.1f}–{n['z_max']:.1f}"
        tgt = f" (hedef {n['target_z0']:g})" if n.get("target_z0") else ""
        rows.append(f"<b>{net}</b>: Z0 {z} Ω{tgt} · {n.get('length_mm', 0):.1f} mm · "
                    f"{n.get('delay_ps', 0):.0f} ps · kayıp {n.get('il_db', 0):.2f} dB @ {n.get('il_freq_ghz', 5):g} GHz"
                    f" · {n.get('vias', 0)} via")
        for sg in n.get("segments", []):
            rows.append(f"&nbsp;&nbsp;{sg['layer']} {sg['width_mm']:.3f} mm: {sg['z0']:.1f} Ω, "
                        f"εeff {sg['eps_eff']:.2f}, {sg['length_mm']:.1f} mm")
    for pr in results.get("diff_pairs", []):
        if pr["pos"] in nets or pr["neg"] in nets:
            rows.append(f"Çift {pr['pos']}/{pr['neg']}: Zdiff {pr.get('z_diff', '-')} Ω (hedef {pr['target_zdiff']:g}), "
                        f"boy farkı {pr.get('skew_mm', 0):.2f} mm")
    for x in results.get("crosstalk", []):
        if x["net_a"] in nets or x["net_b"] in nets:
            rows.append(f"Crosstalk {x['net_a']} ↔ {x['net_b']}: NEXT %{x.get('next_pct', 0):.2f}, "
                        f"FEXT %{x.get('fext_pct', 0):.2f}, aralık {x['spacing_mm']:.3f} mm, paralel {x['parallel_mm']:.1f} mm")
    for e in ex.get("eye", []) or []:
        if e["net"] in nets:
            rows.append(f"Göz {e['bitrate_gbps']:g} Gb/s: yükseklik %{e['eye_height_pct']:.0f}, genişlik {e['eye_width_ui']:.2f} UI")
    circ = ex.get("circuit") or {}
    for r in circ.get("nets", []) or []:
        if r["net"] in nets:
            o = r["overshoot"]
            rows.append(f"Devre ({circ.get('engine')}): overshoot %{o['overshoot_pct']}, undershoot %{o['undershoot_pct']}, "
                        f"TDR {r['tdr']['z_min']:g}-{r['tdr']['z_max']:g} Ω, göz %{r['eye']['height_pct']:g}")
    for x in circ.get("crosstalk", []) or []:
        if any(n in nets for n in x["nets"]):
            rows.append(f"Devre crosstalk {' / '.join(x['nets'])}: NEXT {x['next_mv']:g} mV, FEXT {x['fext_mv']:g} mV")
    for v in ex.get("via", []) or []:
        if any(n in nets for n in v["nets"]):
            rows.append(f"Via {v['from']}→{v['to']}: L {v['l_nh']:.3f} nH, C {v['c_pf']:.3f} pF, "
                        f"S11 {v['s11_db'].get('5GHz', '-')} dB @ 5 GHz")
    for v in results.get("violations", []):
        if any(n in nets for n in (v.get("nets") or [])):
            rows.append(f'<span style="color:#fca5a5">[{v["type"]}] {v["message"]}</span>')
    return "<br>".join(rows)


class Overlay(QWidget):
    results_changed = Signal()

    def __init__(self, results_path: Path, folder: Path | None = None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.results_path = results_path
        self.folder = folder          # verilirse en yeni *.sipi.json'a gore sonuc yolu guncellenir
        self._tick = 0
        self.results: dict = {}
        self._drag: QPoint | None = None
        self._last_mtime = 0.0
        self.settings = QSettings("altium-sipi", "overlay")

        self.setObjectName("root")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self.resize(420, 520)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 10)
        root.setSpacing(6)

        head = QHBoxLayout()
        self.title = QLabel("SI/PI")
        self.title.setObjectName("title")
        head.addWidget(self.title, 1)
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(20, 100)
        self.opacity.setFixedWidth(70)
        self.opacity.setToolTip("Saydamlık")
        self.opacity.valueChanged.connect(lambda v: self.setWindowOpacity(v / 100))
        head.addWidget(self.opacity)
        self.btn_an = QPushButton("Analiz")
        self.btn_an.setToolTip("Hangi analizler çalışsın; ağır analizleri başlat")
        self.an_menu = QMenu(self)
        self.btn_an.setMenu(self.an_menu)
        self.an_menu.aboutToShow.connect(self._build_an_menu)
        head.addWidget(self.btn_an)
        self.btn_through = QPushButton("Arkaya geçir")
        self.btn_through.setCheckable(True)
        self.btn_through.setToolTip("Tıklamalar Altium'a geçsin. Geri almak: üstte çıkan Geri al düğmesi, "
                                    "Ctrl+Alt+S ya da tepsi simgesi")
        self.btn_through.toggled.connect(self.set_click_through)
        head.addWidget(self.btn_through)
        btn_close = QPushButton("x")
        btn_close.setFixedWidth(22)
        btn_close.clicked.connect(QApplication.instance().quit)
        head.addWidget(btn_close)
        root.addLayout(head)

        self.hint = QLabel("")            # kisayol kaydi basarisizsa uyari
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color:#fcd34d; font-size:10px;")
        self.hint.hide()
        root.addWidget(self.hint)

        self.engine_hint = QLabel("")     # ngspice secili ama kurulu degilse
        self.engine_hint.setWordWrap(True)
        self.engine_hint.setStyleSheet("color:#fcd34d; font-size:10px;")
        self.engine_hint.hide()
        root.addWidget(self.engine_hint)

        self.summary = QLabel("Sonuç bekleniyor…")
        self.summary.setWordWrap(True)
        root.addWidget(self.summary)

        self.tabs = QTabWidget()
        self.viol = QListWidget()
        self.viol.setWordWrap(True)
        self.viol.itemDoubleClicked.connect(self._on_violation)
        self.nets = self._table(["Net", "Z0 (Ω)", "Hedef", "Kayıp dB", "Gecikme ps"])
        self.pairs = self._table(["Çift", "Zdiff (Ω)", "Hedef", "w/s mm", "Boy farkı mm", "Gecikme ps"])
        self.xt = self._table(["Netler", "NEXT %", "FEXT %", "Aralık mm", "Paralel mm"])
        for t in (self.nets, self.pairs, self.xt):
            t.cellDoubleClicked.connect(lambda r, c, tb=t: self._on_row(tb, r))
        self.focus_w = QWidget()
        fl = QVBoxLayout(self.focus_w)
        fl.setContentsMargins(4, 4, 4, 4)
        self.focus_lbl = QLabel("Altium'da bir net ya da iz seçin (StartLive açık olmalı).")
        self.focus_lbl.setWordWrap(True)
        self.focus_lbl.setTextFormat(Qt.RichText)
        self.focus_lbl.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        fl.addWidget(self.focus_lbl)
        self.tdr = _TdrPlot()
        fl.addWidget(self.tdr)
        fl.addStretch(1)
        self.extra_lbl = QLabel("")
        self.extra_lbl.setWordWrap(True)
        self.extra_lbl.setTextFormat(Qt.RichText)
        self.extra_lbl.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.tabs.addTab(self.focus_w, "Seçili")
        self.tabs.addTab(self.viol, "İhlaller")
        self.tabs.addTab(self.nets, "Netler")
        self.tabs.addTab(self.pairs, "Çiftler")
        self.tabs.addTab(self.xt, "Crosstalk")
        self.tabs.addTab(self.extra_lbl, "Diğer")
        self.tabs.setCurrentWidget(self.viol)
        self.focus_nets: list[str] = []
        self._focus_seq = None
        root.addWidget(self.tabs, 1)

        self.status = QLabel("")
        self.status.setStyleSheet("color:#94a3b8; font-size:10px;")
        root.addWidget(self.status)

        self.opacity.setValue(int(self.settings.value("opacity", 85)))
        pos = self.settings.value("pos")
        if isinstance(pos, QPoint):
            self.move(pos)
        else:
            geo = QGuiApplication.primaryScreen().availableGeometry()
            self.move(geo.right() - self.width() - 20, geo.top() + 80)

        self.watcher = QFileSystemWatcher(self)
        self.watcher.fileChanged.connect(lambda _: self.reload())
        self.watcher.directoryChanged.connect(lambda _: self.reload())
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.reload)
        self.poll.start(1000)       # os.replace ile degisen dosyalari kacirmamak icin yedek
        self.results_changed.connect(self.reload)
        self.bar = _ControlBar(self)
        self.hotkey_ok: bool | None = None   # run() doldurur; None = denenmedi
        self.only_altium = sys.platform == "win32" and \
            str(self.settings.value("only_altium", "true")).lower() == "true"
        self._top: bool | None = None
        self.zorder = QTimer(self)
        self.zorder.timeout.connect(self._update_zorder)
        if sys.platform == "win32":
            self.zorder.start(400)
        self.reload()

    # ------------------------------------------------------------------ yardimcilar
    def _table(self, headers: list[str]) -> QTableWidget:
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.verticalHeader().setVisible(False)
        h = t.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.ResizeToContents)
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        t.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        t.setEditTriggers(QTableWidget.NoEditTriggers)
        t.setSelectionBehavior(QTableWidget.SelectRows)
        return t

    def _fill(self, t: QTableWidget, rows: list[tuple[list, list[str], bool]]) -> None:
        t.setRowCount(len(rows))
        for r, (cells, nets, bad) in enumerate(rows):
            for c, v in enumerate(cells):
                it = QTableWidgetItem("-" if v is None else str(v))
                if bad:
                    it.setForeground(QColor("#fca5a5"))
                if c == 0:
                    it.setData(Qt.UserRole, nets)
                t.setItem(r, c, it)

    # ------------------------------------------------------------------ veri
    def reload(self) -> None:
        self._tick += 1
        if self.folder is not None and (not self.results_path.exists() or self._tick % 5 == 0):
            new, _ = _resolve(self.folder)
            if new != self.results_path:   # yeni bir kart disa aktarildi
                self.results_path = new
                self._last_mtime = 0.0
        p = self.results_path
        for path in (str(p), str(p.parent)):
            if p.exists() and path not in self.watcher.files() + self.watcher.directories():
                self.watcher.addPath(path)
        if not p.exists():
            if self.folder is not None:
                self.summary.setText("Altium'da ExportSIPI'yi çalıştır; sonuçlar burada görünecek.\n"
                                     f"İzlenen klasör: {self.folder}")
            else:
                self.summary.setText(f"Sonuç dosyası yok: {p}")
            return
        mtime = p.stat().st_mtime
        if mtime == self._last_mtime:
            self._check_focus()
            return
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return  # yazim suruyor; bir sonraki turda tekrar dene
        self._last_mtime = mtime
        self.results = data
        self.populate()
        self._check_focus()

    # ------------------------------------------------------------------ Altium'da secili net
    def _check_focus(self) -> None:
        src = self.results.get("source", "")
        if not src:
            return
        got = read_focus(focus_file_for(src, self.results_path))
        if got is None or got[0] == self._focus_seq:
            return
        first = self._focus_seq is None
        self._focus_seq = got[0]
        if first:
            return                    # acilista eski secimi gosterme
        self.show_focus(got[1])

    def show_focus(self, nets: list[str], switch: bool = True) -> None:
        self.focus_nets = nets
        self.focus_lbl.setText(focus_html(self.results, nets))
        by = {n["net"]: n for n in self.results.get("nets", [])}
        curves = [(n, by[n]["tdr"]["t_ns"], by[n]["tdr"]["z"]) for n in nets[:4]
                  if n in by and by[n].get("tdr")]
        tgt = next((by[n].get("target_z0") for n in nets if n in by and by[n].get("target_z0")), None)
        self.tdr.set_data(curves, tgt)
        if nets and switch:
            self.tabs.setCurrentWidget(self.focus_w)

    # ------------------------------------------------------------------ analiz secimi
    def _config(self) -> dict:
        return A.load_config(self.folder) if self.folder else {}

    def _build_an_menu(self) -> None:
        m = self.an_menu
        m.clear()
        if self.folder is None:
            a = m.addAction("Analiz seçimi yalnız klasör izlenirken")
            a.setEnabled(False)
            return
        cfg = self._config()
        enabled = cfg.get("enabled") or A.default_set(live=True)
        heavy = cfg.get("heavy", [])
        m.addSection("Canlı modda çalışsın")
        for k, an in A.ANALYSES.items():
            if an.weight == "ağır":
                continue
            act = m.addAction(f"{an.label}  [{an.weight}]")
            act.setCheckable(True)
            act.setChecked(k in enabled)
            act.toggled.connect(lambda on, key=k: self.set_analysis(key, on))
        m.addSection("Ağır analizler (istenince)")
        for k in A.HEAVY:
            act = m.addAction(A.ANALYSES[k].label)
            act.setCheckable(True)
            act.setChecked(k in heavy)
            act.toggled.connect(lambda on, key=k: self.set_heavy(key, on))
        run = m.addAction("Seçili ağır analizleri şimdi çalıştır")
        run.setEnabled(bool(heavy))
        run.triggered.connect(self.run_heavy)
        m.addSection("Devre analizi motoru")
        have = self._ngspice() is not None
        cur = cfg.get("engine", "auto")
        grp = QActionGroup(m)
        grp.setExclusive(True)
        for key, label in (("auto", "Otomatik (ngspice varsa ngspice)"),
                           ("ngspice", "ngspice" + ("" if have else " (kurulu değil, numpy kullanılır)")),
                           ("numpy", "numpy (hızlı, harici araç gerekmez)")):
            act = m.addAction(label)
            act.setCheckable(True)
            act.setChecked(cur == key)
            grp.addAction(act)
            act.triggered.connect(lambda _=False, k=key: self.set_engine(k))

    def _ngspice(self) -> str | None:
        if not hasattr(self, "_ng_ver"):
            from .circuit import ngspice_status
            try:
                self._ng_ver = ngspice_status()
            except Exception:                                    # pragma: no cover
                self._ng_ver = None
        return self._ng_ver

    def set_engine(self, key: str) -> None:
        cfg = self._config()
        cfg["engine"] = key
        A.save_config(self.folder, cfg)
        self._engine_hint()

    def _engine_hint(self) -> None:
        eng = self._config().get("engine", "auto") if self.folder else "auto"
        c = (self.results or {}).get("extra", {}).get("circuit") or {}
        msg = ""
        if eng == "ngspice" and self._ngspice() is None:
            msg = "ngspice kurulu değil; devre analizi numpy ile yapılıyor. Kurmak için KUR_EMTOOLS.bat."
        elif c.get("note") and eng != "numpy":
            msg = c["note"]
        self.engine_hint.setText(msg)
        self.engine_hint.setVisible(bool(msg))

    def set_analysis(self, key: str, on: bool) -> None:
        cfg = self._config()
        en = [k for k in (cfg.get("enabled") or A.default_set(live=True)) if k != key]
        if on:
            en.append(key)
        cfg["enabled"] = [k for k in A.ANALYSES if k in en]
        A.save_config(self.folder, cfg)
        self.status.setText("Analiz seçimi kaydedildi; sonuçlar yenileniyor…")

    def set_heavy(self, key: str, on: bool) -> None:
        cfg = self._config()
        hv = [k for k in cfg.get("heavy", []) if k != key] + ([key] if on else [])
        cfg["heavy"] = [k for k in A.HEAVY if k in hv]
        A.save_config(self.folder, cfg)

    def run_heavy(self) -> None:
        cfg = self._config()
        cfg["heavy_seq"] = int(cfg.get("heavy_seq", 0)) + 1
        A.save_config(self.folder, cfg)
        self.status.setText("Ağır analizler başladı: " + ", ".join(cfg.get("heavy", [])) +
                            ". Bitince Diğer sekmesinde görünür.")

    def populate(self) -> None:
        d = self.results
        s = d.get("summary", {})
        name = Path(d.get("source", "").replace("\\", "/")).name or "kart"
        self.title.setText(f"SI/PI  {name}")
        n_v = s.get("violations", 0)
        color = "#fca5a5" if n_v else "#86efac"
        self.summary.setText(
            f'<span style="color:{color}; font-weight:600">{n_v} ihlal</span>'
            f" &middot; {s.get('nets', 0)} net &middot; {s.get('diff_pairs', 0)} çift"
            f" &middot; {s.get('crosstalk_pairs', 0)} crosstalk &middot; {s.get('seconds', 0)} s")

        self.viol.clear()
        for v in d.get("violations", []):
            it = QListWidgetItem(f"[{v['type']}] {v['message']}")
            it.setForeground(QColor("#fca5a5"))
            nets = v.get("nets") or [x for x in v.get("net", "").split("/") if x]
            it.setData(Qt.UserRole, nets)
            self.viol.addItem(it)
        if not d.get("violations"):
            self.viol.addItem(QListWidgetItem("İhlal yok"))

        self.extra_lbl.setText(A.extra_html(d))
        self._engine_hint()
        if self.focus_nets:
            self.show_focus(self.focus_nets, switch=False)
        bad_nets = {n for v in d.get("violations", []) for n in (v.get("nets") or [])}
        self._fill(self.nets, [
            ([n["net"], f"{n['z_min']:.1f}" if f"{n['z_min']:.1f}" == f"{n['z_max']:.1f}" else f"{n['z_min']:.1f}–{n['z_max']:.1f}",
              n.get("target_z0"), n.get("il_db"), n.get("delay_ps")], [n["net"]], n["net"] in bad_nets)
            for n in d.get("nets", [])])
        self._fill(self.pairs, [
            ([f"{p['pos']}/{p['neg']}", p.get("z_diff"), p["target_zdiff"],
              f"{p.get('width_mm', '-')}/{p.get('spacing_mm', '-')}", p.get("skew_mm"), p.get("delay_ps")],
             [p["pos"], p["neg"]], p["pos"] in bad_nets)
            for p in d.get("diff_pairs", [])])
        self._fill(self.xt, [
            ([f"{x['net_a']}/{x['net_b']}", x.get("next_pct"), x.get("fext_pct"), x["spacing_mm"], x["parallel_mm"]],
             [x["net_a"], x["net_b"]], x["net_a"] in bad_nets and x["net_b"] in bad_nets)
            for x in d.get("crosstalk", [])])
        self.status.setText("Çift tıklayın: net Altium'da seçilir")

    # ------------------------------------------------------------------ Altium'a secim
    def _on_violation(self, item: QListWidgetItem) -> None:
        self.send_to_altium(item.data(Qt.UserRole) or [])

    def _on_row(self, table: QTableWidget, row: int) -> None:
        it = table.item(row, 0)
        self.send_to_altium(it.data(Qt.UserRole) if it else [])

    def send_to_altium(self, nets: list[str]) -> None:
        if not nets:
            return
        QGuiApplication.clipboard().setText(nets[0])
        target = select_file_for(self.results.get("source", ""), self.results_path)
        try:
            write_selection(target, nets)
            self.status.setText(f"Altium'a gönderildi: {', '.join(nets)}")
        except OSError as e:
            self.status.setText(f"Köprü dosyası yazılamadı: {e}")

    # ------------------------------------------------------------------ pencere davranisi
    def set_hotkey_state(self, ok: bool, error: int = 0) -> None:
        self.hotkey_ok = ok
        if ok:
            self.hint.hide()
            return
        self.hint.setText(f"Ctrl+Alt+S kısayolu kaydedilemedi (başka bir program kullanıyor olabilir, "
                          f"hata {error}). Arkaya geçirince üstte çıkan Geri al düğmesini kullanın.")
        self.hint.show()

    def set_only_altium(self, on: bool) -> None:
        self.only_altium = on
        self.settings.setValue("only_altium", "true" if on else "false")
        self._top = None
        if not on and sys.platform == "win32":
            _set_topmost([self, self.bar], True)

    def _update_zorder(self) -> None:
        if not self.only_altium or sys.platform != "win32" or not self.isVisible():
            return
        hwnd, exe = _foreground()
        if not exe:
            return                      # masaustu ya da okunamayan surec: oldugu gibi kalsin
        top = exe == "<self>" or exe in ALTIUM_EXES
        if top == self._top:
            return
        self._top = top
        _set_topmost([self, self.bar], top, behind=hwnd)

    def set_click_through(self, on: bool) -> None:
        self.setWindowFlag(Qt.WindowTransparentForInput, on)
        self.show()  # bayrak degisince pencere yeniden gosterilmeli
        if on:
            self.bar.follow()
            self.bar.show()
            self.bar.raise_()
            tray = getattr(self, "_tray", None)
            if tray is not None and not self.settings.value("through_tip_shown", False, type=bool):
                tray.showMessage("SI/PI", "Tıklamalar arkada. Geri almak: üstteki Geri al, Ctrl+Alt+S "
                                 "ya da bu simge.", QSystemTrayIcon.Information, 5000)
                self.settings.setValue("through_tip_shown", True)
        else:
            self.bar.hide()
        self._top = None                # pencere yeniden olustu, z-sirasi yeniden uygulanmali
        if self.btn_through.isChecked() != on:
            self.btn_through.blockSignals(True)
            self.btn_through.setChecked(on)
            self.btn_through.blockSignals(False)
        if hasattr(self, "tray_action"):
            self.tray_action.setChecked(on)

    def toggle_click_through(self) -> None:
        self.set_click_through(not bool(self.windowFlags() & Qt.WindowTransparentForInput))

    def paintEvent(self, _):
        _paint_panel(self, 215)

    def moveEvent(self, e):
        if hasattr(self, "bar") and self.bar.isVisible():
            self.bar.follow()
        super().moveEvent(e)

    def resizeEvent(self, e):
        if hasattr(self, "bar") and self.bar.isVisible():
            self.bar.follow()
        super().resizeEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() < HEADER_H:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _):
        self._drag = None

    def closeEvent(self, e):
        self.settings.setValue("pos", self.pos())
        self.settings.setValue("opacity", self.opacity.value())
        self.bar.close()
        super().closeEvent(e)


def _resolve(target: Path) -> tuple[Path, Path | None]:
    """Doner: (results.json yolu, izlenecek klasor veya None)."""
    if target.is_file() and target.name.endswith(".json") and not target.name.endswith(".sipi.json"):
        return target, None
    folder = target if target.is_dir() else target.parent
    boards = sorted(folder.rglob("*.sipi.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if boards:
        b = boards[0]
        return b.parent / (b.name.replace(".sipi.json", "") + "_sipi") / "results.json", folder
    return folder / "results.json", folder


def pick_folder() -> Path | None:
    """Kart klasorunu bir pencereyle sor; son secilen klasor hatirlanir."""
    from PySide6.QtWidgets import QFileDialog
    st = QSettings("altium-sipi", "overlay")
    last = str(st.value("last_folder", "") or "")
    d = QFileDialog.getExistingDirectory(None, "Kart klasörünü seç (PcbDoc'un olduğu klasör)", last)
    if not d:
        return None
    st.setValue("last_folder", d)
    return Path(d)


def make_tray(app: QApplication, w: Overlay) -> QSystemTrayIcon | None:
    """Sistem tepsisi simgesi. Sol tik: paneli one getirir ve tiklama gecirmeyi kapatir."""
    if not QSystemTrayIcon.isSystemTrayAvailable():
        w.hint.setText((w.hint.text() + " " if w.hint.text() else "") +
                       "Sistem tepsisi bulunamadı; paneli x ya da Geri al ile yönetin.")
        w.hint.show()
        return None
    tray = QSystemTrayIcon(_tray_icon(), app)
    menu = QMenu()
    act = QAction("Tıklamalar arkaya geçsin  (Ctrl+Alt+S)", menu, checkable=True)
    act.toggled.connect(w.set_click_through)
    w.tray_action = act
    menu.addAction(act)
    show = QAction("Paneli göster / gizle", menu)
    show.triggered.connect(lambda: w.setVisible(not w.isVisible()))
    menu.addAction(show)
    if sys.platform == "win32":
        alt = QAction("Yalnızca Altium öndeyken üstte kal", menu, checkable=True)
        alt.setChecked(w.only_altium)
        alt.toggled.connect(w.set_only_altium)
        menu.addAction(alt)
    menu.addSeparator()
    quit_act = QAction("Kapat", menu)
    quit_act.triggered.connect(app.quit)
    menu.addAction(quit_act)
    w.quit_action = quit_act

    def activated(reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            w.set_click_through(False)
            w.show()
            w.raise_()
    tray.activated.connect(activated)
    tray.setContextMenu(menu)
    tray.setToolTip("altium-sipi: sol tık paneli geri getirir, sağ tık menü")
    tray.show()
    w._tray = tray
    w._tray_menu = menu
    return tray


def run(target: Path | None, rules: str | None = None, solver: str = "fd2d", jobs: int = 0,
        analyze: bool = True) -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)
    if target is None:
        target = pick_folder()
        if target is None:
            return 0
    results_path, folder = _resolve(target)
    if folder is not None and analyze:
        from .watcher import watch
        threading.Thread(target=watch, args=(folder, rules, solver, jobs), daemon=True).start()

    w = Overlay(results_path, folder)
    make_tray(app, w)

    hk = _WinHotkey(w.toggle_click_through)
    if hk.ok:
        app.installNativeEventFilter(hk)
        w._hotkey = hk
    if sys.platform == "win32":
        w.set_hotkey_state(hk.ok, hk.error)
    w.show()
    return app.exec()
