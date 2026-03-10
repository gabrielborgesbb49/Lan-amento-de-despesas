@echo off
setlocal
title Lancamento de Despesas - Build EXE Portavel

cd /d "%~dp0"

echo ===============================================
echo Lancamento de Despesas - Gerador de EXE Portavel (Windows)
echo ===============================================
echo.

set "PYTHON_CMD=py -3"
where py >nul 2>nul
if errorlevel 1 (
  set "PYTHON_CMD=python"
)

echo [1/6] Preparando ambiente virtual...
if not exist ".venv\Scripts\python.exe" (
  %PYTHON_CMD% -m venv .venv
  if errorlevel 1 goto :error
)

call ".venv\Scripts\activate.bat"
if errorlevel 1 goto :error

echo [2/6] Atualizando pip...
python -m pip install --upgrade pip
if errorlevel 1 goto :error

echo [3/6] Instalando dependencias do projeto...
pip install -r requirements.txt
if errorlevel 1 goto :error

echo [4/6] Instalando PyInstaller...
pip install pyinstaller
if errorlevel 1 goto :error

set "MYPYC_MOD="
for /f "usebackq delims=" %%m in (`python -c "import glob, os, re, site; c=[]; [c.extend(glob.glob(os.path.join(p, '*__mypyc*.pyd'))) for p in site.getsitepackages()]; m=(re.sub(r'\.cp\d+.*$', '', os.path.splitext(os.path.basename(c[0]))[0]) if c else ''); print(m)"`) do set "MYPYC_MOD=%%m"
set "MYPYC_FLAG="
if defined MYPYC_MOD set "MYPYC_FLAG=--hidden-import %MYPYC_MOD%"

echo [5/6] Gerando executavel (modo pasta/onedir)...
if exist "build" rmdir /s /q "build"
if exist "dist" rmdir /s /q "dist"

pyinstaller --noconfirm --clean --onedir --name "LeitorNFS" ^
  --hidden-import flask ^
  --hidden-import pandas ^
  --hidden-import openpyxl ^
  --hidden-import fitz ^
  --hidden-import pdfplumber ^
  --hidden-import pytesseract ^
  %MYPYC_FLAG% ^
  --collect-all charset_normalizer ^
  --add-data "templates;templates" ^
  --add-data "static;static" ^
  app.py
if errorlevel 1 goto :error

echo [6/6] Criando inicializador da versao portavel...
(
  echo @echo off
  echo setlocal
  echo cd /d "%%~dp0LeitorNFS"
  echo start "" "LeitorNFS.exe"
  echo timeout /t 3 /nobreak ^>nul
  echo start "" "http://127.0.0.1:5000"
) > "dist\Abrir_LeitorNFS.bat"

echo.
echo Build concluido com sucesso.
echo EXE: dist\LeitorNFS\LeitorNFS.exe
echo Atalho de execucao: dist\Abrir_LeitorNFS.bat
echo.
echo Copie a pasta "dist" para qualquer computador Windows.
echo Depois execute "Abrir_LeitorNFS.bat" no computador destino.
echo.
pause
exit /b 0

:error
echo.
echo Falha ao gerar EXE. Verifique os erros acima.
echo.
pause
exit /b 1
