@echo off
rem Gera o DASMed.exe localmente, sem precisar de administrador.
rem Rode este arquivo UMA VEZ no Windows (nao funciona no Linux/Mac).
cd /d "%~dp0"
where python >nul 2>nul || (echo Python nao encontrado. Instale em python.org marcando "Add python.exe to PATH". & pause & exit /b 1)

if not exist .venv_build\Scripts\python.exe (
  echo Preparando ambiente de build - precisa de internet, so desta vez...
  python -m venv .venv_build
  .venv_build\Scripts\pip install -q -r requirements.txt pyinstaller
)

echo Gerando o executavel...
set EXTRA=
if exist tesseract_bundle set EXTRA=--add-data "tesseract_bundle;tesseract"
.venv_build\Scripts\pyinstaller --onefile --name DASMed --add-data "ui;ui" %EXTRA% --noconfirm app.py

if exist dist\DASMed.exe (
  echo.
  echo Pronto! O executavel esta em dist\DASMed.exe
  echo Copie esse arquivo para onde quiser: ele roda sozinho, sem instalar nada.
) else (
  echo.
  echo Algo deu errado. Veja as mensagens acima.
)
pause
