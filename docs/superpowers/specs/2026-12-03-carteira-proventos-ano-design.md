# Proventos do ano na Carteira — mini-coluna ao lado do ticker

**Data:** 2026-12-03
**Objetivo:** mostrar na Carteira → Ações, logo após o ticker, quanto cada ação já pagou
de proventos no ano corrente frente à média de 5 anos — o mesmo dado da barra do ano
corrente no gráfico *Dividendos por ano* do modal de detalhe —, sem precisar abrir o modal.

Decisões do usuário (brainstorm de 2026-12-03):
- formato **mini-coluna empilhada**, igual à barra do ano corrente no modal (escolhida
  entre barrinha horizontal, barrinha com %, mini-coluna e só texto);
- dado entregue **junto com a carteira** (`GET /api/portfolio`), por uma função com cache
  em memória que o endpoint do modal também passa a usar.

## Contexto

- **Modal:** `renderDivChart(hist, ytdData)` (`index.html`) empilha a barra do ano corrente:
  - pago < média: laranja "Pago em AAAA" (`paid`) + azul "Projeção Restante" (`avg5y − paid`);
  - pago ≥ média: verde "Projetado" (`avg5y`) + dourado "Excedente" (`paid − avg5y`);
  - `avg5y` = `hist.avg_dividends_5y` (`/api/history/<ticker>`, `stock_history.json`);
    `paid` vem de `GET /api/dividends_ytd/<ticker>`, buscado depois que o modal abre.
- **`GET /api/dividends_ytd/<ticker>`** (`api_server.py`): consulta o yfinance na hora, sem
  cache — `Ticker("<T>.SA").dividends`, soma dos eventos do ano corrente; em qualquer erro
  responde `paid: 0.0`.
- **O yfinance indexa proventos pela data ex** (investigação de 2026-12-02): "pago em 2026"
  quer dizer data ex em 2026; um provento com data ex em dezembro pode cair no caixa só no
  ano seguinte. A mini-coluna herda essa semântica do modal.
- **Carteira:** cada posição de ação em `GET /api/portfolio` já traz `avg_dividends_5y`
  (de `valuations.json`; ROMI3 = 0,7104, o mesmo valor do `stock_history.json` que o modal
  usa). Nenhum JSON guarda os proventos do ano corrente: `stock_history.json` só tem anos
  fechados e não é atualizado desde 29/07/2026.
- `portfolio_service.load()` já consulta o yfinance em paralelo para os FIIs
  (`dividends_sum_12m`, 8 threads, sem cache) a cada carga.
- A Carteira carrega na primeira abertura da aba e recarrega a cada 30 min
  (`silentRefresh`) e depois de cada operação ± (`_ptReloadAfterChange`).
- **Exemplo de hoje (ROMI3):** pago R$ 0,52, média R$ 0,71 → 73% da média, faltam R$ 0,19.

## Fora de escopo

- FIIs: não têm `avg_dividends_5y` (usam a soma de 12 meses); a sub-aba FIIs fica como está.
- Screening, Favoritos e o gráfico do modal (o modal só passa a ler o mesmo cache).
- Valor recebido pela posição (qtd × provento): a mini-coluna é por ação, como o modal.
- Data de pagamento real e agenda de proventos (APIs da B3).
- Ordenar a tabela pelos proventos do ano.
- Cache em disco: o cache é em memória; reiniciar o servidor o esvazia.

## 1. Regra

Para cada ação da carteira, com `pago` = proventos por ação com data ex no ano corrente
(yfinance) e `média` = `avg_dividends_5y`:

| Situação | Mini-coluna (de baixo para cima) |
|---|---|
| `média > 0` e `pago < média` | laranja com `pago ÷ média` da altura + azul no resto |
| `média > 0` e `pago ≥ média` | verde com `média ÷ pago` da altura + dourado no resto (excedente) |
| sem `média` (nula ou 0) e `pago > 0` | toda laranja |
| sem `média` e `pago = 0`, ou `pago` desconhecido (falha no yfinance) | sem mini-coluna |

- `média > 0` e `pago = 0` cai na primeira linha: coluna toda azul (nada pago ainda no ano).
- A coluna não tem eixo: a altura inteira representa o maior entre `pago` e `média`.
- Cores do modal: laranja `rgba(255,165,0,.75)`, azul `rgba(56,139,253,.3)`,
  verde `rgba(57,211,83,.5)`, dourado `rgba(255,215,0,.75)`.

## 2. Backend

| Unidade | Mudança |
|---|---|
| `services/dividend_service.py` *(novo)* | `ytd_paid(ticker) -> Optional[float]`: soma por ação dos proventos com data ex no ano corrente (yfinance `.dividends`), arredondada a 4 casas; ano sem provento ainda → `0.0`; erro **ou série vazia** → `None` (o yfinance 0.2.61 devolve série vazia, sem exceção, quando a consulta falha em silêncio; ação com média de 5 anos sempre tem série). Cache em memória por ticker (ano, valor, instante da busca), protegido por lock; vale enquanto o ano for o mesmo e a idade for menor que `DIV_YTD_CACHE_HOURS`. Erro não entra no cache (a próxima chamada tenta de novo). `ytd_paid_many(tickers) -> dict`: `ytd_paid` em paralelo (8 threads) → `{ticker: valor ou None}` |
| `config/rules.py` | `DIV_YTD_CACHE_HOURS = 6` |
| `services/portfolio_service.py` | `load()` chama `dividend_service.ytd_paid_many()` com os tickers de ações e grava `div_ytd` em cada posição de ação (qualificadas e FORA_CRITERIOS). FIIs não recebem o campo |
| `api_server.py` | `GET /api/dividends_ytd/<ticker>` passa a usar `dividend_service.ytd_paid()`. Contrato inalterado: `{"year": ano, "paid": valor}`, com `paid: 0.0` quando o serviço devolve `None` — o modal continua igual |

Campo novo em cada item de `positions` de `GET /api/portfolio`:

```json
{ "ticker": "ROMI3", "avg_dividends_5y": 0.7104, "div_ytd": 0.52 }
```

`div_ytd` é `null` quando o yfinance falhou para o ticker.

**Latência:** com o cache frio (primeira carga após o cache vencer ou após reiniciar o
servidor), `GET /api/portfolio` espera ~1–3 s a mais pelas consultas em paralelo. Com o
cache valendo, nada muda: a recarga de 30 min não consulta o yfinance de novo. O modal das
ações da carteira passa a receber o valor já em cache.

## 3. Frontend (`index.html`)

- Helper `ptDivYtdCol(p)` → HTML da mini-coluna a partir de `p.div_ytd` e
  `p.avg_dividends_5y`, seguindo a seção 1 (string vazia quando não há coluna).
- `renderPortfolioTable()`: a célula Ativo fica `[±] TICKER ▮ ⚠` — a mini-coluna logo
  depois do ticker e antes do ⚠ (quando houver).
- Visual: 10×22 px (a altura do botão ±), cantos levemente arredondados, borda fina
  `var(--border)`, segmentos empilhados de baixo para cima. O ticker ganha largura mínima
  para as mini-colunas ficarem alinhadas umas sob as outras.
- Tooltip `data-tip` (o mesmo mecanismo do ⚠), valores com `fmtBRL`, ano = ano corrente
  do navegador:
  - pago < média: `Proventos 2026 (por ação)` / `Pago: R$ 0,52 (73% da média)` /
    `Falta: R$ 0,19` / `Média 5 anos: R$ 0,71`
  - pago ≥ média: `Proventos 2026 (por ação)` / `Pago: R$ X — superou a média` /
    `Excedente: +R$ Y (+Z%)` / `Média 5 anos: R$ M`
  - sem média: `Proventos 2026 (por ação)` / `Pago: R$ X` / `Sem média de 5 anos para comparar`
  - última linha em todos: `Pela data ex (yfinance), como no modal`
- Clicar na mini-coluna faz o mesmo que clicar na linha: abre o modal, onde está o gráfico
  completo.

## 4. Testes

- `tests/test_dividend_service.py` *(novo)*, com o yfinance simulado:
  - soma só os eventos do ano corrente (série com 2025 e 2026);
  - ano sem provento ainda (série só com anos anteriores) → `0.0`;
  - série vazia → `None` (falha silenciosa do yfinance), fora do cache;
  - erro do yfinance → `None`, e a chamada seguinte consulta de novo;
  - segunda chamada dentro da validade não consulta o yfinance;
  - validade vencida → consulta de novo;
  - virada de ano: o valor guardado em 2026 não vale em 2027;
  - `ytd_paid_many` devolve um valor por ticker, com `None` para a falha.
- `portfolio_service.load()` com custódia, valuations, preços, FIIs e `dividend_service`
  simulados: `div_ytd` nas posições de ação (qualificada e FORA_CRITERIOS) e ausente nos FIIs.
- `GET /api/dividends_ytd/<ticker>`: devolve o valor do serviço, e `paid: 0.0` quando o
  serviço devolve `None`.
- Frontend (o projeto não tem testes automatizados de JS): conferir na Carteira os casos da
  seção 1, o alinhamento das mini-colunas, o tooltip e que tabela e modal mostram o mesmo
  valor (ROMI3: R$ 0,52 de R$ 0,71).

## 5. Documentação

- `brain_frontend.md` §9.2: coluna Ativo com a mini-coluna + subseção
  "Mini-coluna de proventos do ano".
- `brain_architecture.md`: `dividend_service` (nova subseção em §5), `DIV_YTD_CACHE_HOURS`
  em §5.1, `div_ytd` em `/api/portfolio` e cache em `/api/dividends_ytd` (§5.11), linha nova
  em "Intervalos de Atualização" e o Diagrama 3.
