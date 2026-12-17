# EM capraz kontrol

Araclar: fastercap: Running FasterCap version 6.0.7, fasthenry: Running FastHenry 3.0.1 (28May12), ngspice: ngspice-42 : Circuit level simulation program

## Kesitler (fd2d referans, lehim maskesiz)

| Katman | w/s mm | Netler | Z0 fd2d | Z0 analitik (%) | Z0 FasterCap (%) | eeff fd2d | eeff FC (%) | Zdiff fd2d | Zdiff FC (%) | NEXT fd2d | NEXT FC (%) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Top Layer | 0.170 | CLK_25M, DDR_DQ0, DDR_DQ1 | 50.75 | 50.91 (0.3) | 51.58 (1.6) | 2.917 | 2.907 (-0.4) | yok | yok (yok) | yok | yok (yok) |
| Mid-Layer 1 | 0.160 | DDR_DQ0, DDR_DQ1 | 50.28 | 50.88 (1.2) | 50.37 (0.2) | 4.260 | 4.301 (1.0) | yok | yok (yok) | yok | yok (yok) |
| Top Layer | 0.080 | DDR_DQ1 | 70.95 | 71.39 (0.6) | 73.07 (3.0) | 2.692 | 2.648 (-1.6) | yok | yok (yok) | yok | yok (yok) |
| Top Layer | 0.150 | USB_D_N, USB_D_P | 54.09 | 54.28 (0.4) | 55.14 (1.9) | 2.876 | 2.849 (-0.9) | yok | yok (yok) | yok | yok (yok) |
| Top Layer | 0.150/0.120 | USB_D_P, USB_D_N | 53.33 | 54.28 (1.8) | 53.83 (0.9) | 2.881 | 2.854 (-0.9) | 90.85 | 91.72 (1.0) | 0.0752 | 0.0750 (-0.2) |
| Top Layer | 0.170/0.150 | CLK_25M, SPI_MOSI | 50.34 | 50.91 (1.1) | 50.99 (1.3) | 2.915 | 2.884 (-1.1) | 89.04 | 90.74 (1.9) | 0.0582 | 0.0555 (-4.7) |

Lehim maskesiyle fd2d (analizde kullanilan): Top Layer 0.170 -> 49.27 ohm, Top Layer 0.080 -> 67.89 ohm, Top Layer 0.150 -> 52.39 ohm, Top Layer 0.150 -> 51.46 ohm, Top Layer 0.170 -> 48.77 ohm

## Crosstalk zaman domeni (ngspice CPL, 0.5 V gelen dalga)

| Netler | Paralel mm | NEXT ngspice V | NEXT numpy V | NEXT formul V | FEXT ngspice V | FEXT numpy V | FEXT formul V |
|---|---|---|---|---|---|---|---|
| USB_D_P / USB_D_N | 25.0 | 0.0353 | 0.0353 | 0.0355 | -0.0131 | -0.0130 | -0.0128 |
| CLK_25M / SPI_MOSI | 30.0 | 0.0293 | 0.0293 | 0.0291 | -0.0139 | -0.0137 | -0.0137 |

## Via DDR_DQ0 (Top Layer -> Mid-Layer 1, delik 0.2 mm, pad 0.45 mm, antipad 0.75 mm)

Varsayim: antipad = pad + 0.3 mm ve donus via'si 1.0 mm uzakta (kart verisinde yok).

| Buyukluk | FastHenry / FasterCap | Analitik | Fark |
|---|---|---|---|
| Iki via dongusu, duzlemsiz (ayni tanim) | 0.168 nH | 2(Lp-M) 0.153 nH | 9.8 % |
| Gecis dongu L, duzlemler + donus via'si (iz uclari cikarilmis) | 0.499 nH | formulu yok | |
| Namlu oz L (Rosa) | | 0.089 nH | |
| Johnson pratik L | | 0.215 nH | |
| R (1 GHz, DC'ye yakin) | 8.93 mohm | | |
| Via-toprak C | 0.162 pF | Johnson 0.129 pF | 25.5 % |

Pi modeli: L 0.499 nH, C 0.162 pF (iki yarim). ngspice ile scikit-rf S-parametre farki: S11 1.4e-07, S21 1.4e-07. Touchstone: via_DDR_DQ0.s2p

openEMS 3D (276750 hucre, 43.9 s), 5.0 mm iz + via + 5.0 mm iz:

| f | S21 openEMS | S21 model | S21 yalniz hat | S11 openEMS | S11 model | S11 yalniz hat | kayip guc % |
|---|---|---|---|---|---|---|---|
| 2GHz | -0.14 | -0.02 | -0.02 | -24.2 | -22.6 | -23.7 | 2.9 |
| 5GHz | -0.22 | -0.03 | -0.03 | -19.2 | -22.4 | -21.6 | 3.7 |
| 10GHz | -0.47 | -0.02 | -0.02 | -13.1 | -24.1 | -23.4 | 5.3 |
| 20GHz | -0.81 | -0.18 | -0.04 | -15.2 | -13.8 | -20.7 | 13.9 |

## Kanal DDR_DQ0 (iz + via + iz)

TDR ngspice ile numpy: en buyuk fark 0.43 ohm, rms 0.019 ohm; Z aralik ngspice 47.2-56.7 ohm.
PRBS7 goz (3.2 Gb/s): yukseklik ngspice 0.470 V, numpy 0.471 V (-0.27 %); genislik 0.95 UI.

## PDN +3V3 (PWR/GND2, 0.700 mm)

Duzlem C 0.093 nF; FastHenry montaj+yayilma L 1.339 nH (analitik yayilma 1.370 nH, -2.2 %).
Hedef 165 mohm; en yuksek |Z| 5265 mohm @ 1000 MHz; hedef 133.4-1000 MHz bandinda asiliyor. ngspice ile numpy en buyuk bagil fark 4.4e-06.

Toplam sure 98.9 s.
