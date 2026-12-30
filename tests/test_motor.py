import glob, io, shutil, json, os, re, socket, sys, tempfile, threading, unittest, zipfile, http.client
from decimal import Decimal
from pathlib import Path
from unittest import mock
RAIZ = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(RAIZ)); sys.path.insert(0, str(RAIZ / 'tests'))
from fiscal_engine.engine import analisar, corrigir
from fiscal_engine.readers import localizar_tesseract, MSG_SEM_TESSERACT
from fiscal_engine.learning import BaseConhecimento
from fiscal_engine.pipeline import Processador, iterar_zip
from fiscal_engine.textutil import valid_cnpj, valid_cpf, parse_money
import avaliar, make_fixtures
SINT = RAIZ / 'tests/fixtures/sinteticos'; REAL = RAIZ / 'tests/fixtures/real'
GAB = json.load(open(SINT / 'gabarito.json'))
def ler(p): return Path(p).read_bytes()
def silenciosos(kb=None, filtro=lambda n: n.startswith('cripto')):
    """Campos com valor ERRADO mas status de reconhecido (erro silencioso)."""
    ruins = []
    for nome, t in GAB.items():
        if not filtro(nome): continue
        r = analisar(nome, ler(SINT / nome), kb); c = r['campos']; ok = lambda k: c.get(k, {}).get('status') in ('validado', 'identificado_nao_validado')
        if ok('valor_servicos') and abs(float(c['valor_servicos']['valor']) - t['valor']) > .005: ruins.append((nome, 'valor'))
        if ok('iss_retido') and r['iss']['status'] != t['iss']: ruins.append((nome, 'iss'))
        if ok('doc_prestador') and c['doc_prestador']['valor'] != t['cnpj']: ruins.append((nome, 'cnpj'))
    return ruins

class Reais(unittest.TestCase):
    def test_18_notas_reais(self):
        rs = [analisar(f.name, ler(f)) for f in sorted(REAL.glob('*.xml'))]
        self.assertEqual(len(rs), 18)
        total = sum(Decimal(r['campos']['valor_servicos']['valor']) for r in rs)
        ret = sum(Decimal(r['campos']['valor_servicos']['valor']) for r in rs if r['iss']['status'] == 'retido')
        self.assertEqual(total, Decimal('41416.82')); self.assertEqual(ret, Decimal('24666.82'))
        self.assertEqual(sum(r['iss']['status'] == 'retido' for r in rs), 6); self.assertEqual(sum(r['iss']['status'] == 'nao_retido' for r in rs), 12)
        self.assertEqual({r['medico'] for r in rs}, {'Marina Alves', 'Rafael Moura'})
        self.assertTrue(all(not r['duvidas'] for r in rs))
        for r in rs:
            for k in ('valor_servicos', 'iss_retido', 'aliquota_iss'): self.assertEqual(r['campos'][k]['status'], 'validado', (r['arquivo'], k))
    def test_documentos_das_notas_reais_validam(self):
        r = analisar('x', ler(REAL / 'nota_01.xml')); self.assertEqual(r['campos']['doc_prestador']['status'], 'validado'); self.assertEqual(r['campos']['doc_tomador']['status'], 'validado')
        self.assertEqual(r['campos']['serie']['valor'], '70000')
    def test_cnpj_com_digito_invalido_nao_valida(self):
        x = ler(REAL / 'nota_01.xml').decode(); prest = re.search(r'<emit>.*?<CNPJ>(\d{14})</CNPJ>', x, re.S)[1]
        ruim = prest[:-1] + str((int(prest[-1]) + 1) % 10); r = analisar('x', x.replace(prest, ruim).encode())
        self.assertNotEqual(r['campos']['doc_prestador']['status'], 'validado'); self.assertTrue(any('inválido' in d for d in r['divergencias']))
    def test_cnpj_alfanumerico(self):    # CNPJ alfanumérico (IN RFB 2229/2024): exemplo oficial 12ABC34501DE35
        self.assertTrue(valid_cnpj('12.ABC.345/01DE-35')); self.assertFalse(valid_cnpj('12ABC34501DE36'))
        x = b'<nf><nNFSe>7</nNFSe><vServ>100.00</vServ><prest><CNPJ>12ABC34501DE35</CNPJ></prest></nf>'; r = analisar('a.xml', x)
        self.assertEqual(r['campos']['doc_prestador']['valor'], '12ABC34501DE35'); self.assertEqual(r['campos']['doc_prestador']['status'], 'validado')
    def test_conflito_vtotnf_resolvido_por_validacao_cruzada(self):
        r = analisar('x', ler(REAL / 'nota_02.xml')); vs = r['campos']['valor_servicos']
        self.assertEqual(vs['valor'], '9163.64'); self.assertEqual(vs['status'], 'validado'); self.assertTrue(any('compatível' in e for e in vs['evidencia']))

class Layouts(unittest.TestCase):
    def test_layouts_variados_sem_aprendizado(self):
        n, tot = avaliar.rodar(filtro=lambda x: not x.startswith('cripto'), verbose=False)
        self.assertEqual(n, 13); self.assertEqual(tot, {'valor': 13, 'iss': 13, 'numero': 13, 'cnpj': 13, 'medico': 13})
    def test_formatos_xml_txt_pdf_ocr(self):
        for nome, fmt in [('abrasf_ret.xml', 'xml'), ('texto.txt', 'txt'), ('pdf_a_ret.pdf', 'pdf-texto'), ('pdf_b_ret.pdf', 'pdf-texto'), ('pdf_scan_ret.pdf', 'pdf-ocr')]:
            self.assertEqual(analisar(nome, ler(SINT / nome))['formato'], fmt)
    def test_semantica_oposta_do_mesmo_digito(self):   # IssRetido=1 -> retido; tpRetISSQN=1 -> NÃO retido
        a = make_fixtures.abrasf(1, 100.0, True, 'Ana Souza'); self.assertEqual(analisar('a.xml', a)['iss']['status'], 'retido')
        n = b'<infNFSe><nNFSe>9</nNFSe><vServ>100.00</vServ><tpRetISSQN>1</tpRetISSQN></infNFSe>'; self.assertEqual(analisar('n.xml', n)['iss']['status'], 'nao_retido')
        n = n.replace(b'>1<', b'>2<'); self.assertEqual(analisar('n.xml', n)['iss']['status'], 'retido')

class ValidacaoFiscal(unittest.TestCase):
    def test_digitos_verificadores(self):
        self.assertTrue(valid_cnpj(make_fixtures.PREST)); self.assertFalse(valid_cnpj('11222333000182')); self.assertTrue(valid_cpf('52998224725')); self.assertFalse(valid_cpf('52998224726'))
        r = analisar('a.xml', make_fixtures.abrasf(1, 100.0, False, 'Ana Souza')); self.assertEqual(r['campos']['doc_prestador']['status'], 'validado')
    def test_divergencia_liquido(self):
        x = make_fixtures.abrasf(1, 1000.0, False, 'Ana Souza').replace(b'<ns3:ValorLiquidoNfse>1000.00', b'<ns3:ValorLiquidoNfse>900.00')
        r = analisar('d.xml', x); self.assertTrue(any('líquido' in d for d in r['divergencias'])); self.assertEqual(r['campos']['valor_servicos']['status'], 'requer_confirmacao')
    def test_divergencia_iss_base_aliquota(self):
        x = make_fixtures.abrasf(1, 1000.0, False, 'Ana Souza').replace(b'<ns3:ValorIss>30.00', b'<ns3:ValorIss>45.00'); self.assertTrue(any('base × alíquota' in d for d in analisar('d.xml', x)['divergencias']))
    def test_flag_nao_com_valor_retido_vira_conflito(self):
        x = make_fixtures.abrasf(1, 1000.0, False, 'Ana Souza').replace(b'<ns3:ValorIssRetido>0.00', b'<ns3:ValorIssRetido>30.00')
        r = analisar('c.xml', x); self.assertEqual(r['iss']['status'], 'conflito'); self.assertEqual(r['campos']['iss_retido']['status'], 'requer_confirmacao'); self.assertIsNone(r['campos']['iss_retido']['valor'])
    def test_retido_com_valor_zero_gera_divergencia(self):
        x = make_fixtures.abrasf(1, 1000.0, True, 'Ana Souza').replace(b'<ns3:ValorIssRetido>30.00', b'<ns3:ValorIssRetido>0.00'); self.assertTrue(any('valor retido informado é zero' in d for d in analisar('z.xml', x)['divergencias']))
    def test_nada_e_presumido_quando_ausente(self):
        x = b'<nf><nNFSe>5</nNFSe><vServ>500.00</vServ><xDescServ>Consulta</xDescServ></nf>'; r = analisar('s.xml', x)
        self.assertEqual(r['iss']['status'], 'sem_indicador'); self.assertEqual(r['campos']['iss_retido']['status'], 'ausente'); self.assertIsNone(r['campos']['iss_retido']['valor'])
        self.assertNotIn('valor_iss_retido', r['campos']); self.assertTrue(any(d['conceito'] == 'iss_retido' for d in r['duvidas']))
    def test_texto_livre_negacao_e_mencao(self):
        base = lambda t: b'<nf><nNFSe>5</nNFSe><vServ>500.00</vServ><xDescServ>' + t.encode() + b'</xDescServ></nf>'
        self.assertEqual(analisar('a', base('Servico medico. Sem retencao de ISS'))['iss']['status'], 'nao_retido')
        self.assertEqual(analisar('a', base('ISS retido na fonte pelo tomador'))['iss']['status'], 'retido')
        self.assertEqual(analisar('a', base('Observar ISS retido conforme contrato'))['iss']['status'], 'indefinido')
    def test_proveniencia_e_confianca_por_campo(self):
        r = analisar('o.xml', ler(SINT / 'municipal_x_ret.xml')); c = r['campos']['valor_servicos']
        self.assertTrue(c['origem']['caminho'].endswith('total_dos_servicos')); self.assertTrue(c['evidencia']); self.assertIn(c['status'], ('validado', 'identificado_nao_validado')); self.assertGreater(c['confianca'], .7)
    def test_xml_truncado_nao_e_aceito_em_silencio(self):
        r = analisar('t.xml', b'<nota><vServ>12'); self.assertTrue(r['divergencias']); self.assertTrue(all(c['status'] == 'requer_confirmacao' for c in r['campos'].values()))
    def test_parse_money(self):
        for s, v in [('R$ 1.234,56', '1234.56'), ('9163.64', '9163.64'), ('1.000', '1000'), ('0,03', '0.03'), ('1,234.56', '1234.56'), ('12', '12')]: self.assertEqual(parse_money(s), Decimal(v), s)

class Aprendizado(unittest.TestCase):
    def setUp(self): self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.db = os.path.join(self.dir.name, 'kb.db')
    def tearDown(self): self.dir.cleanup()
    def test_aprende_com_correcoes_e_melhora_documentos_posteriores(self):
        antes_n, antes = avaliar.rodar(filtro=lambda n: n.startswith('cripto'), verbose=False)
        self.assertEqual(antes_n, 11); self.assertEqual((antes['valor'], antes['iss'], antes['cnpj']), (0, 0, 0))
        self.assertEqual(silenciosos(), [], 'antes de aprender, o motor deve pedir confirmação — nunca errar em silêncio')
        kb = BaseConhecimento(self.db); d0, d1 = ler(SINT / 'cripto_00.xml'), ler(SINT / 'cripto_01.xml')
        corrigir('cripto_00.xml', d0, 'valor_servicos', 'vl_srv', kb); corrigir('cripto_00.xml', d0, 'doc_prestador', 'cnpj_pr', kb)
        corrigir('cripto_00.xml', d0, 'iss_retido', 'sit_ret', kb, sentido='sim')       # neste layout, 2 = retido
        corrigir('cripto_01.xml', d1, 'iss_retido', 'sit_ret', kb, sentido='nao')        # e 1 = não retido
        kb.db.close(); kb = BaseConhecimento(self.db)                                    # persistência: reabre do disco
        resto = lambda n: n.startswith('cripto') and n not in ('cripto_00.xml', 'cripto_01.xml')
        n, depois = avaliar.rodar(kb, resto, verbose=False)
        self.assertEqual(n, 9); self.assertEqual((depois['iss'], depois['cnpj']), (9, 9)); self.assertEqual(depois['valor'], 8)   # a variante só é sugerida, não aceita sozinha
        self.assertEqual(silenciosos(kb), [])
        r = analisar('cripto_05.xml', ler(SINT / 'cripto_05.xml'), kb); self.assertTrue(r['layout']['conhecido']); self.assertIn('aprendido', r['campos']['valor_servicos']['origem']['metodo'])
        print(f'\n   aprendizado (9 docs não vistos): valor {antes["valor"]}/11->{depois["valor"]}/9 | iss {antes["iss"]}/11->{depois["iss"]}/9 | cnpj {antes["cnpj"]}/11->{depois["cnpj"]}/9', end=' ')
    def test_generalizacao_parcial_sugere_mas_nao_aceita_sozinha(self):
        kb = BaseConhecimento(self.db); d0 = ler(SINT / 'cripto_00.xml'); corrigir('cripto_00.xml', d0, 'valor_servicos', 'vl_srv', kb)
        r = analisar('cripto_variante.xml', ler(SINT / 'cripto_variante.xml'), kb)
        self.assertEqual(r['campos']['valor_servicos']['status'], 'requer_confirmacao')
        duv = next(d for d in r['duvidas'] if d['conceito'] == 'valor_servicos'); self.assertEqual(duv['candidatos'][0]['chave'], 'vl_srv_total'); self.assertTrue(duv['candidatos'][0]['sugerido'])
    def test_aprender_nao_regride_outros_layouts(self):
        kb = BaseConhecimento(self.db); d0 = ler(SINT / 'cripto_00.xml')
        for c, k in [('valor_servicos', 'vl_srv'), ('doc_prestador', 'cnpj_pr')]: corrigir('cripto_00.xml', d0, c, k, kb)
        n, tot = avaliar.rodar(kb, lambda x: not x.startswith('cripto'), verbose=False); self.assertEqual(tot, {'valor': 13, 'iss': 13, 'numero': 13, 'cnpj': 13, 'medico': 13})
    def test_valor_de_flag_ainda_nao_ensinado_nunca_cai_no_padrao_generico(self):
        kb = BaseConhecimento(self.db); d0 = ler(SINT / 'cripto_00.xml')       # sit_ret=2 -> ensinado como RETIDO
        corrigir('cripto_00.xml', d0, 'iss_retido', 'sit_ret', kb, sentido='sim')
        r = analisar('cripto_01.xml', ler(SINT / 'cripto_01.xml'), kb)          # sit_ret=1 (não ensinado): o padrão genérico diria "sim" — errado neste layout
        self.assertEqual(r['campos']['iss_retido']['status'], 'ausente' if r['iss']['status'] == 'sem_indicador' else r['campos']['iss_retido']['status'])
        self.assertIsNot(r['campos']['iss_retido']['valor'], True); self.assertNotEqual(r['iss']['status'], 'retido')
        self.assertTrue(any(d['conceito'] == 'iss_retido' for d in r['duvidas']))
        self.assertEqual(analisar('cripto_00.xml', d0, kb)['iss']['status'], 'retido')   # o que foi ensinado continua valendo
    def test_flag_sem_semantica_aprendida_pede_confirmacao(self):
        r = analisar('cripto_00.xml', ler(SINT / 'cripto_00.xml')); self.assertEqual(r['campos']['iss_retido']['status'], 'requer_confirmacao')

class LoteEFalhas(unittest.TestCase):
    def test_falha_isolada_nao_interrompe_o_lote(self):
        itens = [(f.name, ler(f), None) for f in sorted(REAL.glob('*.xml'))]
        itens[3:3] = [('lixo.pdf', b'%PDF-nada', None), ('vazio.txt', b'', None), ('bin.xml', bytes(range(1, 256)) + bytes(range(1, 46)), None), ('grande.zip', None, 'arquivo grande demais')]
        res = Processador(':memory:', workers=1).processar(itens)
        self.assertEqual(len(res), 22); self.assertEqual(sum(1 for r in res if r.get('erro')), 3)      # pdf corrompido, arquivo vazio, entrada de ZIP inválida
        bin_ = next(r for r in res if r['arquivo'] == 'bin.xml'); self.assertFalse(any(c['status'] in ('validado', 'identificado_nao_validado') for c in bin_['campos'].values())); self.assertTrue(bin_['duvidas'])
        self.assertEqual(sum(1 for r in res if r['arquivo'].startswith('nota_') and not r.get('erro')), 18)
    def test_paralelo_igual_ao_sequencial(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            db = os.path.join(d, 'kb.db'); itens = [(f.name, ler(f), None) for f in sorted(REAL.glob('*.xml'))] * 2
            itens = [(f'{i}_{n}', b, e) for i, (n, b, e) in enumerate(itens)]
            chave = lambda rs: [(r['arquivo'], r['campos']['valor_servicos']['valor'], r['iss']['status'], r['medico']) for r in rs]
            seq = Processador(db, workers=1).processar(itens); par = Processador(db, workers=2).processar(itens)
            self.assertEqual(chave(seq), chave(par)); self.assertEqual(len(par), 36)
    def test_xml_ilegivel_da_mensagem_clara(self):
        r = Processador(':memory:', workers=1).processar([('x.xml', b'<' + bytes(range(128, 255)), None), ('ok.xml', ler(REAL / 'nota_01.xml'), None)])
        self.assertIn('XML', r[0]['erro']); self.assertNotIn('NoneType', r[0]['erro']); self.assertIsNone(r[1].get('erro'))
    def test_cache_por_hash(self):
        p = Processador(':memory:', workers=1); it = [('a.xml', ler(REAL / 'nota_01.xml'), None)]; p.processar(it); r = p.processar(it)[0]; self.assertTrue(r.get('cache'))
    def test_zip_bomb_e_entradas_invalidas(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z: z.writestr('__MACOSX/x.xml', b'x'); z.writestr('a/n.xml', ler(REAL / 'nota_01.xml'))
        self.assertEqual([n for n, _, _ in iterar_zip(b.getvalue())], ['a/n.xml'])

class LinhaDeComando(unittest.TestCase):
    """O ponto de entrada (python -m fiscal_engine) é o que o usuário executa: precisa ter teste próprio."""
    def run_cli(self, *args):
        import subprocess
        env = dict(os.environ, FISCAL_ENGINE_DB=os.path.join(tempfile.mkdtemp(), 'kb.db'), PYTHONIOENCODING='utf-8')
        return subprocess.run([sys.executable, '-m', 'fiscal_engine', *args], cwd=RAIZ, capture_output=True, text=True, encoding='utf-8', errors='replace', env=env, timeout=120)
    def test_ajuda(self): self.assertEqual(self.run_cli('--help').returncode, 0)
    def test_processar_pasta(self):
        saida = os.path.join(tempfile.mkdtemp(), 'r.json'); r = self.run_cli('processar', str(REAL), '--saida', saida); self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(Path(saida).read_text(encoding='utf-8')); self.assertEqual(len(res), 18); self.assertIn('0 com erro', r.stderr)
    def test_servidor_sobe_pelo_comando(self):
        import subprocess, time, urllib.request
        env = dict(os.environ, FISCAL_ENGINE_DB=os.path.join(tempfile.mkdtemp(), 'kb.db'))
        p = subprocess.Popen([sys.executable, '-m', 'fiscal_engine', 'servir', '--porta', '8777'], cwd=RAIZ, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            for _ in range(40):
                try: self.assertTrue(json.loads(urllib.request.urlopen('http://127.0.0.1:8777/api/status', timeout=2).read())['local']); return
                except OSError: time.sleep(.25)
            self.fail('servidor não respondeu: ' + (p.stderr.read().decode() if p.poll() is not None else 'sem saída'))
        finally: p.terminate(); p.wait(5)

@unittest.skipUnless(localizar_tesseract(), 'Tesseract não instalado')
class OcrDeImagem(unittest.TestCase):
    """/api/ocr: mesma interface do tesseract.js, usada pela leitura do extrato PGDAS-D na interface."""
    def test_palavras_com_caixas_e_numeros_exatos(self):
        from PIL import Image, ImageDraw, ImageFont
        from fiscal_engine.readers import ocr_palavras
        im = Image.new('RGB', (1500, 200), 'white'); d = ImageDraw.Draw(im); f = ImageFont.load_default(size=34)
        d.text((20, 20), 'Aliquota:   0,298008846   0,260757740   1,046756070', fill='black', font=f); d.text((20, 100), 'Valor:   49,92   43,68   175,33', fill='black', font=f)
        b = io.BytesIO(); im.save(b, 'PNG'); r = ocr_palavras(b.getvalue(), 11)
        textos = [w['text'] for w in r['words']]
        for esperado in ('0,298008846', '0,260757740', '1,046756070', '49,92', '43,68', '175,33'): self.assertIn(esperado, textos)
        w = next(w for w in r['words'] if w['text'] == '49,92'); self.assertTrue(0 < w['bbox']['x0'] < w['bbox']['x1'] and 0 < w['bbox']['y0'] < w['bbox']['y1']); self.assertGreater(w['confidence'], 50)
    def test_endpoint_ocr_e_limites_do_zip(self):
        from fiscal_engine.server import criar_servidor
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); srv = criar_servidor(str(RAIZ / 'ui/DASMed.html'), os.path.join(d.name, 'kb.db'), 0, workers=1); porta = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            from PIL import Image, ImageDraw, ImageFont
            im = Image.new('RGB', (600, 90), 'white'); ImageDraw.Draw(im).text((10, 20), '3,233395975', fill='black', font=ImageFont.load_default(size=36)); b = io.BytesIO(); im.save(b, 'PNG')
            c = http.client.HTTPConnection('127.0.0.1', porta, timeout=60); c.request('POST', '/api/ocr?psm=11', b.getvalue()); r = json.loads(c.getresponse().read())
            self.assertIn('3,233395975', [w['text'] for w in r['words']])
            z = io.BytesIO()                                       # ZIP corrompido -> mensagem amigável, sem derrubar o servidor
            c.request('POST', '/api/processar', b'PK\x03\x04lixo', {'X-Nome': 'x.zip'}); r = c.getresponse(); self.assertEqual(r.status, 400); self.assertIn('ZIP', json.loads(r.read())['erro'])
            with zipfile.ZipFile(z, 'w') as zz:
                for i in range(1001): zz.writestr(f'n{i}.xml', '<a/>')
            c.request('POST', '/api/processar', z.getvalue(), {'X-Nome': 'x.zip'}); self.assertIn('mais de 1.000', json.loads(c.getresponse().read())['erro'])
            z2 = io.BytesIO()
            with zipfile.ZipFile(z2, 'w') as zz: zz.writestr('a.xml', ler(REAL / 'nota_01.xml')); zz.writestr('leiame.docx', b'x'); zz.writestr('foto.png', b'x')
            c.request('POST', '/api/processar', z2.getvalue(), {'X-Nome': 'x.zip'}); r = json.loads(c.getresponse().read()); self.assertEqual((len(r['notas']), r['ignorados']), (1, 2))
        finally: srv.shutdown(); d.cleanup()

class LocalizarTesseract(unittest.TestCase):
    """Sem administrador não há instalação global: o motor precisa achar o Tesseract embutido no .exe ou ao lado do programa."""
    def _fake(self, pasta):
        exe = 'tesseract.exe' if os.name == 'nt' else 'tesseract'; (Path(pasta) / 'tessdata').mkdir(parents=True); p = Path(pasta) / exe; p.write_bytes(b'x'); return p
    def test_variavel_de_ambiente(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            p = self._fake(d)
            with mock.patch.dict(os.environ, {'TESSERACT_CMD': str(p)}): self.assertEqual(localizar_tesseract(), str(p))
    def test_pasta_embutida_no_exe_tem_prioridade_e_define_tessdata(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            p = self._fake(Path(d) / 'tesseract')
            with mock.patch.object(sys, '_MEIPASS', d, create=True), mock.patch.dict(os.environ, {'TESSERACT_CMD': '', 'TESSDATA_PREFIX': 'outro'}):
                self.assertEqual(localizar_tesseract(), str(p)); self.assertEqual(os.environ['TESSDATA_PREFIX'], str(Path(d) / 'tesseract' / 'tessdata'))
    def test_sem_tesseract_mensagem_clara(self):
        from fiscal_engine import readers
        with mock.patch.object(readers, 'localizar_tesseract', return_value=None):
            with self.assertRaises(RuntimeError) as c: readers.ocr_palavras(b'x')
        self.assertIn('DASMed.exe', str(c.exception)); self.assertEqual(str(c.exception), MSG_SEM_TESSERACT)

class OfflineESeguranca(unittest.TestCase):
    def test_pipeline_completo_sem_nenhuma_conexao_de_rede(self):
        tentativas = []
        def bloqueia(*a, **k): tentativas.append(a); raise OSError('rede bloqueada pelo teste')
        with mock.patch.object(socket.socket, 'connect', bloqueia), mock.patch('socket.create_connection', bloqueia), mock.patch('socket.getaddrinfo', bloqueia):
            itens = [(f.name, ler(f), None) for f in sorted(SINT.iterdir()) if f.suffix in ('.xml', '.txt', '.pdf') and (localizar_tesseract() or not f.name.endswith('_scan_ret.pdf') and not f.name.endswith('_scan_nao.pdf'))] + [(f.name, ler(f), None) for f in sorted(REAL.glob('*.xml'))]
            res = Processador(':memory:', workers=1).processar(itens)
        self.assertEqual(tentativas, []); self.assertEqual([r['arquivo'] for r in res if r.get('erro')], [])
        self.assertEqual(len(res), 24 + 18 - (0 if localizar_tesseract() else 2))   # PDFs digitalizados exigem o Tesseract
    def test_codigo_nao_importa_modulos_de_rede(self):
        proibidos = re.compile(r'^\s*(?:import|from)\s+(requests|urllib\.request|urllib3|http\.client|httpx|aiohttp|ftplib|smtplib|telnetlib|xmlrpc)\b', re.M)
        for f in (RAIZ / 'fiscal_engine').glob('*.py'): self.assertIsNone(proibidos.search(f.read_text(encoding='utf-8')), f.name)
        self.assertNotIn('0.0.0.0', (RAIZ / 'fiscal_engine/server.py').read_text(encoding='utf-8'))

class Servidor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fiscal_engine.server import criar_servidor
        cls.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); cls.srv = criar_servidor(str(RAIZ / 'ui/DASMed.html'), os.path.join(cls.dir.name, 'kb.db'), 0, workers=1)
        cls.porta = cls.srv.server_address[1]; threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown(); cls.dir.cleanup()
    def req(self, metodo, caminho, corpo=None, headers=None):
        c = http.client.HTTPConnection('127.0.0.1', self.porta, timeout=60); c.request(metodo, caminho, corpo, headers or {}); r = c.getresponse(); return r.status, r.read()
    def test_escuta_somente_em_loopback(self): self.assertEqual(self.srv.server_address[0], '127.0.0.1')
    def test_api_processar_e_corrigir(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z:
            for n in ('cripto_00.xml', 'cripto_01.xml', 'cripto_05.xml'): z.writestr(n, ler(SINT / n))
        cod, corpo = self.req('POST', '/api/processar', b.getvalue(), {'X-Nome': 'x.zip'}); self.assertEqual(cod, 200); notas = json.loads(corpo)['notas']
        self.assertEqual(len(notas), 3); self.assertTrue(all(any(d['conceito'] == 'valor_servicos' for d in n['duvidas']) for n in notas))
        cod, corpo = self.req('POST', '/api/corrigir', json.dumps({'sha256': notas[0]['sha256'], 'conceito': 'valor_servicos', 'chave': 'vl_srv'}), {'Content-Type': 'application/json'})
        self.assertEqual(cod, 200); self.assertEqual(json.loads(corpo)['nota']['campos']['valor_servicos']['valor'], '1000.00')
        cod, corpo = self.req('POST', '/api/processar', b.getvalue()); n2 = json.loads(corpo)['notas']; self.assertTrue(all(n['campos']['valor_servicos']['status'] != 'requer_confirmacao' for n in n2))
    def test_rejeita_host_externo_dns_rebinding(self):
        c = http.client.HTTPConnection('127.0.0.1', self.porta); c.putrequest('GET', '/api/status', skip_host=True); c.putheader('Host', 'site-malicioso.com'); c.endheaders(); self.assertEqual(c.getresponse().status, 403)
    def test_interface_servida_sem_dependencias_externas(self):
        cod, corpo = self.req('GET', '/'); self.assertEqual(cod, 200); html = corpo.decode()
        self.assertEqual(re.findall(r'(?:src|href)=["\']https?://[^"\']+', html), []); self.assertNotIn('JSZip', html); self.assertIn('/api/processar', html)
if __name__ == '__main__': unittest.main(verbosity=2)
