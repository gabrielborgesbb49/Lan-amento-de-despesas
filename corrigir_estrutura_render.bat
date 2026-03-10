@echo off
setlocal
chcp 65001 >nul

echo ==========================================
echo Corrigir Estrutura para Deploy no Render
echo ==========================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference='Stop';" ^
  "function Merge-Rename([string]$oldName, [string]$newName) {" ^
  "  if (!(Test-Path -LiteralPath $oldName)) { return }" ^
  "  if (Test-Path -LiteralPath $newName) {" ^
  "    Get-ChildItem -LiteralPath $oldName -Force | ForEach-Object {" ^
  "      Move-Item -LiteralPath $_.FullName -Destination $newName -Force" ^
  "    };" ^
  "    Remove-Item -LiteralPath $oldName -Force -Recurse" ^
  "  } else {" ^
  "    Rename-Item -LiteralPath $oldName -NewName $newName" ^
  "  }" ^
  "}" ^
  "Merge-Rename 'extratores' 'extractors';" ^
  "Merge-Rename 'serviços' 'services';" ^
  "Merge-Rename 'servicos' 'services';" ^
  "Merge-Rename 'modelos' 'templates';" ^
  "Merge-Rename 'estático' 'static';" ^
  "Merge-Rename 'estatico' 'static';" ^
  "if (Test-Path -LiteralPath 'requisitos.txt') { Move-Item -LiteralPath 'requisitos.txt' -Destination 'requirements.txt' -Force };" ^
  "Merge-Rename 'prontos_pra_lancar' 'prontos pra lancar';" ^
  "Write-Output 'OK: estrutura corrigida.'"

if errorlevel 1 (
  echo.
  echo ERRO: nao foi possivel corrigir a estrutura.
  pause
  exit /b 1
)

echo.
echo Estrutura corrigida com sucesso.
echo.
echo Proximos comandos:
echo   git add .
echo   git commit -m "corrige estrutura para render"
echo   git push
echo.
pause
exit /b 0
