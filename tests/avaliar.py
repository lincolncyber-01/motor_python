"""Avalia o motor contra o gabarito dos fixtures sintéticos. Um campo só conta como RECONHECIDO se o valor está certo
E o status não é 'requer_confirmacao'/'ausente' (acerto silencioso de palpite não conta)."""
import json, sys, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fiscal_engine.engine import analisar
D = Path(__file__).parent / 'fixtures' / 'sinteticos'
def confere(r, t):
    c = r['campos']; ok = lambda k: c.get(k, {}).get('status') in ('validado', 'identificado_nao_validado')
    iss = r['iss']['status'] == t['iss'] and ok('iss_retido')
    return {'valor': ok('valor_servicos') and abs(float(c['valor_servicos']['valor']) - t['valor']) < .005 if 'valor_servicos' in c else False,
            'iss': iss, 'numero': ok('numero_nota') and c['numero_nota']['valor'] == t['numero'] if 'numero_nota' in c else False,
            'cnpj': ok('doc_prestador') and c['doc_prestador']['valor'] == t['cnpj'] if 'doc_prestador' in c else False,
            'medico': r['medico'] == t['medico']}
def rodar(kb=None, filtro=lambda n: True, verbose=True):
    gab = json.loads((D / 'gabarito.json').read_text(encoding='utf-8')); tot = {}; n = 0; linhas = []
    for nome, t in gab.items():
        if not filtro(nome): continue
        try: r = analisar(nome, (D / nome).read_bytes(), kb); res = confere(r, t)
        except Exception as e: res = {k: False for k in ('valor', 'iss', 'numero', 'cnpj', 'medico')}; r = {'erro': str(e)}
        n += 1
        for k, v in res.items(): tot[k] = tot.get(k, 0) + v
        linhas.append((nome, res, r.get('erro')))
    if verbose:
        for nome, res, er in linhas: print(f'{nome:22}', ' '.join(f'{k}={"ok" if v else "ERRO"}' for k, v in res.items()), er or '')
    return n, tot
if __name__ == '__main__':
    n, tot = rodar(); print('\nTOTAL', n, {k: f'{v}/{n}' for k, v in tot.items()})
