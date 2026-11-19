@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Painel de Demandas - SESAP/RN
echo Verificando dependencias...
python -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo.
  echo Erro ao instalar dependencias. Verifique se o Python esta instalado.
  pause
  exit /b 1
)
python server.py %*
pause
