# Lancamento de Despesas em Lote

Sistema local para leitura em lote de PDFs de NFS, com interface web (HTML/CSS/JS), backend Flask e exportacao para Excel.

## Garantia de privacidade
- Nenhum PDF e enviado para internet.
- Leitura e processamento 100% local.
- OCR local opcional com Tesseract apenas como fallback.

## Stack
- Backend: Python + Flask
- Leitura de PDF: pdfplumber + PyMuPDF (fallback interno)
- OCR local: pytesseract + Tesseract instalado na maquina
- Exportacao: pandas + openpyxl
- Frontend: HTML + CSS + JavaScript

## Estrutura
```text
projeto_nfs/
├── app.py
├── requirements.txt
├── README.md
├── exports/
├── prontos pra lancar/
├── logs/
├── uploads/
├── extractors/
│   ├── pdf_reader.py
│   ├── text_cleaner.py
│   ├── field_parser.py
│   └── ocr_reader.py
├── layouts/
│   ├── base.py
│   ├── generico.py
│   ├── layout_prefeitura_x.py
│   ├── layout_prefeitura_y.py
│   └── detector.py
├── services/
│   ├── processor.py
│   ├── excel_exporter.py
│   └── normalizer.py
├── templates/
│   └── index.html
└── static/
    ├── style.css
    └── script.js
```

## Instalacao
1. Criar e ativar ambiente virtual:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

2. Instalar dependencias:
```powershell
pip install -r requirements.txt
```

3. Instalar o Tesseract local (opcional, recomendado para PDFs imagem):
- Windows: instalar Tesseract OCR e adicionar ao PATH.
- Pacote de idioma portugues (`por`) recomendado.

## Execucao
```powershell
python app.py
```
Acesse: `http://127.0.0.1:5000`

## Login e permissoes
- Login principal:
  - Usuario: `Admin`
  - Senha: `Admin`
- O Admin pode criar novos usuarios na aba lateral direita da tela inicial.
- Ao criar usuario, o Admin define as permissoes de fluxo:
  - `Despesas`
  - `Fiscal`
  - `Contabil`

## Fluxos no terminal
- `Despesas`:
  - Nao exibe tela de retencoes.
  - Campos editaveis:
    - `Tipo de pagamento` (`Boleto`, `Deposito em C/C`, `Adiantamento`, `Carteira`, `PIX`)
    - `Vencimento` (dd/mm/aaaa)
    - `Ocorrencia a lancar`
- `Fiscal`: permissao de edicao apenas para `Retencao ISS`.
- `Contabil`: permissao de edicao apenas para `Retencoes Federais`.
- Ao concluir fluxo:
  - `Despesas` -> mensagem `Lote enviado para verificacao do fiscal`
  - `Fiscal` -> mensagem `Lote enviado para verificacao do contabil`
  - `Contabil` -> mensagem `Lote finalizado`
- Se o usuario tiver permissao do proximo fluxo, o sistema navega automaticamente para a proxima etapa.
- Apos finalizado, usuarios com permissao `Despesas` podem marcar o lote como `Pronto para lancamento`.

## Historico de lotes
- A tela inicial mostra os lotes exportados com status por fluxo.
- Status principal:
  - `Pendente no fluxo: ...`
  - `Lote finalizado`
  - `Pronto para lancamento`
- Cada linha do historico tem:
  - acao de revisao para abrir o lote no terminal
  - botao de download do lote (ou da planilha pronta para lancamento, quando existir)
- Os lotes sao enumerados automaticamente como `Lote 1`, `Lote 2`, `Lote 3`...

## Pasta pronta para lancamento
- Ao concluir o fluxo completo do lote (`Despesas -> Fiscal -> Contabil`), o sistema gera automaticamente:
  - `prontos pra lancar/pronto_lancamento_<nome_do_lote>.xlsx`
- Essa planilha ja consolida os campos validados por fluxo para uso em automacao (bot/ERP).
- O botao de download no terminal so aparece apos o lote estar finalizado.

### Terminal de validacao de retencoes
- URL: `http://127.0.0.1:5000/terminal`
- Lista notas da planilha mais recente em `exports/`.
- Colunas fixas para validacao:
  - `Retencao ISS` (Sim/Nao)
  - `Retencao Federais` (Sim/Nao + marcacao de IR, PCC, INSS e INSS Patronal)
- Permite abrir o PDF de cada linha por link direto.

### Execucao com dois cliques (Windows)
- Use o arquivo `abrir_app.bat`.
- Ele cria/usa `.venv`, instala dependencias e inicia o servidor local.
- Se ocorrer erro, a janela permanece aberta para leitura da mensagem.

### Gerar EXE portavel (Windows)
- Use o arquivo `gerar_exe_portavel.bat`.
- Ele faz tudo automaticamente:
  - cria/atualiza `.venv`
  - instala dependencias
  - instala `pyinstaller`
  - gera `dist\LeitorNFS\LeitorNFS.exe` (modo pasta)
  - gera `dist\Abrir_LeitorNFS.bat`
- Para distribuir:
  - copie a pasta `dist` para outro computador Windows
  - execute `Abrir_LeitorNFS.bat` (ou `LeitorNFS.exe`)
- Observacao:
  - para OCR funcionar no computador destino, instale o Tesseract localmente e adicione no PATH.

## Fluxo implementado
1. Upload multiplo de PDFs (ou pasta via seletor com `webkitdirectory`).
2. Extracao textual nativa (`pdfplumber`, fallback `PyMuPDF`).
3. Limpeza de texto.
4. Se texto insuficiente: OCR local (`pytesseract`).
5. Deteccao de layout (`layouts/detector.py`).
6. Parser por layout e fallback generico.
7. Normalizacao de datas/documentos/valores.
8. Exportacao:
- Aba `Notas processadas`
- Aba `Erros`
- Aba `Resumo`
- CSV opcional (gerado junto)

## Campos
A base do parser cobre os campos principais solicitados (identificacao, prestador, tomador, servico, valores, adicionais), mantendo colunas fixas para todos os PDFs.

## Como adicionar novos layouts
1. Criar arquivo em `layouts/`, por exemplo `layout_prefeitura_z.py`.
2. Herdar de `BaseLayout` ou `GenericLayout`.
3. Implementar:
- `detect(text) -> bool` com palavras-chave e estrutura do PDF.
- `extract(text) -> dict` com regex e regras especificas.
4. Registrar no `layouts/detector.py` antes do `GenericLayout`.

Exemplo minimo:
```python
from layouts.generico import GenericLayout

class PrefeituraZLayout(GenericLayout):
    name = "prefeitura_z"

    @classmethod
    def detect(cls, text: str) -> bool:
        return "prefeitura z" in text.lower()

    @classmethod
    def extract(cls, text: str):
        data = super().extract(text)
        # ajustes especificos
        return data
```

## Logs e erros
- Cada execucao gera log em `logs/process_YYYYMMDD_HHMMSS.log`.
- Erros por arquivo sao registrados na aba `Erros` sem interromper o lote.

## Observacoes
- Esta e a primeira versao funcional, preparada para evolucao incremental por layout real.
- Para aumentar precisao, adicione regexs especificas por prefeitura e por provedor de NFS-e.

