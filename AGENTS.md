# AGENTS.md — YFinance B3 Screening & Gestão de Carteira

> **Fonte Única de Regras Multi-IA:** Este documento define as instruções canônicas do repositório para **qualquer assistente de IA** (Claude Code, Google Antigravity, Gemini CLI, OpenAI Codex, Cursor, Windsurf, GitHub Copilot, Cline/Roo, Aider, etc.).

## 1. Antes de começar qualquer tarefa (Leitura Progressiva)

Leia **apenas o arquivo do `src/brain/` relevante** para a tarefa atual. Evite carregar todos de uma vez para preservar janela de contexto:

| Se a tarefa envolve... | Leia |
|------------------------|------|
| Filosofias de investimento (Barsi, Bazin, Graham, Buffett) | `src/brain/brain_overview.md` |
| Arquitetura, pipeline, classes, serviços, endpoints REST, persistência | `src/brain/brain_architecture.md` |
| Fórmulas, Score (21 critérios), BRank, Piotroski, Moat, DCF, Swing, DARF, limiares | `src/brain/brain_calculations.md` |
| Frontend SPA, tabelas, modais, gráficos, fontes de dados externas, limitações | `src/brain/brain_frontend.md` |

**Restrições de leitura (economia de contexto):**
- **Não leia** `src/brain/brain_yfinance.md` (índice legado monolítico substituído pelos 4 arquivos acima).
- **Não inspecione** `src/doc_initial/` nem `src/knowledge_base/`, exceto se o usuário pedir explicitamente.
- Specs e planos de features recentes ficam em `docs/superpowers/specs/` e `docs/superpowers/plans/` (consulte apenas sob demanda).

## 2. Estrutura Real do Projeto

```text
.
├── AGENTS.md                        ← Regras canônicas universais (qualquer IA)
├── CLAUDE.md / GEMINI.md            ← Pontes de compatibilidade → AGENTS.md
├── .agents/skills/                  ← Skills sob demanda (ex.: pipeline de dados)
├── src/
│   ├── frontend/index.html          ← SPA completo (~5840 linhas, HTML/CSS/JS vanilla + Chart.js)
│   ├── brain/                       ← Documentação técnica modular (4 partes)
│   └── backend/
│       ├── api_server.py            ← Flask REST + schedulers (decision 30m, swing diário)
│       ├── config/rules.py          ← TODOS os thresholds e constantes (zero magic numbers)
│       ├── repositories/
│       │   ├── stock_repository.py  ← Acesso centralizado aos JSONs (atomic write)
│       │   └── custody_repository.py← Leitura xlrd + escrita LibreOffice headless na planilha B3
│       ├── services/
│       │   ├── valuation_calculator.py       ← Motor: pré-qualificação, 21 critérios, Score, Piotroski, Moat, DCF
│       │   ├── decision_service.py           ← Preço ao vivo + zonas + medalhas + selo + BRank (unified_rank)
│       │   ├── portfolio_service.py          ← Consolida custódia B3 (Ações + FIIs), PM, proventos YTD e recomendações
│       │   ├── portfolio_operations_service.py← Operações ± (compra/venda) na custódia com preview/apply/undo
│       │   ├── swing_service.py              ← Setups técnicos long-only (Pullback, Reversão, Rompimento) + nota A/B/C
│       │   ├── swing_journal_service.py      ← Diário manual de operações de swing + alertas de stop/alvo
│       │   ├── darf_service.py               ← Controle mensal de isenção de IR (R$ 20k: Carteira ± + Swing)
│       │   ├── dividend_service.py           ← Proventos pagos no ano (data ex via yfinance, cache 6h)
│       │   ├── history_dashboard_service.py  ← Dashboard histórico de proventos e marcos de R$ 10k (B3.xlsx)
│       │   ├── price_service.py              ← Preço atual: Google Finance → fallback yfinance → cache JSON
│       │   ├── market_service.py             ← Índices globais/locais (IBOV, USD, S&P 500, Ouro)
│       │   ├── history_fetcher.py            ← Mín/máx 6m, dividendos 5a, lucro 5a, payout e métricas Buffett
│       │   ├── buffett_fetcher.py            ← FCF, Owner Earnings e tendências históricas (4a yfinance)
│       │   ├── financials_fetcher.py         ← DRE, Balanço e FCO de 10 anos (StatusInvest + CapEx yfinance)
│       │   └── stock_validator.py            ← Validação semanal de tickers ativos na B3
│       ├── tests/                   ← Suíte principal de testes unitários e de API (pytest)
│       └── data/                    ← JSONs persistidos + B3/Custodia*.xls + History/B3.xlsx
└── tests/                           ← Testes adicionais na raiz (ex.: test_swing_service.py)
```

## 3. Comandos de Execução e Testes

- **Subir servidor local (API + Frontend):**
  `cd src/backend && python3 api_server.py` (padrão `http://localhost:5000`, porta configurável via `PORT`)
- **Rodar testes automatizados (sempre valide alterações no backend):**
  `python3 -m pytest src/backend/tests -v && python3 -m pytest tests -v`
  *(Rode em dois comandos ou com `--import-mode=importlib`, pois ambos os diretórios possuem um `test_swing_service.py` distinto).*
- **Rodar um arquivo de teste específico:**
  `python3 -m pytest src/backend/tests/test_price_service.py -v`

## 4. Padrões de Engenharia e Invariantes Obrigatórias

- **Persistência JSON:** sempre use escrita atômica (`tempfile.mkstemp` + `os.replace`) através de `src/backend/repositories/stock_repository.py`. Nunca leia/grave JSONs diretamente dentro dos services.
- **Custódia B3 (`.xls`):** toda escrita em `src/backend/data/B3/Custodia*.xls` deve passar exclusivamente por `custody_repository.py` (que faz backup prévio, usa LibreOffice headless para preservar fórmulas `=D*E` e valida hash SHA-256). Nunca edite ou sobrescreva o `.xls` diretamente.
- **Thresholds e Constantes:** toda constante de negócio, peso ou limiar deve viver em `src/backend/config/rules.py`. Nunca introduza *magic numbers* nos services.
- **Paridade de `BRank` (`unified_rank`) e Preço Ao Vivo:** calculado em `decision_service._calc_unified_rank()`. Na Carteira (`portfolio_service.py`), ativos qualificados herdam `unified_rank` de `decision_stocks.json`, ativos `FORA_CRITERIOS` calculam via `_calc_unified_rank()` sobre `forced_val`, e campos derivados de preço (`zone`, `dy_real`, `p_now_p_min`, `gain_pct`) devem refletir o preço corrente via `_refresh_price_derived()`.
- **Compatibilidade Python 3.8+ (Linux e macOS):** mantenha código compatível com Python 3.8+ — use `Optional`, `List`, `Dict`, `Tuple` de `typing`, evite *walrus operator* (`:=`), evite `match/case` e evite expressões aninhadas complexas dentro de f-strings.
- **Frontend Vanilla:** `src/frontend/index.html` não usa framework nem build step (apenas JS/CSS nativo e Chart.js via CDN). Funções centrais: `renderTable()`, `renderPortfolioTable()`, `renderFiiTable()`, `renderHistorico()`, `renderFavoritos()`, `renderRadarView()`, `renderSwingTable()`. Ordenação por atributos `data-col` (Screening), `data-ptcol` (Carteira Ações) e `data-fiicol` (FIIs).
- **Sincronia da Documentação (`src/brain/`):** ao alterar fórmulas, limiares, endpoints REST ou colunas da UI, atualize o respectivo arquivo em `src/brain/` na mesma entrega.

## 5. Ferramentas de Exploração e Graphify MCP (Agnóstico de IA)

Este projeto suporta opcionalmente o grafo estrutural `graphify-ts` em `./graphify-out/graph.json` (configurado em `.mcp.json`, ignorado no git).

- **Se o MCP `graphify-ts` estiver disponível na sua sessão** e `./graphify-out/graph.json` existir:
  - Use `community_overview` / `graph_stats` para visão geral, `retrieve` para localizar código, `call_chain` para rastrear chamadas e `impact` / `pr_impact` antes de editar funções compartilhadas.
- **Se o MCP `graphify-ts` NÃO estiver ativo** (comportamento normal em qualquer IA sem o servidor MCP iniciado ou em clone limpo):
  - Navegue normalmente combinando a leitura seletiva de `src/brain/` com ferramentas nativas de busca (`grep` / `ripgrep` / busca de símbolos) antes de abrir arquivos grandes como `src/frontend/index.html`.
