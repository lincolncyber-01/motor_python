"""Motor de reconhecimento: candidatos semânticos → escolha com confiança → validação cruzada → dúvidas."""
from __future__ import annotations
import re
from dataclasses import dataclass
from decimal import Decimal
from .textutil import norm, parse_money, parse_percent, parse_date, digits, valid_cnpj, valid_cpf, fmt_cnpj, doc_limpo, doc_valido_formato
from .ontology import CONCEITOS, DOC_TOKENS, NOME_TOKENS, pontuar, papel
from .readers import Entrada, ler_xml, ler_texto, ler_pdf, tipo_arquivo, decodificar, sha
from .medico import extrair_medico

CONF_OK = .75
TOL = Decimal('0.02')
OBRIGATORIOS = ('valor_servicos', 'numero_nota', 'doc_prestador', 'iss_retido')
KIND = {c: v['kind'] for c, v in CONCEITOS.items()}
KIND.update(doc_prestador='doc', doc_tomador='doc', razao_prestador='nome', razao_tomador='nome')
SIM = {'1', 's', 'sim', 'true', 'yes', 'y', 'retido', 'retida'}; NAO = {'2', '0', 'n', 'nao', 'false', 'no', 'naoretido', 'naoretida'}
FED = ('valor_irrf', 'valor_pis', 'valor_cofins', 'valor_csll', 'valor_inss')

@dataclass
class Cand:
    conceito: str; score: float; e: Entrada; v: object; via: str; sentido: str | None = None

def _limpo(v): return re.sub(r'[^a-z0-9]', '', norm(v))

def sentido_flag(e: Entrada, kb):
    """'sim'|'nao'|None para um campo-flag. A semântica depende do campo: IssRetido 1=sim, tpRetISSQN 1=não."""
    v = _limpo(e.valor)
    if kb:
        s = kb.semantica_flag(e.chave_aprendizado, v)
        if s: return s, 'aprendido'
        if kb.tem_semantica(e.chave_aprendizado): return None, None   # campo já ensinado: valor ainda não confirmado → nunca usar o padrão genérico
    tk = set(e.tokens)
    if 'responsavel' in tk: return ('sim', 'estrutural') if v in ('1', '2') else (None, None)
    if 'tipo' in tk: return {'1': 'nao', '2': 'sim', '3': 'sim'}.get(v), 'estrutural'
    return ('sim' if v in SIM else 'nao' if v in NAO else None), 'estrutural'

def _tipar(conc, e, kb):
    raw = e.valor.strip(); k = KIND.get(conc)
    if k == 'money':
        v = parse_money(raw)
        if v is None: return None
        if conc == 'valor_iss_retido' and 'valor' not in e.tokens and not re.search(r'[.,]\d{1,2}$', raw): return None
        return v
    if k == 'percent': return parse_percent(raw)
    if k == 'flag':
        s, via = sentido_flag(e, kb); return (s, via) if s else None
    if k == 'date': return parse_date(raw)
    if k == 'number':
        d = digits(raw)
        if re.fullmatch(r'[\w./-]{1,20}', raw) and d and len(d) <= 15 and not parse_date(raw) and not (doc_valido_formato(raw) and (valid_cnpj(d) or valid_cpf(d))): return raw
        return None
    if k == 'text': return raw or None
    if k == 'doc': return doc_valido_formato(raw)
    if k == 'nome': return raw if raw and sum(c.isdigit() for c in raw) < len(raw) / 3 else None
    return None

def _opcoes(e: Entrada, kb, lid):
    tk, ctx = e.tokens, set(e.contexto)
    op = [(c, s, 'ontologia') for c, s in pontuar(tk)]
    p = papel(list(tk) + list(ctx))
    if set(tk) & DOC_TOKENS and not set(tk) & {'municipal', 'estadual'} and p:
        op.append((f'doc_{p}', .9 if set(tk) & {'cnpj', 'cpf', 'cpfcnpj'} else .8, 'ontologia'))
    if set(tk) & NOME_TOKENS and not set(tk) & {'logradouro', 'municipio', 'bairro', 'pais', 'cidade', 'rua', 'complemento'} and p:
        op.append((f'razao_{p}', .88, 'ontologia'))
    op = [(c, (.8 if c == 'numero_nota' and s < .6 and 'nota' in ctx else s), v) for c, s, v in op]
    if any(c == 'numero_nota' and s < .6 for c, s, _ in op) and ctx & {'prestador', 'tomador', 'endereco', 'end', 'rps', 'lote', 'inscricao'}:
        op = [(c, s, v) for c, s, v in op if c != 'numero_nota']
    if kb:
        op += kb.mapeamentos(lid, e.chave_aprendizado) + kb.associacao_tokens(tk)
    return op

def candidatos(entradas, kb, lid):
    out = []
    for e in entradas:
        if e.chave == 'texto_livre' or not e.valor.strip(): continue
        melhor = {}
        for c, s, via in _opcoes(e, kb, lid):
            t = _tipar(c, e, kb)
            if t is None: continue
            if c not in melhor or s > melhor[c][0]: melhor[c] = (s, via, t)
        for c, (s, via, t) in melhor.items():
            sentido = None
            if KIND.get(c) == 'flag': (sentido, fvia) = t; t = sentido
            if e.origem == 'ocr': s *= .93
            out.append(Cand(c, round(s, 3), e, t, via, sentido))
    return out

def _eq(a, b): return a == b if not isinstance(a, str) else norm(a) == norm(b)
def _ser(v):
    if isinstance(v, Decimal): return str(v.quantize(Decimal('0.01'))) if abs(v) >= 1 or v == 0 else str(v)
    return v
def _caminho(e): return '/'.join(e.caminho) + '/' + e.chave if e.origem == 'xml' else e.chave

def _campo(cs):
    cs = sorted(cs, key=lambda c: -c.score); top = cs[0]
    iguais = [c for c in cs if _eq(c.v, top.v)]
    outros = [c for c in cs if not _eq(c.v, top.v) and c.score >= top.score - .1]
    conf = min(.99, top.score + .04 * min(len(iguais) - 1, 3)); status = 'identificado_nao_validado'
    ev = [f'{c.e.chave} = {c.e.valor[:60]} ({c.via}, {c.score:.2f})' for c in iguais[:3]]
    if outros:
        conf = min(conf, .5); status = 'requer_confirmacao'
        ev.append('valores concorrentes: ' + '; '.join(f'{c.e.chave} = {c.e.valor[:30]}' for c in outros[:3]))
    elif conf < CONF_OK: status = 'requer_confirmacao'
    return {'valor': _ser(top.v), 'bruto': top.e.valor[:200], 'confianca': round(conf, 2), 'status': status,
            'origem': {'metodo': f'{top.via}/{top.e.origem}', 'caminho': _caminho(top.e)}, 'evidencia': ev}, top

# ---------------- retenção de ISS ----------------
def _texto_retencao(texto):
    t = norm(texto); out = {'sim': [], 'nao': [], 'mencao': []}
    for m in re.finditer(r'\biss(?:qn)?[\s:(\-]{1,3}retid[oa]|retencao\s+(?:de\s+|do\s+)?iss(?:qn)?', t):
        antes = t[max(0, m.start() - 20):m.start()]; depois = re.sub(r'^[\s:=()\-]+', '', t[m.end():m.end() + 40])
        val = re.match(r'(?:r\$\s*)(\d[\d.,]*)|(\d{1,3}(?:\.\d{3})*,\d{2})', depois); k = 'mencao'
        if re.search(r'\b(?:nao|sem|nenhuma?)\s+(?:(?:ha|houve|existe|haver|com|a|o|de|do)\s+)*$', antes): k = 'nao'
        elif re.match(r'(?:nao|n)\b', depois): k = 'nao'
        elif re.match(r'(?:sim|s)\b|(?:na fonte|pel[oa] (?:tomador|fonte|contratante|intermediario)|pela tomadora)', depois): k = 'sim'
        elif val: k = 'sim' if (parse_money(val[1] or val[2]) or 0) > 0 else 'nao'
        out[k].append(t[max(0, m.start() - 8):m.end() + 25].strip())
    return out

def _hipoteses_liquido(num, iss_val):
    """Combinações (ISS retido? × retenções federais?) que reproduzem o valor líquido informado."""
    if 'valor_servicos' not in num or 'valor_liquido' not in num: return None
    base = num['valor_servicos'] - num.get('desc_incondicionado', 0)
    fed = sum((num.get(f, Decimal(0)) for f in FED), Decimal(0)); res = []
    for iss_r in {False, True} if iss_val else {False}:
        for fed_r in {False, True} if fed else {False}:
            esperado = base - (iss_val if iss_r else 0) - (fed if fed_r else 0)
            if abs(esperado - num['valor_liquido']) <= TOL: res.append((iss_r, fed_r))
    return res

def _compativel(v, num, st, valor_ret):
    base = v - num.get('desc_incondicionado', 0); fed = sum((num.get(f, Decimal(0)) for f in FED), Decimal(0))
    iss = num.get('valor_iss') or valor_ret or Decimal(0)
    return any(abs(base - (iss if st == 'retido' else 0) - f - num['valor_liquido']) <= TOL for f in (Decimal(0), fed))

def _resolver_retencao(cands, num, texto):
    ev, sim, nao, fontes = [], False, False, set()
    flags = [c for c in cands if c.conceito == 'iss_retido_flag']
    conf_flag = max((c.score for c in flags), default=0)
    for c in sorted(flags, key=lambda c: -c.score)[:4]:
        ev.append(f'{c.e.chave} = {c.e.valor} → {"retido" if c.sentido == "sim" else "não retido"} ({c.via}, {c.score:.2f})')
        if c.sentido == 'sim': sim = True
        else: nao = True
        fontes.add('indicador')
    vr = [c for c in cands if c.conceito == 'valor_iss_retido']
    valor_ret = max((c.v for c in vr), default=None)          # maior valor (o XML costuma repetir o bloco de valores)
    if valor_ret is not None and valor_ret > 0:
        sim = True; fontes.add('valor'); ev.append(f'valor de ISS retido informado: {valor_ret:.2f}')
    elif vr: ev.append('valor de ISS retido informado: 0,00')
    t = _texto_retencao(texto)
    for x in t['sim']: sim = True; fontes.add('texto'); ev.append(f'texto: “{x}” → retido')
    for x in t['nao']: nao = True; fontes.add('texto'); ev.append(f'texto: “{x}” → não retido')
    for x in t['mencao']: ev.append(f'texto: “{x}” (menção sem dizer sim/não)')
    iss_val = max((c.v for c in cands if c.conceito == 'valor_iss'), default=None) or valor_ret or Decimal(0)
    hip = _hipoteses_liquido(num, iss_val)
    if hip and iss_val:
        so = {h[0] for h in hip}
        if len(so) == 1:
            r = so.pop(); fontes.add('liquido'); ev.append('valor líquido confere com ISS ' + ('retido' if r else 'não retido'))
            if r: sim = True
            else: nao = True
    if sim and nao: st = 'conflito'
    elif sim: st = 'retido'
    elif nao: st = 'nao_retido'
    elif t['mencao']: st = 'indefinido'
    else: st = 'sem_indicador'
    conf = .3 if st == 'conflito' else .5 if st == 'indefinido' else 0 if st == 'sem_indicador' else \
        min(.98, (min(conf_flag, .9) if 'indicador' in fontes and len(fontes) == 1 else .85) + .05 * (len(fontes) - 1))
    if st in ('retido', 'nao_retido') and conf < CONF_OK: campo_st = 'requer_confirmacao'
    elif st in ('retido', 'nao_retido'): campo_st = 'validado' if len(fontes) >= 2 else 'identificado_nao_validado'
    elif st == 'sem_indicador': campo_st = 'ausente'
    else: campo_st = 'requer_confirmacao'
    campo = {'valor': True if st == 'retido' else False if st == 'nao_retido' else None, 'confianca': round(conf, 2), 'status': campo_st,
             'origem': {'metodo': '+'.join(sorted(fontes)) or '-', 'caminho': ', '.join(c.e.chave for c in flags[:2])}, 'evidencia': ev[:8]}
    return st, campo, valor_ret

# ---------------- análise de um documento ----------------
def analisar(nome: str, dados: bytes, kb=None) -> dict:
    h = sha(dados); tipo = tipo_arquivo(nome, dados); recuperado = False
    if tipo == 'pdf': entradas, texto, fmt = ler_pdf(dados)
    elif tipo == 'xml': (entradas, recuperado), fmt = ler_xml(dados), 'xml'; texto = ''
    else: entradas, fmt = ler_texto(decodificar(dados)), 'txt'; texto = ''
    if not entradas: raise ValueError('nenhum campo reconhecível no documento')
    chaves = {norm(p) for e in entradas for p in e.caminho} | {e.chave_aprendizado for e in entradas}
    lid, sim = kb.casar_layout(chaves) if kb else (None, 0.0)
    cands = candidatos(entradas, kb, lid)
    por = {}
    for c in cands: por.setdefault(c.conceito, []).append(c)
    campos, tops = {}, {}
    for conc, cs in por.items():
        if conc in ('iss_retido_flag', 'valor_iss_retido'): continue
        campos[conc], tops[conc] = _campo(cs)
    # fallbacks por texto livre (nº da nota e documentos citados em linha corrida)
    livres = [e for e in entradas if e.chave == 'texto_livre']
    if 'numero_nota' not in campos:
        for e in livres:
            m = re.search(r'(?i)(?:danfse|nfs-?e|nota)\W{0,12}(?:n[ºo°]\.?\s*|numero\s*)(\d{1,15})\b', e.valor)
            if m: campos['numero_nota'] = {'valor': m[1], 'bruto': e.valor[:80], 'confianca': .8, 'status': 'identificado_nao_validado', 'origem': {'metodo': 'texto-livre/' + e.origem, 'caminho': 'texto_livre'}, 'evidencia': [e.valor[:80]]}; break
    for e in livres:
        for m in re.finditer(r'\b[A-Z0-9]{2}\.[A-Z0-9]{3}\.[A-Z0-9]{3}/[A-Z0-9]{4}-\d{2}\b|\b\d{3}\.\d{3}\.\d{3}-\d{2}\b', e.valor):
            antes = set(norm(e.valor[:m.start()]).split()); p = 'prestador' if 'prestador' in antes else 'tomador' if 'tomador' in antes else None
            if p and f'doc_{p}' not in campos:
                campos[f'doc_{p}'] = {'valor': doc_limpo(m[0]), 'bruto': m[0], 'confianca': .8, 'status': 'identificado_nao_validado', 'origem': {'metodo': 'texto-livre/' + e.origem, 'caminho': 'texto_livre'}, 'evidencia': [e.valor[:80]]}
    # ISS retido
    num = {c: Decimal(str(t.v)) for c, t in tops.items() if KIND.get(c) == 'money' and isinstance(t.v, Decimal)}
    descr = campos.get('descricao', {}).get('valor') or ''; info = campos.get('info_complementar', {}).get('valor') or ''
    livre = ' . '.join([descr, info] + ([texto_livres for texto_livres in (e.valor for e in livres)] if tipo != 'xml' else []))
    st, campo_ret, valor_ret = _resolver_retencao(cands, num, livre)
    campos['iss_retido'] = campo_ret
    # conflito entre valores candidatos a "valor dos serviços": a validação cruzada pode resolvê-lo
    vs = campos.get('valor_servicos')
    discrimina = (num.get('valor_iss') or valor_ret or Decimal(0)) > 0 or any(num.get(f) for f in FED)
    if vs and vs['status'] == 'requer_confirmacao' and discrimina and 'valor_liquido' in num and st in ('retido', 'nao_retido') and len({c.v for c in por['valor_servicos']}) > 1:
        ok = [v for v in {c.v for c in por['valor_servicos']} if _compativel(v, num, st, valor_ret)]
        if ok == [tops['valor_servicos'].v]:
            vs['status'] = 'validado'; vs['confianca'] = .9; vs['evidencia'].append('único valor compatível com o valor líquido e com a retenção de ISS identificada')
    if valor_ret is not None: campos['valor_iss_retido'] = {'valor': _ser(valor_ret), 'confianca': .9, 'status': 'identificado_nao_validado', 'origem': {'metodo': 'ontologia/' + fmt, 'caminho': ''}, 'evidencia': []}
    if st == 'nao_retido' and 'valor_iss' in campos: campos['iss_devido_prestador'] = dict(campos['valor_iss'])
    divergencias = _validar(campos, num, st)
    if recuperado:
        divergencias.append('XML malformado ou truncado: lido em modo de recuperação — confira todos os campos')
        for c in campos.values(): c['status'] = 'requer_confirmacao'
    campos = {k: campos[k] for k in sorted(campos)}
    med = extrair_medico(descr) or extrair_medico(info) or (extrair_medico(' '.join(x.valor for x in livres)) if tipo != 'xml' else None)
    res = {'arquivo': nome, 'sha256': h, 'formato': fmt, 'layout': {'id': lid, 'similaridade': round(sim, 2), 'conhecido': bool(lid)},
           'campos': campos, 'iss': {'status': st, 'valor_retido': _ser(valor_ret) if valor_ret is not None else None, 'evidencias': campo_ret['evidencia'], 'confianca': campo_ret['confianca']},
           'medico': med, 'divergencias': divergencias, 'erro': None}
    res['duvidas'] = _duvidas(campos, entradas, cands)
    return res

def _validar(campos, num, st):
    div = []
    def marca(conc, ok, msg=None):
        if conc in campos:
            if ok and campos[conc]['status'] == 'identificado_nao_validado': campos[conc]['status'] = 'validado'
            if ok is False: campos[conc]['status'] = 'requer_confirmacao'; campos[conc]['evidencia'].append(msg)
    iss_v = num.get('valor_iss', Decimal(0)) or (Decimal(campos['valor_iss_retido']['valor']) if 'valor_iss_retido' in campos else Decimal(0))
    hip = _hipoteses_liquido(num, iss_v)
    fed = sum((num.get(f, Decimal(0)) for f in FED), Decimal(0))
    if hip is not None:
        if hip:
            if iss_v > 0 or fed > 0:      # só valida se a conta discrimina: sem imposto a descontar, serviços = líquido prova pouco
                marca('valor_servicos', True); marca('valor_liquido', True)
        else:
            m = f'valor líquido {num["valor_liquido"]} não confere com serviços {num["valor_servicos"]} − descontos − retenções'
            div.append(m); marca('valor_servicos', False, m); marca('valor_liquido', False, m)
    if all(k in num for k in ('base_calculo', 'valor_servicos')) and 'aliquota_iss' in campos and 'valor_iss' in num:
        a = Decimal(campos['aliquota_iss']['valor']); a = a * 100 if a <= 1 else a
        esp = num['base_calculo'] * a / 100; ok = abs(esp - num['valor_iss']) <= max(TOL, num['valor_iss'] * Decimal('0.005'))
        if ok:
            for c in ('base_calculo', 'aliquota_iss', 'valor_iss'): marca(c, True)
        else:
            m = f'ISS informado {num["valor_iss"]} ≠ base × alíquota ({esp:.2f})'; div.append(m); marca('valor_iss', False, m)
    vr = Decimal(campos['valor_iss_retido']['valor']) if 'valor_iss_retido' in campos else None
    if st == 'retido' and vr is not None and vr == 0: div.append('ISS marcado como retido, mas o valor retido informado é zero')
    if st == 'nao_retido' and vr and vr > 0: div.append('ISS marcado como não retido, mas há valor de ISS retido informado')
    for papel_ in ('prestador', 'tomador'):
        c = campos.get(f'doc_{papel_}')
        if c:
            d = c['valor']; ok = valid_cnpj(d) if len(d) == 14 else valid_cpf(d)
            c['valor'] = d; c['evidencia'].append(('CNPJ' if len(d) == 14 else 'CPF') + (' com dígitos verificadores válidos' if ok else ' com dígito verificador INVÁLIDO'))
            if ok and c['status'] == 'identificado_nao_validado': c['status'] = 'validado'
            if not ok: div.append(f'{papel_}: documento {d} com dígito verificador inválido')
    return div

def _duvidas(campos, entradas, cands):
    out = []
    pools = {'valor_servicos': lambda e: parse_money(e.valor) is not None and re.search(r'\d', e.valor) and len(e.valor) < 20,
             'numero_nota': lambda e: re.fullmatch(r'\d{1,12}', e.valor.strip()) is not None,
             'doc_prestador': lambda e: doc_valido_formato(e.valor) is not None and len(e.valor) < 25,
             'iss_retido': lambda e: _limpo(e.valor) in SIM | NAO or 'retencao' in e.tokens or 'retido' in e.tokens}
    for conc in OBRIGATORIOS:
        c = campos.get(conc)
        if c and c['status'] in ('validado', 'identificado_nao_validado'): continue
        alvo = 'iss_retido_flag' if conc == 'iss_retido' else conc
        pref = {x.e.chave_aprendizado for x in cands if x.conceito == alvo}
        cs = [{'chave': e.chave_aprendizado, 'rotulo': e.chave, 'valor': e.valor[:40], 'sugerido': e.chave_aprendizado in pref}
              for e in entradas if e.chave != 'texto_livre' and pools[conc](e)]
        vistos, uniq = set(), []
        for x in sorted(cs, key=lambda x: (not x['sugerido'])):
            if x['chave'] not in vistos: vistos.add(x['chave']); uniq.append(x)
        out.append({'conceito': conc, 'motivo': 'ausente' if not c or c['status'] == 'ausente' else 'baixa confiança ou conflito', 'candidatos': uniq[:8]})
    return out

def corrigir(nome, dados, conceito, chave, kb, sentido=None):
    """O usuário confirma/corrige: a entrada `chave` representa `conceito`. Aprende e reanalisa."""
    tipo = tipo_arquivo(nome, dados)
    entradas = ler_xml(dados)[0] if tipo == 'xml' else ler_pdf(dados)[0] if tipo == 'pdf' else ler_texto(decodificar(dados))
    e = next((x for x in entradas if x.chave_aprendizado == chave), None)
    if not e: raise ValueError(f'campo {chave!r} não existe no documento')
    chaves = {norm(p) for x in entradas for p in x.caminho} | {x.chave_aprendizado for x in entradas}
    lid = kb.registrar_layout(chaves)
    alvo = 'iss_retido_flag' if conceito == 'iss_retido' else conceito
    kb.aprender(lid, chave, alvo, e.tokens, (_limpo(e.valor), sentido) if sentido else None, sha(dados), '', e.valor)
    return analisar(nome, dados, kb)
