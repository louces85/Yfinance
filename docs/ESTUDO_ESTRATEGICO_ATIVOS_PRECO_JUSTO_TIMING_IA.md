# Estudo Estratégico Completo — Eficiência na Seleção de Ativos, Preço Justo, Timing de Entrada, APIs Públicas e Arquitetura Multi-IA

> **Escopo analisado:** `src/brain/` (4 módulos), `src/backend/` (API, `rules.py`, repositórios, 15 serviços, testes e bases JSON reais), `src/frontend/index.html` (~5.840 linhas) e configurações de agentes na raiz. Conforme solicitado, `src/doc_initial/` e `src/knowledge_base/` não foram inspecionados.

---

## Sumário

1. [Diagnóstico Executivo: Por que Hoje Falta Clareza no Preço Justo e na Hora de Entrar](#1-diagnóstico-executivo-por-que-hoje-falta-clareza-no-preço-justo-e-na-hora-de-entrar)
2. [Onde Estamos Acertando (Fundamentos Sólidos do Projeto Atual)](#2-onde-estamos-acertando-fundamentos-sólidos-do-projeto-atual)
3. [Onde Estamos Errando (Distorções Matemáticas, Armadilhas e Bugs Silenciosos)](#3-onde-estamos-errando-distorções-matemáticas-armadilhas-e-bugs-silenciosos)
4. [Solução para o Problema #1: Como Saber se a Empresa Realmente Está no Preço Justo](#4-solução-para-o-problema-1-como-saber-se-a-empresa-realmente-está-no-preço-justo)
5. [Solução para o Problema #2: A Hora Exata de Montar Posição (Confluência + Escada de Lotes)](#5-solução-para-o-problema-2-a-hora-exata-de-montar-posição-confluência--escada-de-lotes)
6. [Solução para o Problema #3: Como Enxergar se a Empresa Está Ruim no Ano Corrente (Trimestrais `1T/2T/3T`, `YTD` e `TTM` via StatusInvest)](#6-solução-para-o-problema-3-como-enxergar-se-a-empresa-está-ruim-no-ano-corrente-trimestrais-1t2t3t-ytd-e-ttm-via-statusinvest)
7. [Solução para o Problema #4: Cofre Histórico Permanente e Backup Anti-Perda (Caso StatusInvest e `yfinance` Saiam do Ar)](#7-solução-para-o-problema-4-cofre-histórico-permanente-e-backup-anti-perda-caso-statusinvest-e-yfinance-saiam-do-ar)
8. [Novas Possibilidades para Descobrir Bons Ativos Antes do Consenso](#8-novas-possibilidades-para-descobrir-bons-ativos-antes-do-consenso)
9. [Estudo de APIs Públicas e Fontes Abertas Alternativas (B3, Macro e Global)](#9-estudo-de-apis-públicas-e-fontes-abertas-alternativas-b3-macro-e-global)
10. [Padronização Multi-IA Implementada (Claude, Gemini, Antigravity, Codex, Cursor e Qualquer IA)](#10-padronização-multi-ia-implementada-claude-gemini-antigravity-codex-cursor-e-qualquer-ia)
11. [Plano de Evolução Priorizado (Roadmap Prático em 4 Fases)](#11-plano-de-evolução-priorizado-roadmap-prático-em-4-fases)

---

## 1. Diagnóstico Executivo: Por que Hoje Falta Clareza no Preço Justo e na Hora de Entrar

A sua percepção prática — *"não sei a hora exata de montar a posição e se realmente a empresa que estou comprando está no preço justo"* — **não é falta de disciplina pessoal; é consequência direta de 4 desconexões matemáticas e arquiteturais nos dados atuais da aplicação**.

Ao cruzar os arquivos reais em `src/backend/data/` (`decision_stocks.json`, `valuations.json`, `stock_history.json`, `swing_data.json` e `all_indicators.json`), encontramos evidências numéricas exatas:

| Evidência Empírica na Base Atual | Número Real Encontrado | O que isso causa na tomada de decisão |
|----------------------------------|------------------------|---------------------------------------|
| **`COMPRA` / `COMPRA_FORTE` em tendência primária de queda (`trend == "BAIXA"`)** | **57 de 69 ativos (82,6%)** | Ao comprar um ativo "verde" no Screening, em **82,6% das vezes** você está comprando uma ação abaixo da MM200 com MM50 caindo ("faca caindo"), sem nenhum sinal técnico de exaustão vendedora. |
| **Ativos com `p_now_p_min < 1.0` no Screening** | **54 de 120 ativos (45,0%)** | `stock_history.json` e `valuations.json` estão congelados em **29/07/2026**, enquanto `decision_stocks.json` roda a cada 30 min em **dez/2026**. Como o Screening ordena por `p_now_p_min ASC`, os papéis que mais desabaram desde julho vão direto para o `#1` da lista! |
| **Contradição direta entre Bazin (`COMPRA_FORTE`) e DCF (`MoS < 0%`)** | **12 ativos no Screening** | Ex.: `UNIP6` aparece como `COMPRA_FORTE` (Alvo Bazin `R$ 140,40` vs preço `R$ 44,67`), mas ao abrir o modal o DCF diz Valor Intrínseco `R$ 40,54` (`MoS = -54,5%`). O mesmo ocorre em `VALE3` (`MoS -75,3%`), `KLBN11` (`-106%`), `HBOR3` (`-268,5%`) e `EGIE3` (`-34,9%`). |
| **Spikes não recorrentes inflando o topo do ranking** | **4 de 4 como `COMPRA_FORTE`** | `VULC3` tem `resultado_nao_recorrente = True`, mas como o flag é apenas visual no fim do modal, ela recebe `Piotroski 9/9`, `Moat 9/10`, `BRank 80,6` e Alvo Bazin `R$ 46,83` (inflado por dividendos extraordinários de 2024–2025). |

**Em resumo:** hoje o app responde **"quem pagou muito dividendo nos últimos 2 anos e caiu bastante nos últimos meses"**, mas ainda não separa **desconto genuíno** de **armadilha de valor (value trap)**, nem exige **confirmação de virada de fluxo** antes de sinalizar a entrada.

---

## 2. Onde Estamos Acertando (Fundamentos Sólidos do Projeto Atual)

Antes de apontar correções, é essencial preservar o que o projeto faz **muito bem** — há decisões de engenharia e de finanças aqui superiores à maioria dos screeners comerciais de varejo:

1. **Combinação Filosófica Correta na Essência (`BRank`):**
   - Unir **Qualidade Estrutural** (Buffett Moat), **Saúde Financeira** (Piotroski), **Margem de Segurança** (Graham) e **Renda Passiva** (Barsi/Bazin) com **gates multiplicativos** (`× 0.85` quando `Owner Earnings ≤ 0` ou `FCF < 0` em `decision_service._calc_unified_rank`) evita que empresas queimadoras de caixa subam no ranking apenas por um `DY` artificialmente alto.
2. **Foco na Qualidade Real do Lucro (`FCF/Lucro` e `Payout FCF`):**
   - Calcular `FCF = FCO - |CapEx|`, `Owner Earnings = Lucro + D&A - |CapEx|` (`buffett_fetcher.py`) e confrontar o Payout contábil com o `Payout sobre FCF` (`valuation_calculator.py` linhas 605–611) é uma prática institucional excelente para detectar lucros contábeis sem lastro em caixa.
3. **Detector de Resultado Não Recorrente (`resultado_nao_recorrente`):**
   - Identificar automaticamente spikes de Margem Líquida `≥ 1,8×` a média de 4 anos anteriores (capturando créditos fiscais de Lei do Bem/DIFAL como em `ALLD3` e `VULC3`) ataca um dos erros mais comuns de investidores quantitativos no Brasil.
4. **Consciência de Amplitude de Mercado no Módulo Swing (`_apply_regime_penalty`):**
   - Medir a fraqueza interna do mercado pela própria base (`baixa_ratio ≥ 50%` em tendência de `BAIXA`, em vez de confiar apenas no índice Ibovespa concentrado em Vale/Petrobras/Bancos) e penalizar setups contra-tendência (`REVERSAL`) mostra maturidade de gestão de risco.
5. **Engenharia Local Enxuta, Rápida e Segura:**
   - Centralização rigorosa de parâmetros em `src/backend/config/rules.py`.
   - Escrita atômica com `tempfile.mkstemp` + `os.replace` em `stock_repository.py`.
   - Operações `±` na custódia B3 (`custody_repository.py` + `portfolio_operations_service.py`) preservando fórmulas `=D*E` via LibreOffice headless, com 30 backups rotativos, conferência pós-gravação e `undo` protegido por hash SHA-256.
   - Controle integrado do teto mensal de isenção de IR de `R$ 20.000` (`darf_service.py`), unificando vendas da Carteira de longo prazo e do Swing Trade.
   - Documentação viva dividida por domínio em `src/brain/`, reduzindo drasticamente o consumo de tokens de qualquer IA.

---

## 3. Onde Estamos Errando (Distorções Matemáticas, Armadilhas e Bugs Silenciosos)

A auditoria cruzada entre código (`src/backend/` e `src/frontend/`) e dados (`src/backend/data/`) revelou **8 pontos críticos** onde o sistema atual induz a erro de preço justo ou de timing:

### 3.1 Pipeline Desincronizado (Scheduler Parcial)
- **O problema:** Em `api_server.py`, há schedulers automáticos apenas para `decision_service` (30 min) e `swing_service` (23h). Não há agendamento automático para `history_fetcher.py` (7 dias), `financials_fetcher.py` (30 dias), `stock_validator.py` (7 dias) nem `valuation_calculator.py`, e `all_indicators.json` depende de exportação manual do StatusInvest.
- **Efeito real:**
  - `price_min_6m` fica parado no passado; quando uma ação cai ou sofre desdobramento/bonificação, `p_now_p_min = price_now / price_min_6m` cai abaixo de `1.0` (54 ativos hoje!), distorcendo toda a ordenação padrão do Screening.
  - Dentro do `weighted_score` (que vale **30% do BRank**), 4 critérios dependem do preço (`dy_ok`, `abaixo_vpa`, `abaixo_target_6pct`, `abaixo_target_8pct` = 15% do score), mas ficam congelados com o preço do dia em que `valuation_calculator.py` rodou manualmente meses atrás.
  - O `margin_of_safety` do DCF exibido no modal vem congelado de `valuations.json` (ou usa `entry.get("price_now")` antigo no fallback de `api_server.py` linha 155), divergindo do `price_now` em tempo real!

### 3.2 Falha Algébrica no DCF (`lpa = price_now / p_l`) + Taxa de Desconto Irreal para o Brasil
- **Falha algébrica (`valuation_calculator.py` linha 451):**
  O código calcula `lpa = price_now / p_l`, onde `p_l` vem de `all_indicators.json` (estático da data da exportação) e `price_now` vem do preço atualizado.
  Matematicamente, como todo o fluxo de caixa projetado no DCF é múltiplo de `lpa`:
  $$\text{VI} = \text{LPA} \times F(g_1, g_2, r, g_T) = P_{\text{atual}} \times \frac{F(g_1, g_2, r, g_T)}{P/L_{\text{exportado}}}$$
  Consequência grave: **se a ação cair 40% entre duas exportações do `all_indicators.json`, o sistema reduz o LPA da empresa em 40% e corta o Valor Intrínseco em 40%!** E se a ação dobrar de preço em uma bolha, o sistema **dobra o Valor Intrínseco**, mantendo a Margem de Segurança `(VI - P)/VI` artificialmente constante!
  *Detalhe crucial:* O próprio `all_indicators.json` **já possui o campo `lpa` diretamente em 613 de 617 ativos** (e `vpa` em 613 de 617 ativos), permitindo usar o `lpa` contábil real e recalcular `P/L` e `P/VP` ao vivo (`price_now / lpa` e `price_now / vpa`)!
- **Cegueira ao Custo de Capital Brasileiro (`DCF_DISCOUNT_RATE = 0.10`):**
  Usar $r = 10\%$ nominal em Reais quando o **Tesouro IPCA+ (NTN-B)** paga $\text{IPCA} + 6,5\% \text{ a } 7,5\%$ (~$11,5\% \text{ a } 13,5\%$ a.a. nominal, livre de risco!) e a Selic roda em dois dígitos significa aplicar um **Prêmio de Risco de Ações (ERP) negativo**. Com $r = 10\%$ e $g_T = 3,5\%$, até uma empresa com crescimento zero recebe múltiplo justo implícito de $\frac{1}{0,10 - 0,035} = 15,4\times$ lucro, inflando o VI de empresas estagnadas ou cíclicas.

### 3.3 Ilusão dos Dividendos Extraordinários e Cíclicos no Método Bazin
- Em `history_fetcher.py` (linhas 179–184), `avg_dividends_5y` aplica pesos `[1, 2, 3, 4, 5]`. Isso concentra **60% do peso nos 2 anos mais recentes** (`(4+5)/15`).
- Em 2024–2025, dezenas de empresas da B3 distribuíram reservas acumuladas extraordinárias (antecipação à tributação de dividendos da Reforma Tributária) ou tiveram picos cíclicos de commodities:
  - Ex.: `VULC3` pagou `R$ 0,33` (2021), `R$ 0,34` (2022), `R$ 0,87` (2023), `R$ 2,97` (2024) e `R$ 5,32` (2025). A média ponderada saltou para `R$ 2,81`, gerando um **Alvo Bazin 6% de `R$ 46,83`** (+407% de upside sobre `R$ 9,23`!).
  - Ex.: `UNIP6` (superciclo de cloro-soda 2021–2022 + reserva 2025) ganha Alvo Bazin de **`R$ 140,40`**, enquanto `VALE3` ganha Alvo Bazin de **`R$ 119,51`**.
- Sem limitar o dividendo de valuation ao **Lucro/FCF recorrente sustentável**, o Alvo Bazin compra topos de ciclo e distribuições não recorrentes de caixa.

### 3.4 Punição Severa e Injusta aos Setores `BEST` (Bancos, Elétricas, Saneamento, Seguros)
O app foi desenhado em torno da filosofia Barsi (`BEST`), mas as fórmulas de `Piotroski` e `Buffett Moat` aplicam réguas de **indústria manufatureira** para bancos e concessões reguladas:
- **Bancos (`BBAS3`, `ITUB4`, `BBDC4`, `ABCB4`):** No `all_indicators.json`, bancos não possuem `roic`, `dl_pl` nem `dl_ebit` (`None`). Enquanto `weighted_score` isenta financeiras de apenas 2 flags (`passivo_ativo` e `liquidez_corrente`), `_calc_piotroski` e `_calc_buffett_moat_score` **não têm nenhuma adaptação para financeiras**:
  - Todo banco perde automaticamente `P4 (DL/PL ≤ 0,5)`, `P5 (Liq. Corrente ≥ 1,5)` e `P6 (Passivo/Ativo ≤ 0,4)` no Piotroski, além de `moat_roic`, `moat_baixa_divida` e `moat_margem_bruta` no Moat!
  - Resultado real na base hoje: **`BBAS3` tem Moat `1/10 (FRACO)` e Piotroski `4/9`**, ficando atrás de construtoras cíclicas de baixa margem (`PLPL3` tem Score `77,5` e Piotroski `7/9`; `MELK3` tem Score `81,2`)!
- **Elétricas e Saneamento (`EGIE3`, `EQTL3`, `TAEE11`, `SBSP3`):** Concessões de transmissão/distribuição com receitas reajustadas por IPCA/IGP-M operam estruturalmente com project finance (`DL/EBITDA` entre `2,5×` e `4,0×` e `DL/PL > 1,0`) e ciclos de CapEx pesado. Resultado real na base hoje: **`EGIE3` recebe Moat `1,5/10` e BRank `36,5` (vermelho)** e **`EQTL3` recebe BRank `32,0` (vermelho)** — duas das maiores referências históricas de alocação de capital da bolsa brasileira!

### 3.5 Bug de Indicador: `DL/EBIT` Lido Como se Fosse `DL/EBITDA`
- Em `valuation_calculator.py` (linha 557):
  ```python
  dl_ebitda = _safe_float(indicators.get("dividaliquidaebit"))
  ```
- O arquivo `all_indicators.json` contém `dividaliquidaebit` (**Dívida Líquida / EBIT**), e **não** `DL/EBITDA`. Como $\text{EBIT} = \text{EBITDA} - \text{D\&A}$, empresas intensivas em ativos fixos e amortização de concessão (elétricas, telecom, óleo e gás como `PRIO3` onde `dividaliquidaebit = 7,54`, papel e celulose, locadoras) têm `DL/EBIT` muito maior que `DL/EBITDA`, reprovando injustamente no corte `DL_EBITDA_MAX = 3.0` (e exibindo o número sob o rótulo incorreto `DL/EBITDA` na UI!). Nota: `financials_history.json` **já coleta `dl_ebitda` e `ebitda` reais** na DRE!

### 3.6 Tripla Contagem Estática no `BRank` vs. Piotroski Original ($\Delta$)
- O F-Score original de Joseph Piotroski (2000) foi criado especificamente para separar *vencedores* de *armadilhas* entre ações baratas medindo **variações anuais ($\Delta$)**: $\Delta\text{ROA} > 0$, $\text{FCO} > \text{Lucro}$ (accruals), $\Delta\text{Alavancagem} < 0$, $\Delta\text{Liquidez} > 0$, **ausência de diluição acionária ($\Delta\text{Ações} \le 0$)**, $\Delta\text{Margem Bruta} > 0$ e $\Delta\text{Giro do Ativo} > 0$.
- Na adaptação atual (`_calc_piotroski`), `P4`, `P5`, `P6` e `P9` viraram cortes estáticos (`DL/PL ≤ 0,5`, `Liq ≥ 1,5`, `Passivo/Ativo ≤ 0,4`, `ROE ≥ 15%`) — repetindo métricas que já estão no `weighted_score` e no `buffett_moat`. Assim, o `BRank` conta `ROE` e `DL/PL` **três vezes**, perdendo a capacidade de detectar **inflexão operacional**! *(Curiosidade: no gerador de PDF em `index.html` linhas 2380–2386, os textos `PIOTROSKI_LABELS_LOCAL` ainda descrevem "DL/PL reduzindo" e "Liquidez melhorando", divergindo do cálculo real do backend).*

### 3.7 Score de "Acumulação Silenciosa" Confunde Sangria Lenta com Compra Institucional
- A condição atual `(Close < close_avg_6m) AND (Volume < volume_avg_6m)` marca como "acumulação" qualquer ação que esteja derretendo lentamente abaixo da média de 6 meses por desinteresse do mercado (liquidez secando em small caps em tendência de baixa).
- Acumulação institucional real (Wyckoff / fluxo) exige **absorção**: o preço para de fazer novas mínimas mesmo com testes vendedores, o **OBV (On-Balance Volume)** ou **Chaikin Money Flow** faz mínimas ascendentes enquanto o preço lateraliza, e os dias de alta passam a ter volume maior que os dias de queda.

### 3.8 Pequenos Bugs Técnicos Encontrados na Auditoria do Código
1. **`api_server.py` (linha 93):** No fallback de `monitoring_stocks` dentro de `/api/decision`, grava `"unified_rank": m.get("rank")`. Porém `m["rank"]` é a contagem de critérios `0–21`, não o `BRank` (`0–100`), derrubando o BRank do ativo para vermelho (~`14`).
2. **`decision_service.py` (linhas 338–351):** `_save_decision_stocks()` faz `open(path, "w")` direto em vez de escrita atômica via `stock_repository.py`. Como roda em thread a cada 30 min, uma leitura simultânea em `/api/decision` pode pegar o JSON truncado (`JSONDecodeError`).
3. **Divergência de `dy_real` entre serviços:** `valuation_calculator.py` (linha 594) usa `dividends_sum_12m / price_now` (que aprova o flag `dy_ok`), enquanto `decision_service.py` (linha 119) e `portfolio_service.py` (linha 53) usam `avg_dividends_5y / price_now`, e o tooltip do modal (`index.html` linha 2547) ainda diz *"soma dos dividendos pagos nos últimos 12 meses"*.
4. **`portfolio_service.py` (linhas 301–304) em ativos `FORA_CRITERIOS`:** passa `forced_val.get("dy_real")` (calculado antes de atualizar `price_now`) em vez de `live_f["dy_real"]`, e assume `owner_earnings_positivo = True` mesmo quando `forced_val["buffett_moat"]["flags"]["moat_owner_earnings_ok"]` é `False`.
5. **Poluição por Múltiplas Classes do Mesmo Emissor:** `KLBN3/KLBN4/KLBN11`, `SAPR3/SAPR4/SAPR11`, `UNIP3/UNIP6`, `POMO3/POMO4`, `BBDC3/BBDC4` ocupam vagas independentes na lista e distorcem o cálculo de amplitude de mercado (`baixa_ratio`).
6. **Efeito Base COVID no CAGR de 5 Anos (2020 → 2025):** `cagr_lucro` de 5 anos compara 2025 contra 2020 (ano de lockdowns), inflando artificialmente o crescimento de varejo, indústria e construção civil, e gerando `None` em 264/617 ativos que tiveram prejuízo pontual na pandemia.
7. **`stock_validator.py` (linha 102) ignora `CONSECUTIVE_FAILURES_INVALID`:** Embora `config/rules.py` defina `CONSECUTIVE_FAILURES_INVALID = 3` (exigindo 3 falhas seguidas antes de invalidar um ticker), `stock_validator.py` faz `final_is_valid = is_valid` na primeira falha — qualquer timeout pontual do Yahoo Finance exclui uma ação válida por 7 dias.

---

## 4. Solução para o Problema #1: Como Saber se a Empresa Realmente Está no Preço Justo

Investidores institucionais nunca confiam em uma fórmula única de preço justo porque **cada modelo tem um ponto cego**. A certeza sobre o preço justo nasce de **4 melhorias estruturais**:

```mermaid
flowchart TD
    A["Dados Limpos do Ativo + Macro BCB e NTN-B"] --> B{"Classificador de Arquetipo Setorial"}
    B -->|"1. Bancos e Seguros"| C1["Justified P/VP (Gordon ROE vs Ke) + Bazin Recorrente"]
    B -->|"2. Concessoes e Utilities"| C2["DDM do Acionista + EV/EBITDA Historico 5a"]
    B -->|"3. Ciclicas e Commodities"| C3["Lucro e EBITDA Normalizados de Ciclo (7a IPCA)"]
    B -->|"4. Compounders e Geral"| C4["DCF 2-Estagios c/ Owner Earnings de Manutencao"]
    C1 & C2 & C3 & C4 --> D["Reverse DCF: Crescimento Implicito no Preco Atual"]
    D --> E["Banda de Preco Justo (Piso | Central | Teto) + Convergencia 0/3 a 3/3"]
```

### 4.1 Ancorar o Custo de Capital (`Ke`) na Taxa Real da NTN-B (Tesouro IPCA+)
Em vez de usar `6%` nominal fixo no Bazin e `10%` nominal fixo no DCF, ancore tudo no **custo de oportunidade real brasileiro** (coletado automaticamente via API do BCB / Tesouro Transparente):

- **Custo de Capital Próprio Real ($K_{e,\text{real}}$):**
  $$K_{e,\text{real}} = R_{f,\text{NTN-B longa}} + \beta_{\text{setor}} \times \text{ERP}_{\text{Brasil}}$$
  *(Onde $\text{ERP}_{\text{Brasil}} \approx 4,0\% \text{ a } 4,5\%$ real; $\beta_{\text{utilities/seguros}} \approx 0,75$; $\beta_{\text{mercado}} = 1,0$; $\beta_{\text{cíclicas/small caps}} \approx 1,25$).*
  - Exemplo prático com NTN-B pagando $\text{IPCA} + 6,8\%$:
    - Elétrica de transmissão ($\beta = 0,75$): $K_{e,\text{real}} = 6,8\% + 0,75 \times 4,0\% = 9,8\%$ real ($\approx 14,2\%$ nominal com IPCA de 4%).
    - Varejo / Incorporadora ($\beta = 1,25$): $K_{e,\text{real}} = 6,8\% + 1,25 \times 4,5\% = 12,4\%$ real ($\approx 17,0\%$ nominal).
- **Impacto imediato:** Construtoras arriscadas deixam de ter VIs inflados por desconto de 10%, enquanto concessões previsíveis são precificadas pelo seu risco real!

### 4.2 Bazin Sustentável (Blindado Contra Dividendos Extraordinários)
Substitua o dividendo bruto ponderado por recência pelo **Dividendo Sustentável Normalizado ($D_{\text{sust}}$)**:

$$D_{\text{sust}} = \min\Big(\text{Mediana Ajustada IPCA}(D_{5a}),\; \text{LPA}_{\text{recorrente}} \times \text{Payout}_{\text{sustentável}}\Big)$$

Onde:
- Se `resultado_nao_recorrente == True` (ou `Payout > 90%` sem cobertura de `FCF`), o ano atípico sofre *cap* (winsorização) em $1,25 \times$ a mediana dos demais anos.
- **Alvo Bazin Ajustado à Renda Fixa:**
  - Para empresas de repasse inflacionário puro ($g_{\text{real}} \approx 1\%\text{–}2\%$): exigir `Yield Sustentável` competitivo frente à NTN-B líquida de IR (ex.: `6,5%` a `8,0%`).
  - Isso elimina imediatamente falsos `COMPRA_FORTE` como `VULC3` a `R$ 46,83` ou `UNIP6` a `R$ 140,40`!

### 4.3 Valuation Específico por Arquétipo Setorial (4 Motores)

| Arquétipo | Exemplos B3 | Modelo Principal Correto | Por que funciona melhor |
|-----------|-------------|--------------------------|-------------------------|
| **1. Financeiras (Bancos / Seguros)** | `BBAS3`, `ITUB4`, `BBDC4`, `ABCB4`, `BBSE3`, `PSSA3`, `CXSE3` | **P/VP Justo de Gordon:** $\text{P/VP}_{\text{justo}} = \frac{\text{ROE}_{\text{ciclo}} - g}{K_e - g}$ e $\text{Preço Justo} = \text{VPA} \times \text{P/VP}_{\text{justo}}$ | Bancos não têm `EBITDA` nem `FCF` industrial. Um banco com `ROE = 20%`, `Ke = 14,5%`, `g = 5%` vale exatamente `1,58× VPA`; um banco com `ROE = 12% < Ke` **tem que negociar abaixo de 1,0× VPA** (`0,74× VPA`) para estar no preço justo! |
| **2. Concessões / Utilities (`BEST`)** | `EGIE3`, `EQTL3`, `TAEE11`, `ISAE4`, `SBSP3`, `CSMG3`, `SAPR11` | **DDM de 2 Estágios + `EV/EBITDA` vs Mediana 5a** (usando `DL/EBITDA` real até `4,0×`) | Reconhece a previsibilidade contratual indexada à inflação e não pune dívida saudável de infraestrutura. |
| **3. Cíclicas e Commodities** | `VALE3`, `PETR4`, `PRIO3`, `SUZB3`, `KLBN11`, `GGBR4`, `GOAU4` | **Lucro / EBITDA de Meio de Ciclo (Média 7 anos corrigida por IPCA)** × Múltiplo Histórico Mediano | Evita a clássica armadilha de comprar cíclica a `P/L = 4×` no pico da commodity (quando o preço justo real é sobre o lucro médio do ciclo) e vender a `P/L = 20×` no fundo do ciclo. |
| **4. Compounders e Indústria/Consumo** | `WEGE3`, `TOTS3`, `RADL3`, `VIVT3`, `POMO4`, `LEVE3` | **DCF sobre Owner Earnings Ajustado** ($\text{Lucro Recorrente} + \text{D\&A} - \text{CapEx}_{\text{manutenção}}$) | Separa CapEx de manutenção ($\approx \text{D\&A}$ ou $\text{CapEx/Receita}$ histórico de estado estacionário) do CapEx de expansão que gera `ROIC > Ke`. |

### 4.4 A Prova Real do Preço Justo: Reverse DCF (Expectativa Implícita no Preço)
Esta é a ferramenta mais poderosa usada por gestores fundamentalistas para eliminar a dúvida *"será que minhas premissas de preço justo estão otimistas?"*:

- **Como funciona:** Pegue o `price_now` real da tela hoje, o `LPA recorrente` (ou `Owner Earnings por ação`) e o custo de capital $K_e$, e resolva numericamente (busca binária simples de 20 iterações em Python, < 0,1 ms) para encontrar **$g_{\text{implícito}}$** — a taxa anual de crescimento que o mercado está embutindo nos próximos 10 anos:
  $$P_{\text{atual}} = \sum_{t=1}^{10} \frac{\text{FC}_0 (1 + g_{\text{implícito}})^t}{(1 + K_e)^t} + \frac{\text{FC}_{10}(1 + g_T)}{(K_e - g_T)(1 + K_e)^{10}}$$
- **Por que muda tudo na sua decisão:**
  - Em vez de perguntar *"será que `BBAS3` vale `R$ 40,92`?"*, o card mostra:
    > **Crescimento Implícito no Preço Atual (`R$ 15,52`): `-3,8% a.a. real`** *(Histórico 10a: `+6,2% a.a.`)*
  - Quando uma empresa sólida, lucrativa e com vantagem competitiva está precificada como se o lucro fosse **encolher 4% ao ano por 10 anos**, você **não precisa adivinhar o centavo do preço justo** — a assimetria a seu favor é cristalina!
  - Inversamente, se um papel popular exige $g_{\text{implícito}} = +18\%$ a.a. real por 10 anos, você enxerga na hora que não há margem de segurança.

```python
# Implementação referência Python 3.8+ para valuation_calculator.py (< 0.1 ms por ativo)
def calc_reverse_dcf(price_now, fc0_per_share, ke, g_terminal=0.035, years=10):
    if not price_now or price_now <= 0 or not fc0_per_share or fc0_per_share <= 0 or ke <= g_terminal:
        return None
    lo, hi = -0.30, 0.40  # busca entre -30% a.a. e +40% a.a.
    for _ in range(30):
        mid = (lo + hi) / 2.0
        pv = 0.0
        cf = fc0_per_share
        for t in range(1, years + 1):
            cf = cf * (1.0 + mid)
            pv += cf / ((1.0 + ke) ** t)
        tv = cf * (1.0 + g_terminal) / (ke - g_terminal)
        pv += tv / ((1.0 + ke) ** years)
        if pv < price_now:
            lo = mid
        else:
            hi = mid
    return round(((lo + hi) / 2.0) * 100.0, 2)  # retorna g_implícito em % a.a.
```

### 4.5 Índice de Convergência de Valuation (Selo de Preço Justo `0/3` a `3/3`)
Exiba no Screening e no Modal uma **Banda de Preço Justo** e quantos dos **3 pilares independentes** confirmam o desconto simultaneamente:
1. **Pilar Renda:** `Preço Atual ≤ Alvo Bazin Sustentável` (ou Total Shareholder Yield ≥ meta).
2. **Pilar Intrínseco:** `Margem de Segurança ≥ 20%` no Modelo Setorial (DCF c/ $K_e$ real ou Justified P/VP) **e** `g_implícito < CAGR histórico conservador`.
3. **Pilar Relativo Histórico:** `EV/EBIT` (ou `P/VP` em bancos) negociando no **percentil ≤ 30% da própria história de 5–10 anos** da empresa (múltiplo abaixo da sua própria média histórica!).

Quando um ativo de alta qualidade (`BRank ≥ 70`) marca **Convergência `3/3`**, você sabe com altíssima convicção que a empresa está genuinamente barata.

---

## 5. Solução para o Problema #2: A Hora Exata de Montar Posição (Confluência + Escada de Lotes)

Valuation responde **"O QUE comprar e ABAIXO DE QUANTO"**, mas **valuation tem péssimo timing de curto prazo** — uma ação barata pode cair mais 35% e ficar 14 meses de lado enquanto fundos liquidam posição ou o ciclo de juros aperta (como provam os **82,6%** de sinais `COMPRA_FORTE` hoje em tendência de `BAIXA`!).

Para resolver definitivamente o **momento de entrada**, o app deve unir o motor fundamentalista (`valuation_calculator` + `decision_service`) ao motor técnico (`swing_service`) em um **Protocolo de Confluência + Montagem em 3 Tranches**.

### 5.1 Matriz Valor × Momento (4 Quadrantes de Ação no Screening)

Integre os sinais de tendência/reversão do `swing_service.py` diretamente em cada linha do `decision_stocks.json`, substituindo o sinal puramente estático por um **Status Operacional de Entrada**:

| Quadrante | Condição de Valuation | Condição Técnica / Fluxo | Ação Clara no App |
|-----------|-----------------------|--------------------------|-------------------|
| **🔴 1. Faca Caindo (Aguardar Base)** | Barata (`MoS ≥ 20%` / Zona Compra) | `trend == BAIXA`, `Close < MA20`, `MACD Hist` caindo, sem exaustão | **NÃO COMPRAR AINDA** (apenas colocar no Radar automático de virada). Evita comprar os 82,6% em queda livre! |
| **🟡 2. Zona de Acumulação Inicial (Tranche 1)** | Muito Barata (`Convergência ≥ 2/3` ou `MoS ≥ 25%`) | **Exaustão vendedora:** divergência altista de RSI/MACD, ou `OBV` estável/subindo com compressão de ATR perto de suporte | **MONTAR LOTE 1 (30%)** — o "pé na porta" com margem de segurança máxima. |
| **🟢 3. Gatilho Ideal — Virada Confirmada (Tranche 2)** | Barata (`MoS ≥ 15%` / Zona Compra) | **Inflexão de tendência:** reconquista da `MA20` inclinada para cima + `MACD Hist > 0` (ou Setup `REVERSAL` / `PULLBACK` nota A/B no Swing!) | **MONTAR LOTE 2 (40%)** — a hora exata de maior probabilidade estatística (assimetria fundamental + vento a favor do fluxo!). |
| **🔵 4. Confirmação de Tendência (Tranche 3)** | Ainda abaixo do Teto Justo (`MoS ≥ 5%`) | **Estrutura de Alta:** `MA20 > MA50` subindo + primeiro pullback saudável com baixo volume vendedor | **COMPLETAR POSIÇÃO (30%)** — posição cheia destravada e carregada para dividendos. |

### 5.2 Melhorando o Indicador de Acumulação Institucional (Substituindo a Regra Atual)
Substitua `(Close < avg_6m AND Volume < avg_6m)` por um **Institutional Accumulation Score (0–100)** composto por 4 sinais reais de microestrutura diária (todos calculáveis com o OHLCV que você já baixa!):

1. **Up/Down Volume Ratio (21 pregões) ≥ 1,15 (30 pts):** Soma do volume nos pregões de alta dividida pela soma do volume nos pregões de baixa > 1,15 (compradores agredindo mais forte que vendedores).
2. **Divergência / Inclinação do OBV 21d vs Preço 21d (30 pts):** `slope(OBV_21d) ≥ 0` enquanto o preço está lateral ou descontado abaixo da média de 6 meses (absorção silenciosa real!).
3. **Posição de Fechamento nos Candles — Chaikin Money Flow `CMF(20) > 0` (20 pts):**
   $$\text{MFM}_t = \frac{(C_t - L_t) - (H_t - C_t)}{H_t - L_t}, \quad \text{CMF}_{20} = \frac{\sum_{t=1}^{20} \text{MFM}_t \cdot V_t}{\sum_{t=1}^{20} V_t} > 0$$
   Mede se o ativo fecha sistematicamente na metade superior da barra diária (defesa compradora institucional no fechamento do pregão).
4. **Contração de Volatilidade (`ATR_14 < 0,85 × média(ATR_14, 60d)`) (20 pts):** Queda da volatilidade após correção indica secagem da oferta vendedora (*Volatility Contraction Pattern* / base de Wyckoff).

### 5.3 Calculadora Automática de Montagem de Posição no Modal e na Carteira
Para acabar com a dúvida operacional na hora de enviar a ordem no home broker, adicione no Modal do ativo um card **"Plano de Montagem de Posição"**:
- **Peso-Alvo Sugerido na Carteira:** Definido pelo `BRank` e Arquétipo:
  - *Core `BEST` / Compounder (`BRank ≥ 75`, Convergência ≥ 2/3):* até **7%–8%** da carteira.
  - *Qualidade Sólida (`BRank 60–74`):* até **4%–5%** da carteira.
  - *Cíclica / Turnaround / Small Cap:* teto rígido de **2%–3%** da carteira.
- **Comparação com Custódia Atual (`portfolio_service`):**
  - Se você hoje tem `2,1%` em `BBAS3` e a meta é `6,0%`, o card calcula exatamente quantas ações faltam e divide automaticamente nas **3 Tranches** com os gatilhos objetivos de preço/técnica e espaçamento mínimo de `1,5 × ATR semanal` (nunca fazer preço médio para baixo a cada `R$ 0,20` de queda em faca caindo!).

### 5.4 Checklist Prático de 30 Segundos Antes de Montar Posição (Aplicável Imediatamente)
Enquanto as melhorias de código não são implementadas, valide estas **5 perguntas** antes de qualquer compra:
1. **O dividendo/lucro é recorrente?** (Abra as tendências de 10 anos no modal: se os últimos 1–2 anos dispararam por crédito fiscal ou superciclo de commodity, corte o Alvo Bazin pela mediana de 5 anos).
2. **Qualidade passa pelo arquétipo correto?** (Se for banco/elétrica, ignore a penalidade artificial de Moat/Piotroski atual e olhe `ROE > 15%` para bancos ou `DL/EBITDA < 3,5×` real para elétricas).
3. **Há convergência de desconto?** (O preço atual está simultaneamente abaixo do Bazin recorrente **e** abaixo do múltiplo histórico `P/L` ou `P/VP` de 5 anos?).
4. **Parou de cair?** (Clique no badge de Sinal para abrir o gráfico Swing: se `Preço < MA20 < MA50` e `MACD` caindo sem divergência de `RSI`, **espere** — não compre o Quadrante 1).
5. **Qual lote estou comprando?** (Se é apenas exaustão inicial perto do suporte, compre **no máximo 30%** da posição desejada; guarde os **70%** restantes para a reconquista da `MA20` ou próximo balanço trimestral).

---

## 6. Solução para o Problema #3: Como Enxergar se a Empresa Está Ruim no Ano Corrente (Trimestrais `1T/2T/3T`, `YTD` e `TTM` via StatusInvest)

> **Conexão direta com as facas caindo:** Por que **82,6%** dos sinais `COMPRA_FORTE` hoje estão em tendência de `BAIXA`? Porque o mercado institucional reage imediatamente aos balanços trimestrais (`1T`, `2T`, `3T`) derrubando a cotação quando o lucro do ano corrente piora — enquanto o app continua olhando para o lucro fechado do ano anterior e para os dividendos passados!

### 6.1 Diagnóstico no Código: Os 4 Pontos Cegos que Escondem o Ano Corrente Hoje

1. **O `TTM` (`Últ. 12M`) do StatusInvest JÁ está no seu JSON, mas é descartado no cálculo!**
   - Em `src/backend/services/financials_fetcher.py` (linhas 185–195), a chamada `/acao/getdre?type=0` já extrai a coluna `"Últ. 12M"` (soma móvel dos últimos 4 trimestres publicados, incorporando `1T`, `2T` e `3T` do ano corrente!) e grava como `"ttm"` em `financials_history.json`.
   - **Porém**, em `valuation_calculator.py` (linha 118), `_extract_dre_hist()` converte as chaves com `int(k)`, o que lança `ValueError` em `"ttm"` e **descarta silenciosamente o dado do ano corrente**!
   - **Exemplo real já salvo hoje no seu `financials_history.json` e invisível na UI:**
     - `BBAS3`: `2023` ROE `19,11%` → `2024` ROE `15,83%` → `2025` ROE `8,67%` → **`ttm` ROE `7,98%`** (Lucro caindo de `R$ 16,78 bi` em 2025 para `R$ 15,71 bi` no `ttm`!).
     - `LREN3`: `2025` EBITDA `R$ 4,26 bi` → **`ttm` EBITDA `R$ 3,77 bi` (`-11,4%`)**.
     - `PETR4`: `2025` EBITDA `R$ 354,3 bi` → **`ttm` EBITDA `R$ 320,1 bi` (`-9,6%`)** (além de `dl_ebitda: 1,01`, que o StatusInvest só preenche na chave `ttm`!).
2. **Falta a abertura Trimestre a Trimestre (`1T`, `2T`, `3T`, `4T`) — o `TTM` sozinho pode mascarar quebra recente:**
   - Se uma empresa lucrou `+R$ 300M` no `4T` passado e `+R$ 250M` no `1T`, mas despencou para `+R$ 40M` no `2T` e **prejuízo de `-R$ 80M` no `3T`**, o `TTM` ainda soma **`+R$ 510M` (positivo!)**. Sem ver `1T`, `2T` e `3T` isolados e o acumulado `YTD` (`9M` deste ano vs `9M` do ano passado), você compra uma empresa que acabou de entrar no prejuízo!
3. **`history_fetcher.py` e `buffett_fetcher.py` só consultam séries anuais fechadas do `yfinance`:**
   - `history_fetcher.py` (linha 107) busca `target_years` apenas até `current_year - 1` (`yf_ticker.financials`), e `buffett_fetcher.py` (linhas 69–70) usa `yft.cashflow` e `yft.income_stmt` anuais — deixando **Piotroski (`P1`/`P3`)**, **FCF** e **Owner Earnings** cegos por **12 a 15 meses** até sair o `4T` em março do ano seguinte.
4. **Atualização desalinhada do calendário de ITRs da B3:** `financials_fetcher.py` não roda no scheduler automático e só detecta defasagem quando `ano_atual - ultimo_ano_dre >= 2`, ignorando trimestres novos do ano em curso.

### 6.2 Como Contornar Mantendo o StatusInvest Periodicamente (+ Fallback `yfinance`)

Você **pode continuar usando o próprio StatusInvest periodicamente** com total segurança, reaproveitando o parser `parse_statusinvest_value()` que já existe em `financials_fetcher.py`!

```mermaid
flowchart LR
    SI0["StatusInvest getdre/getativos/getfluxocaixa (Anual + TTM)"] --> FH["financials_history.json"]
    SIQ["StatusInvest modo Trimestral (ultimos 8 a 12 trimestres: 1T..4T)"] --> FH
    YFQ["yfinance quarterly_income_stmt + quarterly_cashflow (CapEx + Fallback)"] --> FH
    FH --> CY["Motor de Saude no Ano Corrente (YTD YoY + Ultimo Tri YoY + QoQ Divida)"]
    CY --> UI["Badge no Screening/Carteira + Tabela Trimestral no Modal + Trava no BRank"]
```

#### Passo 1 — Estender `financials_fetcher.py` para Coletar os Últimos 8–12 Trimestres
- Nos mesmos endpoints `/acao/getdre`, `/acao/getativos` e `/acao/getfluxocaixa`, além da visão anual (`type=0`, que já traz `ttm` + 10 anos), buscar a grade **Trimestral** (cerca de 2–3 anos = 8 a 12 colunas `1T2025`, `2T2025`, ..., `3T2026`), salvando em uma nova chave `"trimestral"` dentro de `financials_history.json`:
  ```json
  "trimestral": {
    "quarters": ["3T2026", "2T2026", "1T2026", "4T2025", "3T2025", "2T2025", "1T2025", "4T2024"],
    "dre": {
      "receita_liquida": {"3T2026": 910000000.0, "3T2025": 840000000.0},
      "ebitda":          {"3T2026": 210000000.0, "3T2025": 245000000.0},
      "lucro_liquido":   {"3T2026": -15000000.0, "3T2025": 110000000.0},
      "margem_liquida":  {"3T2026": -1.65,       "3T2025": 13.10}
    },
    "balanco": { "divida_liquida": {"3T2026": 1450000000.0, "4T2025": 980000000.0} }
  }
  ```
- **Complemento e Fallback gratuito via `yfinance`:** `yft.quarterly_income_stmt`, `yft.quarterly_cashflow` e `yft.quarterly_balance_sheet` já fornecem os últimos 4–5 trimestres sem custo extra e suprem o **CapEx trimestral** (que o StatusInvest omite).

#### Passo 2 — Estratégia Anti-Bloqueio: Coleta Periódica Inteligente (Fila Diária + Temporada CVM)
Para nunca sofrer bloqueio de IP no StatusInvest e ter os dados sempre frescos:
1. **Escopo enxuto (~135 ativos em vez de 617):** rodar a coleta trimestral apenas sobre `monitoring_stocks` (~120) + `Carteira` + `Favoritos` + `Radar`.
2. **Fila *Round-Robin* Suave no Scheduler (`api_server.py`):** atualizar apenas **10 a 15 ativos por dia** em background (os mais antigos da fila, levando < 1 minuto/dia com `1,5s` de pausa!). Em 10 dias toda a base gira suavemente sem rajadas.
3. **Gatilho das 4 Janelas Oficiais de Balanços da B3/CVM:**
   - Prazos máximos legais na CVM: **1T** até `15/maio` · **2T** até `15/agosto` · **3T** até `15/novembro` · **4T (DFP)** até `31/março`.
   - O método `get_stale_tickers()` passa a checar `latest_quarter`: passou de 16/maio e o ativo ainda está no `4T` anterior? Entra no topo da fila automática! (Com botão manual `⟳ Atualizar Trimestrais` ou CLI `python3 financials_fetcher.py --quarters --update`).

### 6.3 As 3 Comparações Corretas para Detectar Empresa "Ficando Ruim" no Ano Corrente

> **Regra de ouro contra falsos alarmes de sazonalidade:** Nunca compare DRE de `1T` direto contra `4T` (no varejo, `4T` tem Natal/Black Friday e `1T` é sempre menor; no agro e setor elétrico há sazonalidade de safra/chuvas). Compare **DRE sempre contra o mesmo período do ano anterior (`YoY`)**, e **Dívida/Caixa contra o trimestre anterior (`QoQ`)**:

1. **Acumulado no Ano Corrente (`YTD YoY`: ex. `9M26 vs 9M25`, `6M26 vs 6M25` ou `3M26 vs 3M25`):**
   Soma os $k$ trimestres já divulgados no ano corrente ($k \in \{1, 2, 3\}$) contra os **mesmos $k$ trimestres do ano anterior**:
   $$\Delta\text{Lucro}_{\text{YTD}} = \frac{\sum_{q=1}^{k} \text{LL}_{q,\text{atual}}}{\sum_{q=1}^{k} \text{LL}_{q,\text{anterior}}} - 1, \qquad \Delta\text{EBITDA}_{\text{YTD}} = \frac{\sum_{q=1}^{k} \text{EBITDA}_{q,\text{atual}}}{\sum_{q=1}^{k} \text{EBITDA}_{q,\text{anterior}}} - 1$$
2. **Aceleração ou Piora na Ponta (`Último Trimestre Isolado YoY` vs `YTD YoY`):**
   - Se `9M26` cai `-5%`, mas o `3T26 vs 3T25` tombou **`-38%`** com queda de Margem EBITDA de `-4 p.p.`, a empresa **está piorando rapidamente na margem**!
   - Se `9M26` cai `-15%` (por um `1T` ruim), mas o `3T26 vs 3T25` já subiu **`+22%`**, a empresa **já virou a esquina (inflexão positiva)** antes de aparecer no balanço anual!
3. **Estresse de Balanço no Ano (`QoQ` / `YTD`):**
   - Evolução da `Dívida Líquida` e do `DL/EBITDA TTM` do fim do ano passado (`4T`) para o trimestre atual, além de checar se o `FCO` trimestral cobriu juros e CapEx.

### 6.4 Semáforo do Ano Corrente (`Pulso Trimestral`) + Trava Automática de Compra

| Status no Ano Corrente | Regra Objetiva | Efeito Prático no Screening, Carteira e Modal |
|------------------------|----------------|-----------------------------------------------|
| **🟢 FORTE / ACELERANDO** | Lucro e EBITDA `YTD YoY ≥ 0%` (ou crescendo real), último tri positivo e margens estáveis/subindo | Destrava `COMPRA_FORTE` / Tranches normais. Badge `🟢 3T +18%` na tabela. |
| **🟡 ATENÇÃO / DESACELERANDO** | Queda moderada de Lucro ou EBITDA `YTD YoY` (`-5%` a `-25%`), mas empresa segue lucrativa e sem explosão de dívida | Mantém em observação; limita entrada inicial ao Lote 1 conservador. Badge `🟡 3T -12%`. |
| **🔴 DETERIORANDO NO ANO** | **Prejuízo no último trimestre ou no `YTD`**, **ou** queda de Lucro/EBITDA `YTD YoY > 25%`, **ou** `DL/EBITDA` saltando `> +1,0×` no ano | **Trava anti-armadilha:** bloqueia selo `COMPRA_FORTE` (rebaixa para `AGUARDAR_BALANCO`), aplica penalidade multiplicativa no `BRank` (`× 0.80`) e exibe alerta vermelho **`🔴 Alerta 3T: Prejuízo / -42% A/A`**! |

**Na interface (`index.html`), a visualização fica imediata em 3 lugares:**
1. **Screening e Carteira:** nova coluna compacta **`Ano Atual`** (no mesmo espírito visual da sua mini-coluna `div_ytd` de proventos do ano!), mostrando `🟢 9M +14%`, `🟡 6M -9%` ou `🔴 3T Prej.` com tooltip completo de Receita, EBITDA, Lucro e Margem do ano corrente.
2. **Tabela de Tendências do Modal:** inclusão imediata da coluna **`Últ. 12M (TTM)`** ao lado do último ano fechado + botão de alternância **`Anual (10a) | Trimestral (1T..4T + YTD)`**.
3. **Gráfico "Lucro Trimestral & Acumulado no Ano"** espelhando o excelente gráfico `Dividendos por Ano (2026 ⟳)` que você já tem no modal!

---

## 7. Solução para o Problema #4: Cofre Histórico Permanente e Backup Anti-Perda (Caso StatusInvest e `yfinance` Saiam do Ar)

### 7.1 Riscos Reais de Perda de Histórico Encontrados no Código Atual

Ao inspecionar `stock_repository.py`, `financials_fetcher.py` e `history_fetcher.py`, identificamos **3 armadilhas silenciosas de perda de dados** que tornam esse backup indispensável antes mesmo de rodar novas coletas:

1. **Sobrescrita Destrutiva em Falha Parcial (`financials_fetcher.py` linhas 473–480 + `stock_repository.py` linha 533):**
   - Hoje `save_financials()` substitui o bloco inteiro do ticker (`data["stocks"][ticker] = entry`).
   - Se num dia de instabilidade o StatusInvest bloquear `/getdre` e `/getativos` (retornando `{}`), mas o `yfinance` retornar os 4 anos de `fluxo_caixa`, a política atual de falha parcial **grava `dre: {}` e `balanco: {}` por cima do ticker**, apagando os 10 anos de DRE e Balanço que você já tinha!
2. **Descarte Automático dos Anos Antigos (Janela Móvel sem Acumulação):**
   - A cada ano novo, `year_min = current_year - 10` descarta o ano mais antigo (`2015`, depois `2016`...), e o `yfinance` só entrega os últimos 4 anos de `cashflow` / `income_stmt` / `net_income_per_year`. Sem **merge incremental**, você perde o histórico antigo em vez de acumular uma base própria de 15–20 anos!
3. **Reset Zero-Backup em Caso de Corrupção (`stock_repository.py` linhas 178–180):**
   - Se `financials_history.json` ou `stock_history.json` sofrer qualquer erro de leitura, `_load_ticker_file()` chama `rebuild_ticker_file()` e **recria o arquivo vazio (`stocks: {}`) por cima**, sem guardar cópia nem restaurar de backup (diferente do `custody_repository.py`, que protege o `.xls` com 30 backups).

### 7.2 Arquitetura em 3 Camadas: "Cofre Histórico Permanente" (`vault_backup_service.py`)

```mermaid
flowchart TD
    F["Fetchers (StatusInvest, yfinance, CVM)"] --> SG{"1. Smart Merge + Sanity Gate (stock_repository.py)"}
    SG -->|"Preserva anos/tris antigos e bloqueia resposta vazia"| JSON["JSONs Vivos em data/ (financials_history, stock_history, all_indicators)"]
    JSON -->|"Pre-update hook automatico"| SNAP["2. Snapshots GFS Compactados (.json.gz + SHA-256) em data/backups/vault/"]
    JSON -->|"Exportacao sob demanda ou trimestral"| COLD["3. Cold Vault Portavel (SQLite unico b3_vault.sqlite + .zip p/ Drive, NAS e Modo Offline)"]
```

#### Camada 1 — *Smart Merge* Incremental (*Append-Only* para Anos e Trimestres Fechados)
Alterar `save_financials()` e `save_history()` em `src/backend/repositories/stock_repository.py` para **nunca apagar passado válido**:
- **Fusão por campo e por período (`merge_deep_by_period`):** se `BBAS3` já possui `2015..2025` salvos e a nova coleta trouxer `2017..2026` (ou falhar trazendo `{}`), o repositório **mantém `2015` e `2016` intactos** e apenas acrescenta/atualiza períodos com valor válido (`not None`).
- **Acúmulo perpétuo de `yfinance` e `all_indicators`:** o CapEx/FCF de 4 anos do `yfinance` e cada atualização de `all_indicators.json` passam a acumular série histórica anual/trimestral local — em poucos anos você terá histórico próprio de múltiplos (`P/L`, `P/VP`, `EV/EBIT`, `ROIC`) que nem APIs gratuitas entregam!
- **Guarda de Desdobramento/Grupamento (*Split Guard*):** se os dividendos/preços de 3+ anos passados mudarem todos pela mesma razão exata (ex.: `÷ 2` após split `1:2`), salva o estado pré-split no backup e atualiza a série ajustada com segurança; só aceita sobrescrita destrutiva manual com flag explícita `--reapurar`.

#### Camada 2 — Snapshots Automáticos Compactados com Retenção GFS + Auto-Restore
Seguir o mesmo padrão de excelência já usado na custódia B3 (`data/B3/backups/`), criando `src/backend/data/backups/vault/` (ignorado no `.gitignore`):
- **Snapshot pré-gravação em lote (`.json.gz` + `manifest.json` com hash `SHA-256`):** compactar JSONs de texto com `gzip` nativo do Python reduz ~`88%` do tamanho (todo o histórico de 10 anos de 410 empresas + dividendos + indicadores cai para **~2 a 4 MB por snapshot**!).
- **Trava Anti-Regressão (*Sanity Gate*):** antes de consolidar um lote, compara o total de `tickers × períodos preenchidos` contra o último manifesto; se cair mais de `5%` (sinal de bloqueio/quebra de layout no StatusInvest), **aborta a gravação e alerta no log**.
- **Auto-Recuperação em `_load_ticker_file()`:** se um JSON principal estiver ilegível/corrompido, move o arquivo defeituoso para `.corrupt.<timestamp>` e **restaura automaticamente o último snapshot `.json.gz` válido com SHA-256 conferido** (nunca mais zera a base!).
- **Retenção Inteligente GFS (*Grandfather-Father-Son*):**
  - Mantém os **últimos 7 snapshots de execução** (curto prazo) + **4 semanais** (médio prazo) + **1 snapshot trimestral IMUTÁVEL por temporada de balanços** (`vault_2026_Q1.tar.gz`, `vault_2026_Q2.tar.gz`... — nunca expira; 10 anos inteiros ocupam menos de `150 MB`!).

#### Camada 3 — Cofre Frio Portável (`b3_fundamental_vault.sqlite`) + Modo Sobrevivência Offline
- **Arquivo Único Portável (`SQLite` nativo do Python `sqlite3`, zero dependências externas):**
  - Comando `python3 services/vault_backup_service.py --export` (e botão **"⬇ Baixar Backup Completo do Histórico"** no header/config da UI via `GET /api/backup/export`) gera um único arquivo `b3_vault_YYYY-MM-DD.sqlite` (ou `.zip` com CSVs/JSONs) contendo todas as empresas, DRE, Balanço, Fluxo de Caixa, Trimestrais, Dividendos e Indicadores — fácil de copiar para Google Drive, iCloud, pendrive ou HD externo.
  - Comando `python3 services/vault_backup_service.py --restore <arquivo>` reconstrói todos os JSONs de `src/backend/data/` em segundos em qualquer máquina nova!
- **Modo Sobrevivência Offline (*Fallback Total*):**
  - Se o StatusInvest bloquear de vez **e** o `yfinance` ficar indisponível, o `valuation_calculator.py`, o `decision_service.py` e o Modal continuam funcionando **100% sobre o Cofre Histórico Local** (exibindo badge discreto `📦 Dados do Cofre Local` com a data do último balanço salvo), precisando apenas da cotação corrente (via Brapi, Twelve Data ou planilha) até que você rode uma importação dos `.zip` públicos da CVM!

---

## 8. Novas Possibilidades para Descobrir Bons Ativos Antes do Consenso

Hoje o funil de pré-qualificação (`valuation_calculator.py` linhas 533–550) exige simultaneamente **5 anos seguidos de dividendos + 5 anos seguidos de lucro + P/L > 0 + liquidez ≥ `R$ 200k`**. Isso é ótimo para **Renda Pura madura**, mas **esconde 4 minas de ouro** na B3.

A solução ideal **não é afrouxar a régua da aba Renda**, e sim ter **Lentes / Radares de Descoberta** dedicados sobre os ~617 tickers:

### 8.1 Radar de *Insider Buying* Oficial (CVM Resolução 44 — `VLMO`)
- **O sinal:** Quando o CEO, o CFO ou múltiplos conselheiros compram ações da própria empresa com dinheiro do próprio bolso no mercado à vista, eles conhecem a carteira de pedidos, a regulação e o fluxo de caixa futuro melhor do que qualquer analista externo.
- **Como pontuar (*Cluster Insider Score*):**
  - Compras líquidas de Diretoria/Conselho nos últimos 90 dias > `R$ 500 mil` (ou ≥ 2 executivos diferentes comprando no mesmo mês) **+** ação negociando com `MoS ≥ 20%` = **Alerta de Alta Convicção**. *(Nota: vendas de insiders têm vários motivos pessoais; compras em mercado aberto só têm um motivo: acham que a ação vai subir!).*

### 8.2 Radar de *Total Shareholder Yield* (Recompras + Dividendos + Desalavancagem)
- Muitas empresas excelentes (ex.: `PRIO3`, `TOTS3`, ou bancos/utilities em momentos de múltiplo comprimido) preferem **recomprar e cancelar 5%–10% das próprias ações** (isento de IR para o acionista e aumenta o LPA/dividendo futuro por ação permanentemente!) em vez de distribuir tudo em dividendos hoje.
- **Fórmula:**
  $$\text{Total Shareholder Yield} = \text{DY}_{\text{sustentável}} + \text{Buyback Yield}\;(-\Delta\% \text{Ações em Tesouraria/Total})$$
  Incluir isso descobre *cannibal stocks* (empresas que reduzem sua base acionária ano após ano, multiplicando a participação do sócio silenciosamente).

### 8.3 Radar de *Vacas Leiteiras do Futuro* (Compounders & Dividend Growth)
- Empresas que hoje têm `Payout = 25%–35%` e `DY = 3%–4,5%` porque reinvestem a `ROIC = 22%–30%` (`WEGE3`, `EQTL3`, `RADL3`, `SHUL4` em fases de expansão) dobram o lucro a cada 4–5 anos; em 5 anos, o seu **Yield on Cost (`DY s/PM`)** supera `10%–15%` a.a., batendo empresas estagnadas que pagavam `8%` no dia 1!
- **Critério da lente:** `ROIC - Ke ≥ 5 p.p.` + `CAGR Receita Real ≥ 6%` + `DL/EBITDA ≤ 2,0×` + `g_implícito` razoável no Reverse DCF.

### 8.4 Radar de Inflexão Trimestral (Piotroski $\Delta$ sobre ITR + Magic Formula)
- Ao usar dados trimestrais (`ITR` da CVM, últimos 4 trimestres / TTM vs. 4 trimestres anteriores), você detecta **no 1º ou 2º trimestre de melhora** uma empresa cujo ROIC, margem bruta e geração de caixa livre acabaram de virar para cima enquanto o mercado ainda olha para o ano fechado anterior.
- Combinar **Greenblatt Magic Formula** (`Earnings Yield = EBIT / EV` + `ROIC` ranqueados por percentil) com **Piotroski $\Delta$ ≥ 7** e **Beneish M-Score < -1,78** (filtro anti-fraude contábil) e **Sloan Accrual Ratio** ($\frac{\text{Lucro Líquido} - \text{FCO}}{\text{Ativo Total}} < 5\%$) é um dos setups quantitativos com maior alfa documentado na literatura financeira global e brasileira.

---

## 9. Estudo de APIs Públicas e Fontes Abertas Alternativas (B3, Macro e Global)

### 9.1 Fragilidades das Fontes Atuais do Projeto
1. **Google Finance (Scraping HTML em `price_service.py`):** Depende das classes CSS ofuscadas `N6SYTe` / `YMlKec fxKbKc` e faz requisições sequenciais por ticker; qualquer mudança de layout do Google derruba a fonte primária.
2. **StatusInvest (`all_indicators.json` manual + endpoints internos em `financials_fetcher.py`):** Exige exportação manual periódica do CSV/JSON de 617 ativos (causando defasagem de `P/L`, `LPA`, `VPA`, `ROIC`) e depende de endpoints web internos não documentados com rate limit lento (`1,5s` por chamada).
3. **`yfinance` (Yahoo Finance):** Excelente biblioteca gratuita, mas sofre com falhas silenciosas ocasionais em séries de dividendos `.SA`, atrasos em ajustes de bonificação/desdobramento da B3 e histórico de fluxo de caixa restrito a ~4 anos.

### 9.2 Mapa Completo de APIs Públicas e Gratuitas Avaliadas

> **Aviso importante descoberto na pesquisa:** Muitas APIs americanas famosas (**Financial Modeling Prep / FMP**, **Finnhub** e **Alpha Vantage**) **restringem seus planos gratuitos exclusivamente a ações dos EUA**, retornando erro `403` ou dados vazios para tickers `.SA` da B3! A tabela abaixo separa exatamente o que funciona de verdade no Brasil sem custo:

| Fonte / API | Custo / Limite Gratuito | Autenticação | Cobertura B3 / Brasil | Melhor Uso no Seu App |
|-------------|-------------------------|--------------|-----------------------|-----------------------|
| **1. Portal Dados Abertos CVM** (`dados.cvm.gov.br`) | **100% Gratuito e Ilimitado** (arquivos `.zip`/`.csv` oficiais) | Nenhuma | **Total e Oficial** (`DFP` anual, `ITR` trimestral, `FRE` ações/recompras, `VLMO` **Insiders**, `IPE` avisos de dividendos) | **Fonte primária oficial** para eliminar o export manual do `all_indicators.json`, ter balanços trimestrais (`ITR` TTM) e criar o **Radar de Insiders (`VLMO`)**! |
| **2. Banco Central — API SGS** (`api.bcb.gov.br`) | **100% Gratuito** (JSON REST direto ou lib `python-bcb`) | Nenhuma | **Oficial Macro Brasil** (Selic `432`/`1178`, IPCA `433`, CDI `12`, PTAX `1`, IBC-Br `24363`) | Alimentar automaticamente Selic, IPCA 12m (para deflacionar lucros/dividendos históricos) e indicadores na `Market Bar`. |
| **3. Banco Central — API Olinda Focus** (`olinda.bcb.gov.br`) | **100% Gratuito** (OData JSON REST / `python-bcb`) | Nenhuma | **Consenso de Mercado BCB** (IPCA, Selic, PIB e Câmbio esperados para +12m/+24m/+36m) | Projetar $g_T$ nominal/real e expectativas de juros futuros no cálculo dinâmico do $K_e$. |
| **4. Tesouro Transparente (Tesouro Direto)** | **100% Gratuito** (CSV/JSON oficial diário) | Nenhuma | **Taxas diárias das NTN-Bs** (`Tesouro IPCA+ 2035 / 2045`) e Pré-fixados | Obter a **taxa livre de risco real exata do dia** ($R_{f,\text{NTN-B}}$) para o DCF e para o Spread Bazin Dinâmico! |
| **5. Brapi (`brapi.dev` + SDK `brapi`)** | **Plano Gratuito Generoso** (~15.000 req/dia para cotações básicas) | API Key gratuita (`Bearer`) | **Nativa B3** (Ações, FIIs, ETFs, BDRs, cotações em lote, dividendos básicos) | **Substituta ideal #1 para o scraping do Google Finance** no `PriceService`! Busca múltiplos tickers por chamada JSON limpa. *(Nota: balanços longos na Brapi exigem plano Pro, então use CVM para balanços e Brapi para preços!).* |
| **6. Twelve Data (`twelvedata.com`)** | **Gratuito até 800 créditos/dia** (8 req/min) | API Key gratuita | **Suporta B3** no free tier (OHLCV e cotações) | Ótimo **fallback secundário** estruturado para cotações/séries quando Brapi e `yfinance` falharem. |
| **7. IPEADATA (`ipeadata.gov.br/api/odata4`) & IBGE SIDRA** | **100% Gratuito** (OData4 JSON) | Nenhuma | Macro setorial brasileiro, índices de preços (IGP-M, INCC para construtoras/elétricas), crédito e varejo | Ajustar inflação específica de contratos (ex.: IGP-M em `TAEE11`, INCC em incorporadoras). |
| **8. Dados de Mercado / Bolsai / Fintz** | Freemium / Trial (planos pagos acessíveis) | API Key | Balanços CVM já higienizados em JSON REST + indicadores TTM (Bolsai inclusive tem suporte MCP) | Opção caso queira evitar manter um script ETL próprio dos CSVs da CVM e prefira JSON pronto de múltiplos TTM. |
| **9. FRED (`fred.stlouisfed.org`) & SEC EDGAR (`data.sec.gov`)** | **100% Gratuito** (JSON REST oficial) | FRED: Key grátis; SEC: apenas `User-Agent` | Macro Global / EUA (Treasury 10Y, VIX, Fed Funds, Commodities globais) e Stocks/REITs americanos | Enriquecer regime macro global e permitir, no futuro, expandir o mesmo motor do app para **Stocks e REITs nos EUA**! |
| **10. EODHD / FMP / Finnhub / Alpha Vantage** | EODHD: só 20 req/dia grátis; FMP/Finnhub/AV: **sem `.SA` no grátis** | API Key | ❌ Restrito/Inviável no plano gratuito para B3 | **Não recomendado** para os 120–600 ativos da B3 no plano gratuito. |

### 9.3 Arquitetura Recomendada de Dados (100% Automatizada, Gratuita e Sem Scraping Frágil)

```mermaid
flowchart LR
    subgraph Fontes["Fontes Publicas Oficiais e APIs JSON"]
      BRAPI["Brapi API (JSON) - Cotacoes B3 em lote"]
      YF["yfinance - Fallback OHLCV e Dividendos"]
      CVM["CVM Dados Abertos - DFP, ITR, FRE e VLMO Insiders"]
      BCB["BCB SGS e Olinda Focus - Selic, IPCA e Consenso"]
      TD["Tesouro Transparente - Taxa Real NTN-B 2035"]
    end

    BRAPI -->|"Primario (30 min)"| PS["price_service.py"]
    YF -->|"Fallback"| PS
    CVM -->|"Semanal / Trimestral"| ETL["cvm_etl_service.py (TTM + LPA/VPA + Insiders)"]
    BCB & TD -->|"Diario (1x/dia)"| MAC["macro_service.py (Ke real, NTN-B, IPCA)"]

    PS & ETL & MAC --> VAL["valuation_calculator.py + decision_service.py"]
```

**Ganhos diretos dessa nova arquitetura de dados:**
1. **Fim da exportação manual do StatusInvest (`all_indicators.json`):** Um coletor leve da CVM baixa 1 único arquivo `.zip` anual/trimestral (`itr_cia_aberta_2026.zip` / `dfp_cia_aberta_2025.zip`, ~15 MB) contendo **todas as empresas da B3 de uma só vez** em 5 segundos, sem tomar *rate limit* nem bloqueio de IP!
2. **Preços em lote rápidos e estáveis:** Em vez de 127 chamadas HTML ao Google Finance a cada 30 min, a `Brapi` (com fallback `yfinance`) resolve cotações em JSON estruturado em poucos segundos.
3. **Custo de capital vivo:** 1 chamada diária ao BCB/Tesouro atualiza a NTN-B real e o IPCA 12m para todo o sistema.

```python
# Exemplo direto (sem chave de API, usando apenas httpx já presente no projeto):
# 1) Selic Meta (432) e IPCA últimos 12 meses (433) via Banco Central SGS:
#    GET https://api.bcb.gov.br/dados/serie/bcdata.sgs.432/dados/ultimos/1?formato=json
#    GET https://api.bcb.gov.br/dados/serie/bcdata.sgs.433/dados/ultimos/12?formato=json
# 2) Insiders (CVM Resolução 44 - Valores Mobiliários Negociados):
#    GET https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/VLMO/DADOS/vlmo_cia_aberta_2026.zip
# 3) Demonstrações Trimestrais Oficiais (ITR CVM):
#    GET https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/ITR/DADOS/itr_cia_aberta_2026.zip
```

---

## 10. Padronização Multi-IA Implementada (Claude, Gemini, Antigravity, Codex, Cursor e Qualquer IA)

Atendendo ao seu pedido de deixar o repositório **100% genérico para funcionar com Claude, Gemini ou qualquer outra IA sem retrabalho nem duplicação de regras**, implementamos o padrão aberto da indústria (**Single Source of Truth em `AGENTS.md` + Pontes Leves por Ferramenta + Skill Progressiva**):

### 10.1 Arquivos Criados / Atualizados no Repositório

| Arquivo | Ferramentas de IA que Leem Automaticamente | Papel na Arquitetura Multi-IA |
|---------|--------------------------------------------|-------------------------------|
| **[AGENTS.md](../AGENTS.md)** | **Google Antigravity, Gemini CLI, OpenAI Codex, Cursor, Windsurf, GitHub Copilot, Cline, Roo Code, Aider, Zed, Opencode** | **Fonte Única da Verdade.** Contém a tabela de leitura progressiva de `src/brain/`, a árvore real completa (todos os 15 serviços e repositórios), comandos exatos de execução/testes, invariantes de engenharia e uso condicional/agnóstico do `graphify-ts`. |
| **[CLAUDE.md](../CLAUDE.md)** | **Claude Code / Anthropic** | Ponte enxuta com import nativo `@AGENTS.md` + instrução de fallback caso aberto por outro wrapper. Nunca fica desatualizado em relação ao `AGENTS.md`. |
| **[GEMINI.md](../GEMINI.md)** | **Gemini CLI / ecossistema Google** | Ponte enxuta com `@AGENTS.md` + referência direta ao `AGENTS.md` (projetada para não duplicar tokens no Antigravity, que já carrega `AGENTS.md` nativamente). |
| **[.cursor/rules/project-rules.mdc](../.cursor/rules/project-rules.mdc)** | **Cursor IDE** | Regra `.mdc` com `alwaysApply: true` apontando para `AGENTS.md` e reforçando as 5 invariantes críticas do projeto. |
| **[.github/copilot-instructions.md](../.github/copilot-instructions.md)** | **GitHub Copilot (VS Code / GitHub)** | Ponte automática para o Copilot seguir `AGENTS.md` e a leitura seletiva de `src/brain/`. |
| **[.agents/skills/yfinance-pipeline/SKILL.md](../.agents/skills/yfinance-pipeline/SKILL.md)** | **Antigravity, Gemini, agentes compatíveis com Agent Skills** | *Skill* carregada sob demanda (*progressive disclosure* — custo quase zero de tokens quando inativa) ensinando a ordem exata de atualização dos JSONs e verificação com `pytest`. |
| **[.claude/settings.json](../.claude/settings.json) & [.gitignore](../.gitignore)** | **Claude Code / Git** | Removidos caminhos absolutos presos à máquina Linux antiga (`/home/fabiano/...`), substituídos por permissões portáveis (`pytest`, `curl localhost:5000`), e adicionado `.claude/settings.local.json` ao `.gitignore`. |

### 10.2 O que foi Corrigido nas Regras para Funcionarem em Qualquer IA
1. **Graphify MCP agora é condicional (não bloqueante):** O antigo `CLAUDE.md` ordenava usar `retrieve`/`impact` obrigatoriamente antes de ler arquivos, o que quebrava ou confundia IAs quando o servidor MCP `graphify-ts` não estava rodando ou em um clone limpo (já que `graphify-out/` está no `.gitignore`). Agora qualquer IA usa o `graphify-ts` **se disponível** e faz fallback limpo para `grep`/`ripgrep` + `src/brain/` caso contrário.
2. **Proteção explícita de contexto:** As regras instruem qualquer IA a **não ler** o índice legado monolítico `src/brain/brain_yfinance.md` (82 KB) e a **não inspecionar** `src/doc_initial/` nem `src/knowledge_base/` sem pedido explícito.
3. **Mapa completo do código real:** Atualizado com todos os serviços adicionados recentemente (`swing_service`, `swing_journal_service`, `darf_service`, `dividend_service`, `history_dashboard_service`, `portfolio_operations_service` e `custody_repository`).

### 10.3 E se Você Quiser Usar IA *Dentro* do Próprio App no Futuro? (Arquitetura LLM Agnóstica)
Hoje o app em Python/JS não chama nenhuma API de LLM em tempo de execução — toda a lógica é determinística. Caso futuramente você queira adicionar um **"Analista de Fatos Relevantes / Notas Explicativas CVM"** (ex.: resumir por que o lucro da `VULC3` teve spike fiscal ou ler o release trimestral de um ativo da Carteira), a recomendação arquitetural é:
- Criar um único `src/backend/services/ai_analyst_service.py` baseado em variáveis de ambiente genéricas (`AI_PROVIDER=gemini|claude|openai|ollama`, `AI_MODEL`, `AI_API_KEY`, `AI_BASE_URL`), usando `litellm` ou um *Adapter* HTTP mínimo de 40 linhas.
- Manter os prompts do analista em arquivos Markdown puros em `src/backend/config/prompts/` (sem tags proprietárias de um único modelo) — assim o mesmo app funciona com **Gemini**, **Claude**, **OpenAI** ou **modelos locais gratuitos no seu computador via Ollama**.

---

## 11. Plano de Evolução Priorizado (Roadmap Prático em 4 Fases)

Para transformar este estudo em resultado real na sua carteira sem quebrar o que já funciona, esta é a sequência recomendada de maior retorno por esforço:

### Fase 1 — Blindagem do Histórico (Backup/Cofre), Bugs Críticos e Visibilidade no Ano Corrente (2 a 3 dias)
1. **Ativar primeiro o Cofre Histórico e Backup Anti-Perda (`vault_backup_service.py` + `stock_repository.py`):**
   - Implementar **Smart Merge incremental** em `save_financials()` e `save_history()` (nunca apagar anos/trimestres antigos nem sobrescrever com `{}` em falhas parciais do StatusInvest/`yfinance`).
   - Criar snapshots automáticos `.json.gz` com `SHA-256` em `data/backups/vault/` (retenção GFS: 7 recentes + 4 semanais + trimestrais permanentes), auto-restore em `_load_ticker_file()` e exportação/restauração em arquivo único portável (`b3_vault.sqlite` / `.zip`).
2. **Corrigir os bugs pontuais de código identificados na auditoria:**
   - Usar `lpa` direto de `indicators.get("lpa")` em `_calc_dcf()` e recalcular `P/L`, `P/VP` e `margin_of_safety` com o `price_now` ao vivo em `decision_service.py` / `api_server.py`.
   - Substituir `open(path, "w")` por escrita atômica em `decision_service._save_decision_stocks()` via `stock_repository.py`.
   - Corrigir `"unified_rank": m.get("rank")` em `api_server.py` (linha 93), o uso de `CONSECUTIVE_FAILURES_INVALID` em `stock_validator.py` (linha 102) e o cálculo de `FORA_CRITERIOS` em `portfolio_service.py`.
   - Usar `dl_ebitda` real de `financials_history.json` (ou calcular `divida_liquida / ebitda`) em vez de `dividaliquidaebit`, e unificar a definição de `dy_real` + tooltips.
3. **Destravar imediatamente o `TTM` já existente + Coleta Trimestral (`1T..4T`) via StatusInvest/`yfinance`:**
   - Expor o `"ttm"` que já está salvo em `financials_history.json` nas tendências do Modal e nos cálculos de `dl_ebitda`, `ROE` e `Margem Líquida`.
   - Estender `financials_fetcher.py` para coletar os últimos 8–12 trimestres no StatusInvest (com fallback `yfinance.quarterly_income_stmt` / `quarterly_cashflow`), calculando `YTD YoY` (`3M/6M/9M`), `Último Tri YoY` e o **Semáforo do Ano Corrente** (🟢/🟡/🔴) com trava anti-armadilha no Screening e na Carteira.
4. **Automatizar o pipeline completo no scheduler (`api_server.py`):**
   - Rodar automaticamente em background `history_fetcher` → fila suave diária de `financials_fetcher` (alinhada às 4 janelas de ITR da CVM: mai/ago/nov/mar) → `valuation_calculator` → `decision_service`, eliminando para sempre o bug de `p_now_p_min < 1.0` e resultados defasados.
5. **Deduplicar classes de ações por emissor (opcional por toggle na UI):** Mostrar por padrão a classe de maior liquidez/yield (`ITUB4`, `BBDC4`, `KLBN11`, `SAPR11`, `UNIP6`, `POMO4`).

### Fase 2 — Preço Justo Realista para o Brasil (3 a 5 dias)
1. **Integrar `macro_service.py` (BCB SGS + Tesouro IPCA+):** Buscar Selic, IPCA 12m e taxa real da NTN-B 2035 automaticamente (1× ao dia, 100% gratuito e sem chave).
2. **Implementar os 4 Motores Setoriais + Bazin Sustentável:**
   - **Justified P/VP** (`(ROE - g)/(Ke - g)`) e adaptações de score para Bancos e Seguradoras (corrigindo a nota injusta de `BBAS3`, `ITUB4`, `BBSE3`).
   - Régua específica de alavancagem para Concessões/Utilities (`EGIE3`, `EQTL3`, `TAEE11`, `SBSP3`).
   - Lucro médio real de ciclo (5–7 anos deflacionados pelo IPCA) para Cíclicas/Commodities (`VALE3`, `PETR4`, `UNIP6`, `KLBN11`).
   - Cap de dividendos não recorrentes no Bazin Sustentável.
3. **Adicionar Reverse DCF (`g_implícito`) e Convergência `0/3` a `3/3` no Modal e no Screening.**

### Fase 3 — Hora Exata de Montar Posição (Confluência + Tranches) (3 a 4 dias)
1. **Unificar `swing_service` + `decision_service`:** Exibir na tabela do Screening o **Quadrante Valor × Momento** (`Faca Caindo` vs `Base/Exaustão` vs `Virada Confirmada`).
2. **Substituir o cálculo de Acumulação Silenciosa:** Implementar `Up/Down Volume Ratio` + `OBV Slope` + `Chaikin Money Flow (CMF 20)` + `Contração de ATR`.
3. **Criar o Card "Plano de Montagem em 3 Lotes"** no Modal do ativo, integrado ao peso atual do ativo na sua `Carteira`.

### Fase 4 — Novas Fontes de Alfa e Independência de Dados (5 a 7 dias)
1. **Integrar `Brapi` no `PriceService`** (substituindo o scraping HTML do Google Finance como fonte primária, mantendo `yfinance` como fallback).
2. **Criar `cvm_etl_service.py` (`DFP` + `ITR` + `VLMO`):**
   - Eliminar o export manual do StatusInvest (`all_indicators.json`).
   - Habilitar **Piotroski $\Delta$ trimestral real**, **Total Shareholder Yield (recompras)** e o **Radar de Compras de Insiders (`VLMO`)**.
3. **Suíte de Testes de Valuation (`test_valuation_calculator.py` e `test_decision_service.py`):** Cobrir os 4 arquétipos setoriais, Reverse DCF, Bazin Sustentável e sinais de confluência para blindar o motor contra regressões futuras.
