# Plano Mestre de Implementação Detalhado — Evolução YFinance B3

> **Documento Canônico de Engenharia & Finanças Quantitativas (Instância Final — Etapa 6: Agente Juiz Supremo)**
> **Processo Deliberativo:** 2 Revisores Independentes (Etapa 1) → 1 Consolidador de Auditoria (Etapa 2) → 5 Especialistas de Domínio (Etapa 3) → 2 Revisores Convergentes (Etapa 4) → Banca Julgadora de 10 Cadeiras (Etapa 5) → Sentença & Plano Mestre do Juiz (Etapa 6) — **Total: 21 Agentes**.
> **Repositório Alvo:** `/Users/fabiano.cesario/Documents/repo/Yfinance`
> **Invariantes Obrigatórias:** Compatibilidade estrita **Python 3.8+** (`Optional`, `List`, `Dict`, `Tuple`; zero `:=`; zero `match/case`), escrita atômica centralizada em `src/backend/repositories/stock_repository.py`, custódia `.xls` exclusiva via `custody_repository.py`, zero *magic numbers* fora de `src/backend/config/rules.py`, orçamento estrito de colunas em `src/frontend/index.html` (**17 colunas** no Screening e **18 colunas** na Carteira → Ações) e sincronia integral de `src/brain/` (`brain_overview.md`, `brain_architecture.md`, `brain_calculations.md`, `brain_frontend.md`).

---

## Sumário

1. [Seção 1 — Sentença Executiva do Juiz & Placar da Banca de 21 Agentes](#seção-1--sentença-executiva-do-juiz--placar-da-banca-de-21-agentes)
2. [Seção 2 — Matriz de Decisões Judiciais (Emendas Incorporadas vs. Escopo Cortado/Adiado)](#seção-2--matriz-de-decisões-judiciais-emendas-incorporadas-vs-escopo-cortadoadiado)
3. [Seção 3 — Especificação Técnica Consolidada (Fórmulas Finais & Contratos de Dados)](#seção-3--especificação-técnica-consolidada-fórmulas-finais--contratos-de-dados)
4. [Seção 4 — Plano de Implementação Detalhado Etapa por Etapa (Roadmap Executável)](#seção-4--plano-de-implementação-detalhado-etapa-por-etapa-roadmap-executável)
   - [Etapa 1 — Blindagem do Repositório, Concorrência, Cofre Anti-Perda & Quick-Fixes Críticos](#etapa-1--blindagem-do-repositório-concorrência-cofre-anti-perda--quick-fixes-críticos)
   - [Etapa 2 — Saneamento Contábil (`USD→BRL`, `EBITDA/D&A`, Proventos) & Contexto Macro Real](#etapa-2--saneamento-contábil-usdbrl-ebitdada-proventos--contexto-macro-real)
   - [Etapa 3 — Equidade Setorial (`5 Arquétipos`), Preço Justo Real, Reverse DCF & Paridade Live](#etapa-3--equidade-setorial-5-arquétipos-preço-justo-real-reverse-dcf--paridade-live)
   - [Etapa 4 — Visibilidade no Ano Corrente (`TTM` + Trimestrais `1T..4T` / `YTD YoY` Sign-Safe)](#etapa-4--visibilidade-no-ano-corrente-ttm--trimestrais-1t4t--ytd-yoy-sign-safe)
   - [Etapa 5 — Motor de Timing (`IAS 0–100`), Confluência Valor × Momento & Escada de 3 Tranches/DARF](#etapa-5--motor-de-timing-ias-0100-confluência-valor--momento--escada-de-3-tranchesdarf)
   - [Etapa 6 — Evolução Cirúrgica do SPA Vanilla (`index.html`), Relatório PDF & Sincronia `src/brain/`](#etapa-6--evolução-cirúrgica-do-spa-vanilla-indexhtml-relatório-pdf--sincronia-srcbrain)
5. [Seção 5 — Governança Operacional, Limites de APIs Externas, Modo Offline e Guia de Execução por Sprints](#seção-5--governança-operacional-limites-de-apis-externas-modo-offline-e-guia-de-execução-por-sprints)

---

## Seção 1 — Sentença Executiva do Juiz & Placar da Banca de 21 Agentes

### 1.1 Julgamento do Diagnóstico Original (`docs/ESTUDO_ESTRATEGICO_ATIVOS_PRECO_JUSTO_TIMING_IA.md`)

Após auditoria direta no código-fonte (`src/backend/`, `src/frontend/index.html`, `src/brain/`) e cruzamento empírico nos arquivos JSON reais de produção (`src/backend/data/`), **este Juízo confirma em 100% o diagnóstico empírico do Estudo Estratégico sobre as quatro dores estruturais da aplicação atual**:

1. **Congelamento da camada estática frente ao preço ao vivo:** `valuations.json` e `stock_history.json` permanecem estáticos entre execuções manuais enquanto `decision_service.py` atualiza cotações a cada 30 minutos. Isso gera **54/120 ativos (45,0%)** com `p_now_p_min < 1.0`, empurra papéis em colapso para o topo do Screening (`sortCol = 'p_now_p_min' ASC`) e congela 4 dos 21 critérios do `weighted_score` (`dy_ok`, `abaixo_vpa`, `abaixo_target_6pct`, `abaixo_target_8pct`), além de manter o `dcf` estático em `api_server.py:150` (`if entry.get("dcf") is None`).
2. **Compra prematura de "facas caindo":** **57/69 ativos (82,6%)** classificados como `COMPRA` ou `COMPRA_FORTE` operam em `trend == "BAIXA"` (`Close < MA200` e `MA50` descendente em `swing_data.json`), agravado pelo indicador legado de "acumulação silenciosa" (`Close < avg_6m AND Volume < avg_6m`), que confunde sangria por falta de liquidez com absorção institucional.
3. **Distorções severas no Preço Justo (DCF e Bazin) e punição aos setores `BEST`:**
   - `valuation_calculator.py:451` calcula `lpa = price_now / p_l`, fazendo o Valor Intrínseco escalar proporcionalmente à cotação entre exportações de `all_indicators.json` (apesar de `all_indicators.json` já fornecer `lpa` e `vpa` contábeis explícitos em 613/617 ativos) e descontando fluxos em Reais a `DCF_DISCOUNT_RATE = 0.10` nominal (ERP negativo frente à NTN-B `IPCA + ~6,8%`).
   - `history_fetcher.py:179-184` pondera dividendos com `[1, 2, 3, 4, 5]` (60% nos 2 últimos anos), inflando alvos Bazin com distribuições extraordinárias de reservas de 2024–2025 e superciclos (`VULC3` `R$ 46,83`, `UNIP6` `R$ 140,40`, `VALE3` `R$ 119,51`).
   - Bancos, seguradoras e concessões elétricas/saneamento (`BBAS3`, `ITUB4`, `BBSE3`, `EGIE3`, `EQTL3`, `TAEE11`) são avaliados por réguas de indústria manufatureira (`ROIC`, `DL/PL <= 0.5`, `Margem Bruta >= 40%`, `Passivo/Ativo <= 0.40`), enquanto `valuation_calculator.py:557` lê `dividaliquidaebit` (`DL/EBIT`) como se fosse `DL/EBITDA`.
4. **Cegueira ao ano corrente e risco silencioso de perda de histórico:**
   - `valuation_calculator.py:118` usa `int(k)` em `_extract_dre_hist()`, descartando a coluna `"ttm"` já persistida por `financials_fetcher.py:194` (ocultando deteriorações em curso como `BBAS3` ROE `19,1% → 8,7% → 7,98% ttm` e `PETR4` EBITDA `-9,6%`).
   - `stock_repository.py` carece de `threading.RLock` por arquivo, sobrescreve `dre: {}` / `balanco: {}` em falhas parciais de rede e zera JSONs corrompidos via `rebuild_ticker_file()` sem backup prévio; adicionalmente, `decision_service.py:350` grava `decision_stocks.json` com `open(..., "w")` não-atômico.

### 1.2 Principais Correções de Rota Descobertas nas Etapas 1 a 5

Se implementadas literalmente como redigidas no Estudo original — ou mesmo sem os refinamentos cirúrgicos da Banca da Etapa 5 sobre o Charter da Etapa 4 —, as propostas introduziriam **falhas algébricas, contábeis e operacionais graves**. As correções definitivas julgadas procedentes por este Juízo são:

1. **Eliminação total da mistura Real vs. Nominal e do "Crescimento Grátis" (*Free Growth*):** O Estudo misturava `Ke` real (NTN-B) com `g` nominal (`3,5%` / `5,0%`) e `lucros_cagr5` nominal, projetando crescimento positivo sem deduzir reinvestimento (`b = g / ROIIC_real` ou retenção de Basileia `b = g / ROE_real`) e saturando o Reverse DCF para `P/L < 8,2x` por assumir liquidação fictícia de ativos quando `g < 0` ($1 - b > 1$). A especificação final opera **100% em moeda real constante (Equação Exata de Fisher)** com reinvestimento assimétrico $b(g) = \max(0, g / R_{\text{reinv,real}})$.
2. **Descoberta e correção de 4 corrupções graves e inéditas nos dados atuais de produção:**
   - **Mistura cambial `BRL + USD` sem conversão:** `financials_fetcher.py`, `buffett_fetcher.py` e `history_fetcher.py` somam `FCO` em `BRL` (StatusInvest) com `CapEx` em `USD` (`yfinance`), transformando o FCF negativo de `PRIO3` em `+R$ 5,04 bi` e exibindo `VALE3`/`EMBJ3` em dólares crus rotulados como Reais.
   - **Corrupção de `EBITDA` e `D&A` no StatusInvest (`financials_history.json`):** O StatusInvest soma trimestres acumulados YTD em `depreciacao`/`da`, gerando absurdos contábeis reais na base como `EBITDA > Receita Líquida` (`PETR4` 2022: `R$ 824,5 bi` de EBITDA sobre `R$ 641,3 bi` de Receita = `128,6%`!) e `EBITDA < EBIT` em 79 empresas (`ISAE4` ttm: `R$ 3,81 bi < R$ 4,10 bi`).
   - **Corrupção de 92,5% no `payout` e exclusão silenciosa de elétricas clássicas:** `/acao/payoutresult` retorna `None` em 71/120 ativos e valores parciais distorcidos (`ITUB4 = 9,23%`, `SANB11 = 498,9%`), enquanto falhas na série `.dividends` do `yfinance` zeraram anos recentes de `ISAE4` (migração `TRPL4`), `CPFE3` e `CPLE3`, excluindo-as do Screening.
   - **Bomba-relógio de 2027 em `dividend_growing` e regressão de `VULC3` no `TTM`:** Os dividendos extraordinários de reservas de dez/2025 (`Payout > 100%` sem `RNR`, como `ITUB4`, `ITSA4`, `GRND3`, `TIMS3`, `KLBN11`) reprovariam toda a bolsa em `dividend_growing` a partir de jan/2027 se não truncados; paralelamente, inserir `"ttm"` ingenuamente na posição `0` de `_extract_dre_hist()` empurraria `2025` para a média-base e desligaria `resultado_nao_recorrente` justamente em `VULC3`.
3. **Correção da Ponte `EV → Equity Controlador → Ação/Unit` e Fechamento da Partição Setorial:** Multiplicar Equity por `price_export / valormercado` erra entre `-68%` e `+101%` em emissores multi-classe com spread `ON/PN` (`SHUL4`, `IGTI11`, `FESA4`, `PETR4`, `CMIG4`), enquanto subtrair `PNC` pelo valor contábil fixo distorce holdings operacionais (`GOAU4` com `64,5%` de PNC, `KLBN11` com `45,2%`, `SIMH3` com `39,1%`). A ponte definitiva usa quantidade equivalente fundamental `N_eq`, fração patrimonial controladora $\phi_{\text{ctrl}}$ e fator estatutário `k_charter` (resgatando `TFCO4`).
4. **Corte de erros factuais e de *over-engineering*:** Descartada a migração para `Brapi` Free Tier (limite real de `1.000 req/mês`, 1 ativo/chamada, esgotando em ~4h de pregão, e não `15.000 req/dia`), o banco `SQLite` em paralelo como dupla fonte de verdade em tempo de execução (mantido exclusivamente como **artefato frio de exportação/restauração sob demanda** `b3_vault.sqlite`), o ETL completo `COSIF/SUSEP/FRE/VLMO` no caminho crítico e a reconstrução retroativa de múltiplos 5–10a sem histórico de ações ex-tesouraria.

### 1.3 Placar Consolidado da Banca de 10 Cadeiras (Etapa 5 — Total do Processo: 21 Agentes)

| Cadeira da Banca (Etapa 5) | Domínio Auditado | Veredito | Nota | Principais Emendas Incorporadas pelo Juiz |
|----------------------------|------------------|----------|------|-------------------------------------------|
| **Banca 01** | Renda Passiva & Setores `BEST` (Barsi/Bazin) | `APROVADO_COM_EMENDAS` | **7,8 / 10** | Adaptação setorial nos 3 Scores (`weighted_score`, `piotroski`, `buffett_moat`); fechamento de partição para `CSAB4`/`BRGE11`/`Telecom`; guarda `BBAS3` e fim da dupla retenção no Bazin Sustentável; fallback SI para `ISAE4`/`CPFE3`/`CPLE3`; `dividend_growing` truncado; `payout_efetivo`; `div_ref` unificado + cache FIIs; dedup Barsi `ON/PN/UNT`. |
| **Banca 02** | Valuation Intrínseco & Compounders (Buffett/Graham) | `APROVADO_COM_EMENDAS` | **8,2 / 10** | Ponte `N_eq` invariante a preço ON/PN + `k_charter` (`TFCO4`); higienização temporal de `"ttm"` preservando `RNR` em `VULC3` e `LPA_rec` proporcional; DCF Clean-Surplus com `g=0` quando `R_reinv <= Ke_real` e separação CapEx manutenção/expansão; Reverse DCF assimétrico ($b=0$ p/ $g \le 0$); corredor NTN-B anti-403 e `WACC_real` fechado. |
| **Banca 03** | Ativos Cíclicos, Commodities & Normalização IPCA | `APROVADO_COM_EMENDAS` | **7,8 / 10** | Saneamento de `EBITDA` e `D&A` corrompidos do StatusInvest (`PETR4` 2022, `ISAE4`); eliminação do viés procíclico `Margem × Receita_TTM` via guarda de topo de ciclo em moeda real + resgate de holdings puras (`BRAP4` com `Receita == 0`); fração controladora $\phi_{\text{ctrl}}$ para `GOAU4`/`KLBN11`/`SIMH3`; mitigação do efeito-base COVID em `cagr5`. |
| **Banca 04** | Timing Técnico, Fluxo Institucional (`IAS`) & Confluência | `APROVADO_COM_EMENDAS` | **8,4 / 10** | `_split_closed_bars()` contra candle parcial intraday; proteção `H == L` no `CMF_20` e winsorização de volume `3× mediana(63d)` no `UDVR_21`/`OBV_21`; expansão do universo Swing p/ ~135 ativos (`6 workers` às 18:30 BRT); fechamento da partição exaustiva dos Quadrantes (`NEUTRO_AGUARDAR` p/ `MoS 5%–15%` lateral). |
| **Banca 05** | Saúde no Ano Corrente (`TTM`/`ITR`) & Contabilidade | `APROVADO_COM_EMENDAS` | **8,1 / 10** | Máquina de estados algébrica *sign-safe* no `YTD YoY` + filtro de materialidade (`max(|LL_ant|, 1% Rec, 0.5% PL)`); alinhamento por trimestre civil para safras agrícolas (`SMTO3`, `RAIZ4`); fila *round-robin* de 12 ativos/dia c/ janelas CVM; unificação de gates no `BRank` (`penalty >= 0.72`). |
| **Banca 06** | Repositório, Concorrência (`RLock`) & Cofre Anti-Perda | `APROVADO_COM_EMENDAS` | **8,7 / 10** | `_FILE_LOCKS` (`RLock` por chave) + `save_*_batch()`; *Smart Merge* por período com *Split Guard* e *Sanity Gate* (`5%`); snapshots `.json.gz` + `SHA-256` relativos a `PATHS[key]` (100% compatível com `tmp_path` e sem `_schema` em `financials_history`); `b3_vault.sqlite` restrito a exportação/restauração fria sob demanda. |
| **Banca 07** | APIs Externas, Câmbio (`USD→BRL`) & Resiliência Macro | `APROVADO_COM_EMENDAS` | **8,5 / 10** | Rejeição definitiva da `Brapi` Free Tier; detecção determinística `USD→BRL` pela razão `Receita_SI_BRL / Receita_YF` + fallback `BRL=X` anual nos 3 fetchers; coleta BCB SGS (`432`/`433`) + Tesouro IPCA+ com cache de 30 dias contra HTTP 403; correção de `CONSECUTIVE_FAILURES_INVALID` em `stock_validator.py`. |
| **Banca 08** | Carteira, Custódia B3 (`.xls`), FIIs & Fiscal (`DARF`) | `APROVADO_COM_EMENDAS` | **8,6 / 10** | Intocabilidade absoluta do fluxo `.xls` em `custody_repository.py`; paridade estrita em `portfolio_service.py` (`FORA_CRITERIOS`, `dy_real`, `dy_on_cost`, retrocompatibilidade `FLRY3_SNAPSHOT`); cache de 6h p/ FIIs em `dividend_service.py`; Plano de 3 Tranches com separação lote padrão (`100`) / fracionário (`F`) e guarda de isenção `R$ 20.000/mês`. |
| **Banca 09** | Frontend Vanilla SPA (`index.html`), UX & Relatório PDF | `APROVADO_COM_EMENDAS` | **8,5 / 10** | Teto rígido de **17 colunas** no Screening e **18 colunas** na Carteira; ordenação padrão por `entry_priority ASC → unified_rank DESC → p_now_p_min ASC`; toggle `ON` de deduplicação por radical preservando Carteira/Favoritos/Radar; correção de `_decFromVal()` e de `PIOTROSKI_LABELS_LOCAL` no PDF; chaveamento Anual+TTM / Trimestral no Modal. |
| **Banca 10** | Qualidade, Python 3.8+, Schedulers & Suíte `pytest` | `APROVADO_COM_EMENDAS` | **8,8 / 10** | Correção imediata dos 3 testes defasados em `tests/test_swing_service.py`; orquestração de schedulers com `_pipeline_lock` em `api_server.py`; eliminação das 120 chamadas `yfinance` de `_calc_accumulation_30d()` a cada 30m; conformidade estrita Python 3.8+ e cobertura de testes por etapa. |
| **MÉDIA GLOBAL** | **Consenso Deliberativo Final (21 Agentes)** | **HOMOLOGADO** | **8,34 / 10** | **100% das emendas obrigatórias incorporadas nas Seções 3 e 4 deste Plano Mestre.** |

---

## Seção 2 — Matriz de Decisões Judiciais (Emendas Incorporadas vs. Escopo Cortado/Adiado)

### 2.1 Propostas Corrigidas, Refinadas e Incorporadas ao Plano Mestre

| # | Tema / Proposta Original do Estudo | Falha Detectada na Auditoria / Banca | Decisão Judicial Incorporada (Especificação Final) |
|---|------------------------------------|--------------------------------------|----------------------------------------------------|
| **E-01** | `Ke` real via NTN-B (§4.1), Gordon nominal (§4.3) e Reverse DCF misto (§4.4) | Mistura de taxas reais e nominais gera erro de `4–5 p.p./ano`; fallback direto na Selic curta (`15%`) em caso de HTTP 403 do Tesouro salta `Rf_real` para `10,3%` e derruba VIs em `-35%`. | **100% Moeda Real Constante via Fisher Exata** `(1+r_nom)/(1+ipca)-1`. `Rf_real` validado em `[4,0%, 8,5%]`, com cache persistente de 30 dias em `macro_context.json` e fallback amortecido `0.35*fisher(Selic,IPCA) + 0.65*0.065`. |
| **E-02** | DCF 2-estágios sobre Owner Earnings (§4.3/§4.4) | Projetava $g > 0$ sem deduzir reinvestimento (*free growth*); se deduzisse $b = g/\text{ROIIC}$ sobre OE total, descontava CapEx de expansão 2× (`WEGE3`); se `ROIC_real <= Ke_real` (`ALOS3`, `AZZA3`), gerava VI negativo ou infinito. | **DCF Clean-Surplus Fechado:** separa `OE_maint_ps` de CapEx de expansão; aplica $b_t = \text{clamp}(g_t / R_{\text{reinv,real}}, 0, 0.80)$ quando $R_{\text{reinv,real}} > K_{e,\text{real}}$ e trava $g_1=g_2=g_T=0, b=0$ ($\text{VI} = \text{OE}_{\text{maint}} / K_{e,\text{real}} > 0$) quando $R_{\text{reinv,real}} \le K_{e,\text{real}}$. |
| **E-03** | Justified P/VP de Gordon `(ROE - g)/(Ke - g)` para Bancos (§4.3) | `g = 5%` exógeno viola *Clean Surplus* ($g = \text{ROE} \cdot b$) e produz Preço Justo **negativo** quando `ROE < g`. | **Residual Income / Gordon Clean-Surplus 2-Estágios em Moeda Real:** retenção $b = g_{\text{real}} / \text{ROE}_{\text{real}}$; se $\text{ROE}_{\text{real}} \le K_{e,\text{real}}$, $g_{\text{real}} = 0 \implies \text{P/VP}_{\text{justo}} = \max(0.25,\; \text{ROE}_{\text{real}} / K_{e,\text{real}}) > 0$. |
| **E-04** | Classificação de 4/5 Arquétipos Setoriais (`valuation_calculator.py`) | Proxy legado `pl_ativo <= 0.20` premiava empresas quebradas (`PL < 0`) como bancos; regra da Etapa 4 deixava seguradoras com `PL/Ativo >= 0.50` e `ROE < 35%` (`CSAB4`, `BRGE11`, `MERC4`) caírem no DCF industrial e esquecia de adaptar `weighted_score`, `piotroski` e `buffett_moat`. | **Partição Setorial Fechada em 5 Arquétipos** (`FIN_BANCOS_SEG`, `FIN_FEE_HOLDING`, `UTILITIES_CONCESSOES` c/ Telecom, `CICLICAS_COMMODITIES`, `COMPOUNDERS_GERAL`) + adaptação dos **3 Scores** por arquétipo, mantendo `decision_service._is_best()` intocada. |
| **E-05** | Ponte `EV → Equity` e Normalização de Ciclo de 7 anos (§4.3 / Etapa 4) | `price_export / valormercado` erra até `3,16x` em multi-classe (`SHUL4`, `IGTI11`, `PETR4`); `Margem_Aparada × Receita_TTM` compra topo de ciclo (`VALE3`/`PETR4` +77%/+55% em 2022) e quebra em `BRAP4` (`Receita == 0`); `PNC` contábil quebra `GOAU4` (`PNC = 64,5%`). | **Cascata Fundamental `N_eq` + `k_charter` (`TFCO4`) + Fração Controladora $\phi_{\text{ctrl}}$**; em Cíclicas, usa **Guarda Contra-Cíclica de Receita Real** + fallback DDM/Lucro Real p/ holdings sem receita (`BRAP4`) e saneia `EBITDA/D&A` corrompidos do StatusInvest (`PETR4`, `ISAE4`). |
| **E-06** | Bazin Sustentável, `dividend_growing` e `payout` (§3.3 / §4.2) | Inflar dividendos passados por IPCA fazia o Alvo Bazin de `BBAS3` subir mesmo com `ROE_ttm` caindo pela metade; bancos sofriam dupla retenção; extraordinários de dez/2025 quebrariam `dividend_growing` em jan/2027; `/payoutresult` é `None`/corrompido em 92,5% da base; `ISAE4`/`CPFE3`/`CPLE3` têm buracos `0.0` no `yfinance`. | **Bazin Sustentável com Guarda de Deterioração Atual (`BBAS3`)**, sem dupla retenção bancária, teto FCF p/ Telecom (`TIMS3`/`VIVT3`), `dividend_growing` sobre série truncada, `payout_efetivo` calculado internamente, janela exata de `365d` em `dividends_sum_12m` e fallback `/companytickerprovents` p/ elétricas. |
| **E-07** | Reverse DCF `calc_reverse_dcf` e Convergência `0/3..3/3` (§4.4 / §4.5) | Bisseção sem checagem de fronteira retornava `-30%`/`+40%` falsos; aplicar $b = g/r < 0$ saturava todo ativo com `P/L < 8,2x` (`BBAS3`, `PETR4`, `VALE3`) em `-30%`; Pilar 2 bloqueava 35,8% da base com `lucros_cagr5 <= 0` ou `None`; Pilar 3 comparava `EV/EBIT` pré-IR com `1/Ke` pós-IR. | **Reverse DCF Assimétrico ($b=0$ p/ $g \le 0$)** com comutação automática p/ `FCFF_EV` quando `LPA_rec <= 0` ou `DL/VM >= 0.60` e flag `clamped`; Pilar 2 aprova `MoS >= 20%` quando `g_implicito_real <= 0` ou `<= 0.75 * g_bench_real`; Pilar 3 compara rendimentos pós-IR homogêneos (`NOPAT/EV >= WACC_real`). |
| **E-08** | Semáforo Trimestral `YTD YoY` e Gates do `BRank` (§6.3 / §6.4) | `(LL_atual / LL_ant) - 1` invertia sinal quando `LL_ant <= 0` (dobrar prejuízo virava `+100% 🟢`; turnaround virava `-300% 🔴`); gates `0.85 * 0.85 * 0.80 = 0.578` esmagavam bancos (`BPAC11`) e concessões (`EQTL3`). | **Máquina de Estados Sign-Safe** (`TURNAROUND`, `VIRA_PREJUIZO`, `REDUZ_PREJUIZO`, `APROFUNDA_PREJUIZO`) c/ filtro de materialidade e alinhamento por trimestre civil; no `BRank`, `owner_earnings_positivo` vira `Optional[bool]`, FCO bancário é isento e `penalty >= 0.72`. |
| **E-09** | `IAS (0–100)` e Matriz de 4 Quadrantes (§5.1 / §5.2) | Candle intraday parcial corrompia volume/ATR; `H == L` quebrava `CMF_20`; leilões MSCI distorciam `UDVR_21`; `MoS` entre `5%` e `15%` em tendência `LATERAL` ficava órfão sem quadrante. | `_split_closed_bars()` separa barras fechadas EOD do `price_now` intraday; proteção `H == L` e winsorização `3× mediana(63d)`; partição **100% exaustiva em 6 estados operacionais** (`Q3`, `Q2`, `Q4`, `NEUTRO_AGUARDAR`, `Q1_FACA_CAINDO`, `VETO`/`CARO`). |
| **E-10** | Cofre Histórico (`vault_backup_service.py` + `b3_vault.sqlite`) (§7.2) | Banco SQLite vivo em paralelo criaria dupla fonte de verdade desnecessária para ~10 MB de JSONs; adicionar `_schema` em `financials_history.json` ou path fixo quebraria `test_stock_repository_seed.py`. | **JSONs em `stock_repository.py` permanecem Fonte Única da Verdade em runtime** (com `RLock`, *Smart Merge*, *Split Guard*, *Sanity Gate* e snapshots GFS `.json.gz` + `SHA-256` relativos a `PATHS[key]`), enquanto `b3_vault.sqlite` é gerado **exclusivamente como artefato frio portável de exportação/restauração sob demanda**. |

### 2.2 Propostas Cortadas ou Adiadas para Backlog Futuro (Anti-Overengineering)

| Item Cortado / Adiado | Origem no Estudo | Motivo Técnico/Factual da Rejeição ou Adiamento |
|-----------------------|------------------|-------------------------------------------------|
| **Migração do `PriceService` para `Brapi` Free Tier** | §9.2 / §9.3 / Fase 4 | **Cortado definitivamente (erro factual):** o plano gratuito atual da `brapi.dev` limita-se a **1.000 requisições/mês** e **1 ativo por chamada** (sem batch no free tier), esgotando a franquia mensal inteira em ~4 horas de pregão. Mantém-se `Google Finance → fallback yfinance → cache JSON` com batch paralelo. |
| **Banco `SQLite` vivo em paralelo no runtime** | §7.2 | **Substituído por Export Frio Sob Demanda:** manter JSON + SQLite sincronizados a cada escrita criaria risco de divergência (*split-brain*) para uma base total de ~10 MB (~2 MB em `.json.gz`). O `b3_vault.sqlite` entra apenas como serializador de backup frio (`--export-vault` / `GET /api/backup/export`). |
| **ETL CVM Completo (`DFP/ITR/FRE/VLMO` + `COSIF/SUSEP`)** | §8.1 / §8.2 / §9.3 / Fase 4 | **Adiado para Backlog v2.0:** conciliar planos de contas industriais, bancários (`COSIF`), seguradoras (`SUSEP`), desacumular DFC trimestral YTD e mapear `CNPJ → ON/PN/Units` via `FRE` exigiria ~1.500 linhas frágeis fora do caminho crítico de Preço Justo e Timing. |
| **Reconstrução retroativa de múltiplos 5–10a (`EV/EBIT`, `P/VP`)** | §4.5 (Pilar 3) | **Cortado na largada:** `financials_history.json` não possui `divida_liquida` histórica pré-TTM (StatusInvest só preenche no TTM), não há série histórica de ações ex-tesouraria e o `Close` ajustado do `yfinance` desconta dividendos (subestimando múltiplos passados em até `-60%`). Substituído pelo **Pilar 3 Cross-Sectional Pós-IR Ao Vivo**, enquanto o *Smart Merge* acumula snapshots reais daqui para frente. |
| **Beneish M-Score, Sloan Accrual Ratio e Magic Formula dedicada** | §8.4 | **Adiado para Backlog v2.0:** exige contas granulares de recebíveis, depreciação pré-corrupção e ativo diferido não padronizadas em 100% dos setores na base atual; a combinação `FCF/Lucro`, `Owner Earnings`, `resultado_nao_recorrente` e `Pulso do Ano` já cobre 90% da proteção anti-armadilha. |
| **Serviço LLM Runtime (`ai_analyst_service.py` / `litellm`)** | §10.3 | **Fora de escopo (já previsto como futuro no Estudo):** mantém-se o motor 100% determinístico, rápido, auditável, gratuito e sem dependência de chaves de IA em produção. |
| **Adição líquida de novas colunas nas tabelas principais da UI** | §6.4 | **Cortado por ergonomia visual:** as tabelas já operam no limite horizontal de 1080p/1440p (**17 colunas** no Screening, **18 colunas** na Carteira). Novas leituras entram por substituição das 2 colunas legadas de Acumulação no Screening e cards ricos no Modal. |

---

## Seção 3 — Especificação Técnica Consolidada (Fórmulas Finais & Contratos de Dados)

### 3.1 Coerência Monetária Real (Fisher Exata), Câmbio (`USD→BRL`) e Custo de Capital (`Ke_real` e `WACC_real`)

#### 3.1.1 Conversão Real de Fisher e Deflator Acumulado IPCA
Todas as taxas nominais contábeis pós-Lei 9.249/95 (`roe`, `roic`, `lucros_cagr5`, `receitas_cagr5`, `Selic`) devem ser convertidas para **moeda real constante** pela Equação Exata de Fisher:

$$r_{\text{real}} = \text{fisher\_real}(r_{\text{nom}}, \pi) = \frac{1 + r_{\text{nom}}}{1 + \pi} - 1$$

- Para fluxos e séries históricas monetárias anuais ($y \in \{2016 \dots \text{ano\_atual}\}$), aplica-se o fator multiplicativo acumulado do IPCA (série BCB SGS `433`) até a data corrente ($\text{Fator\_IPCA}_{y \to \text{hoje}} \ge 1.0$, nunca divisivo):
  $$X_{y,\text{real}} = X_{y,\text{BRL}} \times \prod_{m \in (y \to \text{hoje})} \left(1 + \frac{\text{IPCA}_m}{100}\right)$$
- Para converter `lucros_cagr5` e `receitas_cagr5` nominais (janela de 5 anos) sem viés da inflação pontual de 12m, utiliza-se a **inflação anualizada composta dos últimos 5 anos** ($\pi_{5a}$ calculada sobre os fatores do IPCA de `macro_context.json`; fallback `MACRO_IPCA_EXP_DEFAULT = 0.0425`):
  $$\text{cagr}_{\text{real}} = \frac{1 + \text{cagr}_{\text{nom}}}{1 + \pi_{5a}} - 1$$

#### 3.1.2 Normalização Cambial Determinística (`USD/EUR → BRL`)
Em `financials_fetcher.py`, `buffett_fetcher.py` e `history_fetcher.py`, demonstrativos do `yfinance` de emissores da B3 que reportam em moeda estrangeira (`VALE3`, `PRIO3`, `EMBJ3`, `SUZB3` quando aplicável) são convertidos para `BRL` exercício a exercício:
1. **Detecção sem depender de `yft.info` (imune a HTTP 429):** Para cada ano $y$ comum entre a DRE/DFC em `BRL` do StatusInvest e `yft.income_stmt` / `yft.cashflow`:
   $$\text{ratio}_y = \frac{\text{Receita\_SI\_BRL}_y}{\text{Total\_Revenue\_YF}_y} \quad \text{ou} \quad \frac{\text{FCO\_SI\_BRL}_y}{\text{Operating\_Cash\_Flow\_YF}_y}$$
   Se a mediana dos $\text{ratio}_y$ válidos (mesmo sinal e denominadores $> 0$) estiver em `[3.0, 8.5]` — **ou** se `fast_info`/`financialCurrency` indicar moeda `!= "BRL"` — marca-se `_fx_converted = True`.
2. **Taxa de conversão por ano/trimestre ($FX_p$):** Usa-se prioritariamente $\text{ratio}_y$ implícito da própria empresa no exercício $y$ (que reflete exatamente o câmbio médio contábil auditado na DFP!) e, nos períodos sem par direto no StatusInvest, a média do câmbio `BRL=X` (ou série PTAX BCB SGS `1`) do respectivo ano/trimestre.

#### 3.1.3 Custo de Capital Próprio Real ($K_{e,\text{real}}$) e `WACC_real` Fechado
1. **Taxa Livre de Risco Real ($R_{f,\text{real}}$) com Corredor Anti-Choque:**
   - Fonte primária (TTL 24h): média das taxas de compra dos títulos `Tesouro IPCA+` (sem juros semestrais) com vencimento entre `hoje + 8 anos` e `hoje + 15 anos` no JSON/CSV público do Tesouro Transparente, validada no corredor `rf_ntnb_real ∈ [0.040, 0.085]`.
   - Fallback 1 (Cache Persistente Anti-WAF/403): último `rf_ntnb_real` válido salvo em `macro_context.json` com idade $\le 30\text{ dias}$.
   - Fallback 2 (Amortecido, nunca Selic curta pura):
     $$R_{f,\text{real,fallback}} = \text{clamp}\Big(0.35 \times \text{fisher\_real}(\text{Selic}, \text{IPCA}_{12m}) + 0.65 \times \text{MACRO\_RF\_REAL\_DEFAULT},\; 0.045,\; 0.080\Big)$$
2. **Custo de Capital Próprio Real por Arquétipo ($K_{e,\text{real}}$):**
   $$K_{e,\text{real}} = \text{clamp}\Big(R_{f,\text{real}} + \beta_{\text{arq}} \times \text{ERP\_BR\_REAL} + \delta_{\text{liq}},\; 0.075,\; 0.165\Big)$$
   Onde `ERP_BR_REAL = 0.0425`, $\beta_{\text{arq}}$ vem de `ARCHETYPE_BETA` (`UTILITIES_CONCESSOES: 0.75`, `FIN_FEE_HOLDING: 0.85`, `COMPOUNDERS_GERAL: 0.95`, `FIN_BANCOS_SEG: 1.05`, `CICLICAS_COMMODITIES: 1.15`) e $\delta_{\text{liq}} = +0.010$ se `liquidezmediadiaria < R$ 2.000.000/dia` (prêmio de iliquidez de small caps; `0.0` caso contrário).
3. **Custo Médio Ponderado de Capital Real (`calc_wacc_real`):**
   - Peso da dívida travado contra distorção de insolvência:
     $$w_d = \text{clamp}\left(\frac{\max(0.0, \text{DL}_{\text{ttm}})}{\max(0.0, \text{DL}_{\text{ttm}}) + \text{VM}_{\text{live}}},\; 0.0,\; 0.50\right), \qquad w_e = 1.0 - w_d$$
   - Escudo fiscal: $\tau = 0.34$ **somente se** $\text{EBIT}_{\text{ttm}} > 0$ **e** $\text{LPA}_{\text{econ}} > 0$; caso contrário $\tau = 0.0$.
   - Custo da dívida real pós-IR: $K_{d,\text{real,pós-IR}} = \max\!\big(R_{f,\text{real}} \cdot (1 - \tau),\; (R_{f,\text{real}} + s_{\text{crédito}}) \cdot (1 - \tau)\big)$, onde $s_{\text{crédito}} = 0.015$ (+ `0.015` de *step-up* se $\text{DL}/\text{EBITDA}_{\text{econ}} > 3.5$ ou $\text{EBIT}_{\text{ttm}} \le 0$).
   - Piso de segurança: $\text{WACC}_{\text{real}} = \max\!\big(R_{f,\text{real}} + 0.015,\; w_e K_{e,\text{real}} + w_d K_{d,\text{real,pós-IR}}\big)$.

---

### 3.2 Partição Exaustiva dos 5 Arquétipos Setoriais & Adaptação dos Scores (`BEST`)

A função pura `classify_sector_archetype(sector_info: dict, indicators: dict, financials_hist: Optional[dict] = None) -> str` em `valuation_calculator.py` substitui integralmente `_is_financial = pl_ativo <= 0.20` (mantendo `decision_service._is_best(sector_info)` **100% inalterada** para preservar os testes de `test_sector_lookup.py` e o filtro `BEST` da UI):

| Ordem | Arquétipo | Regra Determinística de Classificação (Partição Fechada nos 617 Ativos) | Exemplos Reais na Base |
|-------|-----------|-------------------------------------------------------------------------|------------------------|
| **1** | `FIN_FEE_HOLDING` | (a) `segmento in ("Corretoras de Seguros", "Gestão de Recursos e Investimentos", "Serviços Financeiros Diversos")`; **OU** (b) `segmento == "Bancos"` com `pl_ativo >= 0.50` (holdings bancárias puras); **OU** (c) `segmento in ("Seguradoras", "Resseguradoras")` com `pl_ativo >= 0.45` e `(roe or 0) >= 25.0`; **OU** (d) empresa com `receita_liquida_ttm == 0` em todos os anos da DRE e `pl_ativo >= 0.75` (holdings puras de equivalência patrimonial como `BRAP3`/`BRAP4`). | `B3SA3`, `CXSE3`, `WIZC3`, `BBSE3`, `ITSA4`, `RPAD3`, `BRAP4` |
| **2** | `FIN_BANCOS_SEG` | Todos os demais tickers com `subsetor in ("Intermediários Financeiros", "Previdência e Seguros")` ou `segmento in ("Bancos", "Soc. Crédito e Financiamento", "Seguradoras", "Resseguradoras")` — **sem buraco de `PL/Ativo`** (captura 100% de `CSAB3/4`, `BRGE*`, `MERC3/4`, `PSSA3`, `IRBR3`, `ITUB4`, `BBAS3`, `BBDC4`, `SANB11`, `BPAC11`, `ABCB4`). | `ITUB4`, `BBAS3`, `BPAC11`, `PSSA3`, `CSAB4`, `BRGE11`, `ABCB4` |
| **3** | `UTILITIES_CONCESSOES` | `setor in ("Utilidade Pública", "Telecomunicações")` (exceto `"Mídia"/"Publicidade"`) **OU** `segmento in ("Energia Elétrica", "Água e Saneamento", "Gás", "Exploração de Rodovias", "Transporte Ferroviário", "Telecomunicações")`. | `TAEE11`, `EGIE3`, `EQTL3`, `ISAE4`, `CPFE3`, `CPLE3`, `SBSP3`, `SAPR11`, `VIVT3`, `TIMS3` |
| **4** | `CICLICAS_COMMODITIES` | `setor in ("Materiais Básicos", "Petróleo, Gás e Biocombustíveis")` **OU** `subsetor == "Agropecuária"` **OU** `segmento in ("Incorporações", "Açucar e Alcool", "Carnes e Derivados", "Construção Pesada", "Material Rodoviário", "Transporte Aéreo", "Transporte Hidroviário")`. | `VALE3`, `PETR4`, `PRIO3`, `SUZB3`, `KLBN11`, `GGBR4`, `GOAU4`, `UNIP6`, `SMTO3`, `CURY3`, `DIRR3`, `POMO4` |
| **5** | `COMPOUNDERS_GERAL` | Fallback universal para todos os demais setores industriais, saúde, TI, comércio, consumo e shoppings (`Exploração de Imóveis`). | `WEGE3`, `TOTS3`, `RADL3`, `LEVE3`, `VULC3`, `SHUL4`, `TFCO4`, `FLRY3`, `ALOS3` |

#### Adaptação Setorial dos 3 Scores (`weighted_score`, `piotroski`, `buffett_moat` e `is_buffett_seal`)
- **Proteção Universal de Sinal nos Múltiplos e Dívida (todos os arquétipos):**
  - `dl_pl_ok`: exige `dl_pl is not None and dl_pl <= limiar` **E** `(vpa is not None and vpa > 0)` (PL negativo gera `dl_pl < 0` falso-positivo — agora reprova `False`!).
  - `dl_ebitda_ok`: usa `dl_ebitda_real` (calculado sobre `ebitda_saneado > 0`, nunca `dividaliquidaebit` quando `EBITDA` disponível; se `ebitda_saneado <= 0` e `divida_liquida > 0`, reprova `False`!).
  - `p_vp_ok` e `abaixo_vpa`: exigem `vpa is not None and vpa > 0` e `p_vp > 0`.
  - `graham_combo_ok`: exige `p_l > 0` **E** `p_vp > 0` **E** `(p_l * p_vp) <= GRAHAM_COMBO` (impede `(-5) * (-2) = +10 <= 22.5`!).
- **Substituições por Arquétipo (mantendo as mesmas 21 chaves de `flags`, 9 de `piotroski` e 8 de `buffett_moat` para 100% de retrocompatibilidade de JSON e UI):**
  1. Em `FIN_BANCOS_SEG`:
     - `weighted_score`: `roic_ok` avalia `roa >= 1.0%` (bancos) ou `roe >= 15.0%` (seguradoras); `margem_ebit_ok` avalia `margem_liq >= 12.0%`; `dl_pl_ok` e `dl_ebitda_ok` avaliam adequação patrimonial `0.05 <= pl_ativo <= 0.50` e `roe >= 10.0%`; `passivo_ativo_ok` (`pl_ativo >= 0.05`) e `liquidez_corrente_ok` (`roe > 0` e `lpa > 0`) usam solvência bancária.
     - `piotroski`: `P2` avalia `roe > 0` (em vez de `margem_ebit > 0`); `P4` avalia `pl_ativo >= 0.07` (ou `Δpl_ativo >= -0.005`); `P5` avalia `roa >= 1.0%`; `P6` avalia `roe >= 12.0%` e `vpa > 0`; `P7` avalia estabilidade/expansão de `ROE` (`roe_ttm >= 0.90 * roe_med_4a` ou `cagr_l > cagr_r`); `P8` aceita `cagr_r > 0` **ou** crescimento de `PL`/`Lucro` em 5a (`> 0`).
     - `buffett_moat`: `moat_margem_bruta` (2 pts) avalia `roa >= 1.3%` (ou `roe >= 18%` c/ `pl_ativo >= 0.07`); `moat_roic` (1 pt) avalia `roa >= 1.5%` (ou `roe >= 20%`); `moat_baixa_divida` (1 pt) avalia `pl_ativo >= 0.08`; `is_buffett_seal` dispensa `fcf_quality_ok` / `oe_positivo` industriais e exige `moat_score >= 7 and roe >= 18.0 and dividend_growing`.
  2. Em `FIN_FEE_HOLDING` (`BBSE3`, `CXSE3`, `ITSA4`, `B3SA3`, `BRAP4`):
     - Quando `margembruta` / `margemebit` / `receitas_cagr5` forem `None` ou `0` (contabilidade por equivalência patrimonial MEP), `margem_ebit_ok` usa `roe >= 15%`, `roic_ok` usa `roic >= 10%` ou `roe >= 15%`, `cagr_receita_ok` / `P8` / `moat_receita_crescendo` usam `cagr_lucro >= 5%` (ou crescimento de dividendos 5a), `moat_margem_bruta` usa `roe >= 25%` e `pl_ativo >= 0.45`, e `payout_ok` aceita `40% <= payout_efetivo <= 95%`.
  3. Em `UTILITIES_CONCESSOES` (`TAEE11`, `EGIE3`, `EQTL3`, `SBSP3`, `SAPR11`, `VIVT3`, `TIMS3`):
     - `dl_ebitda_ok` aceita `dl_ebitda_real <= 4.0` (`UTILITIES_DL_EBITDA_MAX = 4.0`); `dl_pl_ok` aceita `dl_pl <= 2.2`; `passivo_ativo_ok` aceita `<= 0.80`; `liquidez_corrente_ok` aceita `>= 1.0`; `payout_ok` aceita `40% <= payout_efetivo <= 95%`.
     - No `piotroski`: `P4` aceita `dl_ebitda_real <= 3.5` (ou `Δdl_ebitda <= 0`); `P5` aceita `liq_corrente >= 1.0`; `P6` aceita `passivo_ativo <= 0.75`. No `buffett_moat`: `moat_baixa_divida` aceita `dl_ebitda_real <= 3.0`, e `moat_margem_bruta` aceita `margem_bruta >= 35%` **ou** `margem_ebitda_saneada >= 45%` (padrão de transmissoras/saneamento).

---

### 3.3 Saneamento de `EBITDA/D&A`, Detector `RNR` c/ `TTM` e Ponte `EV → Controlador → Ação/Unit`

#### 3.3.1 Saneamento Anti-Corrupção de `EBITDA` e `D&A` (`sanitize_ebitda_and_da`)
Para eliminar o bug em que o StatusInvest soma trimestres YTD em `depreciacao`/`da` (`PETR4` 2022 EBITDA `128,6%` da receita; `ISAE4` EBITDA `< EBIT`):
1. Para cada período $p \in \text{anos} \cup \{\text{"ttm"}\}$:
   - Prioriza `da_yf_brl[p]` (convertido p/ BRL) quando disponível e $> 0$.
   - Caso contrário, lê `da_si = abs(dre.depreciacao[p] or cf.da[p] or 0)` e `ebitda_si = dre.ebitda[p]`.
   - Marca `ebitda_si` como **corrompido** se qualquer invariante contábil falhar:
     (i) `ebit[p] is not None and ebitda_si < ebit[p] * 0.98`; **OU**
     (ii) `receita[p] > 0 and ebitda_si > 0.92 * receita[p]` (exceto transmissoras RAP IFRS 15 onde teto é `0.98 * receita[p]`); **OU**
     (iii) `imob_intang[p] > 0 and (ebitda_si - ebit[p]) > 0.35 * imob_intang[p]`.
   - Se válido: `ebitda_saneado[p] = ebitda_si` e `da_saneada[p] = max(0.0, ebitda_si - ebit[p])`.
   - Se corrompido: `da_fallback = da_yf_brl[p]` se disponível; senão `min(da_si, 0.12 * receita[p], 0.15 * imob_intang[p])` (ou mediana histórica limpa de `da/receita × receita[p]`), resultando em `ebitda_saneado[p] = ebit[p] + max(0.0, da_fallback)`.
2. **`dl_ebitda_real`:** Calculado prioritariamente como `divida_liquida_ttm / ebitda_saneado_ttm` (quando `ebitda_saneado_ttm > 0`), com fallback para `dre.dl_ebitda["ttm"]` apenas se o `ebitda_si["ttm"]` passou na validação contábil, e último fallback para `dividaliquidaebit` (sinalizando `_dl_metric_source = "dl_ebit_fallback"`).

#### 3.3.2 Higienização Temporal de `"ttm"`, Detector `resultado_nao_recorrente` e `LPA_recorrente`
1. **`_extract_dre_hist(dre, metric, include_ttm=True)`:**
   - Extrai anos inteiros ordenados decrescentemente (`["2025", "2024", ...]`).
   - Se `include_ttm=True` e `"ttm"` possuir valor numérico válido **diferente** do último ano fechado (`abs(v_ttm - v_y0) > 1e-6` ou `receita_ttm != receita_y0`), expõe `"ttm"` como período corrente separado.
   - Em `_calc_tendencia()`, se `"ttm"` estiver presente, **substitui** `y0` por `"ttm"` na regressão linear (nunca empilha duas janelas sobrepostas de 12 meses!).
2. **Detector de Spike Não Recorrente (`resultado_nao_recorrente`):**
   Seja `mediana_4a_limpa` a mediana de `margem_liquida` nos anos fechados `y1..y4` (excluindo `ttm` e `y0` quando `ttm` reflete janela móvel sobreposta a `y0`, ou `y1..y4` anteriores ao ano mais recente). Ativa `resultado_nao_recorrente = True` se `mediana_4a_limpa > 0` e ocorrer **qualquer** uma das 3 condições:
   - **(a)** `ml_ttm >= 1.75 * mediana_4a_limpa`; **OU**
   - **(b)** `ml_y0 >= 1.80 * mediana(y1..y4)` **E** `ll_ttm >= 0.80 * ll_y0` *(captura créditos fiscais do exercício anterior ainda carregados no TTM ou na cotação exportada — **preserva `VULC3` 100% ativa!**)*; **OU**
   - **(c)** Em arquétipos não-financeiros (`not FIN_*`), `ebit_ttm > 0` e `ll_ttm > 1.15 * ebit_ttm` com `ml_ttm >= 1.50 * mediana_4a_limpa` *(lucro líquido maior que o próprio EBIT por crédito tributário/financeiro extraordinário)*.
3. **`LPA_recorrente` Imune a Minoritários (`PNC`):**
   $$\text{LPA}_{\text{rec}} = \begin{cases} \text{LPA}_{\text{econ}} \times \min\!\left(1.0,\; \dfrac{\text{mediana\_4a\_limpa}}{\text{ML}_{\text{atual}}}\right), & \text{se } \text{resultado\_nao\_recorrente} \land \text{ML}_{\text{atual}} > 0 \\ \text{LPA}_{\text{econ}}, & \text{caso contrário} \end{cases}$$

#### 3.3.3 Ponte Algébrica `EV → Equity Controlador → Ação/Unit` (`N_eq`, `k_charter` e $\phi_{\text{ctrl}}$)
1. **Ajuste Estatutário de Classe Única com Supervoto Econômico Não Listado (`k_charter` — Caso `TFCO4`):**
   Quando o emissor possui **apenas 1 ticker listado** em `all_indicators.json` (mesmo radical `ticker[:4]`) e `p_ebit > 0`, `(ev_ebit - dividaliquidaebit) > 0`, calcula-se:
   $$k_{\text{charter}} = \frac{\text{p\_ebit}}{\text{ev\_ebit} - \text{dividaliquidaebit}}$$
   Se $k_{\text{charter}} > 1.25$ (ex.: `TFCO4` onde $k_{\text{charter}} = 61,33 / (10,50 - 0,53) = 6,15$), corrige-se a subavaliação artificial por ação ordinária não listada: $\text{LPA}_{\text{econ}} = \text{lpa} \times k_{\text{charter}}$ e $\text{VPA}_{\text{econ}} = \text{vpa} \times k_{\text{charter}}$, com $N_{\text{eq}} = \text{valormercado} / \text{price\_export}$. Para todos os demais ativos, $k_{\text{charter}} = 1.0$, $\text{LPA}_{\text{econ}} = \text{lpa}$ e $\text{VPA}_{\text{econ}} = \text{vpa}$.
2. **Quantidade Equivalente Fundamental ($N_{\text{eq}}$) Imune a Spread `ON/PN` e Paridade Automática de `Units` (`*11`):**
   **É expressamente proibido usar `price_export / valormercado` em emissores multi-classe!** Calcula-se $N_{\text{eq}}$ pela cascata fundamental (que já embute automaticamente o multiplicador exato de `Units` — `KLBN11 = 5×`, `TAEE11 = 3×`, `SANB11 = 2×`, `IGTI11 = 3×` — sem ser contaminada por `SHUL3` vs `SHUL4`):
   1. Se `receita_ttm > 0` e `p_sr > 0` e `price_export > 0`: $N_{\text{eq}} = \dfrac{\text{receita\_ttm}}{\text{price\_export} / \text{p\_sr}}$
   2. Senão, se `ebit_ttm > 0` e `p_ebit > 0` e `price_export > 0`: $N_{\text{eq}} = \dfrac{\text{ebit\_ttm}}{\text{price\_export} / \text{p\_ebit}}$
   3. Senão, se `pl_ctrl > 0` e `vpa_econ > 0`: $N_{\text{eq}} = \dfrac{\text{pl\_ctrl}}{\text{vpa\_econ}}$
   4. Fallback final: $N_{\text{eq}} = \dfrac{\text{valormercado}}{\text{price\_export}}$
3. **Fração Patrimonial Controladora ($\phi_{\text{ctrl}}$ — Proteção `GOAU4`, `KLBN11`, `SIMH3`):**
   Seja $\text{PL}_{\text{cons}}$ o Patrimônio Líquido Consolidado e $\text{PNC} = \max(0.0, \text{participacao\_nao\_controladores})$. Define-se:
   $$\phi_{\text{ctrl}} = \begin{cases} \text{clamp}\!\left(1.0 - \dfrac{\text{PNC}}{\text{PL}_{\text{cons}}},\; 0.15,\; 1.0\right), & \text{se } \text{PL}_{\text{cons}} > 0 \\ 1.0, & \text{caso contrário} \end{cases}$$
   Na conversão de `EV_justo` consolidado para valor por ação/Unit do controlador:
   $$\text{Equity}_{\text{justo,ctrl}} = \max\!\Big(0.0,\; (\text{EV}_{\text{justo,cons}} - \text{DL}_{\text{ttm}}) \times \phi_{\text{ctrl}}\Big), \qquad \text{VI}_{\text{ps}} = \frac{\text{Equity}_{\text{justo,ctrl}}}{N_{\text{eq}}}$$
   *(Isto evita zerar `GOAU4` quando a subsidiária `GGBR4` negocia abaixo de `1,0x VPA` e evita inflar `GOAU4` quando negocia acima de `1,0x VPA`!).*

---

### 3.4 Fórmulas Definitivas dos 5 Motores de Preço Justo, Bazin Sustentável, Reverse DCF e Convergência

#### 3.4.1 Bazin Sustentável (`calc_bazin_sustainable`)
1. **Série Real Recorrente de Dividendos (`5 anos`):** Para cada ano $y \in \{y_{-4} \dots y_0\}$:
   - Corrige pela inflação acumulada: $d_{y,\text{real}} = d_{y,\text{nom}} \times \text{Fator\_IPCA}_{y \to \text{hoje}}$.
   - Calcula a mediana real de 5 anos $m_{5a} = \text{mediana}(d_{y,\text{real}})$ e trunca spikes extraordinários (distribuições de reservas como dez/2025): $d_{y,\text{trunc}} = \min(d_{y,\text{real}},\; 1.40 \times m_{5a})$ quando $m_{5a} > 0$ e $(y \text{ teve payout} > 95\% \text{ ou } \text{RNR})$.
   - Média real aparada/estável: $D_{\text{hist,real}} = 0.50 \times \text{mediana}(d_{\text{trunc}}) + 0.50 \times \text{média}(d_{\text{trunc}})$ *(elimina os pesos procíclicos `[1,2,3,4,5]` para o valuation Bazin, mantendo `avg_dividends_5y` bruto salvo para histórico/retrocompatibilidade)*.
2. **Teto de Capacidade Sustentável de Distribuição ($D_{\text{cap}}$):**
   - **Guarda de Deterioração Presente (Anti-Armadilha `BBAS3`):** Se $\text{ROE}_{\text{atual}} < 0.80 \times \text{ROE}_{\text{med,4a}}$ ou $\text{LPA}_{\text{rec}} < 0.80 \times \text{LPA}_{\text{ciclo,real}}$ ou `current_year_status == "DETERIORANDO"`, a base de lucro trava no presente: $E_{\text{base}} = \max(0.0, \text{LPA}_{\text{rec}})$; senão $E_{\text{base}} = \min(\max(0.0, \text{LPA}_{\text{rec}}),\; E_{\text{ciclo,real}})$ (ou $E_{\text{ciclo,real}}$ em cíclicas saudáveis).
   - **Por Arquétipo (sem dupla retenção):**
     - `FIN_BANCOS_SEG`: $D_{\text{cap}} = \min\!\big(\max(0.0, E_{\text{base}}) \times 0.65,\; \text{VPA}_{\text{econ}} \times \max(0.02,\; \text{ROE}_{\text{base,real}} - g_{\text{sust,real}})\big)$ *(onde $g_{\text{sust,real}} = \min(0.02, 0.25 \cdot \max(0, \text{ROE}_{\text{base,real}}))$ — nunca multiplica `ROE_real` novamente por `0.65`!)*.
     - `FIN_FEE_HOLDING`: $D_{\text{cap}} = \max(0.0, E_{\text{base}}) \times 0.92$.
     - `UTILITIES_CONCESSOES` (incluindo Telecom `TIMS3`/`VIVT3`): se `fcf_lucro_ratio >= 1.15` e `dl_ebitda_real <= 2.5`, permite lastro em caixa real $D_{\text{cap}} = \max(E_{\text{base}} \times 0.90,\; \min(\text{FCF}_{\text{ps}}, E_{\text{base}} \times 1.15))$; caso contrário $D_{\text{cap}} = \max(0.0, E_{\text{base}}) \times 0.85$.
     - `CICLICAS_COMMODITIES`: $D_{\text{cap}} = \max(0.0, E_{\text{ciclo,real,guard}}) \times 0.55$.
     - `COMPOUNDERS_GERAL`: $D_{\text{cap}} = \max(0.0, E_{\text{base}}) \times 0.75$.
3. **Dividendo Sustentável e Alvos Bazin:**
   $$D_{\text{sust}} = \begin{cases} \min(D_{\text{hist,real}},\; D_{\text{cap}}), & \text{se } D_{\text{cap}} > 0 \\ D_{\text{hist,real}} \times 0.50, & \text{se } E_{\text{base}} \le 0 \text{ (empresa em prejuízo corrente)} \end{cases}$$
   - `price_target_6pct = round(D_sust / rules.BASIN_BASE, 2)` (`6%`), `price_target_8pct = round(D_sust / rules.BASIN_MAX, 2)` (`8%`), `price_target_5pct = round(D_sust / rules.BASIN_MIN, 2)` (`5%`). *(Preserva a semântica clássica 6%/8%/5% de Barsi/Bazin sobre o dividendo já purificado em moeda real, enquanto a exigência dinâmica frente à NTN-B entra na Banda de Preço Justo e na Convergência!).*
4. **`payout_efetivo` (Substituto limpo do `/payoutresult` corrompido):**
   Se `LPA_econ > 0` e `div_12m_or_last_year > 0`, calcula-se internamente `payout_calc = round((div_ref_anual / LPA_econ) * 100.0, 2)`. O campo `payout` usa `payout_si` do StatusInvest **apenas** quando `5.0 <= payout_si <= 150.0` e `abs(payout_si - payout_calc) <= 35.0`; caso contrário, assume `payout_calc`!

#### 3.4.2 Os 5 Motores Setoriais de Banda de Preço Justo (`fair_value_band: {floor, base, ceiling}`)
Todos os motores operam **100% em função de fundamentos (invariância estrita a `price_now`: $\partial \text{VI}/\partial P_{\text{atual}} = 0$)** e produzem `base` (`intrinsic_value`), `floor` (cenário conservador: $K_{e,\text{real}} + 1,0\text{ p.p.}$ e crescimento reduzido em $30\%$) e `ceiling` (cenário construtivo: $K_{e,\text{real}} - 0,75\text{ p.p.}$, limitado a $1,35 \times \text{base}$):

1. **Motor 1 — `FIN_BANCOS_SEG` (Residual Income / Clean-Surplus 2-Estágios sobre `VPA_econ`):**
   - $\text{ROE}_{\text{ciclo,nom}}$ = média aparada de `roe` (4–7 anos + `ttm`, com peso duplo no presente quando $\text{ROE}_{\text{ttm}} < \text{ROE}_{\text{med}}$); converte-se por $\text{ROE}_{\text{real}} = \text{fisher\_real}(\text{ROE}_{\text{ciclo,nom}}, \pi)$.
   - Se $\text{VPA}_{\text{econ}} \le 0$: retorna `None`.
   - Se $\text{ROE}_{\text{real}} \le K_{e,\text{real}}$: trava $g_1 = g_T = 0, b = 0 \implies \text{VI}_{\text{base}} = \text{VPA}_{\text{econ}} \times \text{clamp}(\text{ROE}_{\text{real}} / K_{e,\text{real}},\; 0.25,\; 1.00) > 0$.
   - Se $\text{ROE}_{\text{real}} > K_{e,\text{real}}$: retenção inicial $b_1 = \text{clamp}(1.0 - \text{payout\_alvo},\; 0.15,\; 0.50)$, $g_1 = \min(0.06,\; b_1 \cdot \text{ROE}_{\text{real}})$, projetando $t=1..10$ anos de *Residual Income* $\text{RI}_t = (\text{ROE}_{t,\text{real}} - K_{e,\text{real}}) \cdot B_{t-1}$ com *fade* linear de $\text{ROE}_t \to \min(\text{ROE}_{\text{real}}, K_{e,\text{real}} + 0.03)$ e $g_T = \min(0.015, K_{e,\text{real}} - 0.03)$:
     $$\text{VI}_{\text{base}} = \text{VPA}_{\text{econ}} + \sum_{t=1}^{10} \frac{\text{RI}_t}{(1 + K_{e,\text{real}})^t} + \frac{\text{RI}_{10}(1 + g_T)}{(K_{e,\text{real}} - g_T)(1 + K_{e,\text{real}})^{10}}$$
2. **Motor 2 — `FIN_FEE_HOLDING` (DDM / FCFE Clean-Surplus 2-Estágios):**
   - Fluxo base $E_0 = \max(\text{LPA}_{\text{rec}}, D_{\text{sust}})$; se $E_0 \le 0$ e $\text{VPA}_{\text{econ}} > 0$ (ex.: holding patrimonial), fallback `0.85 * VPA_econ`.
   - Com $R_{\text{real}} = \max(\text{ROE}_{\text{real}}, K_{e,\text{real}})$, $g_1 = \text{clamp}(\text{cagr\_real},\; 0.0,\; \min(\text{moat\_cap\_real}, 0.60 \cdot R_{\text{real}}))$, $b_t = g_t / R_{\text{real}}$ se $g_t > 0$ senão $0$, descontado a $K_{e,\text{real}}$ com $g_T = 0.015$.
3. **Motor 3 — `UTILITIES_CONCESSOES` (Blend `50% DDM Regulatório + 50% EV/EBITDA Econômico Justo`):**
   - Componente A (`VI_ddm`): fluxo distribuível $D_0 = \max(D_{\text{sust}}, 0.75 \cdot \max(0, \text{LPA}_{\text{rec}}))$ crescendo a $g_1 = \text{clamp}(\text{cagr\_real}, 0.0, 0.04)$ por 5 anos e $g_T = 0.015$ real, descontado a $K_{e,\text{real}}$.
   - Componente B (`VI_ev`): sobre `ebitda_saneado_ttm > 0`, calcula $\text{NOPAT}_{\text{econ}} = (\text{ebitda\_saneado\_ttm} - \text{CapEx}_{\text{manut,reg}}) \times (1 - 0.34)$ (onde $\text{CapEx}_{\text{manut,reg}} = \min(\text{da\_saneada\_ttm},\; |\text{CapEx}_{\text{med,3a}}|)$), obtendo $\text{EV}_{\text{justo}} = \text{NOPAT}_{\text{econ}} / (\text{WACC}_{\text{real}} - 0.015)$ e convertendo para ação/Unit via Ponte $N_{\text{eq}}$ e $\phi_{\text{ctrl}}$. Se `VI_ev > 0`, `VI_base = 0.50 * VI_ddm + 0.50 * VI_ev`; senão `VI_ddm`.
4. **Motor 4 — `CICLICAS_COMMODITIES` (NOPAT de Meio de Ciclo em Moeda Real c/ Guarda Contra-Cíclica):**
   - Converte séries de `receita_liquida` e `ebit` (até `7 anos + ttm`) para `BRL` real constante de hoje.
   - Calcula $\text{EBIT}_{\text{abs,ciclo}}$ = média aparada (descarta mín e máx se $N \ge 5$; mediana se $3 \le N < 5$) de $\text{EBIT}_{y,\text{real}}$, e margem aparada $M_{\text{ebit,ciclo}} = \text{média\_aparada}(\text{EBIT}_y / \text{Receita}_y)$.
   - **Guarda Contra-Cíclica de Receita (`Anti-Peak Guard`):** Se $\text{Receita}_{\text{ttm}} > 1.15 \times \text{Mediana}(\text{Receita}_{\text{real}})$ **e** $\text{Margem\_EBIT}_{\text{ttm}} > M_{\text{ebit,ciclo}}$ **e** o ativo imobilizado+intangível real não cresceu $> 30\%$ em 3 anos, limita $\text{Receita}_{\text{norm}} = 0.50 \cdot \text{Receita}_{\text{ttm}} + 0.50 \cdot \text{Mediana}(\text{Receita}_{\text{real}})$; caso contrário (expansão física real como `PRIO3`), usa $\text{Receita}_{\text{norm}} = \text{Receita}_{\text{ttm}}$.
   - $\text{EBIT}_{\text{norm}} = 0.50 \cdot \text{EBIT}_{\text{abs,ciclo}} + 0.50 \cdot (M_{\text{ebit,ciclo}} \times \text{Receita}_{\text{norm}})$.
   - $\text{NOPAT}_{\text{ciclo}} = \text{EBIT}_{\text{norm}} \times (1 - 0.34)$; $\text{EV}_{\text{justo}} = \text{NOPAT}_{\text{ciclo}} / (\text{WACC}_{\text{real}} - 0.010)$ (com $g_T = 1,0\%$ real e reinvestimento neutro $\text{CapEx}_{\text{manut}} \approx \text{D\&A}$ no ciclo), convertido para $\text{VI}_{\text{base}}$ via $\phi_{\text{ctrl}}$ e $N_{\text{eq}}$.
5. **Motor 5 — `COMPOUNDERS_GERAL` (DCF 2-Estágios Clean-Surplus c/ Separação de CapEx):**
   - Rentabilidade real de reinvestimento: $R_{\text{reinv,real}} = \text{fisher\_real}(\text{roic\_ou\_roe\_med}, \pi)$.
   - Base `OE_maint_ps`:
     - Se $|\text{CapEx}| > \text{D\&A}$ **e** $\text{cagr\_rec\_real} > 0$ **e** $R_{\text{reinv,real}} > K_{e,\text{real}}$: o excesso $|\text{CapEx}| - \text{D\&A}$ é CapEx de expansão (já cobrado via taxa de reinvestimento $b_t$!), logo $\text{OE}_{\text{maint,ps}} = \text{LPA}_{\text{rec}}$ *(evita dupla penalização em `WEGE3`/`RADL3`)*.
     - Se $|\text{CapEx}| > \text{D\&A}$ **e** ($\text{cagr\_rec\_real} \le 0$ ou $R_{\text{reinv,real}} \le K_{e,\text{real}}$): armadilha intensiva em capital; deduz o excesso estrutural $\text{OE}_{\text{maint,ps}} = \max(0.20 \cdot \text{LPA}_{\text{rec}},\; \text{LPA}_{\text{rec}} - \text{excesso\_ps})$.
     - Se $|\text{CapEx}| \le \text{D\&A}$: $\text{CapEx}_{\text{manut}} = \max(|\text{CapEx}|, 0.80 \cdot \text{D\&A})$, logo $\text{OE}_{\text{maint,ps}} = \text{LPA}_{\text{rec}} + (\text{D\&A} - \text{CapEx}_{\text{manut}}) / N_{\text{eq}}$.
   - **Condição de Contorno `ROIC_real <= Ke_real` (`ALOS3`, `AZZA3`, `FIQE3`):** Se $R_{\text{reinv,real}} \le K_{e,\text{real}}$, força $g_1 = g_2 = g_T = 0$ e $b_1 = b_2 = b_T = 0 \implies \text{VI}_{\text{base}} = \text{OE}_{\text{maint,ps}} / K_{e,\text{real}} > 0$.
   - **Crescimento com Criação de Valor ($R_{\text{reinv,real}} > K_{e,\text{real}}$):**
     - $g_1 = \text{clamp}(\text{cagr\_bench\_real},\; 0.0,\; \min(\text{moat\_cap\_real}, 0.80 \cdot R_{\text{reinv,real}}))$; $g_2 = 0.50 \cdot g_1$; $g_T = \min(0.015, g_2)$.
     - $b_1 = g_1 / R_{\text{reinv,real}}$, $b_2 = g_2 / R_{\text{reinv,real}}$, $R_{T,\text{real}} = \min(R_{\text{reinv,real}}, K_{e,\text{real}} + \text{fade\_moat})$ e $b_T = g_T / R_{T,\text{real}}$.
     - Recorrência Clean-Surplus exata ($E_1 = \text{OE}_{\text{maint,ps}}$): para $t=1..10$, $\text{FCF}_t = E_t (1 - b_t)$ e $E_{t+1} = E_t (1 + g_t)$; Valor Terminal no fim do ano 10: $\text{TV}_{10} = \dfrac{E_{11}(1 - b_T)}{K_{e,\text{real}} - g_T}$ *(satisfaz identidade algébrica $\text{PV} \equiv E_1 / K_e$ quando $R = K_e$!)*.

#### 3.4.3 Reverse DCF Monótono Assimétrico (`calc_reverse_dcf`) e Convergência `0/3..3/3`
1. **Formulação Monótona em `[-0.30, +0.40]` Real:**
   - Modo padrão `FCFE`: quando $\text{LPA}_{\text{rec}} > 0$ e $\text{DL}_{\text{ttm}} / \text{VM}_{\text{live}} < 0.60$, busca $g_{\text{imp}} \in [-0.30, +0.40]$ igualando $\text{PV}(g_{\text{imp}}) = P_{\text{atual}}$ com $r_{\text{reinv}} = \max(R_{\text{reinv,real}}, K_{e,\text{real}} + 0.025)$ e **reinvestimento assimétrico**:
     $$b(g) = \begin{cases} \text{clamp}(g / r_{\text{reinv}},\; 0.0,\; 0.85), & \text{se } g > 0 \\ 0.0, & \text{se } g \le 0 \end{cases}$$
     *Prova matemática:* Para $g \le 0$, $b(g)=0 \implies \text{FCF}_t = E_1(1+g)^{t-1}$, que é estritamente crescente em $g$ e atinge $\text{PV}(-0.30) \approx 2,6 \times \text{LPA}_{\text{rec}}$ (eliminando a falsa saturação em `P/L = 8,2x` e revelando $g_{\text{imp,real}} \approx -9,5\%$ para `BBAS3`!). Em $g = 0$, $b(0^+) = 0 = b(0^-)$ (contínua!) e para $g > 0$, $r_{\text{reinv}} > K_{e,\text{real}}$ garante $\partial \text{PV}/\partial g > 0$ em todo o domínio!
   - Modo `FCFF_EV` (alavancadas `DL/VM >= 0.60` ou `LPA_rec <= 0` com `EBIT_ttm > 0`): resolve $\text{PV}_{\text{EV}}(g_{\text{imp}}) = \text{EV}_{\text{live}}$ sobre $\text{NOPAT}_{\text{rec}} = \text{EBIT}_{\text{ttm}}(1 - 0.34)$ descontado a $\text{WACC}_{\text{real}}$. Se $\text{EV}_{\text{live}} \le 0$ ou $\text{NOPAT}_{\text{rec}} \le 0$, retorna `None`.
   - **Checagem Explícita de Fronteira (`clamped`):** Se $P_{\text{atual}} < \text{PV}(-0.30)$, retorna `{"g_implied_real_pct": -30.0, "clamped": "BELOW_MIN", "mode": mode}`; se $P_{\text{atual}} > \text{PV}(+0.40)$, retorna `{"g_implied_real_pct": 40.0, "clamped": "ABOVE_MAX", "mode": mode}`; senão 32 iterações de bisseção com `clamped: None`.
2. **Índice de Convergência de Preço Justo (`0/3` a `3/3`):**
   - **Pilar 1 (Renda Sustentável):** `price_now <= price_target_6pct` (ou, para compounders de baixo payout com `ROIC_real >= Ke_real + 5 p.p.`, `earnings_yield_real >= Ke_real` e `MoS >= 25%`).
   - **Pilar 2 (Intrínseco + Expectativa Implícita):** `margin_of_safety >= 20.0%` **E** (`g_implied_real <= 0.0%` **OU** `g_implied_real <= 0.75 * g_bench_real`), onde `g_bench_real` é limitado por `moat_cap_real` (neutralizando efeito-base COVID de `2020`, como `AZZA3`/`EVEN3`) e usa CAGR real de Receita/EBIT de `financials_history` quando `lucros_cagr5` for `None`.
   - **Pilar 3 (Relativo Cross-Sectional Pós-IR Ao Vivo):**
     - Não-financeiras: $\text{NOPAT}_{\text{rec}} / \text{EV}_{\text{live}} \ge \text{WACC}_{\text{real}}$ **E** múltiplo `EV/EBIT_live` (ou `EV/EBITDA_saneado_live` em concessões) menor ou igual à mediana positiva do arquétipo (deduplicada por radical `ticker[:4]` via maior liquidez).
     - `FIN_BANCOS_SEG` / `FIN_FEE_HOLDING`: $(\text{ROE}_{\text{real,dec}} / \text{p\_vp\_live}) \ge K_{e,\text{real}}$ (ou $\text{LPA}_{\text{rec}} / \text{price\_now} \ge K_{e,\text{real}}$) **E** `p_vp_live` ajustado por ROE abaixo da mediana do arquétipo.

---

### 3.5 Pulso do Ano Corrente (`TTM` + `1T..4T`), Timing (`IAS 0–100` + Quadrantes), `BRank` e Tranches

#### 3.5.1 Máquina de Estados Sign-Safe do Ano Corrente (`calc_current_year_pulse`)
Compara acumulados de trimestres civis equivalentes (`YTD YoY`: ex. soma `1T..3T` do ano corrente vs soma `1T..3T` do ano anterior, e último trimestre isolado `QoQ`/`YoY`; quando `trimestral` ainda não coletado, compara `ttm` vs último ano fechado):
- **Piso de Materialidade ($M_{\text{floor}}$):** $M_{\text{floor}} = \max\!\big(|\text{LL}_{\text{ant}}|,\; 0.01 \times \text{Receita}_{\text{ant}},\; 0.005 \times \max(0, \text{PL}_{\text{atual}}),\; 10^6\big)$.
- **Classificação Algébrica Sem Inversão de Sinal:**
  1. `LL_ant <= 0` e `LL_atual > +0.25 * M_floor` $\implies$ `state = "TURNAROUND"`, `status = "FORTE"` (🟢).
  2. `LL_ant > +0.25 * M_floor` e `LL_atual < 0` $\implies$ `state = "VIRA_PREJUIZO"`, `status = "DETERIORANDO"` (🔴).
  3. `LL_ant <= 0` e `LL_atual <= 0`:
     - Se `LL_atual - LL_ant >= +0.20 * M_floor` $\implies$ `state = "REDUZ_PREJUIZO"`, `status = "ATENCAO"` (🟡).
     - Senão $\implies$ `state = "APROFUNDA_PREJUIZO"`, `status = "DETERIORANDO"` (🔴).
  4. Ambos $> 0$, mas `LL_ant < M_floor` (base muito pequena): usa variação escalada `(LL_atual - LL_ant) / M_floor` (`state = "BASE_BAIXA"`).
  5. Ambos $\ge M_{\text{floor}}$: $\Delta_{\text{YoY}} = (\text{LL}_{\text{atual}} / \text{LL}_{\text{ant}}) - 1$:
     - `status = "DETERIORANDO"` (🔴) se $\Delta_{\text{YoY}} < -0.25$ **ou** último trimestre isolado em prejuízo relevante **ou** salto de alavancagem $\Delta(\text{DL}/\text{EBITDA}) > +1.0\times$ com $\text{DL}/\text{EBITDA}_{\text{ttm}} > 3.0\times$.
     - `status = "ATENCAO"` (🟡) se $-0.25 \le \Delta_{\text{YoY}} < -0.05$ (ou último tri caindo $> 20\%$ com YTD positivo).
     - `status = "FORTE"` (🟢) se $\Delta_{\text{YoY}} \ge -0.05$ com margens estáveis/expandindo.

#### 3.5.2 `BRank` (`_calc_unified_rank`) com Cap de Penalidades e Tri-State
- Mantém os pesos canônicos (`0.30 * score_n + 0.20 * moat_n + 0.20 * pio_n + 0.15 * dy_n + 0.10 * fcf_n + 0.05 * payout_n`), com ajustes setoriais limpos:
  - Em `FIN_BANCOS_SEG` e `FIN_FEE_HOLDING` sem DFC industrial, `fcf_n = min(max(roe / 25.0, 0.0), 1.0)` (não pune bancos com `0.3` nem gate de FCF por expansão da carteira de crédito!).
  - A *tent function* de `payout_n` expande o platô ótimo `1.0` até `85%` (caindo linearmente até `105%`) para `UTILITIES_CONCESSOES` e `FIN_FEE_HOLDING`.
- **Gates Multiplicativos Unificados (Teto de Penalidade Combinada):**
  - `cash_gate`: dispara `0.85` se (`owner_earnings_positivo is False` — **nunca** quando `is None`! — **ou** `fcf_lucro_ratio < 0`), **exceto** em `FIN_BANCOS_SEG` (isento) e em `UTILITIES_CONCESSOES` com `fco > 0` e `dl_ebitda_real <= 4.0` (onde `cash_gate = 0.92`, não esmagando ciclo contratual de CapEx de `SBSP3`/`EQTL3`).
  - `pulse_gate`: dispara `0.85` se `current_year_status == "DETERIORANDO"` (e `0.92` se `resultado_nao_recorrente is True` sem ajuste prévio).
  - **Piso Anti-Colapso:** `penalty = max(rules.BRANK_MIN_PENALTY_MULT, cash_gate * pulse_gate)` onde `BRANK_MIN_PENALTY_MULT = 0.72` (máximo de `-28%`, eliminando o esmagamento de `-42,2%`).

#### 3.5.3 Institutional Accumulation Score (`IAS 0–100`) e Partição Exaustiva dos Quadrantes
1. **Separação de Barras Fechadas (`_split_closed_bars`):** Se o último timestamp de `hist` corresponder à data corrente em `America/Sao_Paulo` e o horário local for `< 18:15`, o último candle (pregão em aberto) é separado como `intraday_bar`, calculando `IAS`, `ATR`, `MA20/50/200`, `OBV` e `CMF` estritamente sobre `closed_bars`!
2. **Cálculo do `IAS (0–100)` com Winsorização de Volume:**
   - Volumes diários winsorizados em $V^*_t = \min(V_t,\; 3.0 \times \text{mediana}(V_{63d}))$ (remove distorção de leilões MSCI/Ibov).
   - **Bloco 1 — `UDVR_21` (`0–30 pts`):** razão $\sum_{\Delta C > 0} V^*_t / \sum_{\Delta C < 0} V^*_t$ em 21 pregões; escala linear de `0.85` (`0 pts`) a `1.30` (`30 pts`).
   - **Bloco 2 — `OBV_21` vs Preço (`0–30 pts`):** `30 pts` se `slope(OBV_21) > 0` com `Close <= 1.05 * SMA_126` (divergência/absorção real); `20 pts` se `slope(OBV_21) > 0` acima da média; `10 pts` se `slope(OBV_21) >= -0.02 * std`.
   - **Bloco 3 — `CMF_20` (`0–20 pts`):** $\text{MFM}_t = 0.0$ se $H_t \le L_t$, senão $\frac{(C_t - L_t) - (H_t - C_t)}{H_t - L_t}$; $\text{CMF}_{20} = \frac{\sum V^*_t \text{MFM}_t}{\sum V^*_t}$ (`0` se $\sum V^*_t \le 0$); escala linear de `-0.10` (`0 pts`) a `+0.15` (`20 pts`).
   - **Bloco 4 — Contração de Volatilidade `ATR_14 / SMA(ATR_14, 60)` (`0–20 pts`):** pontua secagem de oferta quando `ratio < 1.0` fora de queda livre (`Close >= Low_20d * 1.01`), escala linear de `1.05` (`0 pts`) a `0.75` (`20 pts`).
3. **Partição Exaustiva e Determinística Valor × Momento (`classify_entry_quadrant`):**
   Todo ativo recebe **exatamente 1 estado** e `entry_priority` (`1` = melhor prioridade no Screening):
   1. `VETO_FUNDAMENTAL` (`entry_priority = 6`): `current_year_status == "DETERIORANDO"`.
   2. `CARO` (`entry_priority = 5`): `zone == "CARO"` **e** (`margin_of_safety is None` ou `margin_of_safety < 5.0`).
   3. `Q1_FACA_CAINDO` (`entry_priority = 4`): `trend == "BAIXA"` e `price_now < ma20` sem setup qualificado e `ias_score < 55`.
   4. `Q3_GATILHO_IDEAL` (`entry_priority = 1`): (`margin_of_safety >= 15.0` ou `zone in ("COMPRA", "COMPRA_FORTE")`) **E** (`is_setup and grade in ("A", "B")` **ou** (`price_now >= ma20` com `ma20_rising` e `macd_hist > 0`)).
   5. `Q2_ACUMULACAO` (`entry_priority = 2`): (`margin_of_safety >= 20.0` ou `convergence_score >= 2` ou `zone == "COMPRA_FORTE"`) **E** (`ias_score >= 55` ou `rsi_bull_div` ou `trend != "BAIXA"`).
   6. `Q4_TENDENCIA` (`entry_priority = 3`): (`margin_of_safety >= 5.0` ou `zone in ("COMPRA", "COMPRA_FORTE", "MONITORAR")`) **E** `ma20 > ma50` com `trend == "ALTA"`.
   7. `NEUTRO_AGUARDAR` (`entry_priority = 4`): todos os demais casos intermediários (ex.: `MONITORAR` ou `MoS 5%–15%` lateral com `IAS < 55` — **zero ativos sem classificação!**).

---

### 3.6 Matriz Consolidada de Casos de Borda (*Edge Cases*)

| Caso de Borda | Onde Ocorreria Bug | Tratamento Matemático Exato Implementado |
|---------------|--------------------|------------------------------------------|
| `LPA <= 0` (Prejuízo contábil, ex.: `SIMH3`) | DCF / Reverse DCF / `P/L` / Bazin | `P/L_live = None` (`p_l_ok = False`); Bazin corta `D_sust` em `50%` da mediana real; Valuation e Reverse DCF comutam automaticamente para modo `FCFF_EV` sobre `NOPAT` se `EBIT_ttm > 0`, ou retornam `intrinsic_value = None` limpo se `EBIT_ttm <= 0`. |
| `VPA <= 0` (Patrimônio Líquido negativo, 77 cias na B3) | `_is_financial`, `P/VP`, `DL/PL`, `Graham`, `Residual Income` | Jamais classifica como banco (`classify_sector_archetype` usa taxonomia setorial); `p_vp_ok`, `abaixo_vpa`, `graham_combo_ok` e `dl_pl_ok` retornam `False` obrigatório; Motor 1 retorna `None`. |
| `FCF <= 0` ou `Owner Earnings == None` | `BRank` (`× 0.85` duplo), `DCF`, `Moat` | `owner_earnings_positivo` vira `Optional[bool]` (`None` quando D&A/CapEx ausentes, sem penalizar); `FIN_BANCOS_SEG` é isento de FCO; `UTILITIES_CONCESSOES` com `FCO > 0` usa `0.92`; teto combinado `penalty >= 0.72`. |
| `ROE_real <= Ke_real` ou `ROIC_real <= Ke_real` (`BBAS3`, `ALOS3`, `AZZA3`) | Gordon `P/VP < 0` ou DCF com `b > 100%` / `b < 0` | Trava `g_1 = g_2 = g_T = 0` e `b = 0`: em bancos $\text{VI} = \text{VPA} \times \text{clamp}(\text{ROE}_{\text{real}}/K_{e,\text{real}}, 0.25, 1.0) > 0$; em compounders $\text{VI} = \text{OE}_{\text{maint,ps}} / K_{e,\text{real}} > 0$. |
| Denominador $\le 0$ ou próximo de zero no `YoY` trimestral/TTM | `ZeroDivisionError` ou inversão de sinal (`-50M → -100M = +100%`) | Piso de materialidade $M_{\text{floor}} = \max(|\text{LL}_{\text{ant}}|, 1\%\text{ Rec}, 0,5\%\text{ PL}, 10^6)$ + Máquina de Estados (`TURNAROUND`, `VIRA_PREJUIZO`, `REDUZ_PREJUIZO`, `APROFUNDA_PREJUIZO`). |
| Bancos/Seguradoras/Holdings sem `EBITDA`, `ROIC` ou `Receita` (`ITUB4`, `BBSE3`, `BRAP4`) | Scores travados em `<= 6`, `ZeroDivisionError` em margens cíclicas | Substituição de flags por equivalentes setoriais (`ROA`, `PL/Ativo`, `ROE`) e envio de holdings sem receita operacional (`BRAP4`) para `FIN_FEE_HOLDING` (DDM/Lucro Real). |
| Corrupção de `EBITDA/D&A` no StatusInvest (`PETR4` 2022, `ISAE4`) | `EBITDA > Receita` ou `EBITDA < EBIT`, distorcendo `DL/EBITDA` e `EV/EBITDA` | `sanitize_ebitda_and_da()` detecta violação de invariantes contábeis e reconstrói `ebitda_saneado = ebit + da_validada` (priorizando D&A em BRL do `yfinance`). |
| Splits, Bonificações e Trocas de Ticker (`ISAE4` ex-`TRPL4`, `CPFE3`) | *Smart Merge* mistura bases pré/pós-split; `yfinance` grava `0.0` em dividendos | *Split Guard* detecta razão uniforme `[0.1, 10.0]` (CV `< 3%`) em $\ge 3$ anos comuns, arquiva snapshot pré-split e substitui a série inteira; `history_fetcher` consulta `/companytickerprovents` quando `yfinance` retorna `0.0` em pagadora com `dy > 0`. |
| Multi-Classe (`ON/PN`), `Units` (`*11`), Supervoto (`TFCO4`) e Minoritários (`GOAU4`) | Erro de `-68%` a `+101%` no VI e poluição de classes no Screening | Cascata fundamental `N_eq`, ajuste `k_charter` em classe única listada (`TFCO4`), fração controladora $\phi_{\text{ctrl}}$ (`GOAU4`/`KLBN11`) e `select_canonical_class()` por contexto. |

---

### 3.7 Contratos de Dados (Schemas JSON Retrocompatíveis, `b3_vault.sqlite` & `rules.py`)

#### 3.7.1 `src/backend/data/financials_history.json` (100% compatível com `test_stock_repository_seed.py`)
> **Invariante crítica:** A raiz mantém **exatamente** `["_description", "last_updated", "stocks"]` (sem chave `_schema`, preservando `test_financials_recriado_nao_tem_schema`).

```json
{
  "_description": "Demonstrativos financeiros históricos por ticker...",
  "last_updated": "2026-12-20T18:00:00",
  "stocks": {
    "BBAS3": {
      "ticker": "BBAS3",
      "last_updated": "2026-12-20T18:00:00",
      "_fx_currency_raw": "BRL",
      "_fx_converted": false,
      "dre": {
        "_source": "statusinvest",
        "receita_liquida": {"ttm": 326190000000.0, "2025": 319460000000.0, "2024": 273510000000.0},
        "ebit": {"ttm": 6350000000.0, "2025": 5610000000.0},
        "ebitda": {"ttm": 0.0, "2025": null},
        "ebitda_saneado": {"ttm": null, "2025": null},
        "lucro_liquido": {"ttm": 15710000000.0, "2025": 16780000000.0},
        "roe": {"ttm": 7.98, "2025": 8.67, "2024": 15.83},
        "margem_liquida": {"ttm": 4.82, "2025": 5.25},
        "divida_liquida": {"ttm": null},
        "dl_ebitda": {"ttm": null}
      },
      "balanco": {
        "_source": "statusinvest",
        "ativo_total": {"2025": 2410000000000.0},
        "patrimonio_liquido": {"2025": 193570000000.0},
        "participacao_nao_controladores": {"2025": 4360000000.0}
      },
      "fluxo_caixa": {
        "_source": "statusinvest+yfinance",
        "fco": {"2025": 41200000000.0},
        "capex": {"2025": -7366486000.0},
        "da": {"2025": 4120000000.0},
        "fcf": {"2025": 33833514000.0}
      },
      "trimestral": {
        "_source": "yfinance+statusinvest",
        "last_quarter": "3T2026",
        "quarters": ["3T2026", "2T2026", "1T2026", "4T2025", "3T2025", "2T2025", "1T2025", "4T2024"],
        "dre": {
          "receita_liquida": {"3T2026": 82400000000.0, "3T2025": 79100000000.0},
          "ebit": {"3T2026": 1520000000.0, "3T2025": 3100000000.0},
          "ebitda": {"3T2026": null, "3T2025": null},
          "lucro_liquido": {"3T2026": 3650000000.0, "3T2025": 5120000000.0},
          "margem_liquida": {"3T2026": 4.43, "3T2025": 6.47}
        },
        "balanco": {
          "divida_liquida": {"3T2026": null, "4T2025": null},
          "patrimonio_liquido": {"3T2026": 196800000000.0, "4T2025": 193570000000.0}
        },
        "fluxo_caixa": {
          "fco": {"3T2026": 9100000000.0, "3T2025": 10200000000.0},
          "capex": {"3T2026": -1800000000.0, "3T2025": -1650000000.0}
        }
      }
    }
  }
}
```

#### 3.7.2 `src/backend/data/stock_history.json` (Adições Retrocompatíveis por Ticker)
Mantém todas as chaves existentes (`price_min_6m`, `price_max_6m`, `close_avg_6m`, `volume_avg_6m`, `accumulation_score`, `dividends_per_year`, `years_with_dividends`, `paid_dividends_5_years`, `avg_dividends_5y`, `dividends_sum_12m`, `dividend_growing`, `net_income_per_year`, `years_with_positive_income`, `positive_income_5_years`, `payout`, `buffett_cashflow`, `buffett_trends`) e acrescenta:
- `"dividends_source"`: `"yfinance"` | `"yfinance+statusinvest_fallback"`
- `"payout_source"`: `"statusinvest"` | `"calculated_lpa"` | `null`
- `"fx_converted"`: `bool`
- Em `buffett_cashflow`: `fcf_positivo` e `owner_earnings_positivo` passam a `bool | null` (`None` quando insumo ausente, `False` apenas quando calculado e $\le 0$).

#### 3.7.3 `src/backend/data/macro_context.json` (e espelho em `market_data.json["macro"]`)
```json
{
  "last_updated": "2026-12-20T09:00:00",
  "source_status": "live",
  "selic_annual": 0.1475,
  "ipca_12m": 0.0438,
  "ipca_5y_cagr": 0.0462,
  "rf_ntnb_real": 0.0678,
  "rf_ntnb_source": "tesouro_transparente",
  "rf_ntnb_last_valid_at": "2026-12-20T09:00:00",
  "erp_br_real": 0.0425,
  "ipca_factors_to_today": {
    "2019": 1.4412, "2020": 1.3789, "2021": 1.2528,
    "2022": 1.1843, "2023": 1.1320, "2024": 1.0801,
    "2025": 1.0438, "2026": 1.0000
  }
}
```

#### 3.7.4 `src/backend/data/valuations.json` (Adições Retrocompatíveis por Ticker)
Mantém todos os campos atuais e acrescenta/expande:
```json
{
  "archetype": "FIN_BANCOS_SEG",
  "is_best": true,
  "dividend_sustainable": 1.0240,
  "dy_real": 6.60,
  "dy_12m": 3.54,
  "payout_efetivo": 43.17,
  "fair_value_band": {
    "model": "RESIDUAL_INCOME_2S_REAL",
    "floor": 19.40,
    "base": 23.15,
    "ceiling": 27.80,
    "ke_real_pct": 11.24,
    "wacc_real_pct": null,
    "k_charter": 1.0,
    "ctrl_share": 0.9775
  },
  "dcf": {
    "intrinsic_value": 23.15,
    "margin_of_safety": 32.9,
    "model": "RESIDUAL_INCOME_2S_REAL",
    "lpa": 2.74,
    "lpa_recorrente": 2.74,
    "g1_pct": 0.0,
    "g2_pct": 0.0,
    "ke_real_pct": 11.24,
    "fcf_penalty": 1.0
  },
  "reverse_dcf": {
    "g_implied_real_pct": -9.48,
    "g_benchmark_real_pct": 2.15,
    "mode": "FCFE",
    "clamped": null
  },
  "convergence": {
    "score": 2,
    "max_score": 3,
    "pillars": {
      "renda_sustentavel": true,
      "intrinseco_mos_e_g": true,
      "relativo_pos_ir": false
    }
  },
  "current_year": {
    "status": "DETERIORANDO",
    "state": "CONTRAINDO",
    "period_label": "9M26",
    "lucro_ytd_yoy_pct": -28.4,
    "ebitda_ytd_yoy_pct": null,
    "last_quarter_label": "3T26",
    "last_quarter_yoy_pct": -28.7
  }
}
```

#### 3.7.5 `src/backend/data/swing_data.json` e `src/backend/data/decision_stocks.json`
- **`swing_data.json` (novas chaves por item da lista):** `"last_closed_date": "2026-12-19"`, `"ias_score": 68.5`, `"ias_components": {"udvr": 22.0, "obv": 25.0, "cmf": 11.5, "atr_contraction": 10.0}`, `"ma20": 15.80`, `"ma50": 16.40`, `"ma200": 18.90`, `"ma20_rising": true`, `"macd_hist": 0.0812`, `"atr14": 0.42`, `"atr_weekly": 0.94`, `"rsi_bull_div": true`, `"obv_slope_pos": true`.
- **`decision_stocks.json` (novas chaves por item em `stocks`, mantendo 100% das chaves legadas):** `"archetype"`, `"dividend_sustainable"`, `"dy_12m"`, `"intrinsic_value"`, `"fair_floor"`, `"fair_ceiling"`, `"margin_of_safety"`, `"g_implied_real_pct"`, `"convergence_score"`, `"ias_score"`, `"swing_trend"`, `"swing_setup"`, `"swing_grade"`, `"quadrant"`, `"entry_priority"`, `"current_year_status"`, `"current_year_label"`, `"current_year_yoy_pct"`, `"emitter_code"`, `"is_canonical_class"`, `"sibling_classes"`.

#### 3.7.6 `src/backend/data/backups/vault/b3_vault_YYYY-MM-DD.sqlite` (Schema Frio de Exportação/Restauração)
> Gerado **exclusivamente sob demanda** (`python3 src/backend/repositories/stock_repository.py --export-vault` ou `GET /api/backup/export`) via `sqlite3` nativo do Python, sem qualquer leitura/escrita em runtime normal:

```sql
CREATE TABLE IF NOT EXISTS vault_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS json_blobs (
    repo_key TEXT PRIMARY KEY,          -- 'financials_history', 'history', 'indicators', 'valuations', etc.
    sha256 TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    payload_gzip BLOB NOT NULL          -- restauração fiel bit-a-bit em < 1s
);
CREATE TABLE IF NOT EXISTS financial_facts (
    ticker TEXT NOT NULL,
    granularity TEXT NOT NULL,          -- 'ANNUAL' | 'TTM' | 'QUARTERLY'
    section TEXT NOT NULL,              -- 'dre' | 'balanco' | 'fluxo_caixa'
    metric TEXT NOT NULL,
    period TEXT NOT NULL,               -- '2025' | 'ttm' | '3T2026'
    value REAL,
    PRIMARY KEY (ticker, granularity, section, metric, period)
);
CREATE TABLE IF NOT EXISTS dividend_facts (
    ticker TEXT NOT NULL,
    year TEXT NOT NULL,
    amount_brl REAL NOT NULL,
    source TEXT NOT NULL,
    PRIMARY KEY (ticker, year)
);
```

#### 3.7.7 Novas Constantes Canônicas em `src/backend/config/rules.py`
```python
# --- Macro & Custo de Capital Real (Fisher / NTN-B) ---
MACRO_CACHE_TTL_HOURS     = 24
MACRO_NTNB_CACHE_MAX_DAYS = 30
MACRO_RF_REAL_MIN         = 0.040
MACRO_RF_REAL_MAX         = 0.085
MACRO_RF_REAL_DEFAULT     = 0.065
MACRO_RF_FALLBACK_FLOOR   = 0.045
MACRO_RF_FALLBACK_CEIL    = 0.080
MACRO_IPCA_EXP_DEFAULT    = 0.0425
MACRO_SELIC_DEFAULT       = 0.1375
ERP_BR_REAL               = 0.0425
KE_REAL_MIN               = 0.075
KE_REAL_MAX               = 0.165
SMALL_CAP_LIQ_THRESHOLD   = 2_000_000.0
SMALL_CAP_ILLIQ_PREMIUM   = 0.010
CORP_TAX_RATE_BR          = 0.34
WACC_MAX_DEBT_WEIGHT      = 0.50
WACC_CREDIT_SPREAD_BASE   = 0.015
WACC_CREDIT_SPREAD_STRESS = 0.015
WACC_STRESS_DL_EBITDA     = 3.5
WACC_MIN_SPREAD_OVER_RF   = 0.015

# --- Arquétipos Setoriais & Limiares Adaptados ---
ARCHETYPE_BETA = {
    "UTILITIES_CONCESSOES": 0.75,
    "FIN_FEE_HOLDING":      0.85,
    "COMPOUNDERS_GERAL":    0.95,
    "FIN_BANCOS_SEG":       1.05,
    "CICLICAS_COMMODITIES": 1.15,
}
DCF_REAL_MOAT_CAP = {
    "FORTE":    0.10,
    "MODERADO": 0.065,
    "FRACO":    0.030,
}
DCF_REAL_TERMINAL_GROWTH  = 0.015
DCF_CYCLE_TERMINAL_GROWTH = 0.010
REVERSE_DCF_LO            = -0.30
REVERSE_DCF_HI            = 0.40
REVERSE_DCF_LEVERAGE_FLIP = 0.60

UTILITIES_DL_EBITDA_MAX   = 4.0
UTILITIES_DL_PL_MAX       = 2.2
UTILITIES_PASSIVO_MAX     = 0.80
UTILITIES_LIQ_CORR_MIN    = 1.0
CASH_COW_PAYOUT_MAX       = 95.0
BANK_PL_ATIVO_MIN         = 0.05
BANK_PL_ATIVO_HOLDING_MIN = 0.50
INSURER_ASSET_LIGHT_PL    = 0.45
INSURER_ASSET_LIGHT_ROE   = 25.0
BANK_ROA_MIN              = 1.0
BANK_MOAT_ROA_MIN         = 1.3
CHARTER_K_MIN_THRESHOLD   = 1.25
CTRL_SHARE_FLOOR          = 0.15

# --- Bazin Sustentável, Spike Não Recorrente & BRank ---
BAZIN_SPIKE_TRUNC_MULT    = 1.40
BAZIN_DETERIORATION_RATIO = 0.80
RNR_SPIKE_TTM_MULT        = 1.75
RNR_SPIKE_Y0_MULT         = 1.80
BRANK_CASH_PENALTY        = 0.85
BRANK_UTILITY_CAPEX_PEN   = 0.92
BRANK_PULSE_PENALTY       = 0.85
BRANK_MIN_PENALTY_MULT    = 0.72

# --- Cofre JSON, Smart Merge & Fila Trimestral ---
VAULT_SANITY_MAX_DROP_PCT = 0.05
VAULT_GFS_RECENT_KEEP     = 7
VAULT_GFS_WEEKLY_KEEP     = 4
SPLIT_GUARD_MIN_YEARS     = 3
SPLIT_GUARD_MAX_CV        = 0.03
QUARTERLY_QUEUE_BATCH_DAY = 12
PULSE_YOY_SEVERE_DROP     = -0.25
PULSE_YOY_WARN_DROP       = -0.05

# --- Timing Institucional (IAS), Deduplicação & Tranches ---
SWING_RUN_HOUR_BRT        = 18
SWING_RUN_MINUTE_BRT      = 30
SWING_MAX_WORKERS         = 6
IAS_VOL_WINSOR_MULT       = 3.0
IAS_ACCUMULATION_MIN      = 55.0
CLASS_DEDUP_LIQ_FLOOR     = 1_000_000.0
CLASS_DEDUP_DY_ADV_MIN    = 0.25
POSITION_TARGET_WEIGHTS   = {"CORE": 0.075, "SOLID": 0.050, "CYCLICAL": 0.030}
TRANCHE_SPLITS            = (0.30, 0.40, 0.30)
TRANCHE_ATR_WEEKLY_MULT   = 1.5
```


---

## Seção 4 — Plano de Implementação Detalhado Etapa por Etapa (Roadmap Executável)

```mermaid
flowchart LR
    E1["Etapa 1: Cofre JSON, RLock, Batch, Quick-Fixes e Pytest 100% Verde"] --> E2["Etapa 2: Saneamento Cambial USD-BRL, EBITDA/D&A, Elétricas e Macro Real"]
    E2 --> E3["Etapa 3: 5 Arquétipos BEST, Preço Justo Real, Reverse DCF e Paridade Live"]
    E3 --> E4["Etapa 4: TTM Destravado, Coleta Trimestral 1T..4T e Pulso YoY Sign-Safe"]
    E4 --> E5["Etapa 5: Timing IAS 0-100 EOD, Quadrantes, Dedup Classes e 3 Tranches/DARF"]
    E5 --> E6["Etapa 6: UI Vanilla (17/18 cols), Modal Completo, PDF e Sincronia Brain"]
```

---

### Etapa 1 — Blindagem do Repositório, Concorrência, Cofre Anti-Perda & Quick-Fixes Críticos

#### 1) Objetivo, Escopo e Valor Entregue ao Usuário
Blindar 100% da persistência de dados históricos antes de rodar qualquer nova coleta, eliminar condições de corrida entre threads do Flask e *schedulers*, reduzir ~2,6 GB de escrita repetitiva em lote, corrigir todos os micro-bugs estruturais do código atual (§3.8 do Estudo + auditoria) e colocar ambas as suítes `pytest` (`src/backend/tests` e `tests/`) **100% verdes**. Zero alteração de fórmula de valuation nesta etapa (risco zero de regressão financeira).

#### 2) Pré-requisitos e Dependências
- Repositório no estado atual (`HEAD`) com Python 3.8+ e bibliotecas já instaladas (`flask`, `httpx`, `yfinance`, `numpy`, `pytest`, `xlrd`).
- Nenhuma etapa anterior necessária (Fundação Obrigatória).

#### 3) Arquivos Exatos a Criar / Modificar
| Caminho Relativo | Ação | Funções / Métodos / Estruturas Exatas |
|------------------|------|---------------------------------------|
| `src/backend/config/rules.py` | Modificar | Adicionar constantes `VAULT_SANITY_MAX_DROP_PCT`, `VAULT_GFS_RECENT_KEEP`, `VAULT_GFS_WEEKLY_KEEP`, `SPLIT_GUARD_MIN_YEARS`, `SPLIT_GUARD_MAX_CV`. |
| `src/backend/repositories/stock_repository.py` | Modificar | Adicionar `PATHS["decision_stocks"]`, `PATHS["market_data"]`, `PATHS["favoritos"]`, `PATHS["radar"]`, `PATHS["macro_context"]`; `_FILE_LOCKS` (`Dict[str, threading.RLock]`); `merge_financials_entry()`, `merge_history_entry()`, `_detect_uniform_split()`; `save_valuations_batch()`, `save_history_batch()`, `save_financials_batch()`; `create_vault_snapshot()`, `restore_latest_snapshot()`, `export_cold_vault_sqlite()`, `restore_cold_vault_sqlite()`; migrar `get/save_decision_stocks`, `get/save_market_data`, `get/save_favoritos`, `get/save_radar`. |
| `src/backend/services/decision_service.py` | Modificar | Substituir `_save_decision_stocks()` (`open(..., "w")` nas linhas 338–351) por `repo.save_decision_stocks(entries)`; ajustar `_calc_unified_rank()` para tratar `owner_earnings_positivo is False` explicitamente (não penalizando `None`). |
| `src/backend/services/market_service.py` | Modificar | Substituir escrita/leitura direta em `_MARKET_PATH` por `repo.save_market_data()` / `repo.get_market_data()`. |
| `src/backend/services/stock_validator.py` | Modificar | Na linha 102, respeitar `rules.CONSECUTIVE_FAILURES_INVALID` (`final_is_valid = True` enquanto `consecutive_failures < CONSECUTIVE_FAILURES_INVALID` e `reason != "delisted"`). |
| `src/backend/services/dividend_service.py` | Modificar | Adicionar `rolling_12m_paid(ticker)` e `rolling_12m_paid_many(tickers)` com cache em memória de `DIV_YTD_CACHE_HOURS` (6h). |
| `src/backend/services/portfolio_service.py` | Modificar | Substituir `open(_decision_path)` (linha 181) por `repo.get_decision_stocks()`; corrigir `FORA_CRITERIOS` (linhas 301–306) passando `"dy_real": live_f["dy_real"]` e `owner_earnings_positivo` real; substituir `_fii_dy` sem cache (linhas 339–353) por `dividend_service.rolling_12m_paid_many()`. |
| `src/backend/services/history_fetcher.py` | Modificar | Corrigir janela de 13 meses em `dividends_sum_12m` (linhas 189–193) para corte exato de 365 dias (`cutoff_365d`) compatível com índice tz-aware/naive; usar `save_history_batch()` em `update_all()`. |
| `src/backend/services/buffett_fetcher.py` | Modificar | Em `fetch_cashflow()` (linhas 104–105), retornar `fcf_positivo: (fcf > 0 if fcf is not None else None)` e `owner_earnings_positivo: (owner_earnings > 0 if owner_earnings is not None else None)` (tri-state). |
| `src/backend/api_server.py` | Modificar | Migrar leituras diretas de `decision_stocks.json`, `monitoring_stocks.json`, `favoritos.json` e `radar.json` para `repo.*`; corrigir linha 93 no fallback de `monitoring_stocks` calculando `unified_rank` via `decision_service._calc_unified_rank(fallback_entry)` (em vez de `m.get("rank")`); adicionar `GET /api/backup/export`. |
| `.gitignore` | Modificar | Garantir exclusão de `src/backend/data/backups/` e `*.corrupt.*`. |
| `tests/test_swing_service.py` | Modificar | Atualizar os 3 testes defasados (`test_grade_a_for_strong_pullback`, `test_grade_c_for_weak_setup`, `test_pick_best_setup_drops_low_volatility_setup`) para o contrato atual de `grade_setup(setup, levels, ctx_dict)` e quase-setup (`is_setup == False` com `reject_reason`). |
| `src/backend/tests/test_vault_and_concurrency.py` | Criar | Suíte dedicada ao Cofre JSON, `RLock`, *Smart Merge*, *Split Guard*, *Sanity Gate* e export/restore `b3_vault.sqlite`. |

#### 4) Passo a Passo Técnico de Implementação
1. **Locks Reentrantes por Arquivo (`stock_repository.py`):**
   - Instanciar `_LOCKS_GUARD = threading.Lock()` e `_FILE_LOCKS: Dict[str, threading.RLock] = {}`.
   - Função `_lock_for(path: str) -> threading.RLock`: retorna lock específico do caminho absoluto resolvido (`os.path.abspath(path)`). Todo ciclo `_load_ticker_file -> modify -> _save` executa dentro de `with _lock_for(PATHS[key]):`.
2. **Snapshots `.json.gz` + `SHA-256` Relativos a `PATHS[key]` (Compatibilidade `pytest`):**
   - Diretório do cofre calculado dinamicamente como `vault_dir = os.path.join(os.path.dirname(PATHS[key]), "backups", "vault")`.
   - Antes de gravações em lote (`save_history_batch`, `save_financials_batch`, `save_valuations_batch`), se o arquivo destino existir e tiver `stocks` não-vazio, compactar em `gzip` (`<key>_YYYYMMDD_HHMMSS.json.gz`), gravar hash `SHA-256` e contagem de células preenchidas em `manifest.json`, aplicando retenção GFS (`7` recentes + `4` semanais + `1` trimestral imutável por `YYYY_QN`).
   - Em `_load_ticker_file(key)`: se `_load_or_none(PATHS[key])` falhar ou não tiver `isinstance(data.get("stocks"), dict)`, procurar o último snapshot válido em `vault_dir`:
     - Se existir snapshot com `SHA-256` íntegro: mover o arquivo corrompido para `PATHS[key] + ".corrupt." + ts` e restaurar o snapshot automaticamente!
     - Se **não** existir snapshot (ex.: ambiente limpo ou `tmp_path` de `test_stock_repository_seed.py`): chamar `rebuild_ticker_file(key)` mantendo **exatamente** `SKELETONS[key]` (incluindo `financials_history` **sem** `_schema`!).
3. **Smart Merge por Período + Split Guard + Sanity Gate:**
   - `merge_financials_entry(old_entry, new_entry)`: para cada seção (`dre`, `balanco`, `fluxo_caixa`, `trimestral`) e cada métrica, preserva todas as chaves de anos/trimestres antigos presentes em `old_entry` cujo valor em `new_entry` seja `None` ou ausente; nunca substitui uma seção povoada por `{}`!
   - `merge_history_entry(old_entry, new_entry)`: aplica `_detect_uniform_split(old_divs, new_divs)`: se houver $\ge 3$ anos fechados comuns positivos e o coeficiente de variação das razões `new_divs[y] / old_divs[y]` for `< 0.03` com média fora de `[0.97, 1.03]`, dispara snapshot imediato pré-split e substitui toda a série ajustada; caso contrário, faz merge preservando anos históricos antigos.
   - *Sanity Gate* nos métodos `save_*_batch()`: se o total de pares `(ticker, período)` não-nulos cair mais de `5%` (`VAULT_SANITY_MAX_DROP_PCT`) frente ao estado anterior sem `allow_shrink=True`, aborta o write e levanta `RuntimeError("Sanity Gate abortou regressão de cobertura > 5%")`.
4. **Exportador Frio `b3_vault.sqlite` + Endpoint `GET /api/backup/export`:**
   - Implementar `export_cold_vault_sqlite(output_path)` usando `sqlite3` + `gzip` da stdlib (tabelas da Seção 3.7.6) e CLI `python3 src/backend/repositories/stock_repository.py --export-vault` / `--restore-vault <path>`.
5. **Correção da Janela de 12 Meses em `history_fetcher.py`:**
   ```python
   idx_tz = getattr(dividends.index, "tz", None)
   cutoff_dt = datetime.now(tz=idx_tz) - timedelta(days=365) if idx_tz else datetime.now() - timedelta(days=365)
   recent_divs = dividends[dividends.index >= cutoff_dt].dropna()
   dividends_sum_12m = round(float(recent_divs[recent_divs > 0].sum()), 4)
   ```
6. **Sincronia `src/brain/`:** Atualizar `src/brain/brain_architecture.md` documentando `_FILE_LOCKS`, *Smart Merge*, *Sanity Gate*, `rolling_12m_paid_many` e `GET /api/backup/export`.

#### 5) Migração Segura dos Dados Atuais & Plano de Rollback
- **Antes do primeiro deploy da Etapa 1:** executar `python3 src/backend/repositories/stock_repository.py --snapshot-all` + `--export-vault`, gerando o marco zero imutável `vault_baseline_pre_etapa1.sqlite` e os `.json.gz` de todos os JSONs atuais de `src/backend/data/`.
- **Rollback:** restauração instantânea em `< 1 segundo` via `python3 src/backend/repositories/stock_repository.py --restore-vault <arquivo>` + `git checkout` dos módulos alterados; `Custodia*.xls` permanece 100% intocado.

#### 6) Testes Automatizados Obrigatórios (`pytest`)
- `tests/test_swing_service.py`: higienizar os 3 testes legados para passar 100%.
- `src/backend/tests/test_vault_and_concurrency.py`:
  1. `test_smart_merge_preserves_old_years_on_partial_statusinvest_failure`: simula falha retornando `dre: {}` e `fluxo_caixa` parcial; prova que os 10 anos de DRE existentes permanecem intactos.
  2. `test_split_guard_replaces_series_when_uniform_ratio_detected`: simula desdobramento `1:2` em 4 anos comuns (`razão = 0.50`) e verifica substituição limpa + criação de snapshot pré-split.
  3. `test_sanity_gate_aborts_mass_wipe`: tenta gravar batch com queda de `20%` na cobertura e verifica `RuntimeError` mantendo arquivo original intacto.
  4. `test_corrupt_json_auto_restores_from_vault_when_snapshot_exists`: cria snapshot válido, corrompe o JSON com `"{ invalido"`, lê via `repo.get_financials()` e verifica restauração integral + arquivo `.corrupt.*`.
  5. `test_parallel_threads_rlock_no_lost_updates`: dispara 16 threads concorrentes gravando tickers distintos em `save_valuation` e verifica presença dos 16 tickers sem `JSONDecodeError`.
  6. `test_cold_sqlite_export_and_roundtrip_restore`: exporta `b3_vault.sqlite` em `tmp_path` e restaura em diretório limpo verificando igualdade de `SHA-256`.
  7. `test_stock_validator_requires_3_consecutive_failures_except_delisted`: valida `CONSECUTIVE_FAILURES_INVALID == 3`.
  8. `test_dividends_sum_12m_exact_365_days_excludes_13th_month`: prova que dividendo pago há 380 dias (mesmo mês do ano anterior) fica fora de `dividends_sum_12m`.
  9. `test_tri_state_owner_earnings_none_does_not_penalize_brank`: prova que `owner_earnings_positivo=None` mantém `penalty == 1.0`.

#### 7) Critérios Objetivos de Aceite (*Definition of Done*) e Comandos de Verificação
- **DoD:** Zero leituras/escritas diretas `open(..., "w")` fora dos repositórios; `test_stock_repository_seed.py` 100% intacto e passando; suíte raiz e suíte backend 100% verdes; snapshot baseline criado em `src/backend/data/backups/vault/`.
- **Comandos de verificação:**
  ```bash
  python3 -m pytest src/backend/tests -v
  python3 -m pytest tests -v
  python3 src/backend/repositories/stock_repository.py --export-vault
  ```

---

### Etapa 2 — Saneamento Contábil (`USD→BRL`, `EBITDA/D&A`, Proventos) & Contexto Macro Real

#### 1) Objetivo, Escopo e Valor Entregue ao Usuário
Eliminar as corrupções silenciosas nos dados brutos de entrada antes que cheguem aos modelos de preço justo: (a) converter `CapEx`, `D&A`, `FCO`, `FCF`, `Owner Earnings` e `Net Income` de emissores que reportam em `USD` (`PRIO3`, `VALE3`, `EMBJ3`) para `BRL`; (b) sanear os valores de `EBITDA` e `D&A` corrompidos do StatusInvest (`PETR4`, `ISAE4`, `SUZB3`, `SMTO3`); (c) recuperar pagadoras clássicas excluídas por buracos na série de dividendos do `yfinance` (`ISAE4`, `CPFE3`, `CPLE3`); (d) blindar `dividend_growing` contra a bomba-relógio de dividendos extraordinários de 2025/2027 e calcular `payout_efetivo`; e (e) implantar o contexto macroeconômico real brasileiro (`Selic`, `IPCA` acumulado e `NTN-B` longa com blindagem anti-403).

#### 2) Pré-requisitos e Dependências
- **Etapa 1 concluída** (Cofre JSON, *Smart Merge* e `RLock` ativos para proteger a regravação de `financials_history.json`, `stock_history.json` e `macro_context.json`).

#### 3) Arquivos Exatos a Criar / Modificar
| Caminho Relativo | Ação | Funções / Métodos / Estruturas Exatas |
|------------------|------|---------------------------------------|
| `src/backend/config/rules.py` | Modificar | Adicionar constantes do bloco Macro (`MACRO_*`, `ERP_BR_REAL`, `BAZIN_SPIKE_TRUNC_MULT`). |
| `src/backend/services/fx_sanitizer.py` | Criar | Módulo utilitário enxuto (~110 linhas, Python 3.8+) com `infer_fx_rates_by_year(ticker, si_dre, si_cf, yf_inc, yf_cf)`, `convert_series_to_brl(series_dict, fx_map)` e `sanitize_ebitda_and_da(dre, cf, balanco, yf_da_brl)`. |
| `src/backend/services/financials_fetcher.py` | Modificar | Integrar `fx_sanitizer` em `_fetch_fluxo_caixa()` e `fetch_financials()` para converter `capex`/`fco`/`da` do `yfinance` p/ `BRL` antes de calcular `fcf` e gravar `dre["ebitda_saneado"]`; usar `repo.save_financials_batch()` em `update_all()`. |
| `src/backend/services/buffett_fetcher.py` | Modificar | Em `fetch_cashflow()` e `fetch_trends()`, aplicar `fx_sanitizer` para `VALE3`/`PRIO3`/`EMBJ3` e buscar `D&A` na cascata `["Depreciation And Amortization", "Depreciation Amortization Depletion", "Reconciled Depreciation", "Depreciation"]`. |
| `src/backend/services/history_fetcher.py` | Modificar | (1) Converter `net_income_per_year` p/ `BRL` quando `_fx_converted`; (2) criar `fetch_statusinvest_dividends_fallback(ticker, target_years)` em `/acao/companytickerprovents?ticker={t}&chartProventsType=2` acionado quando `yfinance` retornar `0.0` em ano recente para ativo lucrativo com `indicators["dy"] > 0`; (3) calcular `dividend_growing` sobre dividendos truncados em `1.40 * mediana_5a` (anti-bomba 2027); (4) calcular fallback `payout_efetivo`. |
| `src/backend/services/market_service.py` | Modificar | Adicionar `fetch_macro_context(force=False)` (TTL 24h em `macro_context.json`): busca Selic Meta (BCB SGS `432`), IPCA mensal 84 meses (BCB SGS `433` → `ipca_12m`, `ipca_5y_cagr` e `ipca_factors_to_today`) e taxa real `Tesouro IPCA+` duration 8–15a com validação `[0.040, 0.085]`, cache válido de 30 dias e fallback amortecido; expor `"macro"` no retorno de `market_service.load()` / `fetch()`. |
| `src/backend/tests/test_fx_ebitda_and_macro.py` | Criar | Testes completos de conversão `USD→BRL`, saneamento `EBITDA/D&A`, fallback de proventos de elétricas, `dividend_growing` truncado e corredor anti-choque de NTN-B. |

#### 4) Passo a Passo Técnico de Implementação
1. **Conversão Cambial Determinística (`fx_sanitizer.py`):**
   - Para cada exercício $y$, calcula a razão entre `si_dre["receita_liquida"][y]` (em `BRL`) e `yf_inc["Total Revenue"][y]` (ou `si_cf["fco"][y] / yf_cf["Operating Cash Flow"][y]`). Se a mediana das razões válidas estiver em `[3.0, 8.5]`, converte todos os fluxos monetários do `yfinance` daquele exercício pela razão exata $\text{FX}_y$ (e para anos sem par direto no SI, usa a média anual do histórico `BRL=X`).
   - Também provê um script de migração offline `sanitize_existing_json_currency_and_ebitda()` que repara imediatamente os registros já persistidos em `financials_history.json` e `stock_history.json` usando a razão `fco_si / (fcf_atual - capex_atual)` e `receita_si`, corrigindo `PRIO3` e `VALE3` mesmo sem precisar refazer 600 chamadas HTTP!
2. **Saneamento de `EBITDA` e `D&A` (`sanitize_ebitda_and_da`):**
   - Implementa exatamente as 3 invariantes da Seção 3.3.1: nenhum período pode ter `ebitda_saneado < ebit` (quando `ebit > 0`) nem `ebitda_saneado > 0.92 * receita_liquida` (98% p/ transmissoras RAP). Persiste `dre["ebitda_saneado"]` mantendo `dre["ebitda"]` bruto para auditoria.
3. **Resgate de `ISAE4`, `CPFE3` e `CPLE3` + Blindagem de `dividend_growing`:**
   - Em `history_fetcher.fetch_history(ticker)`: após montar `dividends_per_year` via `yfinance`, se `not paid_dividends_5_years`, consulta `ind = repo.get_indicators_by_ticker(ticker)`. Se `(ind.get("dy") or 0) > 0` e `(ind.get("lpa") or 0) > 0`, chama `fetch_statusinvest_dividends_fallback(ticker, target_years)` e preenche apenas os anos com `0.0` onde o StatusInvest reportar proventos agrupados $> 0$, marcando `"dividends_source": "yfinance+statusinvest_fallback"`.
   - Para `dividend_growing`: calcula `med_5y = median([v for v in dividends_per_year.values() if v > 0])`; constrói `capped = {y: min(v, 1.40 * med_5y) for y, v in dividends_per_year.items()}` e avalia `capped[newest] >= max(capped[prior]) * 0.90`. Assim, os picos extraordinários de dez/2025 (`ITUB4`, `BBSE3`, `GRND3`, `TIMS3`) e de IGP-M 2022 (`TAEE11`) deixam de reprovar pagadoras estruturais crescentes!
4. **Coleta Macro Leve com Blindagem Anti-403 (`market_service.py`):**
   - Endpoint BCB SGS `432` (`https://api.bcb.gov.br/dados/serie/bcdata.sgs.432/dados/ultimos/1?formato=json`, timeout `5s`) e `433` (`ultimos/84`, timeout `5s`).
   - Endpoint JSON/CSV público de taxas do Tesouro Direto (`timeout=6s`): filtra títulos `"Tesouro IPCA+"` sem juros semestrais com vencimento entre `ano_atual + 8` e `ano_atual + 15`. Se falhar (HTTP 403 / timeout) ou sair de `[0.040, 0.085]`, reutiliza `rf_ntnb_real` do `macro_context.json` se `idade <= 30 dias`; senão usa a média ponderada amortecida `clamp(0.35 * fisher_real(selic, ipca_12m) + 0.65 * 0.065, 0.045, 0.080)`.
5. **Sincronia `src/brain/`:** Atualizar `src/brain/brain_architecture.md` e `src/brain/brain_calculations.md` com a normalização cambial, `ebitda_saneado`, fallback de dividendos e coleta macro BCB/NTN-B.

#### 5) Migração Segura dos Dados Atuais & Plano de Rollback
- Antes de rodar o reparo local dos JSONs (`python3 src/backend/services/fx_sanitizer.py --migrate-local`), o repositório dispara `create_vault_snapshot("financials_history")` e `create_vault_snapshot("history")`.
- Caso qualquer anomalia seja observada, `restore_latest_snapshot("financials_history")` e `restore_latest_snapshot("history")` revertem instantaneamente para os dados pré-migração.

#### 6) Testes Automatizados Obrigatórios (`pytest`)
- `src/backend/tests/test_fx_ebitda_and_macro.py`:
  1. `test_prio3_and_vale3_usd_capex_converted_to_brl`: reproduz os números reais de `PRIO3` (`FCO = R$ 8,17 bi`, `CapEx_USD = -US$ 1,65 bi`, `FX = 5,50`) provando que `FCF` passa de `+R$ 5,04 bi` falso para `-R$ 0,90 bi` real em `BRL`, e que `buffett_fetcher` converte `VALE3`/`EMBJ3` para `BRL`.
  2. `test_sanitize_ebitda_fixes_petr4_2022_and_isae4`: testa `PETR4` 2022 (`Receita 641B`, `EBITDA_SI 824B`, `EBIT 294B`) e `ISAE4` (`EBITDA_SI 3.81B < EBIT 4.10B`), garantindo `ebit <= ebitda_saneado <= 0.92 * receita`.
  3. `test_electric_utilities_dividend_fallback_rescues_isae4_cpfe3_cple3`: simula `yfinance` retornando `2024: 0.0` em `ISAE4` com `dy=6.89%` e mocka resposta JSON de `/companytickerprovents`, verificando `paid_dividends_5_years == True`.
  4. `test_dividend_growing_immune_to_2025_extraordinary_reserve_payout`: simula série `[1.00, 1.10, 1.20, 3.50, 1.32]` (spike extraordinário no penúltimo ano e crescimento orgânico no último) e prova `dividend_growing == True`.
  5. `test_macro_ntnb_403_uses_cached_or_damped_rate_never_raw_overnight_selic`: simula HTTP 403 com `Selic=15.0%` e `IPCA=4.25%` sem cache e prova `0.045 <= rf_ntnb_real <= 0.080` (jamais `10.31%`).

#### 7) Critérios Objetivos de Aceite (*Definition of Done*) e Comandos de Verificação
- **DoD:** Zero ocorrências de `ebitda_saneado > receita_liquida` ou `ebitda_saneado < ebit` (p/ `ebit > 0`) nos 410 tickers de `financials_history.json`; `PRIO3` e `VALE3` com fluxos 100% em `BRL`; `macro_context.json` gerado e válido; suítes `pytest` 100% verdes.
- **Comandos de verificação:**
  ```bash
  python3 src/backend/services/fx_sanitizer.py --migrate-local
  python3 -m pytest src/backend/tests -v && python3 -m pytest tests -v
  ```

---

### Etapa 3 — Equidade Setorial (`5 Arquétipos`), Preço Justo Real, Reverse DCF & Paridade Live

#### 1) Objetivo, Escopo e Valor Entregue ao Usuário
Resolver integralmente o **Problema #1 (Preço Justo e Equidade Setorial)**: implantar a partição fechada dos 5 arquétipos setoriais, adaptar `weighted_score`, `piotroski`, `buffett_moat` e `BRank` para que bancos, seguradoras e concessões `BEST` concorram em igualdade técnica, corrigir o bug `lpa = price_now / p_l`, construir a Ponte `EV → Controlador → Ação/Unit` imune a classes (`N_eq`, `k_charter`, $\phi_{\text{ctrl}}$), ativar os 5 motores em moeda real (`Piso | Base | Teto`), o Bazin Sustentável com guarda `BBAS3`, o Reverse DCF monótono, o Índice de Convergência `0/3..3/3` e a **paridade matemática ao vivo** entre Screening, Carteira e Modal.

#### 2) Pré-requisitos e Dependências
- **Etapas 1 e 2 concluídas** (`macro_context.json`, `ebitda_saneado`, `payout_efetivo`, fluxos em `BRL` e Cofre JSON operacionais).

#### 3) Arquivos Exatos a Criar / Modificar
| Caminho Relativo | Ação | Funções / Métodos / Estruturas Exatas |
|------------------|------|---------------------------------------|
| `src/backend/config/rules.py` | Modificar | Adicionar todas as constantes de arquétipos, betas, `WACC`, `DCF_REAL_*`, `REVERSE_DCF_*`, `UTILITIES_*`, `BANK_*`, `CHARTER_K_MIN_THRESHOLD`, `CTRL_SHARE_FLOOR` e `BRANK_*` (Seção 3.7.7). |
| `src/backend/services/valuation_engines.py` | Criar | Módulo puro e determinístico (~380 linhas, Python 3.8+) contendo: `fisher_real()`, `calc_ke_real()`, `calc_wacc_real()`, `compute_equity_bridge()` (`N_eq`, `k_charter`, $\phi_{\text{ctrl}}$), `calc_bazin_sustainable()`, `calc_fair_value_band()` (os 5 motores setoriais da Seção 3.4.2), `calc_reverse_dcf()` e `calc_convergence_index()`. |
| `src/backend/services/valuation_calculator.py` | Modificar | Implementar `classify_sector_archetype()`; adaptar `_calc_weighted_score` / `flags`, `_calc_piotroski()` e `_calc_buffett_moat_score()` por arquétipo + travas de sinal (`vpa > 0`, `p_l > 0`); usar `lpa` e `vpa` contábeis diretos de `indicators`; integrar `valuation_engines`; definir `div_ref = dividend_sustainable or avg_dividends_5y` para `dy_real` (expondo `dy_12m` separado); criar helper puro `refresh_live_valuation_metrics(val, price_now, archetype_medians=None)`; usar `repo.save_valuations_batch()` em `update_all()`. |
| `src/backend/services/decision_service.py` | Modificar | Manter `_is_best()` **intocada**; criar `compute_archetype_medians(valuations_map)` (deduplicada por maior liquidez de `ticker[:4]`); criar `build_unified_rank_input(val, live_metrics, history)` compartilhada; atualizar `_build_entry()` e `_calc_unified_rank()` (cap `penalty >= 0.72`, isenção FCO bancário, `is_buffett_seal` adaptado p/ bancos/holdings). |
| `src/backend/services/portfolio_service.py` | Modificar | Atualizar `_refresh_price_derived(val, price_now)`: usar `div_ref = val.get("dividend_sustainable") if val.get("dividend_sustainable") is not None else val.get("avg_dividends_5y")` *(mantendo 100% de compatibilidade com `FLRY3_SNAPSHOT` em `test_portfolio_price_derived.py`!)*; propagar `div_ref` para `dy_on_cost` (qualificadas e `FORA_CRITERIOS`); usar `build_unified_rank_input()` em `FORA_CRITERIOS`. |
| `src/backend/api_server.py` | Modificar | Em `GET /api/valuation/<ticker>` (linhas 141–162), ler `live_price = repo.get_price(t) or entry.get("price_now")` e sempre aplicar `valuation_calculator.refresh_live_valuation_metrics(entry, live_price)` antes de retornar o JSON (nunca mais devolver `dcf` ou `margin_of_safety` congelados!). |
| `src/backend/tests/test_valuation_calculator.py` | Criar | Suíte completa dos 5 arquétipos, invariância de preço, Ponte `N_eq`/`k_charter`/$\phi_{\text{ctrl}}$, Bazin Sustentável, Reverse DCF monótono, Convergência `0/3..3/3` e paridade ao vivo. |

#### 4) Passo a Passo Técnico de Implementação
1. **Invariância Estrita de Preço no Valuation (`valuation_engines.py`):**
   - `calc_fair_value_band()` recebe apenas fundamentos (`indicators`, `history`, `financials_hist`, `macro_ctx`, `archetype`) — `price_now` **não entra** no cálculo de `floor`, `base` nem `ceiling`! Somente `margin_of_safety`, `calc_reverse_dcf()`, os 4 flags de preço do `weighted_score`, `dy_real`, `zone` e `convergence` recebem `price_now` dentro de `refresh_live_valuation_metrics()`.
2. **Recálculo Ao Vivo de Baixíssimo Custo (`refresh_live_valuation_metrics`):**
   - Executa em `< 0,2 ms` por ativo (em memória, sem I/O): atualiza `price_now`, `dy_real`, `dy_12m`, `p_now_p_min`, `gain_pct_to_target`, `zone`, recalcula os 4 flags dependentes de preço (`dy_ok`, `abaixo_vpa`, `abaixo_target_6pct`, `abaixo_target_8pct` + `p_l_ok`, `p_vp_ok`, `graham_combo_ok` com `p_l_live = price_now / lpa_econ` e `p_vp_live = price_now / vpa_econ`), atualiza `weighted_score`, `dcf.margin_of_safety`, `reverse_dcf` e `convergence`.
   - Chamado de forma idêntica por `decision_service._build_entry()`, `portfolio_service.load()` e `api_server.valuation()`.
3. **Preservação Integral dos Testes Existentes:**
   - Em `portfolio_service._refresh_price_derived(val, price_now)`, quando `val` é um snapshot legado sem `"dividend_sustainable"` (como `FLRY3_SNAPSHOT` em `test_portfolio_price_derived.py`), `div_ref` cai exatamente em `val.get("avg_dividends_5y")`, retornando `dy_real == 5.59`, `p_now_p_min == 1.2739`, `gain_pct == -6.86` e `zone == "MONITORAR"` sem tocar uma única linha do teste existente!
4. **Sincronia `src/brain/`:** Atualizar `src/brain/brain_calculations.md` e `src/brain/brain_overview.md` com as fórmulas dos 5 motores reais, `Ke_real`/`WACC_real`, Bazin Sustentável, Reverse DCF, Convergência `0/3..3/3` e Scores adaptados por arquétipo.

#### 5) Migração Segura dos Dados Atuais & Plano de Rollback
- Executar `python3 src/backend/services/valuation_calculator.py` seguido de `python3 src/backend/services/decision_service.py`: `save_valuations_batch()` cria automaticamente snapshot `.json.gz` do `valuations.json` anterior antes de gravar a nova estrutura retrocompatível.
- Rollback imediato via `restore_latest_snapshot("valuations")` + `decision_service.py`.

#### 6) Testes Automatizados Obrigatórios (`pytest`)
- `src/backend/tests/test_valuation_calculator.py`:
  1. `test_archetype_partition_exhaustive_no_financial_falls_into_compounders`: testa `ITUB4`, `BBAS3`, `CSAB4`, `BRGE11`, `PSSA3` (`FIN_BANCOS_SEG`), `BBSE3`, `CXSE3`, `ITSA4`, `B3SA3`, `BRAP4` (`FIN_FEE_HOLDING`), `TAEE11`, `SBSP3`, `TIMS3`, `VIVT3` (`UTILITIES_CONCESSOES`), `VALE3`, `PETR4`, `GOAU4`, `CURY3` (`CICLICAS_COMMODITIES`), `WEGE3`, `ALOS3`, `VULC3` (`COMPOUNDERS_GERAL`) e empresa industrial com `PL < 0` (`pl_ativo = -0.30` → nunca vira financeira!).
  2. `test_intrinsic_value_strictly_price_invariant_all_5_motors`: varia `price_now` em `-50%` e `+100%` nos 5 motores e verifica `abs(vi_low - vi_high) == 0.0`.
  3. `test_equity_bridge_immune_to_on_pn_spread_and_units_and_tfco4_and_goau4`: prova paridade `KLBN11 == 5 * KLBN4`, imunidade de `SHUL4` ao preço de `SHUL3`, resgate estatutário de `TFCO4` (`k_charter > 1.25`) e não-zeramento de `GOAU4` (`PNC = 64,5%`).
  4. `test_bazin_sustainable_cuts_vulc3_unip6_and_applies_bbas3_deterioration_guard`: prova corte de extraordinários (`VULC3`, `UNIP6`, `GRND3`) e redução do alvo Bazin em `BBAS3` quando `ROE_ttm < 0.80 * ROE_med`.
  5. `test_compounders_clean_surplus_identity_and_low_roic_positive_vi`: prova `PV == OE_maint / Ke` (erro `< 1e-9`) quando `ROIC_real == Ke_real`, e `VI > 0` com `g = 0` quando `ROIC_real <= Ke_real` (`ALOS3`, `AZZA3`).
  6. `test_reverse_dcf_strictly_monotonic_no_false_saturation_below_pl_8`: prova `dPV/dg > 0` em `[-0.30, +0.40]` e `g_implied_real_pct` em torno de `-9%` a `-10%` para `BBAS3` (`clamped is None`).
  7. `test_best_sector_equity_in_scores_and_brank_and_live_parity`: prova que `ITUB4`, `BBSE3` e `TAEE11` atingem `FORTE` nos scores sem perder pontos por `roic=None`/`margembruta=None` e que `/api/decision`, `/api/portfolio` e `/api/valuation/<t>` devolvem `dy_real`, `zone` e `margin_of_safety` idênticos.

#### 7) Critérios Objetivos de Aceite (*Definition of Done*) e Comandos de Verificação
- **DoD:** `test_sector_lookup.py` e `test_portfolio_price_derived.py` 100% verdes sem modificação; `VULC3` e `UNIP6` sem alvos Bazin inflados por reservas; `BBAS3`, `ITUB4`, `BBSE3`, `EGIE3` e `TAEE11` avaliados pelas réguas de seus arquétipos; paridade exata de métricas ao vivo nos 3 endpoints.
- **Comandos de verificação:**
  ```bash
  python3 -m pytest src/backend/tests -v && python3 -m pytest tests -v
  python3 src/backend/services/valuation_calculator.py BBAS3 ITUB4 BBSE3 TAEE11 VALE3 WEGE3 VULC3 TFCO4 SHUL4 GOAU4
  ```


---

### Etapa 4 — Visibilidade no Ano Corrente (`TTM` + Trimestrais `1T..4T` / `YTD YoY` Sign-Safe)

#### 1) Objetivo, Escopo e Valor Entregue ao Usuário
Resolver integralmente o **Problema #3 (Cegueira à deterioração no ano corrente)**: (a) destravar imediatamente a coluna `"ttm"` já existente em `financials_history.json` nas tendências, no detector `resultado_nao_recorrente` (sem regressão em `VULC3`) e nos múltiplos operacionais; (b) coletar os últimos 8–12 trimestres (`1T..4T`) combinando `yfinance` (`quarterly_income_stmt`, `quarterly_balance_sheet`, `quarterly_cashflow` em `BRL`) e StatusInvest em fila *round-robin* suave de `12 ativos/dia` sobre o universo ativo (~135 tickers), sincronizada com as 4 janelas oficiais de ITR/DFP da CVM; e (c) calcular o **Semáforo do Ano Corrente (`Pulso Trimestral`)** com máquina de estados *sign-safe*, travando falsos `COMPRA_FORTE` em empresas que viraram para prejuízo ou colapsaram no trimestre recente.

#### 2) Pré-requisitos e Dependências
- **Etapas 1, 2 e 3 concluídas** (*Smart Merge* preservando trimestres passados, `fx_sanitizer` convertendo trimestrais `USD→BRL` e `BRank` preparado para `current_year_status`).

#### 3) Arquivos Exatos a Criar / Modificar
| Caminho Relativo | Ação | Funções / Métodos / Estruturas Exatas |
|------------------|------|---------------------------------------|
| `src/backend/config/rules.py` | Modificar | Adicionar `RNR_SPIKE_TTM_MULT`, `RNR_SPIKE_Y0_MULT`, `QUARTERLY_QUEUE_BATCH_DAY`, `PULSE_YOY_SEVERE_DROP`, `PULSE_YOY_WARN_DROP`. |
| `src/backend/services/financials_fetcher.py` | Modificar | Criar `_normalize_calendar_quarter_label(dt_or_str)` (`"3T2026"` por trimestre civil, alinhando safras agrícolas como `SMTO3`/`RAIZ4`), `_fetch_quarterly_yf(ticker, fx_map)`, `_fetch_quarterly_si(ticker)` (complemento opcional com *circuit breaker* em HTTP 403/429), `fetch_quarters(ticker)`, `get_quarterly_queue(limit=12)` (priorizando ativos sem `trimestral` ou defasados frente às datas CVM `16/mai`, `16/ago`, `16/nov`, `01/abr`) e flag CLI `--quarters`. |
| `src/backend/services/valuation_calculator.py` | Modificar | Atualizar `_extract_dre_hist(dre, metric, include_ttm=True)` (omitindo `"ttm"` quando idêntico ao último ano fechado e substituindo `y0` por `"ttm"` em `_calc_tendencia()`); atualizar detector `resultado_nao_recorrente` para a regra tripla da Seção 3.3.2 (preservando `VULC3`); implementar `calc_current_year_pulse(financials_hist, history, archetype)` (Seção 3.5.1) gravando `valuation["current_year"]`; atualizar `P1` e `P3` de `_calc_piotroski()` para usar `TTM`/`YTD` quando disponível (eliminando o apagão sazonal de 12–15 meses). |
| `src/backend/services/decision_service.py` | Modificar | Propagar `current_year_status`, `current_year_label` e `current_year_yoy_pct` em `_build_entry()`; aplicar `pulse_gate = 0.85` quando `current_year_status == "DETERIORANDO"` em `_calc_unified_rank()` respeitando o piso `BRANK_MIN_PENALTY_MULT = 0.72`, e rebaixar `COMPRA_FORTE` para `MONITORAR` (com flag `veto_ano_corrente = True`) em deterioração severa. |
| `src/backend/api_server.py` | Modificar | Expor `GET /api/financials/<ticker>` (retornando `dre`, `balanco`, `fluxo_caixa` e `trimestral` do Cofre Local para o chaveamento Anual/Trimestral do Modal) e `POST /api/financials/refresh_quarters` (disparo manual suave da fila). |
| `src/backend/tests/test_current_year_pulse.py` | Criar | Suíte dedicada ao destravamento de `"ttm"`, preservação de `VULC3`, normalização de trimestres civis e máquina de estados *sign-safe* do `YTD YoY`. |

#### 4) Passo a Passo Técnico de Implementação
1. **Destravamento Imediato de `"ttm"` Zero-Rede:**
   - Mesmo antes da fila trimestral completar os 10 dias de giro inicial, `financials_history.json` **já possui `"ttm"` salvo para centenas de ativos**! Ao ativar `_extract_dre_hist(..., include_ttm=True)` e `calc_current_year_pulse()` (com fallback automático `TTM vs Último Ano Fechado` quando `trimestral` ainda estiver vazio), o sistema enxerga **no minuto zero** a queda de `BBAS3` (`ROE 8,67% → 7,98% ttm`), `PETR4` (`EBITDA -9,6%`) e `LREN3` (`EBITDA -11,4%`).
2. **Coleta Trimestral Híbrida Resiliente (`fetch_quarters`):**
   - **Primária rápida e sem bloqueio:** `yft.quarterly_income_stmt`, `yft.quarterly_balance_sheet` e `yft.quarterly_cashflow` entregam os últimos 4–5 trimestres fechados (`Total Revenue`, `EBIT`, `EBITDA`, `Net Income`, `Total Debt`, `Cash And Cash Equivalents`, `Stockholders Equity`, `Operating Cash Flow`, `Capital Expenditure`), convertidos para `BRL` via `fx_sanitizer` e rotulados pelo trimestre civil (`1T..4T` + ano).
   - **Complemento histórico (até 8–12 trimestres):** consulta StatusInvest `/acao/getdre?code={t}&type=2` (grade trimestral) com pausa `_SI_DELAY = 1.5s`; se o StatusInvest responder HTTP `!= 200` ou layout inesperado, o *circuit breaker* desativa o complemento SI pela próxima 1h e opera 100% com `yfinance` + trimestres acumulados pelo *Smart Merge*!
3. **Máquina de Estados *Sign-Safe* (`calc_current_year_pulse`):**
   - Agrupa os $k \in \{1, 2, 3\}$ trimestres civis disponíveis do ano corrente (`3M`, `6M` ou `9M`) apenas contra os **mesmos trimestres civis** do ano anterior (ex.: se o ativo tem `1T2026` e `2T2026`, soma apenas `1T2025 + 2T2025`, nunca comparando contra `3T` ou `4T`).
   - Aplica o piso de materialidade $M_{\text{floor}}$ e os estados `TURNAROUND`, `VIRA_PREJUIZO`, `REDUZ_PREJUIZO`, `APROFUNDA_PREJUIZO`, `BASE_BAIXA`, `FORTE`, `ATENCAO` e `DETERIORANDO` exatamente como na Seção 3.5.1.
4. **Sincronia `src/brain/`:** Atualizar `src/brain/brain_calculations.md` e `src/brain/brain_architecture.md` com o schema `trimestral`, calendário de janelas CVM, endpoint `/api/financials/<ticker>` e regras algébricas *sign-safe*.

#### 5) Migração Segura dos Dados Atuais & Plano de Rollback
- A chave `"trimestral"` é puramente aditiva dentro de `financials_history.json["stocks"][ticker]`; leitores antigos a ignoram e `merge_financials_entry` acumula cada novo trimestre sem tocar nos 10 anos de DRE/Balanço anuais.
- Rollback: desligar `pulse_gate` via constante ou restaurar `valuations.json` do snapshot.

#### 6) Testes Automatizados Obrigatórios (`pytest`)
- `src/backend/tests/test_current_year_pulse.py`:
  1. `test_ttm_unlocked_without_breaking_vulc3_rnr_or_overlapping_trend`: alimenta a série real de `VULC3` (`ttm=31.34, 2025=32.73, 2024=18.69, 2023=17.56, 2022=18.52, 2021=16.81`) e verifica `resultado_nao_recorrente is True` e não-duplicação de `2025 + ttm` em `_calc_tendencia()`.
  2. `test_ytd_yoy_sign_safe_all_negative_and_zero_transitions`:
     - `-50M → -100M` = `APROFUNDA_PREJUIZO` (`DETERIORANDO`, nunca `+100% 🟢`!);
     - `-50M → -20M` = `REDUZ_PREJUIZO` (`ATENCAO`);
     - `-50M → +80M` = `TURNAROUND` (`FORTE`, nunca `-260% 🔴`!);
     - `+80M → -15M` = `VIRA_PREJUIZO` (`DETERIORANDO`);
     - `0.0 → +10M` = sem `ZeroDivisionError` (`TURNAROUND`).
  3. `test_off_calendar_agro_quarters_aligned_by_civil_quarter`: datas `2026-06-30` e `2025-06-30` de `SMTO3` comparam `2T2026 vs 2T2025` sem misturar entressafra com safra.
  4. `test_brank_combined_gates_respect_floor_072`: ativo com `OE < 0`, `FCF < 0` e `DETERIORANDO` recebe multiplicador `0.72` (nunca `0.578`), enquanto banco (`BPAC11`) com `FCO < 0` contábil e `FORTE` no ano recebe `1.00`.

#### 7) Critérios Objetivos de Aceite (*Definition of Done*) e Comandos de Verificação
- **DoD:** `"ttm"` ativo nos cálculos e no JSON de valuation; `VULC3`, `ALLD3`, `BMGB4` e `CSED3` permanecem marcados com `resultado_nao_recorrente == True`; fila `--quarters` testada em lote piloto sem bloqueio HTTP; suítes `pytest` 100% verdes.
- **Comandos de verificação:**
  ```bash
  python3 src/backend/services/financials_fetcher.py BBAS3 PETR4 VALE3 WEGE3 VULC3 --quarters --force
  python3 -m pytest src/backend/tests -v && python3 -m pytest tests -v
  ```

---

### Etapa 5 — Motor de Timing (`IAS 0–100`), Confluência Valor × Momento & Escada de 3 Tranches/DARF

#### 1) Objetivo, Escopo e Valor Entregue ao Usuário
Resolver integralmente o **Problema #2 (A Hora Exata de Montar Posição e Fim da Compra de Facas Caindo)**: (a) evoluir `swing_service.py` com separação estrita de candles fechados (`_split_closed_bars`), cálculo do **Institutional Accumulation Score (`IAS 0–100`)** winsorizado, paralelismo (`6 workers`) sobre todo o universo ativo (~135 tickers: Screening + Carteira + Favoritos + Radar) e amplitude deduplicada por emissor; (b) eliminar as 120 chamadas lentas de `_calc_accumulation_30d()` do loop de 30m do `decision_service.py` (acelerando o ciclo de ~4 min para ~8s!); (c) classificar cada ativo na **Partição Exaustiva Valor × Momento** (`Q3_GATILHO_IDEAL`, `Q2_ACUMULACAO`, `Q4_TENDENCIA`, `NEUTRO_AGUARDAR`, `Q1_FACA_CAINDO`, `CARO`, `VETO_FUNDAMENTAL`); (d) implementar `select_canonical_class()` para `ON/PN/UNT`; (e) construir a **Calculadora de 3 Tranches (`30%/40%/30%`) + Lote Padrão/Fracionário + Guarda DARF `R$ 20k`**; e (f) coordenar todos os *schedulers* em `api_server.py`.

#### 2) Pré-requisitos e Dependências
- **Etapas 1 a 4 concluídas** (`valuations.json` com `margin_of_safety` real, `convergence` e `current_year` ativos).

#### 3) Arquivos Exatos a Criar / Modificar
| Caminho Relativo | Ação | Funções / Métodos / Estruturas Exatas |
|------------------|------|---------------------------------------|
| `src/backend/config/rules.py` | Modificar | Adicionar `SWING_RUN_HOUR_BRT`, `SWING_RUN_MINUTE_BRT`, `SWING_MAX_WORKERS`, `IAS_*`, `CLASS_DEDUP_*`, `POSITION_TARGET_WEIGHTS`, `TRANCHE_SPLITS`, `TRANCHE_ATR_WEEKLY_MULT`. |
| `src/backend/services/swing_service.py` | Modificar | Criar `_split_closed_bars(hist, now_brt=None)`, `calc_ias(closes, highs, lows, volumes)` (retornando `ias_score` `0–100` e `ias_components` c/ proteção `H == L` e winsorização `3× mediana`), `_detect_rsi_bull_divergence(closes, rsi_series)` e `get_active_swing_universe()`; paralelizar `run()` com `ThreadPoolExecutor(max_workers=rules.SWING_MAX_WORKERS)` e deduplicar `baixa_ratio` por maior liquidez de `ticker[:4]`. |
| `src/backend/services/decision_service.py` | Modificar | Remover `_calc_accumulation_30d()` do loop de 30m (substituindo `PriceService` sequencial por busca em lote paralelo dos *stale tickers* + `repo.save_prices_batch()`, igual ao `portfolio_service`); cruzar em memória com `repo.load_swing_data()` + `price_now` ao vivo; implementar `classify_entry_quadrant(entry, swing_entry)` e `select_canonical_class(entries, context, protected_tickers)`; ordenar `decision_stocks.json` por `(entry_priority ASC, -unified_rank DESC, p_now_p_min ASC)`. |
| `src/backend/services/position_sizing_service.py` | Criar | Serviço puro (~140 linhas, Python 3.8+) `build_position_plan(ticker, val, dec_entry, swing_entry, portfolio_data, darf_summary)`: calcula peso-alvo (`7,5%` / `5,0%` / `3,0%`), desconta custódia atual, divide saldo em 3 tranches (`30%/40%/30%`) espaçadas por `1,5 * atr_weekly`, separa lote padrão (`100` ações: `TICKER`) e fracionário (`1–99`: `TICKERF`), e calcula cota isenta restante de vendas no mês (`max(0, 20000 - darf.total_sales)`). |
| `src/backend/api_server.py` | Modificar | Anexar `position_plan` em `GET /api/valuation/<ticker>` (lendo custódia consolidada e `darf_service.current_month()` sem buscar preços extras); coordenar os *schedulers* sob `_pipeline_lock`: (1) `decision_service` + `market_service` a cada 30m; (2) `swing_service` wall-clock às `18:30 BRT` em dias úteis (seg–sex) ou se idade `> 23h`; (3) manutenção diária leve às `19:00 BRT`: `stock_validator` (7d) → `history_fetcher` (7d) → `financials_fetcher` fila de `12 ativos/dia` → `valuation_calculator` (quando houver atualização). |
| `src/backend/tests/test_timing_quadrants_and_sizing.py` | Criar | Testes de `_split_closed_bars`, `calc_ias`, partição exaustiva dos quadrantes, deduplicação `ON/PN/UNT` e calculadora de 3 tranches + DARF. |

#### 4) Passo a Passo Técnico de Implementação
1. **Proteção EOD vs Intraday (`_split_closed_bars`):**
   - Obtém `now_brt = datetime.now(timezone(timedelta(hours=-3)))`. Se `len(hist) >= 2`, `hist.index[-1].date() == now_brt.date()` e `(now_brt.hour, now_brt.minute) < (18, 15)`, descarta `hist.iloc[-1]` da série `closed_bars` usada para `IAS`, `ATR`, `MA20/50/200`, `OBV` e `CMF` — impedindo que uma execução às `11:00` da manhã interprete `15%` do volume diário como contração de volume ou estrague o `OBV`!
2. **Confluência Ao Vivo em Memória (`classify_entry_quadrant`):**
   - A cada 30 minutos, `decision_service` lê o snapshot EOD de `swing_data.json` (`ma20`, `ma50`, `ma200`, `ma20_rising`, `macd_hist`, `ias_score`, `trend`, `is_setup`, `grade`) e confronta com o `price_now` ao vivo recém-coletado: se durante a tarde uma ação barata (`MoS >= 15%`) cruzar `price_now >= ma20` com `ma20_rising` e `macd_hist > 0`, ela promove imediatamente de `Q2_ACUMULACAO` para `Q3_GATILHO_IDEAL`!
   - Ações em `trend == "BAIXA"` abaixo da `MA20` sem exaustão (`ias_score < 55`) caem obrigatoriamente em `Q1_FACA_CAINDO` (`entry_priority = 4`), deixando de liderar a tela mesmo que tenham `DY = 12%`!
3. **Deduplicação Determinística `ON / PN / UNT` (`select_canonical_class`):**
   - Agrupa por radical de 4 letras `re.match(r"^[A-Z]{4}", ticker)`.
   - Em `context in ("market_breadth", "sector_median")`: vence estritamente a maior `liquidezmediadiaria`.
   - Em `context == "screening_ui"`: marca `is_canonical_class = True` na vencedora Barsi (entre as classes com `liquidezmediadiaria >= R$ 1.000.000/dia`, vence a de maior `dy_real` sustentável se superar a mais líquida em `>= 0.25 p.p.`, desempatando pela maior liquidez — preservando `SAPR4`, `SANB4`, `ITUB4`, `PETR4`, `CMIG4`, `UNIP6`, `KLBN11`, `TAEE11`) e anota `sibling_classes = [{"ticker": ..., "price_now": ..., "dy_real": ...}]`. No frontend, qualquer classe presente em `Carteira ∪ Favoritos ∪ Radar` jamais é ocultada mesmo se `is_canonical_class == False`.
4. **Sincronia `src/brain/`:** Atualizar `src/brain/brain_calculations.md` e `src/brain/brain_architecture.md` com a fórmula do `IAS (0–100)`, matriz de 7 estados / 4 quadrantes, deduplicação de classes, calculadora de 3 tranches e arquitetura dos *schedulers* coordenados.

#### 5) Migração Segura dos Dados Atuais & Plano de Rollback
- `swing_data.json` e `decision_stocks.json` são artefatos derivados regeneráveis em `< 25 segundos` (`swing_service.run()` + `decision_service.run()`), mantendo 100% das chaves antigas consumidas pelo frontend atual até a entrada da Etapa 6.

#### 6) Testes Automatizados Obrigatórios (`pytest`)
- `src/backend/tests/test_timing_quadrants_and_sizing.py`:
  1. `test_split_closed_bars_drops_incomplete_intraday_session_before_1815_brt`: verifica exclusão do candle parcial às `14:00 BRT` e inclusão após `18:20 BRT`.
  2. `test_ias_zero_range_candle_and_volume_outlier_winsorization`: testa candles com `High == Low` (`ZeroDivisionError` impossível no `CMF_20`) e leilão `15x` volume médio (winsorizado em `3x mediana`).
  3. `test_quadrant_partition_is_exhaustive_and_blocks_falling_knives`: percorre combinações sintéticas cobrindo todo o espaço `(zone, MoS, trend, ma20, ias_score, current_year_status)` provando que 100% retornam estado válido e que `trend="BAIXA" + Close<MA20 + IAS=25` sempre cai em `Q1_FACA_CAINDO`.
  4. `test_canonical_class_selection_barsi_rule_and_breadth_rule`: valida `SAPR4` vs `SAPR11`, `ITUB4` vs `ITUB3` e preservação obrigatória de ativos em `Carteira/Favoritos/Radar`.
  5. `test_position_plan_3_tranches_standard_fractional_lots_and_darf_20k_guard`: carteira de `R$ 100.000`, meta `6%` (`R$ 6.000`), custódia atual `R$ 2.000` → saldo `R$ 4.000` dividido em `R$ 1.200 / R$ 1.600 / R$ 1.200`, separando `100` (`BBAS3`) + `F` (`BBAS3F`), e alerta fiscal quando vendas do mês + venda sugerida `> R$ 20.000`.

#### 7) Critérios Objetivos de Aceite (*Definition of Done*) e Comandos de Verificação
- **DoD:** `decision_service.run()` conclui em `< 15s` (com cache quente `< 2s`); `swing_service.run()` cobre ~135 ativos em `< 25s` sem usar candle intraday parcial; 0% de ativos em queda livre (`trend == BAIXA` sem absorção) recebem `Q3_GATILHO_IDEAL` ou `Q2_ACUMULACAO`; suítes `pytest` (`src/backend/tests` + `tests/`) 100% verdes.
- **Comandos de verificação:**
  ```bash
  python3 src/backend/services/swing_service.py
  python3 src/backend/services/decision_service.py
  python3 -m pytest src/backend/tests -v && python3 -m pytest tests -v
  ```

---

### Etapa 6 — Evolução Cirúrgica do SPA Vanilla (`index.html`), Relatório PDF & Sincronia `src/brain/`

#### 1) Objetivo, Escopo e Valor Entregue ao Usuário
Entregar toda a inteligência de Preço Justo Real, Pulso do Ano Corrente, Fluxo Institucional (`IAS`), Quadrantes de Timing e Plano de 3 Tranches/DARF na interface `src/frontend/index.html` com **clareza cognitiva imediata e zero poluição horizontal**: mantendo estritamente **17 colunas** no Screening e **18 colunas** na Carteira → Ações, propagando `dividend_sustainable` em todos os cálculos de renda do SPA, corrigindo `_decFromVal()` e os rótulos divergentes do Relatório PDF, e sincronizando os 4 documentos modulares de `src/brain/`.

#### 2) Pré-requisitos e Dependências
- **Etapas 1 a 5 concluídas** (todos os campos novos disponíveis em `/api/decision`, `/api/valuation/<ticker>`, `/api/financials/<ticker>`, `/api/portfolio` e `/api/market`).

#### 3) Arquivos Exatos a Criar / Modificar
| Caminho Relativo | Ação | Funções / Métodos / Estruturas Exatas |
|------------------|------|---------------------------------------|
| `src/frontend/index.html` | Modificar | **Header / Market Bar (`loadMarket`):** exibir pílula compacta `NTN-B IPCA+ X,XX% · Selic Y,YY%` a partir de `market.macro`. **Screening (`#mainTable`, `renderTable`):** manter exatas **17 colunas**, substituindo `th[data-col="accumulation_score"]` por `th[data-col="ias_score"]` (`Fluxo IAS`) e `th[data-col="accumulation_30d_days"]` por `th[data-col="current_year_yoy_pct"]` (`Pulso Ano`), acoplando badge `0/3..3/3` em `Alvo Bazin / Justo`, exibindo badge operacional do `quadrant` na coluna `Sinal` (preservando `openSwingChart`), adicionando toggle `Agrupar ON/PN/UNT` (default `true`) e mudando `sortCol` default para `'entry_priority'` (`asc`). **Carteira (`renderPortfolioSummary`, `renderPortfolioTable`, `ptDivYtdCol`):** manter exatas **18 colunas**, usar `divRef = p.dividend_sustainable ?? p.avg_dividends_5y` nos cards de Renda Mensal / Próx 12M e na mini-coluna, exibir mini-ponto de `Pulso Ano` e enriquecer tooltip do `Sinal`. **Favoritos (`_buildBarsiPanel`, `_renderBarsiRenda`):** usar `divRef`. **Modal (`openDetail`, `_decFromVal`, `renderPriceCards`, `renderCharts`, `renderDivChart`, `renderPiotroski`, `renderBuffettMoat`):** corrigir `_decFromVal` (`is_best: !!val.is_best`, `unified_rank: val.unified_rank`, `dividend_sustainable: val.dividend_sustainable`); renderizar Banda de Preço Justo (`Piso | Base | Teto`), Reverse DCF (`g_implícito real` vs `CAGR real`), Convergência `0/3..3/3`, card **Plano de 3 Tranches & Guarda DARF**, linha de Banda VI no `#priceChart`, coluna `TTM` sem falso alerta de ano faltante e toggle `Anual (10a + TTM) | Trimestral (1T..4T + YTD)` consumindo `/api/financials/<ticker>`; alinhar `PIOTROSKI_LABELS`, `MOAT_LABELS` e `PIOTROSKI_LABELS_LOCAL` (PDF, linhas 2380–2389) por arquétipo. |
| `src/brain/brain_overview.md` | Modificar | Documentar evolução filosófica: Moeda Real (Fisher/NTN-B), Equidade Setorial `BEST`, Confluência Valor × Momento e Pulso Trimestral. |
| `src/brain/brain_architecture.md` | Modificar | Atualizar árvore real (`fx_sanitizer.py`, `valuation_engines.py`, `position_sizing_service.py`, `macro_context.json`, Cofre GFS + `b3_vault.sqlite` frio), endpoints (`/api/financials/<t>`, `/api/backup/export`) e *schedulers* coordenados. |
| `src/brain/brain_calculations.md` | Modificar | Documentar todas as fórmulas finais da Seção 3 (5 motores, Ponte `N_eq`/`k_charter`/$\phi_{\text{ctrl}}$, Bazin Sustentável, Reverse DCF, Convergência, Pulso *sign-safe*, `IAS 0–100`, Quadrantes e 3 Tranches). |
| `src/brain/brain_frontend.md` | Modificar | Atualizar tabelas de colunas (17 Screening, 18 Carteira), ordenação padrão, toggle de classes, novos cards do Modal e chaveamento Anual/Trimestral *(sem tocar em `src/brain/brain_yfinance.md`!)*. |
| `src/backend/tests/test_api_contracts_e2e.py` | Criar | Testes de contrato HTTP Flask (`app.test_client()`) verificando payloads de `/api/decision`, `/api/valuation/<t>`, `/api/financials/<t>`, `/api/portfolio`, `/api/market` e `/api/backup/export`, além de teste estático verificando contagem de `<th>` em `src/frontend/index.html` (`17` em `#mainTable` e `18` em `#portfolioTable`). |

#### 4) Passo a Passo Técnico de Implementação
1. **Orçamento Estrito de Colunas (`index.html`):**
   - `#mainTable thead tr`: verificar que permanecem **exatamente 17 `<th>`** e **17 `<td>`** em `renderTable()`:
     - Col 5 (`price_target_6pct`): exibe `R$ XX,XX` (Alvo Bazin Sustentável) + micro-badge `2/3` ou `3/3` da Convergência com tooltip listando Banda Intrínseca (`Piso | Base | Teto`).
     - Col 15 (`ias_score`): exibe `68` colorido (`>= 55` verde, `40–54` amarelo, `< 40` cinza) com tooltip detalhando `UDVR`, `OBV`, `CMF` e `ATR`.
     - Col 16 (`current_year_yoy_pct`): exibe `🟢 9M +14%`, `🟡 6M -9%`, `🔴 3T Prej.` ou `🟢 TTM +6%`.
     - Col 17 (`zone`): exibe badge operacional conjugando Zona + Quadrante (`🟢 GATILHO L2`, `🟡 ACUMULAR L1`, `🔵 TENDÊNCIA L3`, `🔴 FACA CAINDO`, `⛔ VETO ANO`, `◉ AGUARDAR`, `▲ ACIMA`), mantendo `onclick="event.stopPropagation();openSwingChart('${s.ticker}')"`.
   - `#portfolioTable thead tr`: verificar que permanecem **exatamente 18 `<th>`** e **18 `<td>`** em `renderPortfolioTable()`.
2. **Novos Cards Analíticos no Modal de Detalhe (`openDetail`):**
   - Em `#priceCards`: substituir os 2 cards legados `Acumulação 6m` e `Acumulação 30d` por **`Expectativa Implícita (Rev. DCF)`** (`g_implícito real` vs `CAGR real` histórico) e **`Convergência & Fluxo IAS`** (`0/3..3/3` + `IAS XX/100`), e enriquecer o card **`Valor Intrínseco`** com o subtítulo `Piso R$ X · Teto R$ Y · <Arquétipo> (Ke X,X% real)` e o card **`DY Sustentável`** com linha extra `Pago 12m: X,XX%`.
   - Abaixo de `#priceCards`: inserir o painel colapsável/compacto **`Plano de Montagem em 3 Tranches & Guarda Fiscal DARF`**, exibindo peso atual na carteira vs meta sugerida, preços/gatilhos técnicos das Tranches 1 (`30%`), 2 (`40%`) e 3 (`30%`), quantidades separadas em lote padrão (`100`) e fracionário (`F`), e barra de folga de isenção mensal `R$ 20.000`.
   - Em `renderBuffettMoat()`: incluir coluna `TTM` à direita do último ano fechado (eliminando o falso alerta vermelho `Dados desatualizados: faltam ...` quando `TTM` estiver presente) e botão **`Anual (10a + TTM) | Trimestral (1T..4T + YTD)`** carregando sob demanda `GET /api/financials/<ticker>`.

#### 5) Migração Segura dos Dados Atuais & Plano de Rollback
- Todas as leituras novas em `index.html` devem usar *optional chaining* / *nullish coalescing* (`val.fair_value_band || null`, `p.dividend_sustainable ?? p.avg_dividends_5y`), garantindo degradação graciosa mesmo sobre entradas legadas.
- Rollback: `git checkout src/frontend/index.html`.

#### 6) Testes Automatizados Obrigatórios (`pytest`)
- `src/backend/tests/test_api_contracts_e2e.py`:
  1. `test_frontend_html_column_budget_strictly_17_and_18`: faz parse de `src/frontend/index.html` e garante `len(main_ths) == 17`, `len(portfolio_ths) == 18` e ausência de erros de sintaxe JS (via verificação estrutural / `node --check` sobre script extraído se `node` disponível).
  2. `test_api_decision_and_valuation_and_financials_and_portfolio_contracts`: valida todos os endpoints Flask via `app.test_client()` com dados mockados em `tmp_path`.
  3. `test_backup_export_endpoint_returns_valid_sqlite_header`: chama `GET /api/backup/export` e verifica assinatura `"SQLite format 3\x00"` e tabelas populadas.

#### 7) Critérios Objetivos de Aceite (*Definition of Done*) e Comandos de Verificação
- **DoD:** Contagem de colunas exata (`17` no Screening, `18` na Carteira); zero erros no Console do navegador ao abrir Screening, Carteira (Ações/FIIs/Histórico), Favoritos (Simulador Barsi), Radar, Swing, Modal de Detalhe (ativo qualificado, ativo `FORA_CRITERIOS` e FII) e Relatório PDF; os 4 arquivos de `src/brain/` atualizados e consistentes; 100% dos testes `pytest` passando.
- **Comandos de verificação:**
  ```bash
  python3 -m pytest src/backend/tests -v && python3 -m pytest tests -v
  cd src/backend && python3 api_server.py
  ```

---

## Seção 5 — Governança Operacional, Limites de APIs Externas, Modo Offline e Guia de Execução por Sprints

### 5.1 Orçamento de Requisições, Rate Limits e Circuit Breakers por Fonte Externa

| Fonte Externa | Uso na Arquitetura Final | Frequência & Escopo | Volume Médio de Chamadas | Proteção / Rate Limit / Fallback |
|---------------|--------------------------|---------------------|--------------------------|----------------------------------|
| **Google Finance** (`price_service.py`) | Cotação corrente ao vivo (`:BVMF`) | A cada `30 min` sobre ~135 ativos ativos (`ThreadPoolExecutor(max_workers=8)`) | ~135 req / 30 min (com cache `PRICE_UPDATE_INTERVAL_HOURS = 0.5`) | Timeout `5s/10s`, retry curto, fallback imediato por ativo p/ `yfinance` (`period="5d"`) e fallback final p/ último `price_now` válido em `stock_prices.json`. |
| **Yahoo Finance (`yfinance`)** | OHLCV EOD (`swing_service`), min/max 6m + dividendos + DFC/CapEx + ITR trimestral | `swing_service` 1×/dia às `18:30 BRT` (~135 ativos, `6 workers`); `history_fetcher` 1×/7d; fila trimestral `12 ativos/dia` | ~150–180 req/dia distribuídas fora de rajadas | Sem uso de `yft.info` lento; `_split_closed_bars()` evita distorção intraday; cache em memória de `6h` p/ proventos YTD e FIIs (`dividend_service.py`). |
| **StatusInvest** (`financials_fetcher.py` / `history_fetcher.py`) | DRE/Balanço/DFC 10a + TTM, complemento trimestral e fallback de proventos de elétricas | Fila *round-robin* suave de **12 ativos/dia** às `19:00 BRT` (priorizando janelas CVM `16/mai`, `16/ago`, `16/nov`, `01/abr`) | ~36–48 req/dia (`_SI_DELAY = 1.5s` obrigatório, `< 1 min/dia`) | *Circuit breaker* automático por 1h em HTTP `403/429`; *Sanity Gate* (`5%`) e *Smart Merge* impedem que respostas vazias apaguem anos/trimestres já salvos. |
| **Banco Central — API SGS** (`market_service.py`) | Selic Meta (`432`) e IPCA mensal 84m (`433`) | `1× a cada 24h` (`MACRO_CACHE_TTL_HOURS = 24`) | **2 req/dia** (JSON público oficial, sem chave) | Timeout `5s`; se offline, mantém último `macro_context.json` válido indefinidamente; fallback final em constantes de `config/rules.py`. |
| **Tesouro Transparente** (`market_service.py`) | Taxa real da `NTN-B` longa (duration 8–15 anos) | `1× a cada 24h` junto ao `macro_context` | **1 req/dia** | Corredor `[4,0%, 8,5%]`; cache persistente de **30 dias** contra bloqueio WAF/403; fallback amortecido `0.35*fisher(Selic,IPCA) + 0.65*0.065`. |

---

### 5.2 Modo Sobrevivência Offline (*Zero-Network Resilience*)

Caso ocorra indisponibilidade simultânea de StatusInvest, Google Finance, `yfinance` e Tesouro Direto (ou execução em máquina sem internet):
1. **Integridade Perpétua do Cofre Local:** Nenhuma rotina de boot ou *scheduler* apaga ou sobrescreve `financials_history.json`, `stock_history.json`, `valuations.json`, `decision_stocks.json`, `swing_data.json` ou `macro_context.json` quando os *fetchers* retornam `None` ou `{}` (*Smart Merge* + *Sanity Gate* + `mark_prices_failed` preservando `price_now` anterior).
2. **Cálculo Local Completo:** `valuation_calculator.py`, `decision_service.py`, `portfolio_service.py`, `darf_service.py` e todos os endpoints do Modal (`/api/valuation/<t>`, `/api/financials/<t>`, `/api/portfolio`) operam **100% sobre os dados persistidos localmente**, sinalizando na Market Bar / UI o timestamp da última atualização e o ícone discreto `⚠` nos ativos cujo refresh de preço falhou.
3. **Portabilidade e Disaster Recovery em 1 Comando:** O arquivo frio `b3_vault_YYYY-MM-DD.sqlite` (cerca de `2–4 MB` com toda a base histórica de 410+ empresas da B3) permite reconstruir integralmente `src/backend/data/` em qualquer novo computador Linux ou macOS via `--restore-vault`, sem precisar consultar nenhuma API externa.

---

### 5.3 Guia de Execução por Sprints e Checklist de Conformidade Multi-IA (`AGENTS.md`)

#### Cronograma Recomendado em 3 Sprints Enxutas (10 a 12 dias úteis totais)

| Sprint | Etapas Incluídas | Duração Estimada | Marco Entregável Verificável |
|--------|------------------|------------------|------------------------------|
| **Sprint 1 — Blindagem & Dados Íntegros** | **Etapa 1 + Etapa 2** | 3 a 4 dias | Cofre JSON GFS + `b3_vault.sqlite` ativo, `RLock` + escrita batch, ambos os `pytest` 100% verdes, corrupção `USD→BRL` (`PRIO3`/`VALE3`) e `EBITDA/D&A` (`PETR4`/`ISAE4`) eliminada, `ISAE4`/`CPFE3`/`CPLE3` recuperadas e `macro_context.json` vivo. |
| **Sprint 2 — Preço Justo Real & Ano Corrente** | **Etapa 3 + Etapa 4** | 4 a 5 dias | 5 Arquétipos `BEST` com Scores adaptados, 5 Motores Reais + Ponte `N_eq`/`k_charter`/$\phi_{\text{ctrl}}$, Bazin Sustentável c/ guarda `BBAS3`, Reverse DCF monótono, Convergência `0/3..3/3`, `"ttm"` destravado + coleta trimestral `1T..4T` e Semáforo *sign-safe* paritário em Screening/Carteira/Modal. |
| **Sprint 3 — Timing Institucional & UI Final** | **Etapa 5 + Etapa 6** | 3 dias | `IAS (0–100)` EOD (`18:30 BRT`, `6 workers`), Partição Exaustiva de Quadrantes (fim da compra de facas caindo), Deduplicação `ON/PN/UNT`, Plano de 3 Tranches + Guarda DARF `R$ 20k`, SPA `index.html` com teto rígido de `17/18` colunas, PDF corrigido e `src/brain/` 100% sincronizado. |

#### Checklist Obrigatório Pré-Commit para Qualquer Engenheiro ou Agente de IA
Antes de encerrar qualquer etapa deste Plano Mestre, valide rigorosamente os **8 itens inegociáveis**:
- [ ] **Python 3.8+ estrito:** Nenhum operador walrus (`:=`), nenhum `match/case`, nenhum tipo `list[str]`/`dict[str, float]` ou `float | None` em anotações executadas sem `typing` (`Optional`, `List`, `Dict`, `Tuple`), e nenhuma expressão aninhada complexa dentro de f-strings.
- [ ] **Zero I/O JSON fora do repositório:** Nenhum `json.load` / `json.dump` / `open(..., "w")` em `services/` ou `api_server.py` — tudo centralizado sob `_FILE_LOCKS` em `src/backend/repositories/stock_repository.py`.
- [ ] **Intocabilidade da Custódia B3 (`.xls`):** Nenhuma alteração direta em `src/backend/data/B3/Custodia*.xls`; toda escrita permanece restrita a `custody_repository.py`.
- [ ] **Zero *Magic Numbers*:** Todo novo limiar, peso, spread, beta ou janela temporal adicionado primeiro em `src/backend/config/rules.py`.
- [ ] **Invariantes dos Testes Existentes:** `test_stock_repository_seed.py` (`SKELETONS["financials_history"]` sem `_schema`), `test_portfolio_price_derived.py` (`FLRY3_SNAPSHOT`), `test_sector_lookup.py` (`decision_service._is_best()`), `test_custody_repository.py` e `test_darf_service.py` seguem 100% verdes.
- [ ] **Dupla Suíte `pytest` Executada:** `python3 -m pytest src/backend/tests -v` **E** `python3 -m pytest tests -v` executadas e aprovadas com `0` falhas.
- [ ] **Orçamento Visual Respeitado:** `#mainTable` com exatas **17 colunas** e `#portfolioTable` com exatas **18 colunas**.
- [ ] **Documentação Modular Sincronizada:** Atualizados apenas os arquivos correspondentes em `src/brain/` (`brain_overview.md`, `brain_architecture.md`, `brain_calculations.md`, `brain_frontend.md`), respeitando a proibição de ler/editar `src/brain/brain_yfinance.md`, `src/doc_initial/` e `src/knowledge_base/`.
