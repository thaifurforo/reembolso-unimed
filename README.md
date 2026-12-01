# Reembolso Unimed CNU

App local (Python + Streamlit + Playwright) para montar e enviar solicitações de reembolso de psicologia no portal da Central Nacional Unimed.

## O que faz

1. Lê NF + Pix em `{DOCS_ROOT}/{Pessoa}/{Ano}/{Mes}/` e o encaminhamento mais recente
2. Extrai datas/valores da NFS-e (PDF texto) e monta a prévia
3. Você confere na UI (multi-mês, reenvio consciente)
4. **Aprovar prévia** → Playwright preenche o formulário e anexa documentos
5. **Enviar** → confirma no portal, grava o protocolo no SQLite e atualiza a planilha *Controle reembolsos*

## Setup

```bash
python -m venv .venv
# Windows Git Bash:
source .venv/Scripts/activate
pip install -e ".[dev]"
playwright install chromium
cp .env.example .env   # ajuste DOCS_ROOT, CNU_USER, CNU_PASSWORD
cp providers.example.json providers.local.json  # dados reais dos beneficiários
```

Dados pessoais e de prestador ficam só em `providers.local.json` e `.env` (ambos no `.gitignore`). Não committe CPF, nomes reais, senhas ou `credentials.json`.

### Planilha Google (Controle reembolsos)

1. No [Google Cloud Console](https://console.cloud.google.com/), crie um OAuth client **Desktop** e baixe o JSON
2. Salve como `credentials.json` na raiz do projeto (já está no `.gitignore`)
3. Na primeira sincronização, o app abre o navegador para autorizar e grava `data/google_token.json`
4. Após **Enviar** com sucesso, para cada data de sessão na aba configurada em `sheet_tab`:
   - se a data existir → atualiza a linha
   - se não existir → cria linha nova  
   - campos: **Status=`Solicitado`**, **NF=`OK`**, **Comprovante=`OK`**, **Sessões=`1`**

Desative com `SHEETS_ENABLED=false` no `.env` se quiser.

## Uso

**Atalho:** dê dois cliques em `Reembolso Unimed CNU` na área de trabalho  
(ou em `scripts/start-reembolso.bat`).

Pelo terminal:

```bash
streamlit run reembolso/ui/app.py
```

1. Escolha beneficiário e um ou mais meses  
2. Confira sessões, anexos e validações  
3. Se a NF já estiver no histórico, marque **Confirmar reenvio**  
4. Clique **Aprovar prévia** (navegador abre; complete 2FA se pedir)  
5. Revise o formulário no Chrome do Playwright  
6. Clique **Enviar** na app para confirmar no CNU (e sincronizar a planilha)  

Screenshots de erro ficam em `data/screenshots/`. Histórico em `data/history.db`.

## Testes

```bash
PROVIDERS_FILE= pytest -q
```

## Mapeamento de anexos

| Arquivo | Campo CNU |
| --- | --- |
| NF(s) | Nota Fiscal **e** Recibo |
| Encaminhamento | Pedido/Relatório Médico |
| Pix | Desembolso |

O campo texto **Número da Nota Fiscal** recebe só a NF mais recente.

## Escopo MVP

Inclui: pasta local, parse PDF, prévia Streamlit, Playwright CNU, dupla aprovação, histórico, planilha Controle reembolsos.

Fora: OCR/IA, outros tipos de procedimento, sincronização de pastas do Drive.
