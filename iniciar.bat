@echo off
cd /d "%~dp0"
where python >nul 2>nul || (echo Python nao encontrado. Instale em python.org marcando "Add python.exe to PATH". & pause & exit /b 1)
if not exist .venv\Scripts\python.exe (
  python -m venv .venv
  echo Primeira execucao: instalando suporte a PDF - precisa de internet, so desta vez...
  .venv\Scripts\pip install -q -r requirements.txt || echo Aviso: sem suporte a PDF/OCR. XML e TXT funcionam normalmente.
)
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
start "" http://127.0.0.1:8765
%PY% -m fiscal_engine servir --porta 8765
pause
