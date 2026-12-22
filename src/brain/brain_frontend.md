# Brain YFinance — Páginas, Fontes de Dados e Limitações

> Parte 4/4 do brain. Para filosofias → `brain_overview.md`. Para arquitetura/código → `brain_architecture.md`. Para cálculos/fórmulas → `brain_calculations.md`.

---

## 9. Páginas da Aplicação

### 9.0 Header — Barra de Navegação Global

Sempre visível no topo. Da esquerda para a direita:

```
[ ⬡ YFINANCE ]  [ Screening | Carteira | Favoritos | Radar | Swing ]  [ Market Bar (+ SELIC / NTN-B REAL) ]  [ Atualizado: HH:MM ]  [ ⬇ Backup ]  [ 🔔 ]
```

**Market Bar (`#mktBar`)** — exibe 4 índices de mercado atualizados a cada 30 min:

| Índice | Formato | Fonte |
|--------|---------|-------|
| IBOV | `137.420 pts` | `^BVSP` via yfinance |
| USD | `R$ 5,12` | `BRL=X` via yfinance |
| S&P | `5.234 pts` | `^GSPC` via yfinance |
| OURO | `US$ 2.320/oz` | `GC=F` via yfinance |

Cada item mostra: label / valor / variação % do dia (verde se positiva, vermelho se negativa).

**Atualização no frontend:** carregado em `loadDecision()` via `loadMarket() → GET /api/market` e também atualizado no `silentRefresh()` a cada ciclo.

---

### 9.1 Screening — Tela Principal

**Propósito:** Visão completa de todos os ativos monitorados, ranqueados e filtrados.

**Ordenação padrão:** `entry_priority` ASC (Confluência Valor × Momento: `Q3 Gatilho Ideal` → `Q2 Acumulação` → `Q4 Tendência`, empurrando `Q1 Faca Caindo` e `Veto Ano` para baixo) e desempate por `BRank` DESC e `p_now_p_min` ASC. Possui card **`1 Classe`** ativo por padrão para deduplicar `ON/PN/UNT` pela regra Barsi sem ocultar ativos da `Carteira`, `Favoritos` ou `Radar`.

**Colunas (Orçamento estrito de 17 colunas):**

| # | Coluna | Campo JSON (`data-col`) | Descrição |
|---|--------|-------------------------|-----------|
| 1 | `#` | `#` | Posição no ranking |
| 2 | `Ativo` | `ticker` | Ticker + badge `+N` de classes irmãs (quando `1 Classe: ON`) + medalhas e selos |
| 3 | `Preço (R$)` | `price_now` | Preço atual ao vivo (Google Finance → fallback yfinance → cache) |
| 4 | `DYR (%)` | `dy_real` | DY Sustentável em moeda real: `dividend_sustainable ÷ price_now × 100` |
| 5 | `Alvo Bazin (R$)` | `price_target_6pct` | Alvo Bazin Sustentável 6% + micro-badge **`0/3..3/3`** de Convergência (tooltip exibe Banda de Preço Justo `Piso | Base | Teto`, `MoS` e `g implícito`) |
| 6 | `Potencial (%)` | `gain_pct` | Upside ao vivo até o Alvo Bazin Sustentável 6% |
| 7 | `Mín. 6m (R$)` | `price_min_6m` | Mínimo de preço dos últimos 6 meses |
| 8 | `Máx. 6m (R$)` | `price_max_6m` | Máximo de preço dos últimos 6 meses |
| 9 | `Dist. Mín.` | `p_now_p_min` | Razão preço atual / mínimo 6m (barra colorida) |
| 10 | `Score` | `weighted_score` | Score ponderado 0–100 (21 critérios adaptados ao arquétipo setorial) |
| 11 | `BRank` | `unified_rank` | Ranking Unificado Buffett×Barsi×Bazin 0–100 |
| 12 | `MOAT` | `buffett_moat_score` | Score Buffett Moat 0–10 (adaptado ao arquétipo) |
| 13 | `Saúde` | `piotroski_score` | Piotroski F-Score 0–9 (adaptado ao arquétipo e sensível a TTM/YTD) |
| 14 | `FCF/L` | `fcf_lucro_ratio` | FCF / Lucro Líquido (qualidade do lucro) |
| 15 | **`Fluxo IAS`** | `ias_score` | Institutional Accumulation Score (`0–100 EOD`): `≥ 55` verde, `40–54` amarelo, `< 40` cinza; tooltip detalha `UDVR`, `OBV`, `CMF`, `ATR` e Acumulação 6m |
| 16 | **`Pulso Ano`** | `current_year_yoy_pct` | Semáforo do Ano Corrente (`🟢/🟡/🔴` + período `1T..4T/6M/9M/TTM` + variação YoY *sign-safe* do lucro) |
| 17 | `Sinal` | `zone` | Badge operacional Valor × Momento (`🎯 GATILHO`, `🧲 ACUMULAR`, `📈 TENDÊNCIA`, `🔪 FACA CAINDO`, `⛔ VETO ANO`, `◉ AGUARDAR`, `▲ ACIMA`); clique abre gráfico técnico |

**Filtros disponíveis (Barra Superior `#screeningSummary` — Confluência Valor × Momento):**

| Card | Filtro | Significado |
|------|--------|-------------|
| `Ativos` | `ALL` | Total do universo ativo (respeita `1 Classe: ON/OFF` e `💸 Acima`) |
| `🎯 Gatilho` | `Q3_GATILHO_IDEAL` | Barata + virada técnica confirmada (`Setup A/B` ou `MA20` subindo c/ `MACD > 0`) |
| `🧲 Acumular` | `Q2_ACUMULACAO` + `Q4_TENDENCIA` | Desconto relevante + absorção institucional (`IAS >= 55`) ou tendência de alta |
| `◉ Aguardar` | `NEUTRO_AGUARDAR` | Zona intermediária aguardando maior desconto ou gatilho técnico |
| `🔪 Faca Caindo` | `Q1_FACA_CAINDO` | Barata, mas em tendência de `BAIXA` abaixo da `MA20` sem absorção `IAS` |
| `⛔ Veto Ano` | `VETO_FUNDAMENTAL` | Queda severa de lucro ou reversão p/ prejuízo no ano corrente |
| `💸 Acima` | `CARO` | Toggle padrão oculto: caras tanto no Bazin quanto no Preço Justo (preserva resgatadas pelo Valor Intrínseco) |
| `🥇` / `🥈` / `🥉` | Medalhas Barsi | Ouro, Prata e Bronze sobre VPA e Alvo Bazin Sustentável |
| `★` | Selo Buffett | Moat `FORTE` + geração de caixa/ROE sustentável por arquétipo |
| `BEST` | Setores Barsi | Bancos · Elétricas · Saneamento · Seguros · Transmissão |
| `1 Classe` | `ON / OFF` | Deduplicação `ON/PN/UNT` pela regra Barsi (nunca oculta Carteira/Favoritos/Radar) |

**Sort:** clique nos headers (`data-col` attribute) → toggle asc/desc. Default: `entry_priority ASC` (desempate por `BRank DESC` e `p_now_p_min ASC`).

**Badge Sinal clicável:** clicar no badge COMPRA / FORTE / MONITORAR / CARO chama `openSwingChart(ticker)` com `event.stopPropagation()` — abre o modal de gráfico de indicadores técnicos sem abrir o modal de detalhe da ação. Clicar no restante da linha continua abrindo o modal de detalhe normalmente.

**Ícone ⚠ preço indisponível:** quando Google Finance **e** yfinance falham na última tentativa, o ticker ganha um ⚠ amarelo (`.price-unavailable-icon`, helper `priceUnavailableIcon(s)`) ao lado do nome, com tooltip `data-tip` dizendo que o ticker provavelmente está desabilitado da B3. Aparece no Screening, na Carteira (Ações) e na Carteira (FIIs). Campo `price_unavailable` vem de `GET /api/decision` (anotado na hora a partir de `fetch_failed` em `stock_prices.json`) e de `GET /api/portfolio` (`portfolio_service`). Some sozinho no próximo fetch bem-sucedido.

**Destaque de ativos da carteira:** linhas cujo ticker está em custódia recebem a classe `tr.in-portfolio` (fundo verde claro + faixa verde clara à esquerda, tooltip "Na carteira" na coluna `#`), em qualquer zona (FORTE, COMPRA, AGUARDAR, ACIMA). Os tickers vêm de `GET /api/portfolio/tickers` → `portfolio_service.load_tickers()` (só lê o XLS da B3, sem buscar preços) e ficam em `_portfolioTickers` (Set). Carregado em `loadDecision()` e atualizado a cada `silentRefresh()` (re-renderiza só se o conjunto mudou). O destaque não altera filtros: com "Ocultar CARO" ativo, ações ACIMA da carteira continuam ocultas.

---

#### Modal de Detalhe — Cards de Preço (`#priceCards`)

Ao clicar em qualquer ativo no Screening, Carteira ou Favoritos, abre o modal com um grid de cards de preço. Renderizado por `renderPriceCards(dec, val)` em `index.html`.

**Fonte dos dados DCF:** lidos de `val.dcf` (retornado por `/api/valuation/<ticker>`). O cálculo é feito no backend — `_calc_dcf()` em `valuation_calculator.py`. O frontend não recalcula.

| Card | Campo | Cor | Observação |
|------|-------|-----|-----------|
| Preço Atual | `val.price_now` / `dec.price_now` | neutro | Paridade ao vivo entre Screening, Carteira e Modal |
| **Preço Justo (Base)** | `val.fair_value_band.base` | 🟢 se Base > preço / 🔴 se Base < preço | Exibe `Piso · Teto`, modelo setorial e `Ke real` / `WACC real` |
| **Margem & Convergência** | `val.dcf.margin_of_safety` | 🟢 ≥20% / 🟡 0–20% / 🔴 negativo | Inclui `g implícito real` (Reverse DCF) e `Convergência 0/3..3/3` |
| Target 6% | `val.price_target_6pct` | verde | Bazin Sustentável em moeda real (trava presente em deterioração) |
| Target 8% | `val.price_target_8pct` | amarelo | Zona agressiva sobre dividendo sustentável |
| Potencial | `val.gain_pct_to_target` | verde se ≥0 | Upside ao vivo até Target 6% Sustentável |
| DY Sustentável | `val.dy_real` + `val.dy_12m` | verde | Yield recorrente sustentável + linha auxiliar `Pago 12m` |
| Payout Efetivo | `val.payout` | 🔴 se >100% | Auditado contra LPA econômico + linha FCF |
| Acumulação 6m / 30d | `dec.accumulation_score` | gradiente | % pregões Barsi |
| **Pulso & Trimestres** | `val.current_year` + `/api/financials/<t>` | 🟢/🟡/🔴 | Semáforo do Ano Corrente + chaveamento `Anual (10a + TTM)` / `Trimestral (1T..4T)` |

> **Cards removidos (histórico):** `Mín. 6 meses` (suporte técnico) e `Máx. 6 meses` (resistência técnica) foram removidos do modal em abril/2026 para dar lugar aos cards de VI e Margem de SEG. Os campos `price_min_6m` e `price_max_6m` continuam disponíveis nos dados e exibidos na seção Preços do relatório PDF.

#### Modal de Detalhe — Gráfico Preço & Volume

Renderizado por `renderCharts(chartData, dec, val)`. Períodos: 6m / 3m / 1m (botões no header do modal).

**Linhas do gráfico de preço (`#priceChart`):**

| Linha | Cor | Padrão | Fonte |
|-------|-----|--------|-------|
| Preço | `#58a6ff` azul | contínua (verde quando abaixo da média) | `chartData.closes` |
| Target 6% | `#39d353` verde | `[6,3]` | `dec.price_target_6pct` |
| Target 8% | `#d29922` laranja | `[4,3]` | `dec.price_target_8pct` |
| pMin 6m | `#a371f7` roxo | `[3,3]` | `dec.price_min_6m` |
| Média Preço | `#8b949e` cinza | `[2,4]` | média dos closes do período |
| **Preço Justo (Base)** | `#2dd4bf` teal | `[8,3]` | `val.fair_value_band.base ?? val.dcf.intrinsic_value` |
| **Piso / Teto Justo** | `rgba(45,212,191,.45)` | `[2,4]` | `val.fair_value_band.floor` / `.ceiling` |
| **PM Carteira** | `#f778ba` rosa | contínua | `_portfolioAvgPrices[ticker]` |

A linha **VI (DCF)** só é exibida quando o backend retorna o campo `dcf` com `intrinsic_value` válido. Ausente quando P·L é negativo ou indisponível.

A linha **PM Carteira** (preço médio de compra) só aparece quando o ativo está em custódia — vale para o modal aberto de qualquer origem (Screening, Carteira, Favoritos, Radar, Swing, peers do setor), pois é desenhada dentro de `renderCharts()`. O mapa `_portfolioAvgPrices` vem do campo `avg_prices` de `GET /api/portfolio/tickers` (`portfolio_service.load_avg_prices()`: lê só o XLS da B3; mesma ação em corretoras diferentes consolida como total investido / qtd), carregado no boot junto com `_portfolioTickers` e atualizado no refresh silencioso de 30 min.

**Fundo verde nos candles** (`bgAccumul` plugin): pregões onde preço E volume ficam abaixo de suas médias — sinal de acumulação silenciosa Barsi.

#### Modal de Detalhe — Ranking no Setor (`#sectorRankBox`)

Card compacto no rodapé do `#mElemCard` (abaixo do radar), listando os pares do mesmo setor/segmento ordenados por **BRank (`unified_rank`)** desc. Permite comparar o ticker atual com concorrentes diretos.

Renderizado por `_renderSectorRanking(dec)` e `_sectorRankBodyHTML()` em `index.html`. Estado global `_sectorRankState = { peers, currentTicker, page }`.

**Agrupamento (`sectorKey`):** prefere `dec.segmento` (mais específico); fallback para `dec.sector`. Valor `'-'` é tratado como ausente. Só renderiza se houver ≥2 peers no mesmo setor.

**Fonte de dados:** filtra `allData` (carregado de `/api/decision`) pelo mesmo `sectorKey`. Se o ticker atual não estiver em `allData` (caso **FORA_CRITERIOS** — ex.: RECV3, ISAE4), é injetada uma entrada sintética a partir do `dec` com `unified_rank: null`, preservando `zone`.

**Ordenação:** `unified_rank` desc. Tickers com `unified_rank == null` vão para o final.

**Paginação:** páginas de 5 tickers (`_SECTOR_RANK_PAGE_SIZE`). Ao abrir o modal, a página inicial é a que contém o ticker atual (`Math.floor(idx / PAGE_SIZE)`). Navegação via botões `←` / `→` em `_sectorRankNav(delta)`, que atualiza apenas `#sectorRankBox.innerHTML` via `_sectorRankBodyHTML()`.

**Exibição por linha:**

| Elemento | Fonte | Cor |
|----------|-------|-----|
| `#N - TICKER` | índice no array ordenado + 1 | cor do rank (`--green-s` ≥70, `--yellow` ≥45, `--red` <45) |
| `(sinal)` | `zoneShort[p.zone]` — `forte`/`compra`/`aguardar`/`acima`/`s/preço` | cor da zona (`zoneColors`) |
| BRank | `p.unified_rank.toFixed(0)` ou `—` | cor do rank |
| Label `fora` (itálico cinza) | quando `unified_rank == null` | `--muted` |

**Ticker atual (destaque):** fundo laranja `rgba(245,158,24,.28)` + borda `rgba(245,158,24,.7)` + `font-weight:700`. As cores do texto (rank, BRank, sinal) **permanecem as naturais** — o destaque é apenas estrutural, não sobrescreve semântica (ex.: um ROMI3 com BRank 35 continua vermelho mesmo sendo o corrente).

**Clique em peer:** chama `openDetail(ticker)` — reabre o modal para o ticker clicado, substituindo todo o conteúdo.

**Header do card:** `Ranking no setor · <pos>/<total> por BRank`. Quando `pos` é `null` (ticker sem `unified_rank`), mostra `—/<total>`.

---

### 9.2 Carteira — Gestão de Posições

**Propósito:** Acompanhar posições reais com análise integrada.

**Fonte de dados:** Arquivo XLS de custódia exportado da B3 (`data/B3/Custodia*.xls`).

**Linha do cabeçalho** (`#portfolioHeaderMeta`, abaixo das sub-abas, aparece em todas): "N ações · M FIIs · Patrimônio total: R$ X · Retorno total: R$ Y (Z%)".

- Patrimônio e retorno vêm do `summary` combinado (ações + FIIs) de `GET /api/portfolio`: `total_atual`, `retorno_total` e `retorno_total_pct`.
- O retorno fica verde ou vermelho (`pc-green` / `pc-red`), e a % tem sinal e 2 casas decimais.
- A linha é escrita por `_applyPortfolioJson()`, então atualiza na 1ª carga, no refresh automático e depois do ±.

#### Sub-aba Ações

| Coluna | Campo JSON | Descrição |
|--------|-----------|-----------|
| `Ativo` | `ticker`, `div_ytd`, `current_year_status` | Ticker + ponto colorido de Pulso do Ano Corrente (`🟢/🟡/🔴`) + mini-coluna de proventos do ano (sobre `dividend_sustainable ?? avg_dividends_5y`) + ⚠ se `price_unavailable` |
| `Qtd` | `qtd` | Quantidade de ações |
| `PT %` | calculado | % do portfólio total (valor_atual / total_atual) |
| `PM (R$)` | `preco_medio` | Preço médio de compra |
| `Preço (R$)` | `preco_atual` | Preço atual |
| `DYR (%)` | `dy_real` | DY Sustentável com o preço da linha (`dividend_sustainable ÷ preco_atual × 100`) |
| `Investido (R$)` | `total_investido` | Total investido (Qtd × PM) |
| `Valor (R$)` | `valor_atual` | Valor atual (Qtd × Preço) |
| `Retorno (R$)` | `retorno` | Lucro/prejuízo em R$ |
| `Retorno (%)` | `retorno_pct` | Lucro/prejuízo em % |
| `DY s/PM (%)` | `dy_on_cost` | Dividend Yield Sustentável sobre o PM |
| `Score` | `weighted_score` | Score de qualidade adaptado ao arquétipo (pill colorida) |
| `BRank` | `unified_rank` | Ranking Unificado 0–100 (pill colorida) |
| `MOAT` | `buffett_moat_score` | Moat score adaptado ao arquétipo (pill colorida) |
| `Saúde` | `piotroski_score` | Piotroski adaptado ao arquétipo (badge colorido) |
| `FCF/L` | `fcf_lucro_ratio` | Qualidade do lucro (✓ ou ❌) |
| `Sinal` | `quadrant` / `zone` | Badge operacional Valor × Momento (ou `Fora · <Sinal>` em `FORA_CRITERIOS`), mantendo estritas **18 colunas** |

**DY sobre PM:** `avg_dividends_5y / preco_medio * 100` — yield que o investidor realmente recebe sobre o capital investido.

**Recomendações:**
- `AUMENTAR` → COMPRA_FORTE + rank ≥ 12 + p_now_p_min ≤ 1.15
- `COMPRAR_MAIS` → COMPRA ou COMPRA_FORTE + rank ≥ 9
- `AGUARDAR` → MONITORAR ou rank 6–8
- `AVALIAR_VENDA` → rank < 6 ou CARO
- `FORA_CRITERIOS` → ação na custódia que não passou nos filtros obrigatórios

**Sort:** clique nos headers (`data-ptcol` attribute). Default: `retorno_pct ASC`.

**Badge Sinal clicável:** clicar no badge COMPRA / FORTE / MONITORAR / CARO na coluna Sinal chama `openSwingChart(ticker)` — abre o modal de gráfico de indicadores técnicos. O badge "Fora critérios" não é clicável. Clicar no restante da linha abre o modal de detalhe normalmente.

#### Mini-coluna de proventos do ano (coluna Ativo)

Logo após o ticker (antes do ⚠) há uma coluninha de 10×22 px (`.pt-divcol`, helper `ptDivYtdCol(p)`) com o mesmo empilhamento da barra do ano corrente no gráfico *Dividendos por ano* do modal:

| Situação | Mini-coluna (de baixo para cima) |
|---|---|
| pago < média 5a | laranja (pago ÷ média) + azul (falta) |
| pago ≥ média 5a | verde (média ÷ pago) + dourado (excedente) |
| sem média e pago > 0 | toda laranja |
| sem média e nada pago, ou falha do yfinance | sem mini-coluna |

- **Dados:** `div_ytd` (proventos por ação com **data ex** no ano corrente, yfinance) e `avg_dividends_5y`, os dois de `GET /api/portfolio`. `div_ytd` vem do `dividend_service`, o mesmo cache (6 h) que o gráfico do modal lê em `/api/dividends_ytd/<ticker>`; por isso tabela e modal mostram o mesmo valor. `null` quando o yfinance falhou.
- **Tooltip** (`data-tip`): "Proventos AAAA (por ação)", pago (com % da média), falta ou excedente, média 5 anos e "Pela data ex (yfinance), como no modal".
- **Alinhamento:** o ticker tem largura mínima (`.pt-ticker-name .ticker-link`), então as mini-colunas ficam umas sob as outras.
- Só na sub-aba Ações (FIIs não têm média de 5 anos). Clicar na mini-coluna abre o modal, como o resto da linha.

#### Botão ± — Comprar / vender (grava na planilha de custódia)

Antes de cada ticker (Ações e FIIs) há um botão **±** (`.pt-op-btn`, helper `ptOpButton(ticker)`) que abre o modal `#ptOpModal` sem abrir o modal de detalhe (`stopPropagation`).

- **Visual:** ícone ± em SVG (`PT_OP_ICON`, mesmo traço dos ícones da navegação: viewBox 16, stroke 1.8) numa pílula 22×22 com borda; no hover fica azul com fundo translúcido, como os botões de ação do Swing.
- **Espaçamento:** a coluna Ativo é alinhada à esquerda (`col-ticker`, como no Screening). Botão e ticker ficam num `inline-flex` com `gap` de 8px (`.pt-ticker-cell`), então os botões formam uma coluna reta, e o cabeçalho "Ativo" tem `padding-left` de 38px (8 + 22 + 8) para alinhar com o texto do ticker.

- Mostra a posição atual: qtd, PM, investido e quantidade por corretora (campo `brokers` da posição).
- Escolha obrigatória **Compra** / **Venda** (nada pré-selecionado; campos travados até escolher). Campos: Quantidade, Preço pago / Preço de venda, Data (padrão e máximo = hoje), Corretora (compra: `known_brokers`; venda: só corretoras com saldo do ticker; padrão = a de maior saldo).
- **Dois passos:** `Revisar` → `POST /api/portfolio/operations/preview` mostra Qtd/PM/Investido antes → depois (venda: "PM (mantido)" + lucro realizado; venda total: faixa vermelha "Zera a posição"). Mudar qualquer campo exige revisar de novo. `Confirmar e gravar na planilha` → `POST /api/portfolio/operations`.
- Depois de gravar: aviso por 6 s em `#ptOpStatus` e recarga silenciosa (`_ptReloadAfterChange`: `GET /api/portfolio` + `loadPortfolioTickers()`, sem trocar de sub-aba).
- **Desfazer:** `#ptUndoBtn` no cabeçalho ("↶ Desfazer: TICKER compra|venda N (dd/mm/aa)") aparece quando `last_operation.undoable`; pede confirmação e chama `POST /api/portfolio/operations/undo`.
- O estado vem de `GET /api/portfolio` (`known_brokers`, `last_operation` e `brokers` por posição) e é aplicado por `_applyPortfolioJson(json)`, usado também por `loadPortfolio()` e `silentRefresh()`.
- A conta do PM é sempre do backend (regra em `brain_calculations.md` §7.14).

#### Card "Vendido no mês" (`#ptDarfCard`)

Na sub-aba Ações, é o último card da linha de resumo (`#portfolioSummary`, dentro do bloco sticky): fica logo depois de "Dividendos Est. Próx 12M" e ocupa o espaço que sobra à direita (`flex:1 1 240px`). Se não houver espaço, desce para uma linha própria, com a largura toda. Tem o **mesmo HTML e o mesmo dado do card do Swing** (`#swDarfCard`), vindo de `GET /api/darf`: a soma das vendas de ações do mês feitas pelo ± e pelo diário de swing (regra em `brain_calculations.md` §7.15).

- Desenho único: `renderDarfCards()` pinta os dois cards com `_renderDarfCard(el, d)` a partir do estado `_darf`, carregado por `loadDarf()`. O `#ptDarfCard` é criado por `renderPortfolioSummary()` (só quando a aba ativa é Ações), que já o pinta com o `_darf` em memória. `renderDarfCards()` ignora o card quando ele não existe (FIIs, antes da 1ª carga). Com a Carteira visível, chama `syncStickyOffsets()`, porque o card faz parte do bloco sticky e pode mudar a altura dele.
- Conteúdo: "Vendido no mês (mês/ano)", "R$ X de R$ 20.000,00", barra e badge `Isento` / `Perto do limite` / `Atenção: pode haver IR`. Rodapé (`.sw-darf-foot`): "Carteira R$ A · Swing R$ B — vendas de ações; FIIs não entram no limite." O `title` do valor lista as vendas ("dd/mm TICKER qtd × preço = valor (fonte)").
- Layout compacto, só por CSS (`#ptDarfCard …`): três linhas no ritmo dos price-cards e com a mesma altura deles. Linha 1: rótulo e badge. Linha 2: valor (18 px) e barra. Linha 3: rodapé. É flex com quebras de linha, não grid, para o valor e um badge longo não somarem largura numa coluna comum.
  - A nota "— vendas de ações; …" só aparece se couber na linha do rodapé; se não couber, fica no `title` do rodapé.
  - No estado `over`, o rótulo pode ser cortado com reticências, como o `.pc-label`.
  - No Swing o card continua largo: rótulo e valor empilhados, barra, badge e rodapé.
- `loadDarf()` roda ao abrir a Carteira (1ª carga e cada volta à aba), ao voltar para a sub-aba Ações e em `_ptReloadAfterChange()` (depois do ± e do desfazer). Sem dados (erro na API) o card some (`#ptDarfCard:empty` / `.sw-darf:empty`).

#### Cards de Resumo da Carteira (`#portfolioSummary`)

Renderizado por `renderPortfolioSummary(s)` em `index.html`. Exibido acima da tabela, atualizado ao trocar de aba (Ações / FIIs).

| Card | Cálculo | Escopo |
|------|---------|--------|
| Ações / FIIs | `s.count` | label dinâmico conforme aba ativa |
| Total Investido | `s.total_investido` | aba ativa |
| Valor Atual | `s.total_atual` | aba ativa |
| Retorno (R$) | `s.retorno_total` | aba ativa |
| Retorno (%) | `s.retorno_total_pct` | aba ativa |
| **Renda Mensal** | `sum(qtd × div_anual) / 12` — somente da aba ativa | sub: DY s/atual e s/PM em % a.a. |
| **Dividendos Est. Próx 12M** | `sum(qtd × div_anual)` — ações + FIIs combinados | sub: DY s/atual e s/investido |
| **Vendido no mês** | `GET /api/darf` (card `#ptDarfCard`, ver acima) | só na aba Ações; ocupa o resto da linha |

**Detalhes do cálculo de dividendos:**
- Ações: usa `dividend_sustainable ?? avg_dividends_5y` (dividendo recorrente sustentável em moeda real; fallback para média 5 anos)
- FIIs: usa `dividends_sum_12m` (soma real dos últimos 12 meses por cota)
- `_divCalc(list)` reduz a lista somando `qtd × (dividend_sustainable ?? avg_dividends_5y ?? dividends_sum_12m)`

**Tab-awareness:** `renderPortfolioSummary` detecta a aba ativa via `s === _acoesSummary` (referência). Ações → usa `portfolioData`; FIIs → usa `fiiData`. O card "Dividendos Est. Próx 12M" sempre combina os dois.

#### Sub-aba FIIs

| Coluna | Campo JSON |
|--------|-----------|
| Ativo, Qtd, PT%, PM, Preço, Investido, Valor, Retorno R$, Retorno % | idem Ações |
| `DY Real (%)` | yield sobre preço atual |
| `DY s/PM (%)` | yield sobre preço médio de compra |

---

### 9.3 Favoritos — Lista Personalizada

**Gerenciamento:** ícone ❤️ no Screening adiciona/remove. Persiste em `favoritos.json`.

**Modo Card:** Ticker + badges + Preço + Potencial + Score + **BRank** + DY + Piotroski + MOAT + Setor.

**Modo Tabela:** Colunas: Ticker, Preço, Zona, Score, **BRank**, DY, Ganho, Piotroski, Moat, Setor.

---

### 9.5 Swing Trade — Oportunidades Técnicas

**Propósito:** Identificar setups de swing trade (pullback, reversão, rompimento) sobre o histórico OHLCV de todos os ~127 tickers do Screening, com filtro de tendência, níveis de risco (entrada/stop/alvo/R:R) e nota de qualidade A/B/C.

**Sub-abas (`.swtab-btn`, `data-swtab`):** a aba Swing é dividida em três seções internas, no padrão das sub-abas da Carteira:
- **Sinais** (`#swSinaisSection`) — a lista automática descrita abaixo;
- **Minhas Operações** (`#swOperacoesSection`) — diário de posições abertas com P&L ao vivo;
- **Histórico** (`#swHistoricoSection`) — operações já vendidas.

O **card "Vendido no mês"** (`#swDarfCard`, vendas de ações da Carteira ± + Swing) aparece no topo de Operações/Histórico (oculto em Sinais). Ver §9.5.1.

**Fonte de dados:** `swing_data.json` gerado por `swing_service.py`. Atualizado automaticamente uma vez por dia (scheduler verifica a cada 1h se os dados têm > 23h) **ou sob demanda** pelo botão `⟳ Atualizar` do toolbar.

**Endpoints:**

| Endpoint | Uso |
|----------|-----|
| `GET /api/swing` | Lista completa (`swing_data.json`) |
| `POST /api/swing/refresh` | Força re-coleta + recálculo agora. Roda `swing_service.run()` em background (1-3 min p/ ~127 tickers) e retorna `{"status": "started"}` (ou `"running"` se já em andamento). Não altera o scheduler de 23h |
| `GET /api/swing/refresh/status` | `{"running": bool, "updated_at": str}` — usado pelo frontend para acompanhar o progresso |

**Concorrência:** scheduler automático e refresh manual compartilham o guard `_do_swing_run()` em `api_server.py` (lock + flag `_swing_running`), garantindo que apenas uma execução de `swing_service.run()` ocorra por vez.

**Colunas da tabela:**

| Coluna | Campo JSON | Descrição |
|--------|-----------|-----------|
| `Ativo` | `ticker` | Clicável — abre modal de detalhe (Screening/Carteira) |
| `Preço (R$)` | `price` | Último fechamento |
| `Setup` | `setup_type` | Badge colorido por tipo, clicável → `openSwingChart()` |
| `Nota` | `grade` | A (verde) / B (amarelo) / C (cinza) — `null` → "–" |
| `Gatilho` | `trigger` / `reject_reason` / `regime_weak` | Motivos da virada (ex.: "RSI virando + repique"). Em quase-setups (não qualificados), anexa o motivo da reprovação em vermelho (ex.: "✕ R:R 0.98 < 1.5"). Em setups com `regime_weak`, anexa "⚠ regime fraco" em amarelo (nota rebaixada por mercado de baixa amplitude) |
| `Entrada` | `entry` | Preço de entrada = fechamento atual |
| `Stop` | `stop` | Stop estrutural com clamp ATR (vermelho) |
| `Alvo` | `target` | Alvo por tipo de setup, capado por ATR (verde) |
| `R:R` | `rr` | Risco:Retorno — verde ≥ 2.0, amarelo ≥ 1.5, cinza < 1.5 |
| `Comprar` | — | Botão **"Comprei"** → `swBuyFromSignal(ticker)` abre o modal de operação pré-preenchido com entrada/stop/alvo do sinal (`event.stopPropagation()`). **Exibido só em setups qualificados** (`is_setup`); quase-setups reprovados não mostram o botão, para não induzir compra de candidato sem risco/retorno tradável |

**Badges de setup (coluna Setup):**

| Tipo | Label | Cor |
|------|-------|-----|
| `PULLBACK` | `Pullback ↑` | Verde |
| `REVERSAL` | `Reversão` | Azul |
| `BREAKOUT` | `Rompimento` | Amarelo |
| `null` | `–` | cinza (não clicável) |

Cada badge de setup é clicável: `event.stopPropagation()` + `openSwingChart(ticker)` — abre o modal de gráfico sem disparar o clique na linha.

**Toolbar:**

| Elemento | Comportamento |
|---------|--------------|
| Card `SETUPs` | Total com `is_setup == true` |
| Card `Monitorar` | Total com `setup_type != null` e `is_setup == false` (casou forma do setup, mas reprovou em R:R e/ou volatilidade — ver `reject_reason`) |
| Card `Analisados` | Total de tickers no JSON |
| Botão `⟳ Atualizar` | `refreshSwing()` — POST `/api/swing/refresh`, polling de status a cada 4s (spinner, label "Atualizando…") e recarrega ao concluir |
| Toggle `Só SETUPs` | Padrão **ligado** — mostra só `is_setup == true`. Se **não houver nenhum** setup qualificado, cai automaticamente para os quase-setups (`setup_type != null && !is_setup`) com banner amarelo de aviso, para a aba nunca ficar muda. `○ Todos` mostra o universo inteiro |
| Timestamp | `updated_at` do primeiro item do JSON |

**Ordenação padrão:** `score` DESC. Colunas ordenáveis: `ticker`, `price`, `score`, `rr`.

**Estado JS:**
```javascript
let _swingData      = [];
let _swingSortCol   = 'score';
let _swingSortAsc   = false;
let _swingOnlySetup = true;
```

**Clique na linha:** `openDetail(ticker)` — abre o modal de detalhe completo.

**Função de renderização:** `renderSwingTable()` + helper `_swingSetupBadge(d)`. Quando "Só SETUPs" está ligado e não há setups, faz fallback para os quase-setups (`fallbackNear`) e injeta um banner amarelo no topo do `<tbody>`; o estado vazio só aparece quando não há nem setups nem quase-setups.

#### 9.5.1 Diário de Operações (Minhas Operações / Histórico)

**Propósito:** registrar manualmente o que o usuário comprou/vendeu no swing, com P&L, dias na carteira e controle de vendas do mês para fins de DARF.

**Fonte de dados:** `GET /api/swing/positions` → `{ open, closed }` (ver §endpoints no brain_architecture); o card de vendas do mês vem de `GET /api/darf`. Persistência em `swing_positions.json` via `swing_journal_service`. Posições abertas são enriquecidas com preço atual (`stock_prices.json`, fallback `swing_data.json`).

**Estado JS:** `_swingPositions = { open, closed }`, `_swingPositionsLoaded`. Carregado *lazy* na 1ª visita às sub-abas Operações/Histórico via `loadSwingPositions()` (que também chama `loadDarf()`). Renderização: `renderSwingPositions()` → `renderSwOpen()` + `renderSwHist()`; o card usa `renderDarfCards()`.

**Card "Vendido no mês" (`#swDarfCard`):** o mesmo card da Carteira → Ações (`#ptDarfCard`, ver §9.2), com o mesmo dado de `GET /api/darf`: soma das vendas de **ações** do mês feitas pelo botão ± da Carteira **e** por este diário (FIIs fora), contra o limite de R$ 20.000 (`rules.DARF_MONTHLY_LIMIT` / `DARF_WARN_RATIO`). Rodapé com o detalhamento "Carteira R$ A · Swing R$ B". `loadDarf()` roda ao abrir Operações/Histórico e depois de adicionar, vender, editar ou excluir. Revisão de 2026-10-21: antes o card somava só este diário (não havia fonte de vendas de longo prazo); desde o botão ± o diário `portfolio_operations.json` é essa fonte.

**Tabela Minhas Operações (`#swOpenTbody`):** Ativo · Qtd · Entrada · Preço atual · Valor atual (R$) (`qty × current_price`, "—" sem preço) · P&L (R$) · P&L % · Stop · Alvo · Compra (data) · Dias · ações (Vender / ✎ Editar / ✕ Excluir). Distância % do stop/alvo nos `title` das células Stop/Alvo. P&L verde/vermelho.

**Saldo total (toolbar):** `#swOpenCount` exibe `"N abertas · Valor: R$ V · Saldo: ±R$ X"` (`Valor` = soma de `qty × current_price` via `_swValorTotal`, neutro; saldo = soma de `unrealized_pl`, ignora posições sem preço atual) e o Histórico tem toolbar própria com `#swHistCount`: `"N vendas · Saldo: ±R$ X"` (soma de `realized_pl`, todo o período). Valor formatado por `_swPnlHtml` (verde/vermelho); helper `_swSaldoTotal(rows, field)` retorna `null` quando nenhuma linha tem o campo (chip omite o saldo).

**Tabela Histórico (`#swHistTbody`):** Ativo · Qtd · Entrada · Saída · Resultado (R$) · Resultado % · Valor venda · Compra · Venda · Dias. Ordenada por data de venda DESC.

**Modal de operação (`#swPosModal`, classe `.modal-overlay`):** `openSwPosModal(mode, arg)` com `mode` ∈ `create` (manual) | `signal` (via "Comprei") | `edit` | `close` (vender). Submissões: `submitSwCreate` (POST), `submitSwEdit` (PUT), `submitSwClose` (POST `/close`), `deleteSwPos` (DELETE) — todos recarregam via `loadSwingPositions()`.

**Alertas de stop/alvo (operações abertas):** reaproveitam o **sininho 🔔** (mesmo fluxo do Radar). O backend mescla em `GET /api/radar/alerts` os alertas `type` `stop` (preço ≤ stop, 🔴) / `target` (preço ≥ alvo, 🟢), com `source: "swing"` e o `id` da operação. O frontend:
- **Sininho:** `_bellRenderPanel()` trata os novos tipos (rótulos `STOP`/`ALVO`) e, em vez de "Dispensar", mostra **"Vender"** → `_swSellFromAlert(id)` (carrega posições se preciso e abre o modal de venda). Sem snooze: o alerta **insiste enquanto a operação seguir aberta** (some ao vender).
- **Tabela Operações:** `renderSwOpen()` destaca a linha (vermelho no stop, verde no alvo) + badge `STOP`/`ALVO`, lendo de `_radarAlertsCache` por `id`. `_pollRadarAlerts()` reaplica o destaque a cada poll (5 min) e é disparado ao abrir a sub-aba Operações.

---

#### Modal de Gráfico Swing (`#swingChartModal`)

Abre ao clicar no **badge de sinal/setup** em qualquer uma das 3 abas:

| Aba | Elemento clicável |
|-----|------------------|
| Screening | Badge COMPRA / FORTE / MONITORAR / CARO na coluna Sinal |
| Carteira | Badge COMPRA / FORTE / MONITORAR / CARO na coluna Sinal |
| Swing | Badge `Pullback ↑` / `Reversão` / `Rompimento` na coluna Setup |

Todos usam `event.stopPropagation()` para não disparar o clique na linha (que abre o modal de detalhe). Busca dados on-demand via `GET /api/swing/chart/<ticker>` (yfinance direto, ~1–2s de latência).

**Faixa de informação de setup (`#swingChartBand`):** exibida no topo do modal, acima dos 3 gráficos, quando o ticker tem `setup_type` preenchido em `_swingData`. Conteúdo: `tipo · Nota X · Entrada Y · Stop Z · Alvo W · R:R N.N` seguido de nova linha com o texto do gatilho. Fica oculta (`display:none`) quando aberta pela aba Screening/Carteira (onde `_swingData` pode estar vazio ou sem dados desse ticker).

**3 painéis Chart.js sobrepostos:**

| Painel | Canvas | Conteúdo | Altura |
|--------|--------|---------|--------|
| 1 — Preço | `#swingPriceCanvas` | Linha de preço (azul) + BB Sup/Mid/Inf (cinza pontilhado) + MA20 (amarelo) + MA50 (roxo) | 140px |
| 2 — RSI | `#swingRsiCanvas` | RSI(14) (verde) + linha horizontal em 30 (vermelho pontilhado) + linha em 70 (amarelo pontilhado) | 80px |
| 3 — MACD | `#swingMacdCanvas` | Histograma (barras verde/vermelho) + MACD line (azul) + Signal line (vermelho pontilhado) | 80px |

**Cores dos painéis:**

| Série | Cor |
|-------|-----|
| Preço | `#58a6ff` azul |
| BB bandas | `rgba(139,148,158,.4)` cinza pontilhado |
| MA20 | `#d29922` amarelo |
| MA50 | `#a371f7` roxo |
| RSI(14) | `#3fb950` verde |
| Linha 30 (sobrevenda) | `rgba(248,81,73,.5)` vermelho pontilhado |
| Linha 70 (sobrecompra) | `rgba(210,153,34,.4)` amarelo pontilhado |
| Histograma positivo | `rgba(63,185,80,.45)` verde translúcido |
| Histograma negativo | `rgba(248,81,73,.45)` vermelho translúcido |
| MACD line | `#58a6ff` azul |
| Signal line | `#f85149` vermelho pontilhado |

**Responsividade:** modal tem `max-height: calc(100vh - 32px)` + `overflow-y: auto` — funciona até ~150% de zoom no navegador. Header (ticker + botão fechar) é `position: sticky`.

**Endpoint de dados:**

```
GET /api/swing/chart/<ticker>
```

Retorno: `{ ticker, dates[], closes[], bb_upper[], bb_middle[], bb_lower[], ma20[], ma50[], rsi[], macd_line[], macd_signal[], macd_hist[] }`

Todos os arrays têm o mesmo comprimento (um elemento por fechamento diário). Os primeiros N elementos são `null` onde há dados insuficientes para calcular o indicador (ex: `rsi[0..13] = null`).

**Funções JS:**

| Função | Responsabilidade |
|--------|-----------------|
| `openSwingChart(ticker)` | Fetch → destrói charts anteriores → popula `#swingChartBand` → cria 3 novos Chart.js |
| `closeSwingChart()` | Destrói as 3 instâncias (`_swingChartPrice/Rsi/Macd`) + esconde modal |

**Estado JS (modal de gráfico):**

```javascript
let _swingChartPrice = null;    // instância Chart.js — destruída ao fechar
let _swingChartRsi   = null;
let _swingChartMacd  = null;
```

> Para fórmulas e limiares dos indicadores técnicos → `brain_calculations.md` seção 7.12.
> Para as funções de série backend (`calc_rsi_series`, `calc_bb_series`, `calc_ma_series`, `calc_macd_series`) → `swing_service.py`.

---

### 9.4 Radar — Alertas de Preço

**Configuração por ativo:**
- **Alerta Compra (≤):** dispara quando preço cai abaixo do valor configurado
- **Alerta Venda (≥):** dispara quando preço sobe acima do valor configurado

**Endpoints:**
- `GET /api/radar/alerts` → verifica alertas disparados
- `POST /api/radar/dismiss` → silencia por 24h

---

## 11. Fontes de Dados Externas

### 11.1 Google Finance — Preços em Tempo Real

```
URL:    https://www.google.com/finance/quote/{TICKER}:BVMF
Método: Scraping HTML
Extração: CSS class "YMlKec fxKbKc"
Regex:  r'[\d]+[.,][\d]+'
Cache:  30 minutos
Risco:  frágil (classe CSS pode mudar a qualquer momento)
```

### 11.2 Yahoo Finance (yfinance)

Todos os tickers B3 recebem sufixo `.SA`. Ex: `yfinance.Ticker("BBAS3.SA")`

| Método | Dados | Usado em |
|--------|-------|---------|
| `Ticker.history(period="6mo")` | OHLCV 6 meses | history_fetcher, decision_service |
| `Ticker.history(period="1mo")` | OHLCV 1 mês | decision_service (acum. 30d) |
| `Ticker.dividends` | Série histórica | history_fetcher |
| `Ticker.financials["Net Income"]` | Lucro líquido anual | history_fetcher |
| `Ticker.cashflow` | FCO, CapEx, D&A | buffett_fetcher |
| `Ticker.income_stmt` | Receita, EBIT, Net Income 4a | buffett_fetcher (tendências) |
| `Ticker.balance_sheet` | Dívida, PL, Ativos 4a | buffett_fetcher (tendências) |

### 11.3 StatusInvest — API Não Oficial

| Endpoint | Dados | Rate Limit |
|----------|-------|-----------|
| `/acao/payoutresult?code={t}` | Payout ratio atual | 1.5s |
| `/acao/getdre?code={t}&range.min={y}&range.max={y}` | DRE 10 anos | 1.5s |
| `/acao/getativos?code={t}&range.min={y}&range.max={y}` | Balanço 10 anos | 1.5s |
| `/acao/getfluxocaixa?code={t}&range.min={y}&range.max={y}` | Cashflow 10 anos | 1.5s |

**Headers obrigatórios:**
```python
headers = {
    "User-Agent": "Mozilla/5.0 ...",
    "Accept": "application/json",
    "Referer": "https://statusinvest.com.br/"
}
```

**`all_indicators.json`:** exportado manualmente do StatusInvest, ~615 tickers B3, 36+ indicadores por ação. **Atualização manual periódica.**

### 11.4 B3 — Arquivo de Custódia

```
Local: data/B3/Custodia*.xls (aba única template_operation, colunas A–H)
Leitura: xlrd (custody_repository.read_rows)
Campos: data, corretora, ticker, quantidade, preço médio, total investido (=D*E), retorno, preço venda (H)
Atualização: exportação da B3 + edição manual no Calc + botão ± da Carteira
             (gravação pelo LibreOffice headless, que preserva as fórmulas)
```

---

## 12. Limitações e Considerações Conhecidas

### 11.5 Alertas Visuais no Modal de Tendências Históricas

O modal de Buffett Moat (seção "TENDÊNCIAS HISTÓRICAS") exibe dois tipos de alertas automáticos baseados nos dados do `buffett_moat.trends_values`:

#### Badge de Dados Desatualizados (⚠ vermelho)

Aparece quando o último ano disponível na DRE do StatusInvest (`ext_anos`) está defasado em relação ao ano atual.

```javascript
// Lógica frontend (index.html)
const _anoAtual     = new Date().getFullYear();
const _ultimoAno    = parseInt(anosExib[anosExib.length - 1]);  // último ano disponível
const anosFaltantes = [];
for (let y = _ultimoAno + 1; y < _anoAtual; y++) anosFaltantes.push(String(y));
const dataDesatualizada = anosFaltantes.length > 0;
```

**Threshold:** `ano_atual - ultimo_ano >= 2` — em 2026, dados até 2024 disparam o alerta.

**Visual:**
- Badge vermelho acima da tabela listando os anos faltantes
- Colunas extras no cabeçalho da tabela com o ano em vermelho
- Células das linhas (MB, ML, ROE) preenchidas com `--%` em vermelho/bold
- **Somente** a tabela StatusInvest (MB/ML/ROE) recebe as colunas extras — a tabela "CAIXA/DÍVIDA (yfinance)" **não** é afetada (tem dados próprios e atualizados)

**Como resolver:** `python financials_fetcher.py TICKER --force` + `python valuation_calculator.py TICKER`  
Ou em lote: `python financials_fetcher.py --update` + `python valuation_calculator.py`

**Implementação:** `_buildRowMissing()` — variante de `_buildRow()` que appenda células `--% ` vermelhas para os `anosFaltantes`. As linhas da tabela principal usam `_buildRowMissing()`; as da tabela de caixa usam `_buildRow()` normal.

---

#### Badge de Resultado Não Recorrente (⚠ amarelo)

Aparece quando `buffett_moat.trends_values.resultado_nao_recorrente === true`.

```javascript
const naoRecorrente = tv.resultado_nao_recorrente === true;
```

**Visual:** Badge amarelo com texto explicativo abaixo do título da seção, antes da tabela. Alerta que a margem líquida do último ano é ≥ 1,8× a média dos 4 anos anteriores com receita estagnada, e orienta a verificar eventos tributários/extraordinários.

**Fórmula de detecção:** ver `brain_calculations.md` seção 7.11.

**O que significa na prática:** scores como Piotroski 8/9 e Buffett Moat FORTE podem estar inflados por um único evento irrepetível. O alerta não altera os scores — é informacional para que o usuário investigue antes de tomar decisão.

---

### 12.1 CapEx Total vs. Manutenção

A aplicação usa o **CapEx total** para calcular FCF e Owner Earnings. Para empresas em forte fase de crescimento (ex: WEGE3), o CapEx de expansão é alto — isso **sub-estima** o Owner Earnings e pode gerar score de qualidade injustamente baixo.

**Impacto estimado:** até 17% de distorção negativa em empresas de alto crescimento.

### 12.2 Moat por Proxies Financeiros

O Buffett Moat Score mede **sintomas financeiros de moat** (altas margens, ROE elevado), mas não a causa estrutural. Os verdadeiros moats (switching costs, network effects, intangibles, cost advantages) não são capturados.

### 12.3 Fonte Única de Dados Fundamentalistas

`all_indicators.json` vem exclusivamente do StatusInvest. Sem cross-validação. Verificar valores outliers no Screening.

### 12.4 Setores Financeiros — Critérios Diferentes

Bancos e seguradoras têm alta alavancagem estrutural. Dois critérios são isentos:
- `liquidez_corrente_ok`: inaplicável (depósitos > ativo circulante por design)
- `passivo_ativo_ok`: inaplicável (alavancagem 10-20x é normal e regulada)

**Identificação:** `FINANCIAL_PL_ATIVO_MAX = 0.20` — se PL/Ativo ≤ 20%, tratado como financeira.

### 12.5 Sem Testes sobre Lógica de Negócio

Existe `test_price_service.py`, mas **não há testes cobrindo:**
- Cálculo dos 21 critérios
- Buffett Moat Score
- Piotroski F-Score
- Lógica de medalhas

Mudanças em `valuation_calculator.py` podem introduzir regressões silenciosas.

### 12.6 Frágil Dependência do Google Finance

O scraping depende da CSS class `YMlKec fxKbKc` que pode mudar sem aviso. Se mudar, a coleta de preços para completamente. Verificar logs do `PriceService` regularmente.
