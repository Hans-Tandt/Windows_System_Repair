@echo off
title Build System Repair Assistant v1.0
color 0E

echo ============================================================
echo   BUILD SCRIPT - System Repair Assistant v1.0
echo   created by Hans Tandt
echo ============================================================
echo.

rem -- work from the folder this .bat lives in ------------------
cd /d "%~dp0"

set "SRC=system_repair.py"
set "ICON=wrench.ico"
set "EXE=dist\system_repair.exe"
set "ERRORS=0"

rem ============================================================
rem  STEP 1 - Pre-build checks
rem ============================================================
echo [1/4] Checking that everything is present...
echo.

rem -- Python available? ----------------------------------------
py --version >nul 2>&1
if errorlevel 1 goto no_python
for /f "tokens=*" %%v in ('py --version') do echo   [ OK ] %%v found.
goto check_src
:no_python
echo   [FAIL] Python launcher 'py' not found.
echo          Install Python from https://www.python.org and tick
echo          "Add python.exe to PATH" during setup.
set /a ERRORS+=1

:check_src
rem -- Source file present? -------------------------------------
if exist "%SRC%" goto src_ok
echo   [FAIL] %SRC% is missing - put this .bat in the same
echo          folder as the Python source file.
set /a ERRORS+=1
goto check_icon
:src_ok
echo   [ OK ] %SRC% found.

:check_icon
rem -- Icon present? - warning only, build can continue ---------
set "ICONARG=--icon %ICON%"
if exist "%ICON%" goto icon_ok
echo   [WARN] %ICON% is missing - the exe will be built
echo          WITHOUT the wrench icon.
set "ICONARG="
goto check_pyinstaller
:icon_ok
echo   [ OK ] %ICON% found.

:check_pyinstaller
rem -- PyInstaller installed? - auto-install if not -------------
py -m PyInstaller --version >nul 2>&1
if errorlevel 1 goto install_pyinstaller
for /f "tokens=*" %%v in ('py -m PyInstaller --version') do echo   [ OK ] PyInstaller %%v found.
goto checks_done

:install_pyinstaller
echo   [....] PyInstaller not installed - installing it now...
py -m pip install pyinstaller
py -m PyInstaller --version >nul 2>&1
if errorlevel 1 goto pyinstaller_failed
echo   [ OK ] PyInstaller installed.
goto checks_done
:pyinstaller_failed
echo   [FAIL] Could not install PyInstaller. Check your
echo          internet connection and try again.
set /a ERRORS+=1

:checks_done
echo.
if "%ERRORS%"=="0" goto clean
color 0C
echo ============================================================
echo   BUILD ABORTED - %ERRORS% problem^(s^) found above.
echo ============================================================
goto the_end

rem ============================================================
rem  STEP 2 - Remove the old exe from dist
rem ============================================================
:clean
echo [2/4] Cleaning previous build...
if not exist "%EXE%" goto clean_nothing
del /f /q "%EXE%" >nul 2>&1
if not exist "%EXE%" goto clean_ok
color 0C
echo   [FAIL] Cannot delete the old %EXE%.
echo          It is probably still RUNNING - close the app
echo          and start this build again.
goto the_end
:clean_ok
echo   [ OK ] Old exe deleted.
goto build
:clean_nothing
echo   [ OK ] No old exe found - nothing to clean.

rem ============================================================
rem  STEP 3 - Build
rem ============================================================
:build
echo.
echo [3/4] Building the exe - this takes a minute or two...
echo ------------------------------------------------------------
py -m PyInstaller --onefile --noconsole --uac-admin %ICONARG% --name system_repair "%SRC%"
echo ------------------------------------------------------------

rem ============================================================
rem  STEP 4 - Verify the result
rem ============================================================
echo.
echo [4/4] Verifying...
if not exist "%EXE%" goto build_failed
color 0A
echo   [ OK ] Build succeeded!
for %%F in ("%EXE%") do echo   [ OK ] %%~fF  - %%~zF bytes
echo.
echo ============================================================
echo   DONE - your exe is ready in the 'dist' folder.
echo ============================================================
echo.
goto the_end

:build_failed
color 0C
echo   [FAIL] Build finished but no exe was produced.
echo          Scroll up and read the PyInstaller messages
echo          above to see what went wrong.

:the_end
echo.
pause
