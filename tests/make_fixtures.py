"""Gera documentos de teste (sintéticos, escritos por nós) com gabarito conhecido.
Os 18 XML reais anonimizados ficam em tests/fixtures/real/ (fornecidos pelo usuário)."""
import json, os, sys
from pathlib import Path

def dv_cnpj(base12):
    def calc(d, pesos):
        r = sum(int(a)*b for a, b in zip(d, pesos)) % 11
        return '0' if r < 2 else str(11-r)
    d1 = calc(base12, [5,4,3,2,9,8,7,6,5,4,3,2]); d2 = calc(base12+d1, [6,5,4,3,2,9,8,7,6,5,4,3,2])
    return base12+d1+d2
def fmt_cnpj(c): return f'{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}'
PREST = dv_cnpj('112223330001'); TOMA = dv_cnpj('459974180001')

def br(v): return f'{v:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')

FIX = []   # (nome, conteúdo, gabarito)
def add(nome, conteudo, **truth): FIX.append((nome, conteudo, truth))

def abrasf(num, valor, ret, medico):
    iss = round(valor*0.03, 2); liq = round(valor-(iss if ret else 0), 2)
    return f'''<?xml version="1.0" encoding="ISO-8859-1"?>
<ns3:CompNfse xmlns:ns3="http://www.ginfes.com.br/tipos"><ns3:Nfse><ns3:InfNfse>
<ns3:Numero>{num}</ns3:Numero><ns3:DataEmissao>2026-10-15T10:00:00</ns3:DataEmissao>
<ns3:Servico><ns3:Valores><ns3:ValorServicos>{valor:.2f}</ns3:ValorServicos><ns3:ValorDeducoes>0.00</ns3:ValorDeducoes>
<ns3:ValorPis>0.00</ns3:ValorPis><ns3:ValorCofins>0.00</ns3:ValorCofins><ns3:ValorInss>0.00</ns3:ValorInss><ns3:ValorIr>0.00</ns3:ValorIr><ns3:ValorCsll>0.00</ns3:ValorCsll>
<ns3:IssRetido>{1 if ret else 2}</ns3:IssRetido><ns3:ValorIss>{iss:.2f}</ns3:ValorIss><ns3:ValorIssRetido>{iss if ret else 0:.2f}</ns3:ValorIssRetido>
<ns3:BaseCalculo>{valor:.2f}</ns3:BaseCalculo><ns3:Aliquota>0.03</ns3:Aliquota><ns3:ValorLiquidoNfse>{liq:.2f}</ns3:ValorLiquidoNfse></ns3:Valores>
<ns3:Discriminacao>Consultas medicas realizadas pela Dra. {medico} CRM 1234</ns3:Discriminacao></ns3:Servico>
<ns3:PrestadorServico><ns3:IdentificacaoPrestador><ns3:Cnpj>{PREST}</ns3:Cnpj></ns3:IdentificacaoPrestador><ns3:RazaoSocial>CLINICA TESTE LTDA</ns3:RazaoSocial></ns3:PrestadorServico>
<ns3:TomadorServico><ns3:IdentificacaoTomador><ns3:CpfCnpj><ns3:Cnpj>{TOMA}</ns3:Cnpj></ns3:CpfCnpj></ns3:IdentificacaoTomador><ns3:RazaoSocial>HOSPITAL EXEMPLO SA</ns3:RazaoSocial></ns3:TomadorServico>
</ns3:InfNfse></ns3:Nfse></ns3:CompNfse>'''.encode('iso-8859-1')
add('abrasf_ret.xml', abrasf(1234, 2500.0, True, 'Ana Paula Souza'), valor=2500.0, iss='retido', numero='1234', cnpj=PREST, medico='Ana Paula Souza')
add('abrasf_nao.xml', abrasf(1235, 1800.0, False, 'Ana Paula Souza'), valor=1800.0, iss='nao_retido', numero='1235', cnpj=PREST, medico='Ana Paula Souza')

def paulistana(num, valor, ret):
    return f'''<?xml version="1.0" encoding="UTF-8"?><RetornoConsulta><NFe><ChaveNFe><InscricaoPrestador>123</InscricaoPrestador><NumeroNFe>{num}</NumeroNFe></ChaveNFe>
<DataEmissaoNFe>2026-10-20T09:00:00</DataEmissaoNFe><CPFCNPJPrestador><CNPJ>{PREST}</CNPJ></CPFCNPJPrestador><RazaoSocialPrestador>CLINICA TESTE LTDA</RazaoSocialPrestador>
<ValorServicos>{valor:.2f}</ValorServicos><ValorDeducoes>0.00</ValorDeducoes><ValorISS>{valor*0.02:.2f}</ValorISS><AliquotaServicos>0.02</AliquotaServicos><ISSRetido>{'true' if ret else 'false'}</ISSRetido>
<CPFCNPJTomador><CNPJ>{TOMA}</CNPJ></CPFCNPJTomador><Discriminacao>Plantao medico prestado por Dr. Carlos Eduardo Lima</Discriminacao></NFe></RetornoConsulta>'''.encode()
add('paulistana_ret.xml', paulistana(77, 4000.0, True), valor=4000.0, iss='retido', numero='77', cnpj=PREST, medico='Carlos Eduardo Lima')
add('paulistana_nao.xml', paulistana(78, 950.5, False), valor=950.5, iss='nao_retido', numero='78', cnpj=PREST, medico='Carlos Eduardo Lima')

def municipal_x(num, valor, ret):
    iss = round(valor*0.03, 2); liq = valor-(iss if ret else 0)
    return f'''<?xml version="1.0"?><nota_servico><cabecalho><nr_documento>{num}</nr_documento><dt_emissao>20/10/2026</dt_emissao></cabecalho>
<empresa_emitente><cnpj_emitente>{PREST}</cnpj_emitente><nome_emitente>CLINICA TESTE LTDA</nome_emitente></empresa_emitente>
<cliente><documento_cliente>{TOMA}</documento_cliente></cliente>
<totais><total_dos_servicos>{br(valor)}</total_dos_servicos><desconto_incondicionado>0,00</desconto_incondicionado><base_de_calculo_iss>{br(valor)}</base_de_calculo_iss>
<percentual_iss>3,00</percentual_iss><iss_apurado>{br(iss)}</iss_apurado><retencao_de_iss>{'S' if ret else 'N'}</retencao_de_iss><valor_iss_retido>{br(iss if ret else 0)}</valor_iss_retido><total_liquido>{br(liq)}</total_liquido></totais>
<detalhamento_servico>Plantao medico realizado pelo Dr. Carlos Eduardo Lima</detalhamento_servico></nota_servico>'''.encode()
add('municipal_x_ret.xml', municipal_x(987, 1800.0, True), valor=1800.0, iss='retido', numero='987', cnpj=PREST, medico='Carlos Eduardo Lima')
add('municipal_x_nao.xml', municipal_x(988, 12345.67, False), valor=12345.67, iss='nao_retido', numero='988', cnpj=PREST, medico='Carlos Eduardo Lima')

# layout opaco (abreviações que nenhuma ontologia conhece) — usado no teste de aprendizado
def cripto(i, valor, ret, raiz='nf', extra=''):
    return f'''<?xml version="1.0"?><{raiz}><cab><nro>{5000+i}</nro></cab><emi><cnpj_pr>{PREST}</cnpj_pr></emi><tm><cnpj_tm>{TOMA}</cnpj_tm></tm>
<tot><vl_srv{extra}>{br(valor)}</vl_srv{extra}><vl_liq>{br(valor)}</vl_liq><sit_ret>{2 if ret else 1}</sit_ret></tot><txt>Atendimento medico</txt></{raiz}>'''.encode()
for i in range(10):
    add(f'cripto_{i:02d}.xml', cripto(i, 1000+137.5*i, i % 3 == 0), valor=1000+137.5*i, iss='retido' if i % 3 == 0 else 'nao_retido', numero=str(5000+i), cnpj=PREST, medico=None)
add('cripto_variante.xml', cripto(11, 777.0, True, raiz='nota', extra='_total'), valor=777.0, iss='retido', numero='5011', cnpj=PREST, medico=None)

add('texto.txt', f'''NOTA FISCAL DE SERVICOS ELETRONICA
Numero da Nota: 301
Data de Emissao: 21/10/2026
PRESTADOR
CNPJ: {fmt_cnpj(PREST)}
Razao Social: CLINICA TESTE LTDA
TOMADOR
CNPJ: {fmt_cnpj(TOMA)}
Discriminacao do Servico: Consultas realizadas pela Dra. Marina Alves CRM 999
Valor dos Servicos: R$ 1.500,00
Base de Calculo: R$ 1.500,00
Aliquota: 3,00%
Valor do ISS: R$ 45,00
ISS Retido: Nao
Valor Liquido: R$ 1.500,00
'''.encode(), valor=1500.0, iss='nao_retido', numero='301', cnpj=PREST, medico='Marina Alves')

def pdf_a(path, num, valor, ret):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path)); y = 800
    iss = round(valor*0.03, 2); liq = valor-(iss if ret else 0)
    linhas = ['NFS-e - NOTA FISCAL DE SERVICOS ELETRONICA', f'Numero da Nota: {num}', 'Data de Emissao: 22/10/2026', 'PRESTADOR DE SERVICOS',
              f'CNPJ: {fmt_cnpj(PREST)}', 'Razao Social: CLINICA TESTE LTDA', 'TOMADOR DE SERVICOS', f'CNPJ: {fmt_cnpj(TOMA)}', 'Razao Social: HOSPITAL EXEMPLO SA',
              'DISCRIMINACAO DO SERVICO', 'Servicos medicos prestados pela Dra. Marina Alves CRM 999', 'VALORES',
              f'Valor dos Servicos: R$ {br(valor)}', 'Deducoes: R$ 0,00', f'Base de Calculo: R$ {br(valor)}', 'Aliquota: 3,00%', f'Valor do ISS: R$ {br(iss)}',
              f'ISS Retido: {"Sim" if ret else "Nao"}', f'Valor Liquido: R$ {br(liq)}']
    for l in linhas: c.drawString(60, y, l); y -= 22
    c.save()
add('pdf_a_ret.pdf', None, valor=2000.0, iss='retido', numero='4455', cnpj=PREST, medico='Marina Alves', _pdf=('a', 4455, 2000.0, True))
add('pdf_a_nao.pdf', None, valor=3200.0, iss='nao_retido', numero='4456', cnpj=PREST, medico='Marina Alves', _pdf=('a', 4456, 3200.0, False))

def pdf_b(path, num, valor, ret):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path)); iss = round(valor*0.02, 2)
    c.drawString(60, 800, f'DANFSe  No {num}'); c.drawString(60, 780, f'Prestador  CNPJ {fmt_cnpj(PREST)}  CLINICA TESTE LTDA')
    c.drawString(60, 760, f'Tomador  CNPJ {fmt_cnpj(TOMA)}  HOSPITAL EXEMPLO SA')
    c.drawString(60, 730, 'Discriminacao dos Servicos'); c.drawString(60, 714, 'Plantao realizado por Dr. Paulo Reis CRM 321')
    cols = [60, 160, 260, 360, 440, 520]; c.setFont('Helvetica', 8.5)
    for x, t in zip(cols, ['Valor dos Servicos', 'Deducoes', 'Base de Calculo', 'Aliquota', 'Valor ISS', 'ISS Retido']): c.drawString(x, 680, t)
    for x, t in zip(cols, [f'R$ {br(valor)}', 'R$ 0,00', f'R$ {br(valor)}', '2,00%', f'R$ {br(iss)}', 'Sim' if ret else 'Nao']): c.drawString(x, 664, t)
    c.save()
add('pdf_b_ret.pdf', None, valor=1000.0, iss='retido', numero='9001', cnpj=PREST, medico='Paulo Reis', _pdf=('b', 9001, 1000.0, True))
add('pdf_b_nao.pdf', None, valor=8250.0, iss='nao_retido', numero='9002', cnpj=PREST, medico='Paulo Reis', _pdf=('b', 9002, 8250.0, False))
add('pdf_scan_ret.pdf', None, valor=2000.0, iss='retido', numero='4455', cnpj=PREST, medico='Marina Alves', _pdf=('scan', 4455, 2000.0, True))
add('pdf_scan_nao.pdf', None, valor=3200.0, iss='nao_retido', numero='4456', cnpj=PREST, medico='Marina Alves', _pdf=('scan', 4456, 3200.0, False))

def build(out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True); gab = {}
    for nome, cont, truth in FIX:
        pdf = truth.pop('_pdf', None)
        if pdf:
            kind, num, valor, ret = pdf; p = out/nome
            if kind == 'scan':
                import pdfplumber, io
                tmp = out/'_tmp.pdf'; pdf_a(tmp, num, valor, ret)
                with pdfplumber.open(tmp) as d: im = d.pages[0].to_image(resolution=170).original.convert('L')
                im.save(p, 'PDF', resolution=170); tmp.unlink()
            else: (pdf_a if kind == 'a' else pdf_b)(p, num, valor, ret)
        else: (out/nome).write_bytes(cont)
        gab[nome] = truth
    (out/'gabarito.json').write_text(json.dumps(gab, indent=1, ensure_ascii=False), encoding='utf-8')
    return gab
if __name__ == '__main__': print(len(build(sys.argv[1] if len(sys.argv) > 1 else 'tests/fixtures/sinteticos')), 'fixtures')
