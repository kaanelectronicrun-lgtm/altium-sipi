@echo off
rem ======================================================================
rem  SI/PI saydam paneli acar.
rem  - Cift tiklayin: kart klasorunu sorar (son secim hatirlanir).
rem  - Ya da kart klasorunu bu dosyanin uzerine surukleyip birakin.
rem  Hata olursa: %LOCALAPPDATA%\altium-sipi\sipi.log
rem ======================================================================
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" goto run
echo Once KUR.bat dosyasina cift tiklayip kurulumu yapin.
pause
exit /b 1
:run
start "" ".venv\Scripts\pythonw.exe" -m sipi overlay %*
