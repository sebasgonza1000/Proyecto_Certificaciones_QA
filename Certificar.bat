@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Certificacion QA Automatica

echo ============================================================
echo            CERTIFICACION QA AUTOMATICA
echo ============================================================
echo.

set "HU="
set /p "HU=Ingrese el ID de la HU (ej: 407128): "

if "%HU%"=="" (
    echo.
    echo ERROR: No ingreso ningun ID. Cierre y vuelva a intentar.
    echo.
    pause
    exit /b 1
)

set "MODO="
set /p "TEST=Es una prueba? (s = prueba / Enter = oficial): "
if /i "%TEST%"=="s" set "MODO=--test"

echo.
echo ------------------------------------------------------------
echo  Ejecutando certificacion de la HU %HU% %MODO%
echo  (puede tardar 1-2 minutos, no cierre esta ventana)
echo ------------------------------------------------------------
echo.

python certificar.py %HU% %MODO%

echo.
echo ============================================================
echo   Proceso finalizado. Revise los resultados y enlaces arriba.
echo ============================================================
pause
