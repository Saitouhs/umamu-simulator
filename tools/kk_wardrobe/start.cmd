@echo off
setlocal
for %%I in ("%~dp0..\..") do set "PROJECT=%%~fI"
for %%I in ("%PROJECT%\..") do set "HOME_DIR=%%~fI"
if not defined GODOT set "GODOT=%HOME_DIR%\Engine\Godot_v4.7.2-stable_win64.exe"
if not defined KK_WARDROBE_DATA set "KK_WARDROBE_DATA=%HOME_DIR%\LocalData"
if not defined KK_PYTHON set "KK_PYTHON=C:\Program Files\Python313\pythonw.exe"
if not exist "%GODOT%" (
    echo Set GODOT to the path of your local Godot 4.7.2 executable.
    pause
    exit /b 1
)
"%GODOT%" --path "%PROJECT%" --windowed --resolution 1440x810 --audio-driver Dummy res://game/wardrobe/room.tscn -- %*
exit /b %errorlevel%
