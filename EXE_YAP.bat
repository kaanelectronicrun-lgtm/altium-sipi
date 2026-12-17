@echo off
rem ======================================================================
rem  Windows icin exe paketi uretir (Python kurulu olmayan bilgisayarlar icin).
rem  Once KUR.bat calistirilmis olmali. Sonuc:
rem    dist\altium-sipi\SIPI-Panel.exe   (saydam panel, konsolsuz)
rem    dist\altium-sipi\sipi.exe         (komut satiri: analyze, watch, xs ...)
rem    dist\altium-sipi-win64.zip        (baska bilgisayara tasimak icin)
rem ======================================================================
setlocal EnableExtensions
chcp 65001 >nul
title altium-sipi exe paketi
cd /d "%~dp0"
set "ROOT=%CD%"
set "VPY=%ROOT%\.venv\Scripts\python.exe"
set "LOG=%ROOT%\exe_yap.log"
if exist "%VPY%" goto ok
echo Once KUR.bat dosyasina cift tiklayip kurulumu yapin.
pause
exit /b 1
:ok
echo [1/3] PyInstaller yukleniyor...
"%VPY%" -m pip install "pyinstaller>=6.0" > "%LOG%" 2>&1
if errorlevel 1 goto fail
echo [2/3] Paket uretiliyor. Birkac dakika surebilir...
"%VPY%" -m PyInstaller --noconfirm --clean --distpath "%ROOT%\dist" --workpath "%ROOT%\build" "%ROOT%\packaging\sipi.spec" >> "%LOG%" 2>&1
if errorlevel 1 goto fail
echo [3/3] Ornekler ve Altium betikleri ekleniyor, zip yapiliyor...
xcopy /e /i /y /q "%ROOT%\altium" "%ROOT%\dist\altium-sipi\altium" >nul
xcopy /e /i /y /q "%ROOT%\examples" "%ROOT%\dist\altium-sipi\examples" >nul
copy /y "%ROOT%\README.md" "%ROOT%\dist\altium-sipi\" >nul
copy /y "%ROOT%\KURULUM_WINDOWS.md" "%ROOT%\dist\altium-sipi\" >nul
set "SIPI_ROOT=%ROOT%"
powershell -NoProfile -Command "Compress-Archive -Path (Join-Path $env:SIPI_ROOT 'dist\altium-sipi') -DestinationPath (Join-Path $env:SIPI_ROOT 'dist\altium-sipi-win64.zip') -Force" >> "%LOG%" 2>&1
echo.
echo  TAMAM: dist\altium-sipi\SIPI-Panel.exe
echo         dist\altium-sipi-win64.zip
echo.
pause
exit /b 0
:fail
echo.
echo  HATA: Exe uretilemedi. Son satirlar asagida, tamami: %LOG%
powershell -NoProfile -Command "Get-Content -LiteralPath $env:LOG -Tail 25"
pause
exit /b 1
