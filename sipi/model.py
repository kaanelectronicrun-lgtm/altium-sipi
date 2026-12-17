"""Ortak PCB veri modeli (Universal PCB Data Model).

Tum uzunluklar milimetre, acilar derece cinsindendir. Altium koprusu
(altium/ExportSIPI.pas) bu semaya uyan bir JSON uretir; ileride IPC-2581
veya baska bir kaynak da ayni modele donusturulebilir.
"""
from __future__ import annotations

import fnmatch
import math
from typing import Literal

from pydantic import BaseModel, Field


class Dielectric(BaseModel):
    name: str = ""
    material: str = ""
    thickness_mm: float = Field(gt=0)
    er: float = Field(gt=1.0)
    tan_d: float | None = None  # Altium V7 API Df vermiyor; kurallardan doldurulur


class CopperLayer(BaseModel):
    id: str                      # Altium Layer2String ciktisi, ornek "Top Layer", "Mid-Layer 1"
    name: str = ""               # kullanicinin verdigi katman adi
    kind: Literal["signal", "plane"] = "signal"
    thickness_mm: float = Field(gt=0)


class Stackup(BaseModel):
    """Ustten alta sirali bakir katmanlar ve aralarindaki dielektrikler.

    dielectrics[i], copper[i] ile copper[i+1] arasindaki dielektriktir,
    bu yuzden len(dielectrics) == len(copper) - 1 olmalidir.
    """
    copper: list[CopperLayer]
    dielectrics: list[Dielectric]
    soldermask_er: float = 3.5    # dis katman izlerini saran lehim maskesi
    soldermask_mm: float = 0.01   # iz ustundeki maske kalinligi; 0 = maske yok

    def index_of(self, layer_id: str) -> int:
        for i, c in enumerate(self.copper):
            if c.id == layer_id or c.name == layer_id:
                return i
        raise KeyError(f"Katman stackup'ta yok: {layer_id}")

    def cross_section(self, layer_id: str) -> "LayerContext":
        """Bir sinyal katmani icin referans duzlemlerine gore kesit bilgisini verir.

        Varsayim: komsu bakir katmanlar referans (GND/PWR) duzlemidir.
        Dis katman -> microstrip, ic katman -> (asimetrik) stripline.
        """
        i = self.index_of(layer_id)
        n = len(self.copper)
        t = self.copper[i].thickness_mm
        if n < 2:
            raise ValueError("Tek katmanli kartta referans duzlemi yok")
        if i == 0 or i == n - 1:
            d = self.dielectrics[0] if i == 0 else self.dielectrics[-1]
            return LayerContext(kind="microstrip", t=t, h1=d.thickness_mm, er1=d.er,
                                tan_d=d.tan_d or 0.0, sm_t=self.soldermask_mm, sm_er=self.soldermask_er)
        above = self.dielectrics[i - 1]
        below = self.dielectrics[i]
        # Iz, alt dielektrigin ustune oturur; ust dielektrik izin ustunden baslar.
        return LayerContext(kind="stripline", t=t, h1=below.thickness_mm, er1=below.er,
                            h2=above.thickness_mm, er2=above.er,
                            tan_d=max(above.tan_d or 0.0, below.tan_d or 0.0))


class LayerContext(BaseModel):
    kind: Literal["microstrip", "stripline"]
    t: float            # iz kalinligi
    h1: float           # izin altindaki dielektrik kalinligi (alt referansa kadar)
    er1: float
    h2: float = 0.0     # stripline: izin ustundeki dielektrik (ust referansa kadar)
    er2: float = 1.0
    tan_d: float = 0.0
    sm_t: float = 0.0   # microstrip: lehim maskesi kalinligi (mm)
    sm_er: float = 3.5


class Net(BaseModel):
    name: str
    net_class: str | None = None


class Track(BaseModel):
    net: str
    layer: str
    x1: float
    y1: float
    x2: float
    y2: float
    width: float = Field(gt=0)

    @property
    def length(self) -> float:
        return math.hypot(self.x2 - self.x1, self.y2 - self.y1)

    @property
    def angle(self) -> float:
        return math.degrees(math.atan2(self.y2 - self.y1, self.x2 - self.x1)) % 180.0


class Arc(BaseModel):
    net: str
    layer: str
    xc: float
    yc: float
    radius: float
    start_deg: float
    end_deg: float
    width: float = Field(gt=0)

    @property
    def length(self) -> float:
        sweep = (self.end_deg - self.start_deg) % 360.0
        return math.radians(sweep) * self.radius


class Via(BaseModel):
    net: str
    x: float
    y: float
    hole: float
    diameter: float
    from_layer: str
    to_layer: str


class Board(BaseModel):
    """Altium'dan gelen tam kart modeli."""
    source: str = ""
    units: Literal["mm"] = "mm"
    stackup: Stackup
    nets: list[Net] = []
    tracks: list[Track] = []
    arcs: list[Arc] = []
    vias: list[Via] = []

    def tracks_of(self, net: str) -> list[Track]:
        return [t for t in self.tracks if t.net == net]

    def net_names(self) -> list[str]:
        names = {n.name for n in self.nets} | {t.net for t in self.tracks}
        return sorted(n for n in names if n)


# --------------------------------------------------------------------------- kurallar
class ImpedanceRule(BaseModel):
    net_pattern: str                    # fnmatch kalibi, ornek "DDR_DQ*"
    z0: float                           # tek uclu hedef (ohm)
    tolerance_pct: float = 10.0

    def matches(self, net: str) -> bool:
        return fnmatch.fnmatchcase(net, self.net_pattern)


class DiffPairRule(BaseModel):
    pos_pattern: str                    # ornek "USB_D_P" veya "*_P"
    neg_suffix_from: str = "_P"         # pozitif ad sonundaki ek
    neg_suffix_to: str = "_N"           # negatif ad icin degistirilecek ek
    zdiff: float
    tolerance_pct: float = 10.0


class CrosstalkRule(BaseModel):
    net_patterns: list[str]             # bu kaliplara uyan netler kendi aralarinda kontrol edilir
    max_next_pct: float = 5.0           # izin verilen geri (NEXT) kuplaj katsayisi, yuzde
    max_check_spacing_mm: float = 1.0   # bundan uzak paralel kosular yok sayilir
    min_parallel_mm: float = 2.0        # bundan kisa paralel kosular yok sayilir


class Rules(BaseModel):
    default_tan_d: float = 0.02
    materials_tan_d: dict[str, float] = {}
    copper_conductivity: float = 5.8e7  # S/m
    impedance: list[ImpedanceRule] = []
    diff_pairs: list[DiffPairRule] = []
    crosstalk: list[CrosstalkRule] = []
    rise_time_ps: float = 100.0        # crosstalk tahmini icin sinyal yukselme suresi
    driver_ohm: float = 25.0           # devre analizi (overshoot): surucu cikis empedansi
    # Lehim maskesi. Altium disa aktarimi maskeyi yazmadigi icin buradan gelir;
    # bos birakilirsa 0.01 mm / er 3.5 (Altium varsayilan Solder Resist). 0 = maske yok.
    soldermask_mm: float | None = None
    soldermask_er: float | None = None
    report_freq_ghz: float = 5.0       # araya girme kaybinin raporlandigi frekans
    f_max_ghz: float = 20.0
    f_points: int = 401
    bitrate_gbps: float = 3.2          # goz diyagrami icin veri hizi
    gnd_patterns: list[str] = ["GND*", "*GND", "*_GND*", "VSS*", "AGND*", "DGND*"]  # EMC on kontrol: donus netleri
