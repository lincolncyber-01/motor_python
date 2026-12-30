"""Servidor HTTP somente em 127.0.0.1 (nada sai da máquina). Serve a interface e a API de reconhecimento."""
from __future__ import annotations
import json, os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from . import __version__
from .pipeline import Processador, iterar_zip, resumo_zip
from .readers import tipo_arquivo, ocr_palavras, localizar_tesseract

def criar_servidor(ui_html: str, kb_caminho: str, porta=8765, workers=None):
    proc = Processador(kb_caminho, workers)
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _host_ok(self): return self.headers.get('Host', '').split(':')[0] in ('127.0.0.1', 'localhost')
        def _json(self, obj, cod=200):
            b = json.dumps(obj, ensure_ascii=False).encode(); self.send_response(cod)
            self.send_header('Content-Type', 'application/json; charset=utf-8'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_GET(self):
            if not self._host_ok(): return self._json({'erro': 'host não permitido'}, 403)
            if self.path in ('/', '/index.html'):
                b = Path(ui_html).read_bytes(); self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
            elif self.path == '/api/status': self._json({'versao': __version__, 'local': True, 'conhecimento': proc.kb.resumo(), 'ocr': localizar_tesseract()})
            else: self._json({'erro': 'não encontrado'}, 404)
        def do_POST(self):
            if not self._host_ok(): return self._json({'erro': 'host não permitido'}, 403)
            n = int(self.headers.get('Content-Length', 0))
            if n > 100 * 1024 * 1024: return self._json({'erro': 'O arquivo ultrapassa 100 MB. Divida em lotes menores.'}, 413)
            corpo = self.rfile.read(n); rota, _, consulta = self.path.partition('?')
            try:
                if rota == '/api/processar':
                    nome = self.headers.get('X-Nome', 'arquivo')
                    zip_ = corpo[:2] == b'PK'; ign = resumo_zip(corpo)[1] if zip_ else 0
                    itens = iterar_zip(corpo) if zip_ else [(nome, corpo, None)]
                    self._json({'notas': proc.processar(itens), 'ignorados': ign})
                elif rota == '/api/ocr':
                    psm = int(dict(p.split('=') for p in consulta.split('&') if '=' in p).get('psm', 11)); self._json(ocr_palavras(corpo, psm))
                elif rota == '/api/corrigir':
                    d = json.loads(corpo); self._json({'nota': proc.corrigir(d['sha256'], d['conceito'], d['chave'], d.get('sentido'))})
                else: self._json({'erro': 'não encontrado'}, 404)
            except (ValueError, RuntimeError) as e: self._json({'erro': str(e)}, 400)
            except Exception as e: self._json({'erro': f'{type(e).__name__}: {e}'}, 400)
    return ThreadingHTTPServer(('127.0.0.1', porta), H)
