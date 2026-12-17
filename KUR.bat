@echo off
rem ======================================================================
rem  altium-sipi tek tikla kurulum. Bu dosyaya cift tiklayin.
rem  - Python 3.10+ yoksa winget ile Python 3.12 kurar (yalnizca bu kullanici)
rem  - .venv sanal ortamini olusturur, paketleri yukler, testleri calistirir
rem  - Masaustune "SI-PI Panel" kisayolu koyar
rem  Ayrintili kayit: kurulum.log (bu klasorde)
rem ======================================================================
setlocal EnableExtensions
chcp 65001 >nul
title altium-sipi kurulumu
cd /d "%~dp0"
set "ROOT=%CD%"
set "LOG=%ROOT%\kurulum.log"
echo altium-sipi kurulumu %DATE% %TIME% > "%LOG%"

echo.
echo  ==============================================
echo    altium-sipi kurulumu
echo    Klasor: %ROOT%
echo  ==============================================
echo.

rem ---------------------------------------------------------------- 1. Python
call :find_python
if defined PY goto have_python

echo [1/6] Python 3.10 veya ustu bulunamadi. winget ile Python 3.12 kurulacak.
echo       winget sizden kaynak sozlesmesi onayi isteyebilir.
where winget >nul 2>&1
if errorlevel 1 goto no_winget
winget install -e --id Python.Python.3.12 --scope user
if errorlevel 1 winget install -e --id Python.Python.3.12
call :find_python
if defined PY goto have_python
echo.
echo  HATA: Python kuruldu ama bu pencere onu henuz goremiyor.
echo        Pencereyi kapatip KUR.bat'a tekrar cift tiklayin.
goto fail

:have_python
echo [1/6] Python bulundu: %PY%
echo Python: %PY% >> "%LOG%"

rem ---------------------------------------------------------------- 2. Sanal ortam
set "VPY=%ROOT%\.venv\Scripts\python.exe"
if not exist "%VPY%" goto make_venv
"%VPY%" -c "import sys" >nul 2>&1
if not errorlevel 1 goto venv_ok
echo [2/6] Eski sanal ortam calismiyor (klasor tasinmis olabilir), yeniden olusturuluyor...
rmdir /s /q "%ROOT%\.venv"
:make_venv
echo [2/6] Sanal ortam olusturuluyor (.venv)...
%PY% -m venv "%ROOT%\.venv" >> "%LOG%" 2>&1
if errorlevel 1 goto fail_log
:venv_ok
echo [2/6] Sanal ortam hazir.

rem ---------------------------------------------------------------- 3. Paketler
echo [3/6] Paketler yukleniyor. Ilk seferde birkac dakika surebilir...
"%VPY%" -m pip install --upgrade pip >> "%LOG%" 2>&1
"%VPY%" -m pip install -e "%ROOT%[server,watch,dev,overlay]" >> "%LOG%" 2>&1
if errorlevel 1 goto fail_log
echo [3/6] Paketler yuklendi.

rem ---------------------------------------------------------------- 4. Testler
echo [4/6] Testler calistiriliyor...
set "QT_QPA_PLATFORM=offscreen"
"%VPY%" -m pytest -q -p no:cacheprovider "%ROOT%\tests" >> "%LOG%" 2>&1
set "TESTRC=%ERRORLEVEL%"
set "QT_QPA_PLATFORM="
if not "%TESTRC%"=="0" goto fail_tests
echo [4/6] Tum testler gecti.

rem ---------------------------------------------------------------- 5. Kisayol
echo [5/6] Masaustune "SI-PI Panel" kisayolu ekleniyor...
set "SIPI_ROOT=%ROOT%"
powershell -NoProfile -Command "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'SI-PI Panel.lnk')); $s.TargetPath=(Join-Path $env:SIPI_ROOT '.venv\Scripts\pythonw.exe'); $s.Arguments='-m sipi overlay'; $s.WorkingDirectory=$env:SIPI_ROOT; $s.IconLocation=(Join-Path $env:SIPI_ROOT 'SI-PI.ico')+',0'; $s.Description='Altium SI/PI saydam panel'; $s.Save()" >> "%LOG%" 2>&1
if errorlevel 1 (
  echo       Kisayol olusturulamadi. Paneli BASLAT.bat ile acabilirsiniz.
) else (
  echo [5/6] Kisayol eklendi.
)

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

echo.
echo  ==============================================
echo    KURULUM TAMAM
echo  ==============================================
echo   Paneli acmak: masaustundeki "SI-PI Panel" ya da BASLAT.bat
echo   Ilk acilista kartinizin klasorunu (PcbDoc'un oldugu yer) secersiniz.
echo   Altium tarafi: KURULUM_WINDOWS.md, 4. ve 5. adim
echo   (ExportSIPI.pas ve SIPIListener.pas betiklerini Altium'a eklemek).
echo.
pause
exit /b 0

rem ======================================================================
:find_python
set "PY="
where py >nul 2>&1
if errorlevel 1 goto fp_python
for %%V in (3.12 3.13 3.11 3.10) do call :try_py %%V
if defined PY exit /b 0
:fp_python
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 set "PY=python"
if defined PY exit /b 0
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
exit /b 0

:try_py
if defined PY exit /b 0
py -%1 -c "import sys" >nul 2>&1
if not errorlevel 1 set "PY=py -%1"
exit /b 0

rem ======================================================================
:no_winget
echo.
echo  HATA: winget bulunamadi, Python otomatik kurulamiyor.
echo        Python 3.12'yi https://www.python.org/downloads/windows/ adresinden
echo        kurun, sonra KUR.bat'a tekrar cift tiklayin.
goto fail

:fail_tests
echo.
echo  HATA: Bazi testler gecmedi. Kurulum tamamlanmadi.
echo        Son satirlar asagida, tamami: %LOG%
goto show_log

:fail_log
echo.
echo  HATA: Kurulum bu adimda durdu. Son satirlar asagida, tamami: %LOG%
:show_log
echo  ----------------------------------------------
powershell -NoProfile -Command "Get-Content -LiteralPath $env:LOG -Tail 25"
echo  ----------------------------------------------
:fail
echo.
echo  Bu mesaji ve kurulum.log dosyasini gonderirseniz sorunu bulabiliriz.
pause
exit /b 1
