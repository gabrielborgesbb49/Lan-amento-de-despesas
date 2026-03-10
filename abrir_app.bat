@echo off
setlocal
cd /d "%~dp0"
title Lancamento de Despesas - Inicializador

echo ==========================================
echo Lancamento de Despesas - Inicializacao Local (Windows)
echo ==========================================
echo.

set "PY_EXE=.venv\Scripts\python.exe"

if exist "%PY_EXE%" goto venv_ready

echo Ambiente virtual nao encontrado. Criando .venv...

py -3 -V >nul 2>&1
if not errorlevel 1 (
    py -3 -m venv .venv
    if errorlevel 1 goto venv_error
    goto venv_ready
)

python -V >nul 2>&1
if not errorlevel 1 (
    python -m venv .venv
    if errorlevel 1 goto venv_error
    goto venv_ready
)

goto python_missing

:venv_ready
if not exist "%PY_EXE%" goto python_missing

echo Instalando/atualizando dependencias...
call "%PY_EXE%" -m pip install --upgrade pip
if errorlevel 1 goto pip_error

call "%PY_EXE%" -m pip install -r requirements.txt
if errorlevel 1 goto pip_error

echo.
echo Abrindo navegador em http://127.0.0.1:5000
start "" http://127.0.0.1:5000

echo Iniciando servidor Flask...
call "%PY_EXE%" app.py

echo.
echo Servidor encerrado.
pause
exit /b 0

:python_missing
echo [ERRO] Python nao encontrado no sistema.
echo Instale Python 3.10+ e marque "Add Python to PATH".
pause
exit /b 1

:venv_error
echo [ERRO] Falha ao criar o ambiente virtual .venv.
pause
exit /b 1

:pip_error
echo [ERRO] Falha ao instalar dependencias.
pause
exit /b 1
