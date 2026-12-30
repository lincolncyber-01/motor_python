"""Processamento em lote com isolamento de falhas, paralelismo, controle de memória e cache por hash."""
from __future__ import annotations
import io, os, sys, zipfile, time
import concurrent.futures as cf
from .engine import analisar, corrigir
from .learning import BaseConhecimento
from .readers import sha

MAX_ARQUIVOS = 1000
MAX_ENTRADA = 12 * 1024 * 1024
MAX_TOTAL = 150 * 1024 * 1024
SUPORTADOS = ('.xml', '.txt', '.pdf')

def caminho_kb_padrao():
    return os.environ.get('FISCAL_ENGINE_DB') or os.path.join(os.path.expanduser('~'), '.fiscal_engine', 'conhecimento.db')

def _uteis(z):
    return [i for i in z.infolist() if not i.is_dir() and '__MACOSX' not in i.filename and not os.path.basename(i.filename).startswith('.')]

def resumo_zip(dados: bytes):
    """(total de arquivos, ignorados por formato). Valida o ZIP e os limites antes de ler qualquer conteúdo."""
    try: z = zipfile.ZipFile(io.BytesIO(dados))
    except zipfile.BadZipFile: raise ValueError('Não foi possível abrir ou validar o ZIP. O arquivo pode estar corrompido.')
    with z:
        todos = _uteis(z)
        if len(todos) > MAX_ARQUIVOS: raise ValueError('O ZIP contém mais de 1.000 arquivos. Divida o processamento em lotes menores.')
        uteis = [i for i in todos if i.filename.lower().endswith(SUPORTADOS)]
        if sum(i.file_size for i in uteis) > MAX_TOTAL: raise ValueError('O conteúdo descompactado ultrapassa 150 MB. Divida o ZIP em lotes menores.')
        return len(todos), len(todos) - len(uteis)

def iterar_zip(dados: bytes):
    """Gera (nome, bytes|None, erro|None) uma entrada por vez (memória constante). Só XML, TXT e PDF."""
    resumo_zip(dados)
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        for i in _uteis(z):
            if not i.filename.lower().endswith(SUPORTADOS): continue
            if i.file_size > MAX_ENTRADA: yield i.filename, None, 'Arquivo excede 12 MB e não foi processado'; continue
            try: yield i.filename, z.read(i), None
            except Exception as e: yield i.filename, None, f'entrada ilegível no ZIP: {e}'

_KB = {}
def _kb(caminho):
    if caminho not in _KB: _KB[caminho] = BaseConhecimento(caminho)
    return _KB[caminho]

def _um(args):
    nome, dados, caminho = args
    t0 = time.perf_counter()
    try:
        r = analisar(nome, dados, _kb(caminho) if caminho else None)
    except Exception as e:      # uma nota problemática nunca derruba o lote
        r = {'arquivo': nome, 'sha256': sha(dados), 'formato': None, 'campos': {}, 'duvidas': [], 'divergencias': [], 'medico': None,
             'iss': {'status': 'nao_lido', 'valor_retido': None, 'evidencias': [], 'confianca': 0}, 'erro': f'{type(e).__name__}: {e}'}
    r['ms'] = round((time.perf_counter() - t0) * 1000, 1)
    return r

class Processador:
    def __init__(self, kb_caminho=None, workers=None):
        self.kb_caminho = kb_caminho; self.workers = workers if workers is not None else min(4, os.cpu_count() or 1)
        self.kb = _kb(kb_caminho) if kb_caminho else None
        self.cache = {}; self.docs = {}      # sha -> resultado / bytes recentes (para correções)

    def processar(self, itens, lote=64):
        """itens: iterável de (nome, bytes|None, erro). Devolve lista de resultados na mesma ordem."""
        saida, buf = [], []
        def drena():
            if not buf: return
            novos = [(n, d, self.kb_caminho) for n, d in buf]
            paralelo = (not getattr(sys, 'frozen', False)) and self.workers > 1 and len(novos) > 8 and self.kb_caminho and self.kb_caminho != ':memory:'
            if paralelo:
                with cf.ProcessPoolExecutor(self.workers) as ex: res = list(ex.map(_um, novos, chunksize=4))
            else: res = [_um(a) for a in novos]
            saida.extend(res); buf.clear()
        ordem = []
        for nome, dados, erro in itens:
            if dados is None:
                saida.append({'arquivo': nome, 'campos': {}, 'duvidas': [], 'divergencias': [], 'medico': None, 'iss': {'status': 'nao_lido', 'valor_retido': None, 'evidencias': [], 'confianca': 0}, 'erro': erro}); continue
            h = sha(dados); self.docs[h] = (nome, dados)
            if len(self.docs) > 600: self.docs.pop(next(iter(self.docs)))
            if (h, self.kb.versao if self.kb else 0) in self.cache: r = dict(self.cache[(h, self.kb.versao if self.kb else 0)]); r['arquivo'] = nome; r['cache'] = True; saida.append(r); continue
            buf.append((nome, dados))
            if len(buf) >= lote: drena()
        drena()
        for r in saida:
            if r.get('sha256') and not r.get('erro') and not r.get('cache'): self.cache[(r['sha256'], self.kb.versao if self.kb else 0)] = r
        return saida

    def corrigir(self, h, conceito, chave, sentido=None):
        nome, dados = self.docs[h]
        r = corrigir(nome, dados, conceito, chave, self.kb, sentido); self.cache.clear(); return r

def listar_pasta(caminho):
    for raiz, _, fs in os.walk(caminho):
        for f in sorted(fs):
            p = os.path.join(raiz, f)
            if f.lower().endswith('.zip'): yield from iterar_zip(open(p, 'rb').read())
            elif f.lower().endswith(('.xml', '.txt', '.pdf')): yield p, open(p, 'rb').read(), None
