"""Leitores: XML (estrutural), texto/PDF (rótulo→valor com contexto de seção) e OCR. Tudo local."""
from __future__ import annotations
import os, re, io, sys, shutil, hashlib
from dataclasses import dataclass, field
import xml.etree.ElementTree as ET
from .textutil import label_tokens, norm, ident_tokens
from .ontology import pontuar, corrigir_ocr

@dataclass
class Entrada:
    caminho: list          # nomes locais dos elementos (XML) ou [seção] (texto)
    chave: str             # nome da tag ou rótulo
    valor: str
    origem: str            # 'xml' | 'texto' | 'ocr'
    tokens: list = field(default_factory=list)
    contexto: list = field(default_factory=list)   # tokens do caminho/seção (papel prestador/tomador etc.)
    @property
    def chave_aprendizado(self): return norm(self.chave)

def decodificar(b: bytes) -> str:
    for enc in ('utf-8-sig', 'utf-16') if b[:2] in (b'\xff\xfe', b'\xfe\xff') else ('utf-8-sig',):
        try: return b.decode(enc)
        except UnicodeDecodeError: pass
    m = re.search(rb'encoding=["\']([\w-]+)', b[:200])
    try: return b.decode(m.group(1).decode() if m else 'iso-8859-1')
    except (LookupError, UnicodeDecodeError): return b.decode('iso-8859-1', 'replace')

def _local(tag): return tag.split('}')[-1].split(':')[-1]

def ler_xml(b: bytes):
    """Devolve (entradas, recuperado). recuperado=True quando o XML estava malformado/truncado."""
    recuperado = False
    try: raiz = ET.fromstring(b)
    except ET.ParseError:
        recuperado = True
        try:
            from lxml import etree     # opcional: tolera XML malformado
            raiz = ET.fromstring(etree.tostring(etree.fromstring(b, etree.XMLParser(recover=True))))
        except Exception: raise ValueError('XML inválido ou corrompido: não foi possível interpretar o arquivo')
    out = []
    def visita(el, caminho):
        nome = _local(el.tag); cam = caminho + [nome]
        filhos = list(el)
        # layouts "chave/valor como dado": <campo nome="VL_SERV" valor="1.000,00"/>
        at = {k.lower(): v for k, v in el.attrib.items()}
        rotulo = next((at[k] for k in ('nome', 'name', 'campo', 'label', 'rotulo') if k in at), None)
        val_at = next((at[k] for k in ('valor', 'value', 'conteudo') if k in at), None)
        if rotulo and (val_at is not None or (el.text or '').strip()):
            out.append(Entrada(cam, rotulo, (val_at if val_at is not None else el.text).strip(), 'xml'))
        if not filhos:
            t = (el.text or '').strip()
            if t: out.append(Entrada(cam, nome, t, 'xml'))
        for f in filhos: visita(f, cam)
    visita(raiz, [])
    for e in out:
        e.tokens = ident_tokens(e.chave) if not re.search(r'\s', e.chave) else label_tokens(e.chave)
        e.contexto = [t for p in e.caminho[:-1] for t in ident_tokens(p)]
    return out, recuperado

# ---------------- texto / PDF / OCR ----------------
_CAB = re.compile(r'^[A-ZÀ-Ý0-9 \-/&]{4,60}$')
def _eh_valor(s): return bool(re.fullmatch(r'(?i)\s*(r\$\s*)?-?[\d.,]+\s*%?\s*|(sim|n[aã]o|s|n|true|false)|[\d./-]{6,}', s.strip())) or bool(re.search(r'\d{2}[/.-]\d{2}[/.-]\d{4}', s))

def ler_texto(texto: str, origem='texto') -> list[Entrada]:
    out, secao = [], []
    linhas = [l.rstrip() for l in texto.replace('\r', '').split('\n')]
    desc_bloco = None
    def toks(r): t = label_tokens(r); return corrigir_ocr(t) if origem == 'ocr' else t
    i = 0
    while i < len(linhas):
        l = linhas[i].strip(); i += 1
        if not l: continue
        # 1) "Rótulo: valor" (vários pares na mesma linha separados por 2+ espaços)
        pares = re.findall(r'([A-Za-zÀ-ÿ][\wÀ-ÿ/.() %-]{1,48}?)\s*:\s*(.+?)(?=\s{2,}[A-Za-zÀ-ÿ][\wÀ-ÿ/.() %-]{1,48}?:|$)', l)
        if pares:
            for r, v in pares:
                e = Entrada(secao[:1] or ['texto'], r.strip(), v.strip(), origem); e.tokens = toks(r); e.contexto = list(secao); out.append(e)
            desc_bloco = None; continue
        # 2) cabeçalho de seção (caixa alta, sem valor): define contexto e abre bloco de texto livre
        tk = toks(l)
        if (_CAB.match(l) or ({'descricao', 'discriminacao', 'detalhamento'} & set(tk) and len(l.split()) <= 5)) and not re.search(r'\d{3}', l) and len(l.split()) <= 8:
            secao = tk; desc_bloco = (l, []) if {'descricao', 'discriminacao', 'detalhamento'} & set(tk) else None
            if desc_bloco: out.append(Entrada(['texto'], l, '', origem)); out[-1].tokens = tk; out[-1].contexto = []
            continue
        if desc_bloco is not None:
            if re.search(r'\s{2,}', l) or pontuar(tk): desc_bloco = None      # acabou o texto livre: começou a tabela de valores
            else: out[-1].valor = (out[-1].valor + ' ' + l).strip(); continue
        # 3) tabela: linha de rótulos seguida de linha de valores (colunas separadas por 2+ espaços)
        cols = re.split(r'\s{2,}', l)
        if len(cols) >= 2 and i < len(linhas) and any(pontuar(toks(c)) for c in cols):
            prox = re.split(r'\s{2,}', linhas[i].strip())
            if len(prox) == len(cols) and sum(_eh_valor(v) for v in prox) >= len(cols) - 1:
                for r, v in zip(cols, prox):
                    e = Entrada(secao[:1] or ['texto'], r, v, origem); e.tokens = toks(r); e.contexto = list(secao); out.append(e)
                i += 1; continue
        # 4) rótulo numa linha, valor na seguinte
        if pontuar(tk) and i < len(linhas) and linhas[i].strip() and _eh_valor(linhas[i]):
            e = Entrada(secao[:1] or ['texto'], l, linhas[i].strip(), origem); e.tokens = tk; e.contexto = list(secao); out.append(e); i += 1; continue
        # 5) linhas soltas contam como texto livre (descrição/obs.)
        e = Entrada(['texto'], 'texto_livre', l, origem); e.tokens = ['texto', 'livre']; e.contexto = list(secao); out.append(e)
    return out

def ler_pdf(b: bytes):
    """Devolve (entradas, texto, método). Usa texto embutido; se a página não tem texto, tenta OCR local."""
    try: import pdfplumber
    except ImportError: raise RuntimeError('leitura de PDF indisponível: falta a biblioteca pdfplumber (rode o iniciar.sh/iniciar.bat com internet uma vez)')
    paginas, ocr = [], False
    with pdfplumber.open(io.BytesIO(b)) as pdf:
        for p in pdf.pages:
            t = _linhas(p)
            if len(re.sub(r'\W', '', t)) < 40:
                t = _ocr(p); ocr = True
            paginas.append(t)
    texto = '\n'.join(paginas)
    return ler_texto(texto, 'ocr' if ocr else 'texto'), texto, 'pdf-ocr' if ocr else 'pdf-texto'

def _linhas(p) -> str:
    """Reconstrói linhas pela geometria: lacunas largas viram 2+ espaços (separador de colunas de tabela)."""
    ws = p.extract_words(x_tolerance=1.5, y_tolerance=3)
    linhas = {}
    for w in ws: linhas.setdefault(round(w['top'] / 4), []).append(w)
    out = []
    for k in sorted(linhas):
        l = sorted(linhas[k], key=lambda w: w['x0']); txt = l[0]['text']
        for a, b in zip(l, l[1:]): txt += ('   ' if b['x0'] - a['x1'] > 7 else ' ') + b['text']
        out.append(txt)
    return '\n'.join(out)

def _ocr(pagina) -> str:
    pytesseract = _pytesseract()
    try:
        im = pagina.to_image(resolution=200).original.convert('L')
        langs = pytesseract.get_languages(config=''); lang = 'por+eng' if 'por' in langs else 'eng'
        return pytesseract.image_to_string(im, lang=lang, config='--psm 6')
    except Exception as e:
        raise RuntimeError(f'falha no OCR do PDF digitalizado: {e}')

MSG_SEM_TESSERACT = ('O OCR (Tesseract) não foi encontrado neste computador. Use o DASMed.exe gerado pelo GitHub (já traz o OCR embutido), '
                     'coloque uma pasta "tesseract" ao lado do programa ou instale o Tesseract. Enquanto isso, digite as alíquotas manualmente.')

def localizar_tesseract():
    """Caminho do tesseract(.exe) ou None. Ordem: variável TESSERACT_CMD, pasta embutida no .exe, pasta 'tesseract' ao lado
    do programa, PATH e locais comuns de instalação no Windows (inclusive por usuário, sem administrador)."""
    exe = 'tesseract.exe' if os.name == 'nt' else 'tesseract'
    cands = [os.environ.get('TESSERACT_CMD')]
    bases = [getattr(sys, '_MEIPASS', None), os.path.dirname(os.path.abspath(sys.argv[0] or '.')), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
    cands += [os.path.join(b, 'tesseract', exe) for b in bases if b]
    cands.append(shutil.which('tesseract'))
    if os.name == 'nt':
        local = os.environ.get('LOCALAPPDATA', '')
        raizes = [os.environ.get('ProgramFiles'), os.environ.get('ProgramFiles(x86)'), local, os.path.join(local, 'Programs') if local else None, os.path.expanduser('~')]
        cands += [os.path.join(r_, 'Tesseract-OCR', exe) for r_ in raizes if r_]
    for c in cands:
        if c and os.path.isfile(c):
            dados = os.path.join(os.path.dirname(c), 'tessdata')
            if os.path.isdir(dados) and (c.startswith(getattr(sys, '_MEIPASS', '\0')) or not os.environ.get('TESSDATA_PREFIX')): os.environ['TESSDATA_PREFIX'] = dados
            return c
    return None

def _pytesseract():
    """pytesseract já apontado para o Tesseract encontrado; RuntimeError com mensagem clara se não houver."""
    cmd = localizar_tesseract()
    if not cmd: raise RuntimeError(MSG_SEM_TESSERACT)
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = cmd
    return pytesseract

def tipo_arquivo(nome: str, b: bytes) -> str:
    if b[:4] == b'%PDF': return 'pdf'
    if b.lstrip()[:1] == b'<': return 'xml'
    return 'txt'

def sha(b: bytes) -> str: return hashlib.sha256(b).hexdigest()


def ocr_palavras(img_bytes: bytes, psm: int = 11) -> dict:
    """OCR local de uma imagem (ex.: recorte do extrato PGDAS-D). Mesmo formato de palavras do tesseract.js: text, confidence, bbox{x0,y0,x1,y1}."""
    pytesseract = _pytesseract()
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(img_bytes)); im.load()
        langs = pytesseract.get_languages(config=''); lang = 'por' if 'por' in langs else 'eng'
        d = pytesseract.image_to_data(im.convert('RGB'), lang=lang, config=f'--psm {int(psm)}', output_type=pytesseract.Output.DICT)
    except ImportError as e: raise RuntimeError(f'OCR indisponível: biblioteca ausente ({e.name})')
    palavras = []
    for i, t in enumerate(d['text']):
        if t.strip() and float(d['conf'][i]) >= 0:
            x0, y0 = d['left'][i], d['top'][i]
            palavras.append({'text': t.strip(), 'confidence': float(d['conf'][i]), 'bbox': {'x0': x0, 'y0': y0, 'x1': x0 + d['width'][i], 'y1': y0 + d['height'][i]}})
    return {'words': palavras, 'text': ' '.join(p['text'] for p in palavras), 'lang': lang}
