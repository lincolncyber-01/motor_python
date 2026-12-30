"""Identificação do profissional (médico) citado na descrição do serviço. Portado do motor JS anterior, sem alterar a regra."""
from __future__ import annotations
import re
from .textutil import strip_accents

PARTICULAS = {'DE', 'DA', 'DO', 'DAS', 'DOS'}
STOP = set('NO NA NOS NAS EM COM CPF CRM HOSPITAL CLINICA CONSULTORIO COMPETENCIA UBS UPA PRONTO SOCORRO PS ATRAVES PELO PELA AO AOS REFERENTE CODIGO NATUREZA SOCIO SOCIA DR DRA MEDICO MEDICA EMPRESA LTDA SERVICO SERVICOS CONSULTA PLANTAO PLANTOES JANEIRO FEVEREIRO RESPONSAVEL EXECUTANTE TECNICO TECNICA ABRIL MAIO JUNHO JULHO AGOSTO SETEMBRO OUTUBRO NOVEMBRO DEZEMBRO'.split())
TITULO = re.compile(r'^(?:DRA?|DOUTORA?|PROFA?|MEDIC[OA]|[A-Z]+(?:LOG(?:O|A|IA|ISTA)|IATRA|IATRIA)|CIRURGIAO?|CIRURGIA|ORTOPEDISTA|INTENSIVISTA|ANESTESISTA|OBSTETRA|NUTRICIONISTA|GENERALISTA|PLANTONISTA|CLINIC[OA])$')
L = 'A-Za-zÀ-ÿ'
GATILHOS = [
    (re.compile(rf'(?:PRESTAD|REALIZAD|EXECUTAD|ATENDID)[OA]S?\s+(?:POR|PEL[OA]S?(?:\s+S[OÓ]CI[OA])?)(?![{L}])', re.I), 3),
    (re.compile(r'(?:M[EÉ]DIC[OA](?:\(A\))?\s+(?:RESPONS[AÁ]VEL|EXECUTANTE)|RESPONS[AÁ]VEL\s+T[EÉ]CNIC[OA])', re.I), 2),
    (re.compile(rf'(?<![{L}])(?:DOUTORA?|DR(?:A|\(A\))?)(?![{L}])\.?', re.I), 2),
    (re.compile(rf'(?<![{L}])S[OÓ]CI[OA](?![{L}])', re.I), 1)]
up = lambda s: strip_accents(s).upper()

def _title(s): return ' '.join(w.lower() if w.upper() in PARTICULAS else w[:1].upper() + w[1:].lower() for w in s.split(' '))

def _capturar(rest: str):
    out, pend = [], []
    ts = rest.strip().split()
    for i, t in enumerate(ts):
        w = re.sub(r"[^A-Za-zÀ-ÿ']", '', t); U = up(w)
        if TITULO.match(U):
            if out: break
            continue
        if out and U == 'MARCO' and (i + 1 >= len(ts) or re.match(r'(?:\d|DE\b|/)', ts[i + 1], re.I)): break
        if out and U in PARTICULAS: pend.append(w); continue
        if len(w) < 2 or U in STOP or U in PARTICULAS or re.match(r'\d', t): break
        out += pend + [w]; pend = []
        if re.search(r'[,.;:)\-]$', t) or len(out) >= 7: break
    return _title(' '.join(out)) if out else None

def _canon(n):
    ts = [t for t in re.sub(r'[.,;:()\-]', ' ', strip_accents(str(n)).lower()).split() if t.upper() not in PARTICULAS]
    return [t for t in ts if not TITULO.match(t.upper())]

def mesma_pessoa(a, b):
    s, l = sorted((_canon(a), _canon(b)), key=len)
    if not s or s[0] != l[0]: return False
    it = iter(l); return all(any(x == y for y in it) for x in s)

def extrair_medico(descricao: str):
    d = re.sub(r'\s+', ' ', descricao or ''); achados = []
    for rx, score in GATILHOS:
        for m in rx.finditer(d):
            if re.search(r'\b(rua|av|avenida|alameda|travessa|rodovia|pra[çc]a)\b\.?\s*$', d[:m.start()], re.I): continue
            depois = re.sub(r'^[\s:,.\-]+', '', d[m.end():]); depois = re.sub(rf'^(?:(?:DRA?|DOUTORA?)(?![{L}])\.?\s*)', '', depois, flags=re.I)
            nome = _capturar(depois)
            if not nome: continue
            if re.match(rf'^{re.escape(nome)}\s+E\s+(?:DRA?\.?\s+)?[A-ZÀ-Ý]{{3,}}', depois, re.I): return None   # duas pessoas
            achados.append((nome, score * 10 + min(len(nome.split()), 5)))
    if not achados: return None
    achados.sort(key=lambda x: -x[1]); melhor = achados[0]
    if any(f[1] // 10 == melhor[1] // 10 and not mesma_pessoa(f[0], melhor[0]) for f in achados): return None
    return melhor[0]
