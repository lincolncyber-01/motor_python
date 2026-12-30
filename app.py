"""Ponto de entrada para o executável (PyInstaller). Sobe o motor local e abre o navegador.
Uso normal (sem empacotar): python app.py
"""
import multiprocessing, os, sys, threading, time, webbrowser
from fiscal_engine.server import criar_servidor
from fiscal_engine.pipeline import caminho_kb_padrao

PORTA = int(os.environ.get('DASMED_PORTA', '8765'))

def recurso(caminho_relativo):
    """Caminho de um arquivo de dados, dentro ou fora do .exe empacotado."""
    base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, caminho_relativo)

def main():
    ui_html = recurso(os.path.join('ui', 'DASMed.html'))
    kb = caminho_kb_padrao()
    srv = criar_servidor(ui_html, kb, PORTA)
    def abrir():
        time.sleep(1)
        webbrowser.open(f'http://127.0.0.1:{PORTA}')
    threading.Thread(target=abrir, daemon=True).start()
    print(f'DASMed rodando em http://127.0.0.1:{PORTA}  (feche esta janela ou tecle Ctrl+C para encerrar)')
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('\nEncerrado.')

if __name__ == '__main__':
    multiprocessing.freeze_support()
    main()
