@echo off
rem ======================================================================
rem  Harici EM araclari: FasterCap, FastHenry2, ngspice (ve istege bagli openEMS)
rem  KUR.bat'tan SONRA calistirin. Bu betik program kurmaz; kurulu araclari bulur,
rem  yollarini emtools.json'a yazar ve eksik olanlarin resmi indirme sayfasini acar.
rem  Ayrintili kayit: kurulum_emtools.log
rem ======================================================================
setlocal EnableExtensions
chcp 65001 >nul
title altium-sipi EM araclari
cd /d "%~dp0"
set "ROOT=%CD%"
set "LOG=%ROOT%\kurulum_emtools.log"
set "VPY=%ROOT%\.venv\Scripts\python.exe"
echo EM araclari %DATE% %TIME% > "%LOG%"

if not exist "%VPY%" (
  echo  HATA: .venv bulunamadi. Once KUR.bat'i calistirin.
  pause
  exit /b 1
)

echo [1/3] FastHenry2 COM baglantisi icin pywin32 yukleniyor...
"%VPY%" -m pip install --disable-pip-version-check pywin32 >> "%LOG%" 2>&1
if errorlevel 1 (
  echo       pywin32 yuklenemedi. FastHenry calismaz, digerleri calisir. Ayrinti: %LOG%
) else (
  echo [1/3] pywin32 hazir.
)

echo [2/3] Araclar araniyor...
"%VPY%" -m sipi emtools --write "%ROOT%\emtools.json"
set "RC=%ERRORLEVEL%"
echo.

if "%RC%"=="0" (
  echo [2/3] Uc arac da bulundu ve emtools.json'a yazildi.
  goto check
)

echo  Bazi araclar bulunamadi. Resmi indirme sayfalari:
echo    FasterCap ve FastHenry2 : https://www.fastfieldsolvers.com/download.htm
echo      (FastFieldSolvers paketi ikisini birlikte kurar)
echo    ngspice                 : https://ngspice.sourceforge.io/download.html
echo      (Windows 64 bit zip'ini C:\Spice64 altina acin; bin\ngspice_con.exe kullanilir)
echo.
choice /c EH /m " Bu sayfalari tarayicida acayim mi (E/H)"
if errorlevel 2 goto after_open
start "" "https://www.fastfieldsolvers.com/download.htm"
start "" "https://ngspice.sourceforge.io/download.html"
:after_open
echo.
echo  Kurduktan sonra bu dosyaya tekrar cift tiklayin.
echo  Arac farkli bir klasordeyse yolunu emtools.json'a elle yazabilirsiniz, ornek:
echo    {"fastercap": "D:\\Araclar\\FasterCap.exe", "ngspice": "C:\\Spice64\\bin\\ngspice_con.exe",
echo     "fasthenry": "com:FastHenry2.Document"}
pause
exit /b 1

:check
echo [3/3] Kisa dogrulama testleri calistiriliyor...
"%VPY%" -m pytest -q -p no:cacheprovider tests\test_emtools.py >> "%LOG%" 2>&1
if errorlevel 1 (
  echo       Bazi EM testleri gecmedi. Son satirlar:
  powershell -NoProfile -Command "Get-Content -LiteralPath $env:LOG -Tail 20"
  pause
  exit /b 1
)
echo [3/3] EM testleri gecti.
echo.
echo  Kullanim:
echo    .venv\Scripts\python -m sipi emcheck examples\demo_6L.sipi.json --rules examples\rules.json --pdn examples\pdn_demo.json
echo  openEMS ile via dogrulamasi icin ayrica --openems-python ^<openEMS kurulu python.exe^> ekleyin
echo  (openEMS kurulumu: KURULUM_EMTOOLS.md, 4. adim).
pause
exit /b 0
