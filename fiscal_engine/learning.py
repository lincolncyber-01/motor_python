"""Base de conhecimento local (SQLite, stdlib). Guarda layouts, mapeamentos confirmados pelo usuário,
semântica de campos-flag e associações de tokens. Nada sai da máquina."""
from __future__ import annotations
import json, sqlite3, time, os
from .ontology import VOCAB

LIMIAR_LAYOUT = 0.5

class BaseConhecimento:
    def __init__(self, caminho=':memory:'):
        if caminho != ':memory:': os.makedirs(os.path.dirname(os.path.abspath(caminho)), exist_ok=True)
        self.caminho = caminho
        self.db = sqlite3.connect(caminho, check_same_thread=False)
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS layouts(id INTEGER PRIMARY KEY, chaves TEXT, n_docs INTEGER DEFAULT 1);
          CREATE TABLE IF NOT EXISTS mapa(layout_id INTEGER, chave TEXT, conceito TEXT, confirmacoes INTEGER DEFAULT 1, PRIMARY KEY(layout_id, chave, conceito));
          CREATE TABLE IF NOT EXISTS tokens(token TEXT, conceito TEXT, n INTEGER DEFAULT 1, PRIMARY KEY(token, conceito));
          CREATE TABLE IF NOT EXISTS flags(chave TEXT, valor TEXT, sentido TEXT, n INTEGER DEFAULT 1, PRIMARY KEY(chave, valor, sentido));
          CREATE TABLE IF NOT EXISTS correcoes(id INTEGER PRIMARY KEY, ts REAL, doc TEXT, conceito TEXT, chave TEXT, antigo TEXT, novo TEXT, layout_id INTEGER);''')
        self.versao = 0

    # ---- layouts ----
    def casar_layout(self, chaves: set):
        melhor, sim = None, 0.0
        for lid, ch in self.db.execute('SELECT id, chaves FROM layouts'):
            s = set(json.loads(ch)); j = len(s & chaves) / max(1, len(s | chaves))
            if j > sim: melhor, sim = lid, j
        return (melhor, sim) if sim >= LIMIAR_LAYOUT else (None, sim)

    def registrar_layout(self, chaves: set) -> int:
        lid, sim = self.casar_layout(chaves)
        if lid: return lid
        cur = self.db.execute('INSERT INTO layouts(chaves) VALUES(?)', (json.dumps(sorted(chaves)),)); self.db.commit(); return cur.lastrowid

    # ---- consulta ----
    def mapeamentos(self, layout_id, chave):
        """[(conceito, peso, via)]: do mesmo layout (peso alto) e de outros layouts com a mesma chave."""
        out = []
        if layout_id:
            for c, n in self.db.execute('SELECT conceito, confirmacoes FROM mapa WHERE layout_id=? AND chave=?', (layout_id, chave)):
                out.append((c, min(.97, .93 + .01 * n), 'aprendido'))
        have = {c for c, _, _ in out}
        for c, n in self.db.execute('SELECT conceito, SUM(confirmacoes) FROM mapa WHERE chave=? GROUP BY conceito', (chave,)):
            if c not in have: out.append((c, min(.9, .8 + .02 * n), 'aprendido-outro-layout'))
        return out

    def associacao_tokens(self, tokens):
        """Generaliza para chaves nunca vistas: token desconhecido da ontologia já confirmado antes para um conceito."""
        out = {}
        for t in tokens:
            if t in VOCAB: continue
            rows = self.db.execute('SELECT conceito, n FROM tokens WHERE token=?', (t,)).fetchall()
            tot = sum(n for _, n in rows)
            for c, n in rows: out[c] = max(out.get(c, 0), min(.6, .35 + .1 * n) * n / tot)
        return [(c, s, 'aprendido-token') for c, s in out.items() if s >= .3]

    def semantica_flag(self, chave, valor):
        rows = self.db.execute('SELECT sentido, n FROM flags WHERE chave=? AND valor=?', (chave, valor)).fetchall()
        if len(rows) == 1: return rows[0][0]
        return None   # sem registro ou contraditório → pede confirmação

    def tem_semantica(self, chave):
        return self.db.execute('SELECT 1 FROM flags WHERE chave=? LIMIT 1', (chave,)).fetchone() is not None

    # ---- aprendizado ----
    def aprender(self, layout_id, chave, conceito, tokens=(), flag=None, doc='', antigo='', novo=''):
        self.db.execute('INSERT INTO mapa(layout_id,chave,conceito) VALUES(?,?,?) ON CONFLICT(layout_id,chave,conceito) DO UPDATE SET confirmacoes=confirmacoes+1', (layout_id, chave, conceito))
        for t in tokens:
            if t not in VOCAB: self.db.execute('INSERT INTO tokens(token,conceito) VALUES(?,?) ON CONFLICT(token,conceito) DO UPDATE SET n=n+1', (t, conceito))
        if flag:
            valor, sentido = flag
            self.db.execute('INSERT INTO flags(chave,valor,sentido) VALUES(?,?,?) ON CONFLICT(chave,valor,sentido) DO UPDATE SET n=n+1', (chave, valor, sentido))
        self.db.execute('INSERT INTO correcoes(ts,doc,conceito,chave,antigo,novo,layout_id) VALUES(?,?,?,?,?,?,?)', (time.time(), doc, conceito, chave, str(antigo), str(novo), layout_id))
        self.db.commit(); self.versao += 1

    def resumo(self):
        q = lambda t: self.db.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]
        return {'layouts': q('layouts'), 'mapeamentos': q('mapa'), 'correcoes': q('correcoes')}
