# Harici EM araclari (Windows)

Bu adimlar `KUR.bat` calistiktan sonra yapilir. Program kurulumlarini siz yaparsiniz;
`KUR_EMTOOLS.bat` yalnizca kurulu araclari bulur, yollarini `emtools.json`'a yazar ve testleri calistirir.

## 1. FasterCap ve FastHenry2

1. https://www.fastfieldsolvers.com/download.htm sayfasindan FastFieldSolvers paketini indirip kurun.
   Paket ikisini birlikte kurar (genelde `C:\Program Files (x86)\FastFieldSolvers\...`).
2. FasterCap konsol modunda calisir: `FasterCap.exe dosya.lst -a0.005 -b` (`-b` = pencere acmadan).
3. FastHenry2 Windows'ta pencereli bir programdir; Python onu COM ile surer
   (`FastHenry2.Document`). Bunun icin `.venv`'e `pywin32` gerekir; `KUR_EMTOOLS.bat` yukler.
   Not: COM yolu kodda var ama Windows'ta henuz denenmedi; ilk calistirmada sorun cikarsa
   `kurulum_emtools.log` dosyasini gonderin.

## 2. ngspice

1. https://ngspice.sourceforge.io/download.html sayfasindan Windows 64 bit paketini indirin.
2. `C:\Spice64` altina acin. Kullanilan dosya: `C:\Spice64\bin\ngspice_con.exe` (konsol surumu).
3. ngspice'ta HSPICE'in W-elemani yoktur. Esdegerleri kullanilir: kayipsiz hat `T`,
   RLGC'li hat `TXL`, kuplajli hat `CPL`. Frekansa bagli kayip icin scikit-rf Touchstone'u kullanilir.

## 3. Araclari bulma

`KUR_EMTOOLS.bat` dosyasina cift tiklayin. Uc arac da bulunursa `emtools.json` yazilir ve
`tests\test_emtools.py` calisir. Arac baska bir klasordeyse `emtools.json`'a elle yazin:

```json
{"fastercap": "D:\\Araclar\\FasterCap.exe",
 "fasthenry": "com:FastHenry2.Document",
 "ngspice":   "C:\\Spice64\\bin\\ngspice_con.exe"}
```

Ortam degiskenleri de olur: `SIPI_FASTERCAP`, `SIPI_FASTHENRY`, `SIPI_NGSPICE`.
Kontrol: `.venv\Scripts\python -m sipi emtools`

## 4. openEMS (istege bagli, via icin 3D dogrulama)

openEMS'in Windows paketini https://github.com/thliebig/openEMS-Project/releases sayfasindan indirin
ve openEMS belgelerindeki (https://docs.openems.de) Windows + Python kurulum adimlarini izleyin.
openEMS'in Python modulu ayri bir sanal ortamda olabilir; `emcheck` onu alt surec olarak calistirir:

```
.venv\Scripts\python -m sipi emcheck examples\demo_6L.sipi.json --rules examples\rules.json ^
    --pdn examples\pdn_demo.json --openems-python C:\openEMS\.venv-ems\Scripts\python.exe
```

openEMS DLL'leri PATH'te degilse `SIPI_OPENEMS_LIB` ortam degiskeniyle klasorunu verin.

## 5. Calistirma

```
.venv\Scripts\python -m sipi emcheck examples\demo_6L.sipi.json --rules examples\rules.json --pdn examples\pdn_demo.json
.venv\Scripts\python -m sipi xs --kind microstrip --w 0.17 --h 0.1 --t 0.035 --er 4.1 --solver fastercap
```

Cikti klasoru (`demo_6L_emcheck\`): `EMCHECK.md` (tablolar), `emcheck.json`, via ve kanal
Touchstone dosyalari (`*.s2p`), `tdr.png`, `eye.png`, `pdn.png`, openEMS varsa `via_*_openems.png`.

## KUR.bat'a eklenecek bolum

`KUR.bat`'ta "KURULUM TAMAM" yazisindan hemen once:

```bat
rem ---------------------------------------------------------------- 6. EM araclari (istege bagli)
if exist "%ROOT%\KUR_EMTOOLS.bat" (
  echo [6/6] Harici EM araclari kontrol ediliyor: FasterCap, FastHenry2, ngspice...
  "%VPY%" -m sipi emtools --write "%ROOT%\emtools.json" >> "%LOG%" 2>&1
  if errorlevel 1 (
    echo       Bazi EM araclari kurulu degil. Isterseniz KUR_EMTOOLS.bat ile tamamlayin.
  ) else (
    echo [6/6] EM araclari bulundu.
  )
)
```

`if (...)` blogunun icindeki `echo` satirinda parantez kullanmayin; kapanan parantez blogu erken bitirir.
Bu adim kurulumu durdurmaz: araclar yoksa yalnizca uyari yazar, diger analizler calismaya devam eder.
