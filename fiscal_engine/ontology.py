"""Ontologia fiscal: conceitos de uma NFS-e e regras semânticas (conjuntos de tokens) que os reconhecem.
Não há lista de nomes de tag nem posições fixas: o nome ou rótulo é decomposto em tokens e comparado ao conceito."""
from __future__ import annotations
import difflib

FED = {'irrf', 'pis', 'cofins', 'csll', 'inss'}
NEG_VAL = {'liquido', 'deducao', 'iss', 'retido', 'retencao', 'base', 'calculo', 'desconto', 'tributo', 'aproximado',
           'incond', 'incondicionado', 'condicionado', 'cond', 'aliquota', 'percentual', 'desc'} | FED

def R(w, all_=(), any_=(), no=()):
    return (w, frozenset(all_), frozenset(any_), frozenset(no))

# kind: money | flag | percent | doc | text | date | number
CONCEITOS = {
 'valor_servicos': dict(kind='money', regras=[
     R(.92, {'valor', 'servico'}, no=NEG_VAL), R(.85, {'valor', 'total'}, {'servico', 'nota'}, NEG_VAL),
     R(.80, {'total', 'servico'}, no=NEG_VAL), R(.72, {'valor', 'nota'}, no=NEG_VAL), R(.72, {'valor', 'bruto'}, no=NEG_VAL)]),
 'valor_liquido': dict(kind='money', regras=[R(.92, {'valor', 'liquido'}), R(.75, {'liquido'}, no={'aliquota'})]),
 'valor_deducoes': dict(kind='money', regras=[R(.9, {'deducao'}, {'valor', 'total'}), R(.75, {'deducao'})]),
 'desc_incondicionado': dict(kind='money', regras=[R(.88, {'incond'}, {'desconto', 'desc'}),
                                                  R(.88, {'incondicionado'}, {'desconto', 'desc'}), R(.6, {'desconto'}, no={'cond', 'condicionado'})]),
 'base_calculo': dict(kind='money', regras=[R(.9, {'base', 'calculo'})]),
 'aliquota_iss': dict(kind='percent', regras=[R(.9, {'aliquota', 'iss'}), R(.85, {'percentual', 'iss'}), R(.8, {'percentual', 'aliquota'}, no={'red', 'efet', 'reducao', 'efetiva'}),
                                              R(.65, {'aliquota'}, no={'pis', 'cofins', 'csll', 'inss', 'irrf'})]),
 'valor_iss': dict(kind='money', regras=[R(.92, {'valor', 'iss'}, no={'retido', 'retencao', 'base', 'calculo', 'aliquota'}),
                                         R(.8, {'iss'}, {'apurado', 'devido', 'recolher', 'calculado'}, {'retido', 'retencao', 'aliquota', 'base'}),
                                         R(.6, {'iss'}, no={'retido', 'retencao', 'aliquota', 'base', 'calculo', 'percentual', 'tipo', 'valor'})]),
 'valor_iss_retido': dict(kind='money', regras=[R(.95, {'valor', 'iss'}, {'retido', 'retencao'}), R(.8, {'iss', 'retido'}), R(.8, {'retencao', 'iss'})]),
 'iss_retido_flag': dict(kind='flag', regras=[R(.9, {'iss'}, {'retido', 'retencao'}, no={'valor'}), R(.75, {'responsavel', 'retencao'}),
                                              R(.45, {'retencao'}, no={'valor'} | FED)]),
 'valor_irrf': dict(kind='money', regras=[R(.88, {'irrf'}, no={'aliquota', 'base', 'percentual'}), R(.85, {'imposto', 'renda'}, no={'aliquota', 'base'})]),
 'valor_pis': dict(kind='money', regras=[R(.88, {'pis'}, no={'aliquota', 'base', 'percentual', 'cofins'})]),
 'valor_cofins': dict(kind='money', regras=[R(.88, {'cofins'}, no={'aliquota', 'base', 'percentual', 'pis'})]),
 'valor_csll': dict(kind='money', regras=[R(.88, {'csll'}, no={'aliquota', 'base', 'percentual'}), R(.85, {'contribuicao', 'social'}, no={'aliquota'})]),
 'valor_inss': dict(kind='money', regras=[R(.88, {'inss'}, no={'aliquota', 'base', 'percentual'}), R(.85, {'previdencia'}, no={'aliquota'})]),
 'numero_nota': dict(kind='number', regras=[R(.92, {'numero', 'nota'}, no={'rps', 'lote', 'prestador', 'tomador', 'endereco'}),
                                           R(.8, {'numero', 'documento'}, no={'tomador', 'prestador'}), R(.55, {'numero'}, no={'rps', 'lote', 'endereco', 'end', 'prestador', 'tomador', 'inscricao', 'cnae'})]),
 'serie': dict(kind='text', regras=[R(.9, {'serie'}, no={'tipo'})]),
 'data_emissao': dict(kind='date', regras=[R(.9, {'data', 'emissao'}), R(.8, {'emissao'}, no={'local', 'municipio', 'codigo'})]),
 'competencia': dict(kind='date', regras=[R(.9, {'competencia'})]),
 'descricao': dict(kind='text', regras=[R(.92, any_={'descricao', 'discriminacao', 'detalhamento', 'historico'}, no={'codigo', 'tributacao', 'municipio', 'cnae', 'tributo'}),
                                       R(.85, {'desc', 'servico'}, no={'valor'})]),
 'info_complementar': dict(kind='text', regras=[R(.85, {'informacao', 'complementar'}), R(.8, {'observacao'}), R(.75, {'informacao'}, {'outra', 'adicional'})]),
}
DOC_TOKENS = {'cnpj', 'cpf', 'cpfcnpj', 'documento', 'inscricao'}
NOME_TOKENS = {'nome', 'razao', 'social', 'fantasia'}
PRESTADOR = {'prestador'}; TOMADOR = {'tomador'}
# vocabulário usado para tolerar erros de OCR (ex.: "Servlcos" -> "servico")
VOCAB = sorted({t for c in CONCEITOS.values() for (_, a, b, _n) in c['regras'] for t in (a | b)} | {'prestador', 'tomador', 'cnpj', 'cpf', 'razao', 'social', 'discriminacao', 'descricao'})

def corrigir_ocr(tokens):
    tokens = list(tokens); j = 0
    while j < len(tokens) - 1:   # "CNP J" -> "cnpj"
        if tokens[j] + tokens[j + 1] in VOCAB: tokens[j:j + 2] = [tokens[j] + tokens[j + 1]]
        j += 1
    out = []
    for t in tokens:
        if t in VOCAB or len(t) < 5: out.append(t); continue
        m = difflib.get_close_matches(t, VOCAB, n=1, cutoff=.84); out.append(m[0] if m else t)
    return out

def papel(tokens):
    ts = set(tokens)
    if ts & PRESTADOR: return 'prestador'
    if ts & TOMADOR: return 'tomador'
    return None

def pontuar(tokens, kind_filter=None):
    """[(conceito, score)] das regras satisfeitas pelos tokens."""
    ts = set(tokens); out = []
    for nome, c in CONCEITOS.items():
        if kind_filter and c['kind'] not in kind_filter: continue
        best = 0.0
        for (w, a, b, n) in c['regras']:
            if a <= ts and (not b or b & ts) and not (n & ts): best = max(best, w)
        if best: out.append((nome, best))
    return out
