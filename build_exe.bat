@echo off
rem Builds TSPArt.exe from tsp_gui.py and the modules next to it (run this on your Windows PC).
rem The line styles (styles\) and the face model (engine\models\) go inside the .exe.
cd /d "%~dp0"
echo Installing the packages needed to build ...
python -m pip install --upgrade -r requirements.txt pyinstaller
if errorlevel 1 goto failed
echo.
echo Building TSPArt.exe (takes a few minutes) ...
rem rembg (optional AI cut-out) and the test tools are left out on purpose: the .exe stays
rem small and builds the same whether or not they are installed.
python -m PyInstaller --noconfirm --onefile --windowed --name TSPArt ^
  --exclude-module rembg --exclude-module onnxruntime --exclude-module pytest ^
  --collect-submodules styles --add-data "engine\models;engine\models" ^
  tsp_gui.py
if errorlevel 1 goto failed
echo.
echo Done: %~dp0dist\TSPArt.exe
echo You can copy TSPArt.exe anywhere and start it with a double-click.
pause
exit /b 0
:failed
echo.
echo Something went wrong - scroll up for the error message.
pause
exit /b 1
