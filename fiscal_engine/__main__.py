import argparse, json, os, sys
from .pipeline import Processador, listar_pasta, iterar_zip, caminho_kb_padrao

def main():
    ap = argparse.ArgumentParser(prog='fiscal_engine', description='Motor local e offline de reconhecimento de NFS-e')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('processar'); p.add_argument('entrada', nargs='+'); p.add_argument('--saida'); p.add_argument('--kb', default=caminho_kb_padrao()); p.add_argument('--workers', type=int)
    s = sub.add_parser('servir'); s.add_argument('--porta', type=int, default=8765); s.add_argument('--kb', default=caminho_kb_padrao())
    s.add_argument('--ui', default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'ui', 'DASMed.html'))
    a = ap.parse_args()
    if a.cmd == 'processar':
        def itens():
            for e in a.entrada:
                if os.path.isdir(e): yield from listar_pasta(e)
                elif e.lower().endswith('.zip'): yield from iterar_zip(open(e, 'rb').read())
                else: yield e, open(e, 'rb').read(), None
        res = Processador(a.kb, a.workers).processar(itens())
        txt = json.dumps(res, ensure_ascii=False, indent=1)
        (open(a.saida, 'w', encoding='utf-8').write(txt) if a.saida else print(txt))
        print(f'{len(res)} documento(s); {sum(1 for r in res if r.get("erro"))} com erro; {sum(len(r["duvidas"]) for r in res)} dúvida(s)', file=sys.stderr)
    else:
        from .server import criar_servidor
        srv = criar_servidor(a.ui, a.kb, a.porta); print(f'DASMed local em http://127.0.0.1:{a.porta}  (offline; Ctrl+C para sair)'); srv.serve_forever()
main()
