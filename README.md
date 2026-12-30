# Motor local de reconhecimento de NFS-e + DASMed

Tudo roda na sua máquina, sem internet: o motor (Python) lê as notas e a interface (HTML) calcula o DAS.

## Gerar um .exe (opcional)
Duas formas, sem precisar de administrador:

**A) No GitHub (não usa o seu PC):** suba este repositório, abra a aba **Actions**, escolha
**"Build DASMed.exe"** e clique em **"Run workflow"**. Em alguns minutos o `DASMed.exe` fica disponível
para baixar na própria página da execução, em "Artifacts". Criar uma tag (`git tag v1 && git push --tags`)
também anexa o `.exe` a uma Release do repositório.

**B) No seu Windows:** rode `build_exe.bat` uma vez. Ele cria `dist\DASMed.exe`.

No build do GitHub o **Tesseract (OCR) e o idioma português são embutidos no `.exe`**: quem usar o arquivo não precisa instalar nada, nem ter administrador. No `build_exe.bat` local isso só acontece se existir uma pasta `tesseract_bundle` (cópia da instalação do Tesseract).

Dos dois jeitos, o resultado é um arquivo único que abre o navegador e sobe o motor local, sem precisar
instalar Python em quem for usá-lo depois.

## Usar (um comando)
- **Linux:** `./iniciar.sh`  (na primeira vez dá `chmod +x iniciar.sh`)
- **Windows:** duplo clique em `iniciar.bat`

Ele prepara o que faltar (só na 1ª vez, com internet), abre o navegador em **http://127.0.0.1:8765** e inicia o motor
(só aceita conexões desta máquina). XML e TXT funcionam só com o Python; o suporte a PDF/OCR é instalado automaticamente quando possível.
Depois: digite as alíquotas, envie o ZIP e processe.

**Leitura da imagem do PGDAS-D:** também roda no motor local (Tesseract). O programa procura o Tesseract na variável `TESSERACT_CMD`, numa pasta `tesseract` ao lado do programa (versão portátil, sem instalar), no PATH e nos locais usuais do Windows. Para melhor leitura instale o idioma português: `sudo apt install tesseract-ocr tesseract-ocr-por` (Windows: instalador UB-Mannheim, marcando *Portuguese*).

Linha de comando: `python3 -m fiscal_engine processar pasta_ou.zip --saida resultado.json`
Testes: `python3 -m unittest discover -s tests -v` (38 testes)

## Arquitetura (`fiscal_engine/`)
| módulo | função |
|---|---|
| `readers.py` | XML (estrutural, qualquer namespace), texto/PDF (rótulo→valor, tabelas, seções), OCR local |
| `textutil.py` / `ontology.py` | nomes e rótulos viram **tokens semânticos**; regras por conceito fiscal (sem lista de tags nem posições) |
| `engine.py` | candidatos → escolha com confiança por campo → resolução da retenção de ISS → validação cruzada → dúvidas |
| `learning.py` | base SQLite local: layouts, mapeamentos confirmados, semântica de campos-flag, associação de tokens |
| `pipeline.py` | lote, isolamento de falhas, paralelismo, cache por hash, proteção contra ZIP bomb |
| `server.py` | API local (`/api/processar`, `/api/corrigir`), somente 127.0.0.1 |

## Como o aprendizado funciona
O motor nunca presume: campo ausente, conflitante ou de baixa confiança vira **dúvida** (quadro "Campos a confirmar").
Ao confirmar, ele grava em `~/.fiscal_engine/conhecimento.db` (variável `FISCAL_ENGINE_DB`): a chave do campo naquele layout,
os tokens desconhecidos associados ao conceito e, para indicadores de retenção, **o significado de cada valor** (ex.: `2` = retido neste layout).
Documentos seguintes do mesmo layout (ou de layout ≥ 50% semelhante) são reconhecidos com origem `aprendido`.
Valor de indicador ainda não ensinado **sempre** pede confirmação (nunca cai no padrão genérico).

## Limites conhecidos
Ver o relatório de entrega: só um layout real foi validado (NFS-e nacional); os demais foram testados com documentos sintéticos.
