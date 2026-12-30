"""Normalização de texto, tokens de nomes de campos, números, datas e documentos."""
from __future__ import annotations
import re, unicodedata
from decimal import Decimal, InvalidOperation

def strip_accents(s: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn')
def norm(s) -> str:
    return re.sub(r'\s+', ' ', strip_accents(str(s)).lower()).strip()

STOP = {'de', 'da', 'do', 'das', 'dos', 'a', 'o', 'e', 'em', 'no', 'na', 'pelo', 'pela', 'por', 'para', 'com', 'ao', 'um', 'uma'}
# Notação húngara usada em layouts nacionais (vServ, xNome, nNFSe, dhEmi, tpRetISSQN...)
PREFIXOS = {'x': None, 'id': None, 'v': 'valor', 'p': 'percentual', 'n': 'numero', 'd': 'data', 'dh': 'data', 'tp': 'tipo', 'c': 'codigo'}
SIN = {'vlr': 'valor', 'vl': 'valor', 'val': 'valor', 'aliq': 'aliquota', 'liq': 'liquido', 'ded': 'deducao',
       'compet': 'competencia', 'emi': 'emissao', 'dt': 'data', 'num': 'numero', 'nro': 'numero', 'nr': 'numero',
       'nf': 'nota', 'nfse': 'nota', 'nfs': 'nota', 'nfe': 'nota', 'serv': 'servico', 'tot': 'total', 'ret': 'retencao',
       'retida': 'retido', 'retidos': 'retido', 'issqn': 'iss', 'issrf': 'iss retido', 'bc': 'base calculo',
       'prest': 'prestador', 'emit': 'prestador', 'emitente': 'prestador', 'toma': 'tomador', 'tomadora': 'tomador',
       'cliente': 'tomador', 'discr': 'descricao', 'obs': 'observacao', 'cp': 'inss', 'inf': 'informacao',
       'comp': 'complementar', 'ir': 'irrf'}
KEEP = {'iss', 'pis', 'cofins', 'inss', 'csll', 'irrf', 'nfs', 'dos', 'das', 'mais', 'gas'}

def stem(t: str) -> str:
    if len(t) > 4 and t.endswith(('oes', 'aes')): return t[:-3] + 'ao'
    if len(t) > 3 and t.endswith('s') and not t.endswith('ss') and t not in KEEP: return t[:-1]
    return t

def _finish(words):
    out = []
    for w in words:
        if w in STOP: continue
        for t in SIN.get(w, w).split(): out.append(stem(t))
    return out

def ident_tokens(name: str) -> list[str]:
    """Tokens semânticos de um nome de tag (camelCase, snake_case, húngaro)."""
    name = re.sub(r'^[\w.-]+:', '', name)
    pre = []
    m = re.match(r'^(dh|tp|id|x|v|p|n|d|c)(?=[A-Z])', name)
    if m: pre = [PREFIXOS[m.group(1)]] if PREFIXOS[m.group(1)] else []; name = name[len(m.group(1)):]
    name = re.sub(r'NFS-?e|NFe|NFS(?![a-z])', ' nfse ', name)
    s = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', name); s = re.sub(r'([A-Z]+)([A-Z][a-z])', r'\1 \2', s)
    return _finish(pre + norm(re.sub(r'[_\-./]+', ' ', s)).split())

def label_tokens(label: str) -> list[str]:
    return _finish(norm(re.sub(r'[^\w\s]', ' ', label)).split())

# ---------- números, datas, documentos ----------
def parse_money(s) -> Decimal | None:
    if s is None: return None
    t = re.sub(r'(?i)r\$|\s', '', str(s))
    if not re.fullmatch(r'-?[\d.,]*\d', t or 'x'): return None
    if ',' in t and '.' in t:
        t = t.replace('.', '').replace(',', '.') if t.rfind(',') > t.rfind('.') else t.replace(',', '')
    elif ',' in t:
        t = t.replace(',', '.') if len(t.split(',')[-1]) <= 2 or t.count(',') == 1 and len(t.split(',')[-1]) != 3 else t.replace(',', '')
    elif re.fullmatch(r'-?\d{1,3}(\.\d{3})+', t): t = t.replace('.', '')   # 1.234 = mil duzentos e trinta e quatro
    try: return Decimal(t)
    except InvalidOperation: return None

def parse_percent(s) -> Decimal | None:
    v = parse_money(re.sub(r'%', '', str(s)))
    return v

def digits(s) -> str: return re.sub(r'\D', '', str(s or ''))

def doc_limpo(s) -> str:
    return re.sub(r'[^A-Za-z0-9]', '', str(s or '')).upper()

def _dv_cnpj(base: str):
    """Dígito verificador módulo 11, pesos 2..9 da direita para a esquerda; letras valem ord(c)-48 (CNPJ alfanumérico)."""
    soma = 0
    for i, ch in enumerate(reversed(base)):
        v = ord(ch) - 48
        if v < 0 or v > 42: return None
        soma += v * (2 + i % 8)
    r = soma % 11
    return 0 if r in (0, 1) else 11 - r

def valid_cnpj(d: str) -> bool:
    d = doc_limpo(d)
    if not re.fullmatch(r'[A-Z0-9]{12}\d{2}', d) or len(set(d)) == 1: return False
    d1 = _dv_cnpj(d[:12]); d2 = _dv_cnpj(d[:12] + str(d1)) if d1 is not None else None
    return d1 is not None and d2 is not None and d[12:] == f'{d1}{d2}'

def doc_valido_formato(raw):
    """CNPJ (numérico ou alfanumérico, 14) ou CPF (11 dígitos) em formato plausível; devolve o documento limpo ou None."""
    d = doc_limpo(raw)
    if len(d) == 14 and re.fullmatch(r'[A-Z0-9]{12}\d{2}', d): return d
    if len(d) == 11 and d.isdigit(): return d
    return None

def valid_cpf(d: str) -> bool:
    d = digits(d)
    if len(d) != 11 or len(set(d)) == 1: return False
    for n in (9, 10):
        r = sum(int(d[i]) * (n + 1 - i) for i in range(n)) * 10 % 11 % 10
        if r != int(d[n]): return False
    return True

def parse_date(s) -> str | None:
    s = str(s or '').strip()
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})', s)
    if m: return f'{m[1]}-{m[2]}-{m[3]}'
    m = re.match(r'(\d{2})[/.-](\d{2})[/.-](\d{4})', s)
    if m: return f'{m[3]}-{m[2]}-{m[1]}'
    m = re.match(r'(\d{2})[/.-](\d{4})$', s)
    if m: return f'{m[2]}-{m[1]}'
    return None

def fmt_cnpj(d: str) -> str:
    d = doc_limpo(d); return f'{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}' if len(d) == 14 else d
