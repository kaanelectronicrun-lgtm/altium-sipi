# fd2d / analitik / openEMS karsilastirmasi

Referans: openEMS ince. Yuzde farklar (cozucu - referans) / referans.

| Yapi | Buyukluk | fd2d | fark | Analitik | fark | openEMS hizli | fark | openEMS ince |
|---|---|---|---|---|---|---|---|---|
| CLK_25M (Top Layer, w=0.170) | Z0 (ohm) | 49.27 | -0.1% | 50.91 | +3.3% | 49.05 | -0.5% | 49.30 |
|  | eps_eff | 3.099 | -0.6% | 2.915 | -6.5% | 3.121 | +0.1% | 3.118 |
| DDR_DQ0 (Mid-Layer 1, w=0.160) | Z0 (ohm) | 50.28 | +0.8% | 50.88 | +2.0% | 49.66 | -0.4% | 49.88 |
|  | eps_eff | 4.260 | +0.2% | 4.250 | -0.0% | 4.250 | -0.0% | 4.251 |
| DDR_DQ1 (Top Layer, w=0.080) | Z0 (ohm) | 67.89 | +0.2% | 71.39 | +5.3% | 67.27 | -0.8% | 67.78 |
|  | eps_eff | 2.945 | -0.6% | 2.688 | -9.2% | 2.966 | +0.1% | 2.962 |
| USB_D_P/USB_D_N (Top Layer, w=0.150, s=0.120) | Zdiff (ohm) | 86.91 | +0.5% | 92.10 | +6.4% | 85.86 | -0.8% | 86.52 |
|  | Zeven (ohm) | 60.06 | -0.3% | - | - | 59.95 | -0.5% | 60.22 |
|  | eps_eff tek/odd | 2.747 | +0.6% | - | - | 2.749 | +0.7% | 2.729 |
|  | eps_eff cift/even | 3.300 | -0.6% | - | - | 3.331 | +0.4% | 3.319 |
| CLK_25M/SPI_MOSI (Top Layer, w=0.170, s=0.150) | Zdiff (ohm) | 85.73 | +0.4% | 90.25 | +5.7% | 84.87 | -0.6% | 85.40 |
|  | Zeven (ohm) | 54.93 | -0.3% | - | - | 54.86 | -0.4% | 55.10 |
|  | eps_eff tek/odd | 2.811 | +0.7% | - | - | 2.793 | +0.0% | 2.791 |
|  | eps_eff cift/even | 3.322 | -0.6% | - | - | 3.354 | +0.4% | 3.341 |
|  | NEXT Kb (%) | 6.16 | -2.7% | - | - | 6.37 | +0.8% | 6.33 |
|  | FEXT % (30 mm) | 2.40 | -7.0% | - | - | 2.63 | +2.0% | 2.58 |

## Notlar

- Dis katman hatlarinda 10 um lehim maskesi (er 3.5) fd2d ve openEMS'te var. Analitik microstrip formulu maskeyi icermez; maske Z0'i yaklasik %3 dusurur.
- Analitik Zdiff: microstrip ciftte IPC-2141 yaklasimi, gomulu (stripline) ciftte Cohn'un cozumu + kalinlik duzeltmesi. Ikisi de yalniz tahmin; karar icin fd2d kullanilir.

## openEMS ayarlari

- Model: duz hat, kalin PEC iz, kayipsiz; iki ucta PML_8. Besleme iz ile GND arasinda E kaynagi (stripline'da iz ile iki duzlem arasinda simetrik).
- Z ve eps_eff iki olcum duzleminde (4.2 mm arali) gerilim ve akimdan; hat sonu yansimalarindan etkilenmez.
- Gauss darbesi 0-10 GHz; Z ve eps_eff 1-3 GHz bandinin medyani (quasi-TEM, fd2d statik).
- Hizli mesh: iz cevresi en ince 10 um, uzakta en kaba 150 um, yayilma yonu 100 um, her dielektrik 16 hucre, hat boyu 12 mm, bitis olcutu 0.0001 (-40 dB).
- Ince mesh: en ince 5 um, yayilma 50 um, dielektrik basina 20 hucre, en kaba 100 um.
- Cift hatlar cift (even) ve tek (odd) modda ayri simule edildi; NEXT/FEXT bu iki moddan L ve C matrisleri cikarilarak hesaplandi (fd2d ile ayni tanim).
- FEXT %: |FEXT faktoru| x paralel boy / v / yukselme suresi (300 ps), sipi'nin crosstalk kontroluyle ayni formul.
- Toplam openEMS suresi: 20.4 dk.
