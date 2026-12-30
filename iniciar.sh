#!/bin/sh
# Um comando só: prepara o que faltar, abre o navegador e inicia o motor local.
cd "$(dirname "$0")" || exit 1
PY=python3
command -v python3 >/dev/null 2>&1 || { echo "Python 3 não encontrado. Instale com: sudo apt install python3"; exit 1; }
if [ ! -x .venv/bin/python ]; then
  if python3 -m venv .venv >/dev/null 2>&1; then
    echo "Primeira execução: instalando suporte a PDF (precisa de internet, só desta vez)..."
    .venv/bin/pip install -q -r requirements.txt >/dev/null 2>&1 || echo "Aviso: não foi possível instalar o suporte a PDF/OCR. XML e TXT funcionam normalmente."
  else
    echo "Aviso: 'python3-venv' não está instalado; iniciando sem suporte a PDF (XML e TXT funcionam)."
    echo "Para habilitar PDF depois: sudo apt install python3-venv  e apague a pasta .venv, se existir."
  fi
fi
[ -x .venv/bin/python ] && PY=.venv/bin/python
( sleep 2; xdg-open http://127.0.0.1:8765 >/dev/null 2>&1 || true ) &
echo "DASMed rodando em http://127.0.0.1:8765  (feche esta janela ou tecle Ctrl+C para encerrar)"
exec "$PY" -m fiscal_engine servir --porta 8765
