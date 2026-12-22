# Brain YFinance — Cálculos, Métricas, Medalhas e Limiares

> Parte 3/4 do brain. Para filosofias → `brain_overview.md`. Para arquitetura/código → `brain_architecture.md`. Para UI/dados/limitações → `brain_frontend.md`.

---

## 7. Cálculos e Métricas Detalhadas

### 7.1 Alvo Bazin Sustentável, 5 Arquétipos Setoriais e Banda de Preço Justo Real

**Fórmula central do Bazin Sustentável (`valuation_engines.calc_bazin_sustainable`):**
```
Alvo 6% = dividend_sustainable / 0.06   → zona COMPRA
Alvo 8% = dividend_sustainable / 0.08   → zona COMPRA_FORTE
Alvo 5% = dividend_sustainable / 0.05   → zona MONITORAR
```
- **Moeda Real + Corte de Reservas:** os dividendos dos últimos 5 anos são corrigidos pelo IPCA até hoje e picos extraordinários acima de `1,40 × mediana_5a` são truncados.
- **Guarda de Deterioração Presente (`BBAS3`):** quando `ROE_ttm < 0,80 × ROE_med_4a` ou `LPA_rec < 0,80 × LPA_ciclo_real`, a capacidade de pagamento trava no lucro presente (`LPA_rec`) em vez da média passada.
- **5 Arquétipos Setoriais (`classify_sector_archetype`) e Motores Invariantes a Preço (`Piso | Base | Teto`):**
  1. `FIN_BANCOS_SEG`: *Residual Income* 2 estágios real sobre `VPA_econ` (scores adaptados com `ROA` e `PL/Ativo`).
  2. `FIN_FEE_HOLDING`: *DDM / FCFE Clean-Surplus* 2 estágios real (seguradoras leves, bolsa e holdings MEP).
  3. `UTILITIES_CONCESSOES`: blend `50% DDM Regulatório + 50% EV/EBITDA Econômico Justo` sobre `ebitda_saneado` (limiar `DL/EBITDA <= 4,0x`, `payout <= 95%`).
  4. `CICLICAS_COMMODITIES`: *NOPAT de Meio de Ciclo* (7 anos IPCA) com guarda contra-cíclica de pico.
  5. `COMPOUNDERS_GERAL`: *DCF Clean-Surplus* 2 estágios com separação de CapEx de manutenção vs expansão.
- **Ponte `EV → Controlador → Ação/Unit`:** `N_eq` fundamental imune a spread `ON/PN` e paritária em Units (`KLBN11 = 5× KLBN4`), ajuste estatutário `k_charter` (`TFCO4`) e fração controladora $\phi_{\text{ctrl}}$ (`GOAU4`).
- **Reverse DCF Monótono (`[-30%, +40%]`) e Convergência (`0/3` a `3/3`):** resolvem o crescimento real implícito na cotação atual e contam os 3 pilares (`Renda Sustentável`, `Intrínseco + Reverse DCF`, `Múltiplo Relativo Pós-IR`).

**Cálculo da média ponderada de dividendos (5 anos):**
```python
# Pesos: mais recente tem maior peso
# Ordem: [ano-4, ano-3, ano-2, ano-1, ano-0]
pesos = [1, 2, 3, 4, 5]

# Exemplo: dividendos de 2021=0.5, 2022=0.6, 2023=0.7, 2024=0.8, 2025=0.9
weighted_avg = (0.5×1 + 0.6×2 + 0.7×3 + 0.8×4 + 0.9×5) / (1+2+3+4+5)
             = (0.5 + 1.2 + 2.1 + 3.2 + 4.5) / 15
             = 11.5 / 15
             = 0.767
```

**Por que 6%?** Bazin definiu 6% como a taxa mínima de atratividade para renda variável frente à renda fixa.

**Zonas e classificação:**

| Zona | Condição | Yield Implícito | Cor |
|------|---------|----------------|-----|
| `COMPRA_FORTE` | preço ≤ alvo 8% | ≥ 8% | Verde Vivo |
| `COMPRA` | alvo 8% < preço ≤ alvo 6% | 6–8% | Verde |
| `MONITORAR` | alvo 6% < preço ≤ alvo 5% | 5–6% | Amarelo |
| `CARO` | preço > alvo 5% | < 5% | Vermelho |

```python
def _calc_zone(price_now, target_6, target_8, target_5):
    if target_8 and price_now <= target_8:
        return "COMPRA_FORTE"
    if target_6 and price_now <= target_6:
        return "COMPRA"
    if target_5 and price_now <= target_5:
        return "MONITORAR"
    return "CARO"
```

---

### 7.2 Potencial de Valorização (gain_pct)

```python
gain_pct = ((price_target_6pct - price_now) / price_now) * 100
```

- **Positivo (+%)**: ação está abaixo do alvo — há potencial até o preço justo
- **Negativo (-%)**: ação está acima do alvo — "cara" pelo critério Bazin

---

### 7.3 Distância do Mínimo (Dist. Mín. / p_now_p_min)

```python
p_now_p_min = price_now / price_min_6m
```

**Por que é importante:** Barsi compra na queda — quanto mais próximo do mínimo recente, melhor o ponto de entrada.

| Valor | Cor | Significado |
|-------|-----|------------|
| ≤ 1.05 | 🟢 Verde vivo | Máximo 5% acima do mínimo — entrada excelente |
| ≤ 1.20 | 🟢 Verde | 5–20% acima — boa entrada |
| ≤ 1.40 | 🟡 Amarelo | 20–40% acima — entrada moderada |
| ≤ 1.60 | 🟠 Laranja | 40–60% acima — entrada fraca |
| > 1.60 | 🔴 Vermelho | > 60% acima — aguardar correção |

**Escala da barra (frontend):**
```javascript
// ratioBarWidth() — usa raiz quadrada para realçar diferenças perto de 1.0
const norm = Math.max(0, v - 0.85) / 1.35;
return Math.min(Math.max(Math.sqrt(norm) * 100, 5), 100);
```

---

### 7.4 Score Ponderado (0–100)

O Score agrega 21 critérios binários com pesos diferenciados.

**Critérios e Pesos:**

| # | Critério | Flag | Limiar | Peso | Filosofia |
|---|---------|------|--------|------|-----------|
| 1 | ROE | `roe_ok` | ≥ 10% | **3.0** | Graham/Buffett |
| 2 | ROIC | `roic_ok` | ≥ 10% | **3.0** | Greenblatt/Buffett |
| 3 | Margem EBIT | `margem_ebit_ok` | ≥ 10% | **3.0** | Graham |
| 4 | Margem Líquida | `margem_liq_ok` | ≥ 10% | **3.0** | Graham |
| 5 | CAGR Receita 5a | `cagr_receita_ok` | ≥ 5% | 2.0 | Lynch/Graham |
| 6 | CAGR Lucro 5a | `cagr_lucro_ok` | ≥ 5% | 2.0 | Lynch |
| 7 | Dividendo Crescente | `dividendo_crescente_ok` | último ≥ 90% máx anterior | 2.0 | Barsi |
| 8 | DL/PL | `dl_pl_ok` | ≤ 1.0 | 2.0 | Bazin/Graham |
| 9 | DL/EBITDA | `dl_ebitda_ok` | ≤ 3.0 | 2.0 | Bazin |
| 10 | Passivo/Ativo | `passivo_ativo_ok` | ≤ 65% | 2.0 | Graham |
| 11 | Liquidez Corrente | `liquidez_corrente_ok` | ≥ 2.0 | 2.0 | Graham |
| 12 | P/L | `p_l_ok` | ≤ 15 | 1.5 | Graham |
| 13 | P/VP | `p_vp_ok` | ≤ 1.5 | 1.5 | Graham |
| 14 | Graham Combo | `graham_combo_ok` | P/L × P/VP ≤ 22.5 | 1.5 | Graham |
| 15 | Abaixo VPA | `abaixo_vpa` | preço ≤ VPA | 1.5 | Graham/Barsi |
| 16 | DY Real | `dy_ok` | ≥ 6% | 1.5 | Barsi/Bazin |
| 17 | Abaixo Alvo 6% | `abaixo_target_6pct` | preço ≤ alvo 6% | 1.5 | Bazin/Barsi |
| 18 | Abaixo Alvo 8% | `abaixo_target_8pct` | preço ≤ alvo 8% | 1.5 | Barsi |
| 19 | Payout | `payout_ok` | 40–80% | 1.5 | Bazin |
| 20 | Liquidez Diária | `liquidez_diaria_ok` | ≥ R$200k/dia | 1.0 | Bazin |
| 21 | Acumulação Silenciosa | `accumulation_ok` | ≥ 50% | 1.0 | Barsi |

**Fórmula:**
```python
WEIGHTED_SCORE_MAX = 40.0  # soma de todos os pesos

earned_points = sum(weight for flag, weight in WEIGHTS.items() if flag_value[flag] == True)
weighted_score = (earned_points / 40.0) * 100
```

**Interpretação:**
- ≥ 65%: Verde | 40–65%: Amarelo | < 40%: Vermelho

> **Nota:** `liquidez_corrente_ok` e `passivo_ativo_ok` são isentos para empresas do setor financeiro (bancos, seguradoras) — PL/Ativo ≤ 20% identifica como financeira.

---

### 7.5 Piotroski F-Score (0–9)

9 sinais binários de saúde financeira.

**Grupo 1 — Lucratividade (3 sinais):**

| Sinal | Condição | Fonte |
|-------|---------|-------|
| P1 | Lucro Líquido > 0 (ano mais recente) | `net_income_per_year` (yfinance) |
| P2 | Margem EBIT > 0 | `all_indicators.json` |
| P3 | Lucro mais recente > lucro do ano anterior | `net_income_per_year` (yfinance) |

**Grupo 2 — Alavancagem/Liquidez (3 sinais):**

| Sinal | Condição | Limiar |
|-------|---------|--------|
| P4 | DL/PL conservador | ≤ 0.5 |
| P5 | Liquidez Corrente sólida | ≥ 1.5 |
| P6 | Balanço conservador | Passivo/Ativo ≤ 40% |

**Grupo 3 — Eficiência/Qualidade (3 sinais):**

| Sinal | Condição |
|-------|---------|
| P7 | CAGR Lucro > CAGR Receita (margens se expandindo) |
| P8 | CAGR Receita > 0% |
| P9 | ROE ≥ 15% |

**Classificação:** ≥ 7 → FORTE (verde) | 4–6 → MODERADO (amarelo) | ≤ 3 → FRACO (vermelho)

---

### 7.6 Buffett Moat Score (0–10)

#### Fase 1 — Critérios Base (0–10 pontos)

| Critério | Limiar | Peso |
|---------|--------|------|
| Margem Bruta | ≥ 40% | **2** |
| ROE | ≥ 20% | **2** |
| Margem Líquida | ≥ 20% | 1 |
| ROIC | ≥ 15% | 1 |
| DL/PL | ≤ 0.5 | 1 |
| CAGR Lucro 5a | ≥ 10% | 1 |
| CAGR Receita 5a | ≥ 5% | 1 |
| Dividendo crescente | — | 1 |

#### Fase 2 — Validação de Caixa (informacional, não afeta score)

| Flag | Condição |
|------|---------|
| `fcf_positivo` | FCF > 0 |
| `owner_earnings_positivo` | OE > 0 |
| `fcf_quality_ok` | FCF/Lucro ≥ 80% |
| `capex_moat_ok` | CapEx/Lucro ≤ 25% |

#### Fase 3 — Modificadores de Tendência (±0.5 por critério)

| Situação | Ajuste |
|---------|--------|
| Margem Bruta aprovada + tendência CAINDO | −0.5 |
| Margem Bruta reprovada + tendência CRESCENDO | +0.5 |
| ROE aprovado + tendência CAINDO | −0.5 |
| ROE reprovado + tendência CRESCENDO | +0.5 |
| FCF tendência CAINDO | −0.5 |
| FCF reprovado + tendência CRESCENDO | +0.5 |

**Score final:** `clamp(score_fase1 + modificadores, 0, 10)`

**Classificação:** ≥ 7 → FORTE | 4–6 → MODERADO | ≤ 3 → FRACO

---

### 7.7 FCF/Lucro — Qualidade do Lucro

```python
FCF = FCO (Fluxo de Caixa Operacional) - |CapEx|
fcf_lucro_ratio = FCF / Lucro_Liquido
```

| Faixa | Cor | Significado |
|-------|-----|------------|
| ≥ 80% | 🟢 Verde | Excelente — lucro é essencialmente caixa real |
| 50–80% | 🟡 Amarelo | Bom |
| < 50% | 🔴 Vermelho | Atenção |

---

### 7.8 Acumulação Institucional (`IAS 0–100`), Quadrantes Valor × Momento e 3 Tranches

Além da acumulação silenciosa clássica de 6 meses (`Close < avg_6m` e `Volume < avg_6m`), o `swing_service.py` calcula diariamente sobre **barras fechadas EOD** (`_split_closed_bars`, corte `18:15 BRT`, `6 workers`) o **Institutional Accumulation Score (`IAS 0–100`)** com volumes winsorizados em `3,0 × mediana(V_63d)`:
- **Bloco 1 — `UDVR_21` (`0–30 pts`):** razão entre volume em dias de alta e dias de queda nos últimos 21 pregões.
- **Bloco 2 — `OBV_21` vs Preço (`0–30 pts`):** inclinação positiva de `OBV` próxima à média/suporte (` absorção institucional`).
- **Bloco 3 — `CMF_20` (`0–20 pts`):** *Chaikin Money Flow* de 20 pregões com proteção estrita para `High == Low`.
- **Bloco 4 — Contração `ATR_14 / SMA(ATR_14, 60)` (`0–20 pts`):** secagem de volatilidade fora de queda livre.

**Partição Exaustiva Valor × Momento (`decision_service.classify_entry_quadrant`):**
1. `Q3_GATILHO_IDEAL` (`priority = 1`): barato + virada técnica confirmada (`Setup A/B` ou `Close >= MA20` subindo com `MACD > 0`).
2. `Q2_ACUMULACAO` (`priority = 2`): desconto relevante + absorção institucional (`IAS >= 55`, divergência RSI ou fora de `BAIXA`).
3. `Q4_TENDENCIA` (`priority = 3`): margem positiva em tendência de `ALTA` (`MA20 > MA50`).
4. `Q1_FACA_CAINDO` (`priority = 4`): tendência de `BAIXA` abaixo da `MA20` sem setup e `IAS < 55` (bloqueia compra precoce).
5. `NEUTRO_AGUARDAR` (`priority = 4`), `CARO` (`priority = 5`) e `VETO_FUNDAMENTAL` (`priority = 6`).

**Plano de 3 Tranches (`position_sizing_service.py`):** divide o saldo até o peso-alvo (`CORE 7,5%`, `SOLID 5,0%`, `CYCLICAL 3,0%`) em `30% / 40% / 30%` espaçados por `1,5 × ATR semanal`, separando lote padrão (`100` un. — `TICKER`) e fracionário (`TICKERF`) + guarda de isenção mensal DARF (`R$ 20.000/mês`).

---

### 7.9 BRank — Ranking Unificado Buffett × Barsi × Bazin

**Campo JSON:** `unified_rank` (float 0–100)
**Implementação:** `decision_service.py` → `_calc_unified_rank(entry)`

#### O problema que o BRank resolve

Os três scores existentes medem dimensões **independentes**:
- **Score (0-100)** — amplitude: 21 critérios binários
- **MOAT (0-10)** — qualidade: vantagem competitiva Buffett
- **Piotroski (0-9)** — saúde: solidez financeira

O BRank **consolida tudo em uma única escala comparável**, ponderando cada dimensão pela sua importância filosófica.

#### Passo 1 — Normalização para [0, 1]

| Métrica | Normalização | Cap / Observação |
|---------|-------------|-----------------|
| `weighted_score` | `score / 100` | — |
| `buffett_moat_score` | `moat / 10` | — |
| `piotroski_score` | `pio / 9` | — |
| `fcf_lucro_ratio` | `clamp(fcf, 0, 1.5) / 1.5` | Cap em 1.5. Se null → 0.3 (penalidade leve) |
| `dy_real` | `min(dy / 12.0, 1.0)` | Cap em 12%: yield acima disso frequentemente indica queda de preço |
| `payout` | tent function com pico em 60% | Zona ideal Bazin: 40–80% |

**Tent function do Payout:**
```python
if payout is None or payout < 0:
    payout_n = 0.0
elif payout <= 60:
    payout_n = payout / 60.0          # sobe linearmente até 60%
elif payout <= 100:
    payout_n = (100 - payout) / 40.0  # cai linearmente de 60% a 100%
else:
    payout_n = 0.0
```

#### Passo 2 — Soma Ponderada

```
BRank_base = 0.30 × score_n
           + 0.20 × moat_n
           + 0.20 × piotroski_n
           + 0.15 × dy_n
           + 0.10 × fcf_n
           + 0.05 × payout_n
```

| Métrica | Peso | Justificativa |
|---------|------|--------------|
| `weighted_score` | **30%** | Amplitude — "checklist completa" de 21 critérios |
| `buffett_moat_score` | **20%** | Qualidade estrutural — fator mais ligado à performance de longo prazo |
| `piotroski_score` | **20%** | Saúde financeira **independente** — impede empresa fragilizada compensar com DY alto |
| `dy_real` | **15%** | Versão contínua: DY de 9% é muito melhor que 6%, o binário do Score não captura |
| `fcf_lucro_ratio` | **10%** | Qualidade do lucro — distingue lucro contábil de caixa real |
| `payout` | **5%** | Sustentabilidade. Peso menor: Score já cobre faixa 40–80% de forma binária |

#### Passo 3 — Gates Binários e Pulso do Ano Corrente (`BRank_MIN_PENALTY_MULT = 0.72`)

| Condição | Penalidade | Regra Setorial |
|---------|-----------|----------------|
| `owner_earnings_positivo is False` / `fcf_lucro_ratio < 0` | `× 0.85` (ou `0.92` em Concessões c/ `FCO > 0`) | `FIN_BANCOS_SEG` é isento de FCO industrial; `None` nunca penaliza |
| `current_year_status == "DETERIORANDO"` | `× 0.85` + trava `COMPRA_FORTE → MONITORAR` | Máquina de estados *sign-safe* (`TURNAROUND`, `VIRA_PREJUIZO`, `REDUZ_PREJUIZO`, `APROFUNDA_PREJUIZO`) |
| **Piso Anti-Colapso** | `penalty >= 0.72` | Limita penalidade combinada máxima a `−28%` |

**Por que multiplicativo:** subtrair valor fixo seria arbitrário. Multiplicar por 0.85 aplica penalidade **proporcional** — empresa com BRank 80 cai para 68; com BRank 40 cai para 34.

Se ambos os gates disparam: `penalty = 0.85 × 0.85 = 0.7225` → penalidade total de ~28%.

#### Fórmula Completa

```python
# decision_service.py → _calc_unified_rank(entry)

penalty = 1.0
if not entry.get("owner_earnings_positivo", True):
    penalty *= 0.85
if fcf_r is not None and fcf_r < 0:
    penalty *= 0.85

unified_rank = round(BRank_base * penalty * 100, 1)
```

#### Interpretação e Cores

| Faixa BRank | Cor | Interpretação |
|------------|-----|--------------|
| ≥ 70 | 🟢 Verde | Excelente |
| 45–69 | 🟡 Amarelo | Moderado |
| < 45 | 🔴 Vermelho | Baixo |

> **Nota frontend:** `wscoreClass()` usa thresholds ligeiramente diferentes (≥65 verde, ≥45 amarelo, <45 vermelho). A documentação aqui reflete os thresholds conceituais.

#### Onde aparece

| Local | Como aparece |
|-------|-------------|
| **Tabela Screening** | Coluna `BRank` (ordenável), pill colorida |
| **Tabela Carteira (Ações)** | Coluna `BRank` entre FCF/L e Sinal |
| **Cards Favoritos** | Linha de métricas: `Score XX% · BRank YY · DY Z%` |
| **Tabela Favoritos** | Coluna `BRank` entre Score e DY |
| **Modal de detalhe — Radar** | 7º eixo do gráfico heptagonal |

#### Sanity Check — Exemplos Esperados

| Perfil da empresa | BRank esperado |
|------------------|---------------|
| MOAT 9, Piotroski 8, DY 8%, Score 75, FCF/L 110%, Payout 60% | ~88–92 |
| MOAT 5, Piotroski 6, DY 6%, Score 55, FCF/L 80%, Payout 50% | ~60–65 |
| MOAT 2, Piotroski 3, DY 9%, Score 40, FCF/L negativo | ~28–35 (gates disparam) |
| MOAT 7, Piotroski 7, DY 3%, Score 60, OE negativo | ~47–52 (gate OE) |

---

### 7.11 Detector de Resultado Não Recorrente

**Campo JSON:** `resultado_nao_recorrente` (bool) em `buffett_moat.trends_values`
**Implementação:** `valuation_calculator.py` → `_calc_buffett_moat_score()`, após construir `_ext_ml_hist`

#### Problema que resolve

Eventos tributários ou judiciais irrepetíveis (créditos da Lei do Bem, recuperação de DIFAL, IR diferido) inflam o lucro líquido de um único ano, distorcendo todos os scores derivados:
- Piotroski P3 (`lucro_crescendo`) e P7 (`margens_expandindo`) disparam `True` incorretamente
- Buffett Moat: `moat_ml_trend = CRESCENDO` e `moat_roe_trend = CRESCENDO` por spike de ML/ROE
- BRank: sobe por melhora ilusória de margens e rentabilidade

**Exemplos reais:**

ALLD3 2025:
- ML 2025: 6,04% (inclui R$389M em crédito Lei do Bem + DIFAL = 117% do LL)
- ML média 2021–2024: 2,81%
- Ratio: 6,04 / 2,81 = **2,2×** → flag ativado

VULC3 2025:
- ML 2025: 32,73%
- ML média 2021–2024: 17,90%
- Ratio: 32,73 / 17,90 = **1,83×** → flag ativado (receita cresceu 16,8%, mas não explica quase dobrar a margem)

#### Fórmula

```python
# Requer ext_ml_hist com pelo menos 5 anos
ml_ultimo      = ext_ml_hist[0]          # ML do ano mais recente
prev_valid     = [v for v in ext_ml_hist[1:5] if v is not None]  # até 4 anos anteriores
ml_media_prev  = sum(prev_valid) / len(prev_valid)   # exige >= 3 anos válidos

resultado_nao_recorrente = (
    ml_media_prev > 0
    and (ml_ultimo / ml_media_prev) >= 1.8   # ML spike: >= 1.8× média anterior
)
```

#### Limiares

| Parâmetro | Valor | Justificativa |
|-----------|-------|--------------|
| Ratio ML mínimo para spike | **1,8×** | Captura spikes como ALLD3 2025 (2,2×) e VULC3 2025 (1,83×) |
| Anos anteriores mínimos | **3** (de 4 buscados) | Evita falso positivo quando há poucos anos históricos |

#### Comportamento quando ativado

O flag é **apenas informacional** — não altera scores diretamente. O impacto é na **UI** (ver `brain_frontend.md`):
- Badge amarelo ⚠ no modal de tendências históricas
- Alerta ao usuário para investigar notas explicativas antes de usar os scores

#### Histórico de decisões

**2026-04:** Removida a condição de receita estagnada (`rec_growth < 10%`).

Motivo: VULC3 2025 tinha ML 32,7% vs média anterior de 17,9% (ratio 1,83×), mas a receita cresceu 16,8% — acima do limiar — o que bloqueava o flag incorretamente. O crescimento de receita de 16,8% **não explica** ML quase dobrar; alavancagem operacional típica gera 1–3 p.p. de melhora de margem, não 15 p.p. O flag é informacional, então é mais seguro sinalizar e deixar o analista julgar do que silenciar o aviso por crescimento de receita.

> **Nota:** O flag detecta o *sintoma* (spike de ML), não a causa. Pode ativar em turnarounds legítimos. Sempre validar contra as notas dos demonstrativos financeiros.

---

### 7.12 Indicadores Técnicos de Swing Trade

**Implementação:** `swing_service.py`
**Dados:** `yfinance.Ticker(ticker + ".SA").history(period="1y")` — OHLCV diário (High/Low/Close/Volume). Não usa `stock_history.json` (fundamentos anuais).
**Atualização:** uma vez por dia via `_swing_update_loop` em `api_server.py`.
**Saída:** `swing_data.json` — lista ordenada por `is_setup` DESC, `score` DESC, `rr` DESC.
**Universo:** mesmos ~127 tickers de `monitoring_stocks.json`. Tickers com < 60 fechamentos OHLCV são ignorados.
**Escopo:** long-only (coerente com perfil Barsi/Bazin/Graham).

---

#### 7.12.1 Indicadores Base Calculados

Por pregão, `build_context()` calcula:

| Indicador | Função | Parâmetros |
|-----------|--------|-----------|
| RSI | `calc_rsi_series` (Wilder) | período 14 |
| MACD histograma | `calc_macd_series` | EMA 12/26/9 |
| Bollinger Bands (séries) | `calc_bb_series` | período 20, 2σ |
| MA20, MA50 (séries) | `calc_ma_series` | SMA 20 e 50 |
| MA200 (escalar) | `calc_sma` | período 200 |
| ATR | `calc_atr` (Wilder) | período 14 |
| Média de volume (escalar) | `calc_avg_volume` | período 20 |
| `vol_confirm` (bool) | `vol_confirm` | `VOL_SURGE_MULT = 1.5` |
| Desconto vs. médias (`below_avgs`) | `_below_avg_count` | preço < SMA de 21/63/126 pregões (conta 0–3; média indisponível não conta) |
| Volume crescente (`vol_rising`) | `_vol_rising` | média vol(21) > média vol(63) |

`vol_confirm = True` quando `volume_hoje > 1.5 × média_vol(20)`.

---

#### 7.12.2 Contexto de Tendência (`classify_trend`)

```python
# rules.MA50_SLOPE_LOOKBACK = 10
ma50        = SMA(closes, 50)
ma200       = SMA(closes, 200)
ma50_prev   = SMA dos últimos 50 closes terminando 10 pregões antes do fim
ma50_rising  = ma50 > ma50_prev
ma50_falling = ma50 < ma50_prev

if price > ma50 > ma200 and ma50_rising:  → "ALTA"
if price < ma200 and ma50_falling:        → "BAIXA"
else:                                     → "LATERAL"
```

Sem MA200 disponível (< 200 pregões): retorna `"LATERAL"`.

---

#### 7.12.3 Os 3 Setups (long-only)

##### Setup 1 — Pullback em tendência de alta

- **Gate:** `trend == "ALTA"` (obrigatório)
- **Recuo:** ao menos uma das condições nos últimos `PULLBACK_RECENT_LOOKBACK = 5` pregões:
  - RSI esteve na faixa `[PULLBACK_RSI_LO, PULLBACK_RSI_HI]` = `[35, 50]`
  - OU mínima tocou a MA20 ou a banda-média (BB middle)
- **Gatilho de virada** (obrigatório — sem virada não dispara):
  - `rsi[-1] > rsi[-2]` → "RSI virando"
  - `macd_hist[-1] > macd_hist[-2]` → "MACD subindo"
  - `closes[-1] > closes[-2]` → "repique"
  - Trigger text = motivos unidos por " + "; `strength` = quantidade de motivos (cap 3)

##### Setup 2 — Reversão de sobrevenda

- **Gate:** `trend != "BAIXA"` (evita downtrend estrutural)
- **Condição:** nos últimos `REVERSAL_RECENT_LOOKBACK = 3` pregões:
  - RSI esteve `< RSI_OVERSOLD (30)` **e** RSI virando pra cima (`rsi[-1] > rsi[-2]`)
- **Confirmação BB:** `closes[-1] > bb_lower[-1]` (reconquistou a banda inferior) **e** em algum dos 3 pregões anteriores o preço tocou/rompeu a banda inferior
- `strength = 2` (fixo); trigger text = "RSI saindo de sobrevenda + reconquista banda inf"

##### Setup 3 — Rompimento / continuação

- **Gate:** `closes[-1] > ma50` (não bearish)
- **Condição:** `closes[-1]` supera a máxima dos `BREAKOUT_LOOKBACK = 20` pregões anteriores (excluindo o candle atual)
- **Confirmação de volume obrigatória:** `vol_confirm == True` — sem volume, não dispara
- `strength = 2` (fixo); trigger text = "Rompeu máxima 20p + volume"

---

#### 7.12.4 Modelo de Risco (`calc_levels`)

Entrada = `closes[-1]`.

**Stop (estrutura + clamp ATR):**
```python
# Fundo estrutural
swing_low = min(lows[-SWING_LOW_LOOKBACK:])   # SWING_LOW_LOOKBACK = 10
dist = entry - swing_low

# Clamp: ATR_STOP_MIN=1.0 ≤ dist/ATR ≤ ATR_STOP_MAX=3.0
dist = max(ATR_STOP_MIN * atr, min(dist, ATR_STOP_MAX * atr))
stop = entry - dist
```

**Alvo (por tipo de setup, teto = `ATR_TARGET_MAX = 3.0` × ATR):**

| Setup | Alvo bruto |
|-------|-----------|
| PULLBACK | `max(highs[-PULLBACK_TARGET_LOOKBACK:])` — máxima dos últimos 30 pregões |
| REVERSAL | `min(bb_middle[-1], ma50)` — primeiro nível acima da entrada |
| BREAKOUT | `entry + (prior_high − cons_low)` — measured move (altura da consolidação) |

Se o alvo bruto supera `entry + ATR_TARGET_MAX × ATR`, é truncado. Se não há alvo válido acima da entrada, o teto ATR é usado.

**R:R:**
```python
rr = (target - entry) / (entry - stop)
```

**Gate de qualificação (`_setup_reject_reason`):** o candidato só vira setup (`is_setup = True`) se passar nas **duas** barreiras — `rr ≥ RR_MIN (1.5)` **e** volatilidade `ATR/entry ≥ ATR_PCT_MIN (0,5%)`. Falhou em alguma → `is_setup = False`, `grade = None`, `score = None`, e `reject_reason` recebe o texto do(s) motivo(s) (ex.: `"R:R 0.98 < 1.5"`). Esses casos **não são descartados**: entram como "Monitorar" (quase-setups), com o porquê visível na aba.

---

#### 7.12.5 Nota A/B/C (`grade_setup`)

Score composto (0–100) que pondera fatores de qualidade do setup:

| Fator | Constante | Valor |
|-------|-----------|-------|
| Tendência ALTA | `W_TREND_ALTA` | 30 |
| Tendência LATERAL | `W_TREND_LATERAL` | 12 |
| Por motivo de gatilho (cap 3 motivos) | `W_TRIGGER_PER` | 8 cada |
| Confirmação por volume | `W_VOLUME` | 15 |
| R:R ≥ `RR_STRONG (2.0)` | `W_RR_HIGH` | 20 |
| `RR_MIN (1.5)` ≤ R:R < `RR_STRONG` | `W_RR_OK` | 10 |
| Desconto: por média (1m/3m/6m) abaixo — **só em tendência ALTA** (não-BREAKOUT) | `W_BELOW_AVG_PER` | 4 cada (máx. 12) |
| Volume crescente (méd. 1m > méd. 3m) — todos os setups | `W_VOL_RISING` | 8 |

```python
score = (trend_points) + (min(strength, 3) × W_TRIGGER_PER)
      + (W_VOLUME se vol_confirm) + (W_RR_HIGH ou W_RR_OK)
      + (below_avgs × W_BELOW_AVG_PER se setup != BREAKOUT e trend == "ALTA")
      + (W_VOL_RISING se vol_rising)
score = clamp(score, 0, 100)
```

Assinatura: `grade_setup(setup, levels, ctx)` — tendência, `below_avgs` e `vol_rising` vêm do contexto.

Mapeamento (`_grade_from_score`): `score ≥ GRADE_A (70)` → **A** | `score ≥ GRADE_B (50)` → **B** | senão → **C**. O mesmo helper é reusado pela penalidade de regime (§7.12.6).

Profundidade/qualidade do sinal (ex.: quão fundo o RSI foi) não é um peso explícito — atua como desempate via R:R na ordenação da tabela.

---

#### 7.12.6 Precedência e Seleção (`_pick_best_setup`)

Ordem de execução dos detectores: `detect_pullback → detect_reversal → detect_breakout`.

Quando mais de um detector casa, a seleção usa esta chave de ordenação (maior primeiro):
1. `is_setup` (setup qualificado > monitorar)
2. `score` (se ambos qualificados)
3. Precedência de tipo: Pullback (3) > Rompimento (2) > Reversão (1)

Resultado: **um único setup por ticker**.

> Mudança (jun/2026): candidatos reprovados no piso de volatilidade deixaram de ser descartados em `_pick_best_setup` — agora viram quase-setups com `reject_reason`, junto dos reprovados por R:R. Garante que a aba sempre tenha o que mostrar (com o motivo) mesmo em mercados sem setups qualificados. `is_setup` continua exigindo as duas barreiras, então a contagem de setups não muda.

**Pós-passe de regime de mercado (`_apply_regime_penalty`, em `run()`):** a amplitude é global, então depois de montar todos os ~126 resultados (e antes de ordenar) calcula-se `baixa_ratio = nº trend=="BAIXA" / total`. Se `baixa_ratio ≥ REGIME_WEAK_BAIXA_RATIO (0,50)`, cada setup **REVERSAL fora de ALTA** (faca caindo em mercado fraco) leva `score −= W_REGIME_PENALTY (20)`, recalcula a nota e marca `regime_weak = True`. PULLBACK/BREAKOUT (a-favor-da-tendência) e REVERSAL em ALTA (ação forte repicando) ficam de fora. `is_setup` **não** muda — o sinal é rebaixado, não suprimido. Mede-se a amplitude pela própria base, não pelo IBOV (o índice mascara a fraqueza interna).

---

#### 7.12.7 Schema do `swing_data.json` (novo)

```json
{
  "ticker":      "PRIO3",
  "price":       38.20,
  "setup_type":  "PULLBACK",
  "grade":       "A",
  "score":       82,
  "trend":       "ALTA",
  "trigger":     "RSI virando + repique",
  "entry":       38.20,
  "stop":        35.90,
  "target":      43.00,
  "rr":          2.1,
  "vol_confirm": true,
  "is_setup":    true,
  "reject_reason": null,
  "regime_weak": false,
  "rsi":         41.3,
  "below_avgs":  2,
  "vol_rising":  true,
  "updated_at":  "2026-06-01T18:00:00"
}
```

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `setup_type` | string\|null | `"PULLBACK"` / `"REVERSAL"` / `"BREAKOUT"` / `null` (não casou nenhum setup) |
| `grade` | string\|null | `"A"` / `"B"` / `"C"` quando `is_setup`; `null` quando Monitorar |
| `score` | int\|null | Score 0–100; `null` quando não qualificado (grade null) |
| `trend` | string | `"ALTA"` / `"LATERAL"` / `"BAIXA"` |
| `trigger` | string\|null | Texto dos motivos de gatilho |
| `entry` | float\|null | Preço de entrada = último fechamento |
| `stop` | float\|null | Stop estrutural com clamp ATR |
| `target` | float\|null | Alvo por tipo de setup, capado por ATR |
| `rr` | float\|null | Risco:Retorno `(target − entry) / (entry − stop)` |
| `vol_confirm` | bool | Volume acima de `1.5 × média(20)` |
| `is_setup` | bool | `True` se casou um setup **e** passou nas duas barreiras (`rr ≥ RR_MIN` e volatilidade ≥ `ATR_PCT_MIN`) |
| `reject_reason` | string\|null | `null` quando `is_setup`; senão o motivo da reprovação (R:R baixo e/ou volatilidade abaixo do piso) |
| `regime_weak` | bool | `True` em setup REVERSAL fora de ALTA cuja nota foi rebaixada por regime de mercado fraco (§7.12.6) |
| `rsi` | float\|null | RSI escalar no último fechamento |
| `below_avgs` | int | Quantas médias de preço (21/63/126 pregões) o fechamento está abaixo (0–3) |
| `vol_rising` | bool | Média de volume 21p > média 63p (acumulação) |

**"Monitorar"** (quase-setup) = `setup_type != null` **e** `is_setup == false` — o ticker casou a forma do setup mas reprovou em pelo menos uma barreira (R:R < `RR_MIN` ou volatilidade < `ATR_PCT_MIN`); `reject_reason` carrega o motivo. Tickers que não casam nenhum setup ficam com `setup_type = null` e não entram no "Monitorar".

Indicadores crus de série (MACD/BB/MAs completos) **não estão neste JSON**; ficam disponíveis ao vivo via `GET /api/swing/chart/<ticker>` (modal de gráfico).

**Todos os limiares numéricos estão em `config/rules.py`.** Nunca hardcode em `swing_service.py`.

---

### 7.13 Diário de Operações de Swing — P&L, Dias e Alertas

**Implementação:** `swing_journal_service.py` (funções puras, testadas em `tests/test_swing_journal_service.py`). Operações em `data/swing_positions.json`; `status` ∈ `open` | `closed`. Distingue-se do `swing_service.py`, que gera **sinais** automáticos — aqui ficam as operações que o usuário efetivamente comprou/vendeu.

**P&L de posição ABERTA** (`enrich_open`; preço atual de `stock_prices.json`, fallback `swing_data.json`):

```python
unrealized_pl   = (preco_atual − entrada) × qtd
unrealized_pct  = (preco_atual / entrada − 1) × 100
dist_stop_pct   = (preco_atual / stop − 1) × 100     # % acima do stop
dist_target_pct = (alvo / preco_atual − 1) × 100     # % que falta p/ o alvo
days_held       = (hoje − data_compra).days
```
Sem preço disponível → P&L/distâncias = `null` (dias continua sendo calculado).

**P&L de posição FECHADA** (`enrich_closed`):

```python
realized_pl  = (saida − entrada) × qtd
realized_pct = (saida / entrada − 1) × 100
sale_value   = saida × qtd
days_held    = (data_venda − data_compra).days
```

**Vendas do mês (limite de isenção):** as vendas fechadas deste diário entram no card "Vendido no mês" junto com as vendas do botão ± da Carteira — ver §7.15.

**Alertas de stop/alvo** (`position_alerts`; só posições ABERTAS, preço ao vivo):

```python
stop   dispara quando  preco_atual ≤ stop      (cortar a perda)
target dispara quando  preco_atual ≥ target    (realizar o lucro)
```
Mesclados em `GET /api/radar/alerts` (sininho 🔔, `source: "swing"`). Sem snooze — repetem enquanto a operação seguir aberta e somem ao registrar a venda.

---

### 7.14 Carteira — Preço Médio nas Operações ± (compra/venda)

Cada linha da planilha de custódia é um lançamento; o PM sai de `portfolio_service.consolidate(rows)`:

```python
qtd         = Σ Qtd               # vendas entram com Qtd negativa
total_inv   = Σ Total             # venda: Total = −qtd × PM do momento
preco_medio = total_inv / qtd     # consolidado entre corretoras (por CPF, como a Receita)
```

**Compra** (muda o PM):
```python
pm_novo = (total_inv + qtd_compra * preco_pago) / (qtd + qtd_compra)
```

**Venda** (mantém o PM):
```python
total_inv_novo  = total_inv - qtd_venda * pm      # PM inalterado
lucro_realizado = (preco_venda - pm) * qtd_venda
```

A linha de venda grava o PM em **precisão total** (coluna E): arredondar desloca o PM que sobra
(3 ações com Total 10,00 → vender 1 com −3,33 deixaria PM 3,335).

**Exemplo** (SHUL4: 1.911 ações, Σ Total 9.336,75, PM 4,8858): compra 100 a 5,10 → 2.011 ações,
PM 4,896445; depois venda 50 a 5,40 → 1.961 ações, PM 4,896445 (mantido), lucro realizado +25,18.

**Validações:** venda ≤ saldo da corretora escolhida; venda não pode ter data anterior a outra
operação do ticker e compra não pode ter data anterior a uma venda (o PM gravado na venda ficaria
errado). Taxas/emolumentos não entram (lançar o preço já com a taxa, se quiser).

---

### 7.15 Vendido no Mês — Limite de Isenção de IR (Carteira ± + Swing)

**Implementação:** `darf_service.py` (`monthly_summary` pura + `current_month`; testes em `tests/test_darf_service.py`). Servido em `GET /api/darf` e exibido no mesmo card na Carteira → Ações (`#ptDarfCard`) e no Swing (`#swDarfCard`).

Soma as vendas de **ações** do mês corrente registradas pelo app nas duas fontes:

| Fonte | Entra quando | Valor |
|---|---|---|
| Carteira (`portfolio_operations.json`) | `side == "sell"`, `undone_at` vazio, `date` no mês | `qty × price` |
| Swing (`swing_positions.json`) | `status == "closed"`, `exit_date` no mês | `qty × exit_price` |

```python
total_sales = round(Σ valores, 2)     # by_source = {carteira, swing}, cada um com 2 casas
limit  = DARF_MONTHLY_LIMIT           # 20000.0
warn   = limit × DARF_WARN_RATIO      # 0.9 → 18000.0
status = "over" se total_sales ≥ limit
         "warn" se total_sales ≥ warn
         "ok"   caso contrário
```

- **Só ações:** ticker em `stocks_list.json` (mesma regra que separa Ações × FIIs na Carteira; `valuations.json` ⊂ `stocks_list`). FIIs (20%, sem isenção) e ETFs ficam de fora nas duas fontes.
- Compras, swing aberto e operação desfeita (`undone_at`) não entram.
- **Regra fiscal:** vendas de ações no mercado à vista até R$ 20.000 no mês (todas as vendas do CPF) são **isentas de IR**; acima disso, o lucro é tributado em 15%. Day trade tem regime próprio e não entra.
- **Limitações:** venda registrada nos dois diários conta duas vezes; venda lançada à mão no Calc (sem o ±) não entra.

**Exemplo** (out/2026): GOAU4 200 × 11,83 (±) + BMEB4 2 × 74,92 (swing) = R$ 2.515,84 → 12,58% do limite, `ok`.

---

### 7.10 DCF — Valor Intrínseco (VI)

**Implementação:** `valuation_calculator.py` → `_calc_dcf(price_now, p_l, cagr_lucro, fcf_lucro_ratio, moat_label)`

**Campo JSON:** `dcf` (objeto) dentro do retorno de `/api/valuation/<ticker>`

#### Filosofia

Buffett: o valor de um negócio é o valor presente de todos os fluxos de caixa futuros. A taxa de desconto mínima é **10% a.a. — independente da Selic**. Mesmo em ambiente de juros 7%, usar 7% como desconto superestima o VI e reduz a margem de segurança.

#### Base do Cálculo — LPA

```python
lpa = price_now / p_l   # Lucro Por Ação aproximado
```

O LPA é derivado do preço e do P/L (disponíveis em `indicators`), sem necessidade de `shares_outstanding`. É o ponto de partida: representa o lucro atual gerado por ação.

#### Penalidade FCF — Crescimento, Não Base

O `fcf_lucro_ratio` penaliza o **crescimento projetado**, nunca a base. Isso evita distorção em empresas com FCF baixo mas lucro legítimo.

```python
if   fcf_lucro_ratio is None:   fcf_penalty = 0.75   # sem dados: conservador
elif fcf_lucro_ratio < 0:       fcf_penalty = 0.50   # FCF negativo: crescimento limitado
elif fcf_lucro_ratio >= 0.8:    fcf_penalty = 1.00   # qualidade excelente: pleno
else:                           fcf_penalty = 0.50 + 0.50 * (fcf_lucro_ratio / 0.8)
```

#### Teto de Crescimento por MOAT

| MOAT label | Cap fase 1 | Constante |
|-----------|-----------|-----------|
| FORTE     | 15%       | `DCF_MOAT_CAP_FORTE = 0.15` |
| MODERADO  | 10%       | `DCF_MOAT_CAP_MODERADO = 0.10` |
| FRACO     | 5%        | `DCF_MOAT_CAP_FRACO = 0.05` |

#### Fórmula — 2-Stage DCF

```python
cagr_raw = cagr_lucro / 100.0   # CAGR histórico 5 anos
g1_base  = min(max(cagr_raw, 0), moat_cap[moat_label])
g1       = g1_base * fcf_penalty   # fase 1 (anos 1–5): crescimento real
g2       = g1 * 0.5                # fase 2 (anos 6–10): fade 50%

r  = 0.10   # taxa de desconto (Buffett mínimo)
gT = 0.035  # crescimento terminal perpétuo (inflação + PIB longo prazo)

iv = 0.0
cf = lpa
for t in range(1, 11):
    g  = g1 if t <= 5 else g2
    cf = cf * (1 + g)
    iv += cf / (1 + r) ** t

# Terminal Value — Gordon Growth Model
iv += (cf * (1 + gT) / (r - gT)) / (1 + r) ** 10
```

#### Margem de Segurança

```python
margin_of_safety = (iv - price_now) / iv * 100
```

Escala: **0% a 100%** (100% = ação custando zero — máximo teórico).  
Não usar `(iv - price) / price` — esse é "upside %", não margem de segurança Graham/Buffett.

| Faixa MoS | Cor | Significado |
|-----------|-----|------------|
| ≥ 20%     | 🟢 Verde  | Boa margem — ação abaixo do VI com folga |
| 0–20%     | 🟡 Amarelo | Margem estreita — próximo ao VI |
| Negativo  | 🔴 Vermelho | Acima do VI pelo critério DCF |
| < −200%   | 🔴 "< −200%" | Display truncado para evitar valores extremos |

#### Output do campo `dcf`

```json
{
  "intrinsic_value":  63.86,
  "margin_of_safety": 58.1,
  "lpa":              4.2105,
  "g1_pct":           3.61,
  "g2_pct":           1.81,
  "fcf_penalty":      0.72
}
```

#### Quando retorna `null`

- `p_l` ausente ou ≤ 0 (empresa com prejuízo ou sem dado)
- `price_now` ausente ou zero

#### Sanity Check

| Empresa | Preço | VI | MoS | Nota |
|---------|-------|-----|-----|------|
| ROMI3 (CAGR -13%, FCF neg.) | R$7,08 | ~R$10,22 | +30,8% | CAGR negativo → g1=0, apenas terminal value |
| UNIP6 (FCF 6,79%, MOAT MOD) | R$62,03 | ~R$108,66 | +42,9% | FCF penalty=0.54 limita crescimento a 5,4% |
| ALLD3 (FCF 652%, MOAT FORTE) | R$6,75 | ~R$98,17 | +93,1% | Preço muito abaixo do VI — MoS perto do teórico máximo |
| TASA4 (p_l=null) | — | — | — | Sem P·L: DCF inaplicável |

#### Por que FCF penalty no crescimento, não na base?

Se usarmos `base = lpa * fcfQ`, uma empresa com `fcf_lucro_ratio = 6,79%` (UNIP6) teria base = R$0,44 → VI = R$9,62 → MoS = −544%. Isso distorce porque trata FCF baixo como se a empresa "ganhasse menos" — mas o LPA é o lucro reportado, independente do FCF. A qualidade baixa do FCF deve penalizar *quanto o crescimento é sustentável*, não *quanto a empresa ganha hoje*.

---

## 8. Sistema de Medalhas e Selos

### 8.1 Medalha de Ouro 🥇 — Ouro Barsi

**A combinação mais rara e favorável.** Todos obrigatórios:
```python
is_gold = (price_now <= vpa) AND (price_now <= price_target_6pct) AND dividend_growing
```
- Preço ≤ VPA: mercado vendendo abaixo do patrimônio
- Preço ≤ Alvo 6%: yield implícito ≥ 6%
- Dividendo crescente: caixa saudável e em crescimento

---

### 8.2 Medalha de Prata 🥈 — Margem Dupla

```python
is_silver = (price_now <= vpa) AND (price_now <= price_target_6pct) AND NOT is_gold
```
Margem de segurança dupla: desconto patrimonial + yield atraente. Sem exigir crescimento de dividendo.

---

### 8.3 Medalha de Bronze 🥉 — Atrativo por Dividendo

```python
is_bronze = (price_now <= price_target_6pct) AND (price_now > vpa)
```
Zona de compra Bazin, mas sem desconto patrimonial (preço > VPA).

---

### 8.4 Selo Buffett ★ — Excelência de Negócio (Adaptado por Arquétipo)

```python
# Bancos (FIN_BANCOS_SEG): não utilizam FCF industrial; exigem ROE >= 15% + VPA > 0 + PL/Ativo >= 6%
# Concessões reguladas (UTILITIES_CONCESSOES): toleram ciclo de CapEx com FCF/Lucro >= 60% e DL/EBITDA <= 3,5
# Demais arquétipos: Moat >= 7 + FCF/Lucro >= 80% + Owner Earnings > 0
```
Pode coexistir com qualquer medalha ou mesmo com quadrante `CARO`.

---

### 8.5 Filtro BEST — Setores Barsi (`decision_service._is_best`)

Inclui **Bancos**, **Energia Elétrica (Geração/Distribuição/Transmissão)**, **Água e Saneamento** e **Previdência/Seguros** (além de resseguradoras/corretoras de seguros do segmento).

---

## 10. Tabela de Referência — Todos os Limiares

### Bazin/Barsi — Dividendos

| Parâmetro | Valor | Constante |
|-----------|-------|-----------|
| Yield mínimo (zona MONITORAR) | 5% | `BASIN_MIN = 0.05` |
| Yield base (zona COMPRA) | 6% | `BASIN_BASE = 0.06` |
| Yield agressivo (COMPRA_FORTE) | 8% | `BASIN_MAX = 0.08` |
| DY% mínimo aprovado | 6% | `DIVIDEND_YIELD_MIN = 6.0` |
| Payout mínimo saudável | 40% | `PAYOUT_MIN = 40.0` |
| Payout máximo saudável | 80% | `PAYOUT_MAX = 80.0` |
| Anos mínimos com dividendo | 5 | `DIVIDEND_YEARS_MIN = 5` |

### Graham — Valuation

| Parâmetro | Valor | Constante |
|-----------|-------|-----------|
| P/L máximo | 15 | `P_L_MAX = 15.0` |
| P/VP máximo | 1.5 | `P_VP_MAX = 1.5` |
| Graham Combo máximo | 22.5 | `GRAHAM_COMBO = 22.5` |
| Liquidez Corrente mínima | 2.0 | `LIQUIDEZ_CORRENTE_MIN = 2.0` |
| DL/PL máximo | 1.0 | `DL_PL_MAX = 1.0` |
| DL/EBITDA máximo | 3.0 | `DL_EBITDA_MAX = 3.0` |
| Passivo/Ativo máximo | 65% | `PASSIVO_ATIVO_MAX = 0.65` |

### Qualidade — Rentabilidade

| Parâmetro | Valor | Constante |
|-----------|-------|-----------|
| Margem EBIT mínima | 10% | `MARGEM_EBIT_MIN = 10.0` |
| Margem Líquida mínima | 10% | `MARGEM_LIQ_MIN = 10.0` |
| ROE mínimo | 10% | `ROE_MIN = 10.0` |
| ROIC mínimo | 10% | `ROIC_MIN = 10.0` |
| CAGR Receita 5a mínimo | 5% | `CAGR_RECEITA_MIN = 5.0` |
| CAGR Lucro 5a mínimo | 5% | `CAGR_LUCRO_MIN = 5.0` |

### Buffett Moat — Padrões Mais Exigentes

| Parâmetro | Valor | vs. Screening Básico |
|-----------|-------|---------------------|
| Margem Bruta mínima (moat) | 40% | vs. não há no screening |
| Margem Líquida mínima (moat) | 20% | vs. 10% |
| ROE mínimo (moat) | 20% | vs. 10% |
| ROIC mínimo (moat) | 15% | vs. 10% |
| DL/PL máximo (moat) | 0.5 | vs. 1.0 |
| CAGR Lucro (moat) | ≥ 10% | vs. 5% |
| FCF Quality mínimo | 80% | `BUFFETT_FCF_QUALITY_MIN = 0.80` |
| CapEx/Lucro máximo (moat) | 25% | `BUFFETT_CAPEX_MOAT_MAX = 0.25` |

### Piotroski — Limiares Conservadores

| Sinal | Limiar | vs. Screening principal |
|-------|--------|------------------------|
| DL/PL (P4) | ≤ 0.5 | vs. 1.0 |
| Liquidez Corrente (P5) | ≥ 1.5 | vs. 2.0 (Graham) |
| Passivo/Ativo (P6) | ≤ 40% | vs. 65% |
| ROE forte (P9) | ≥ 15% | vs. 10% |

### BRank — Ranking Unificado

| Parâmetro | Valor |
|-----------|-------|
| Peso `weighted_score` | 30% |
| Peso `buffett_moat_score` | 20% |
| Peso `piotroski_score` | 20% |
| Peso `dy_real` | 15% |
| Peso `fcf_lucro_ratio` | 10% |
| Peso `payout` | 5% |
| Cap DY (normalização) | 12% |
| Cap FCF/L (normalização) | 150% |
| Payout ótimo (tent peak) | 60% |
| Gate OE negativo | × 0.85 |
| Gate FCF negativo | × 0.85 |
| Threshold verde (frontend) | ≥ 65 |
| Threshold amarelo (frontend) | ≥ 45 |
| Threshold vermelho (frontend) | < 45 |

### Motores de Preço Justo em Moeda Real & Reverse DCF (`valuation_engines.py`)

| Parâmetro | Valor | Constante |
|-----------|-------|-----------|
| Prêmio de risco acionário real BR | 4,25% a.a. | `ERP_BR_REAL = 0.0425` |
| Piso / Teto de `Ke` real | 7,5% – 16,5% | `KE_REAL_MIN = 0.075`, `KE_REAL_MAX = 0.165` |
| Prêmio de iliquidez Small Cap (`< R$ 2M/dia`) | +1,00 p.p. | `SMALL_CAP_ILLIQ_PREMIUM = 0.010` |
| Crescimento real terminal (geral / cíclicas) | 1,5% / 1,0% | `DCF_REAL_TERMINAL_GROWTH = 0.015`, `DCF_CYCLE_TERMINAL_GROWTH = 0.010` |
| Teto de crescimento real 5a por Moat | `FORTE 10%`, `MOD 6,5%`, `FRACO 3%` | `DCF_REAL_MOAT_CAP` |
| Domínio de busca do Reverse DCF real | `[-30%, +40%]` | `REVERSE_DCF_LO = -0.30`, `REVERSE_DCF_HI = 0.40` |
| Truncamento de reservas no Bazin | `1,40 × mediana_5a` | `BAZIN_SPIKE_TRUNC_MULT = 1.40` |
| Guarda de deterioração presente (`BBAS3`) | `< 0,80 × histórico` | `BAZIN_DETERIORATION_RATIO = 0.80` |
| Limiar de queda severa / alerta no Pulso YoY | `-25%` / `-5%` | `PULSE_YOY_SEVERE_DROP = -0.25`, `PULSE_YOY_WARN_DROP = -0.05` |
| Limiar de acumulação institucional `IAS` | `>= 55 / 100` | `IAS_ACCUMULATION_MIN = 55.0` |
| Escada de montagem por perfil | `30% / 40% / 30%` | `TRANCHE_SPLITS = (0.30, 0.40, 0.30)` |
| Pesos-alvo sugeridos por tier | `CORE 7,5%`, `SOLID 5,0%`, `CYCLICAL 3,0%` | `POSITION_TARGET_WEIGHTS` |

### Técnico/Liquidez

| Parâmetro | Valor | Constante |
|-----------|-------|-----------|
| Liquidez diária mínima | R$200k/dia | `LIQUIDEZ_DIARIA_MIN = 200000.0` |
| Acumulação mínima | 50% | `ACCUMULATION_SCORE_MIN = 50.0` |
| Atualização de preço | 30 min | `PRICE_UPDATE_INTERVAL_HOURS = 0.5` |
| Atualização histórico | 7 dias | `HISTORY_UPDATE_INTERVAL_DAYS = 7` |
| Atualização financials | 30 dias | `FINANCIALS_UPDATE_INTERVAL_DAYS = 30` |

### Swing Trade — Setups, Risco e Nota

| Parâmetro | Valor | Constante |
|-----------|-------|-----------|
| **Dados** | | |
| Período OHLCV | 1 ano | `history(period="1y")` |
| Mínimo de fechamentos | 60 | Descartado se `len(closes) < 60` |
| **Tendência** | | |
| Inclinação da MA50 | últimos 10 pregões | `MA50_SLOPE_LOOKBACK = 10` |
| **Pullback** | | |
| RSI faixa de recuo (mín) | 35 | `PULLBACK_RSI_LO = 35` |
| RSI faixa de recuo (máx) | 50 | `PULLBACK_RSI_HI = 50` |
| Janela de detecção | 5 pregões | `PULLBACK_RECENT_LOOKBACK = 5` |
| Lookback do alvo | 30 pregões | `PULLBACK_TARGET_LOOKBACK = 30` |
| **Reversão** | | |
| RSI sobrevenda | < 30 | `RSI_OVERSOLD = 30` |
| Janela de detecção | 3 pregões | `REVERSAL_RECENT_LOOKBACK = 3` |
| **Rompimento** | | |
| Resistência (lookback) | 20 pregões | `BREAKOUT_LOOKBACK = 20` |
| **Risco** | | |
| Fundo estrutural (stop) | últimos 10 pregões | `SWING_LOW_LOOKBACK = 10` |
| Stop mínimo | 1.0 × ATR | `ATR_STOP_MIN = 1.0` |
| Stop máximo | 3.0 × ATR | `ATR_STOP_MAX = 3.0` |
| Alvo máximo | 3.0 × ATR | `ATR_TARGET_MAX = 3.0` |
| R:R mínimo para qualificar | 1.5 | `RR_MIN = 1.5` |
| **Volume** | | |
| Multiplicador de surge | 1.5 × média(20) | `VOL_SURGE_MULT = 1.5` |
| Janela curta preço/volume (1m) | 21 pregões | `PRICE_AVG_SHORT_DAYS = 21` |
| Janela média preço/volume (3m) | 63 pregões | `PRICE_AVG_MID_DAYS = 63` |
| Janela longa preço (6m) | 126 pregões | `PRICE_AVG_LONG_DAYS = 126` |
| **Nota A/B/C** | | |
| Peso tendência ALTA | 30 | `W_TREND_ALTA = 30` |
| Peso tendência LATERAL | 12 | `W_TREND_LATERAL = 12` |
| Peso por motivo de gatilho | 8 (cap 3) | `W_TRIGGER_PER = 8` |
| Peso volume confirmado | 15 | `W_VOLUME = 15` |
| Peso R:R forte (≥ 2.0) | 20 | `W_RR_HIGH = 20` |
| Peso R:R ok (≥ 1.5 < 2.0) | 10 | `W_RR_OK = 10` |
| Peso por média de preço abaixo (não-BREAKOUT) | 4 (máx. 12) | `W_BELOW_AVG_PER = 4` |
| Peso volume crescente | 8 | `W_VOL_RISING = 8` |
| R:R forte threshold | 2.0 | `RR_STRONG = 2.0` |
| Corte nota A | score ≥ 70 | `GRADE_A = 70` |
| Corte nota B | score ≥ 50 | `GRADE_B = 50` |
| Regime fraco (fração em BAIXA) | ≥ 50% | `REGIME_WEAK_BAIXA_RATIO = 0.50` |
| Penalidade de regime (REVERSAL fora de ALTA) | −20 | `W_REGIME_PENALTY = 20` |
| **Diário / Vendido no mês** | | |
| Limite de isenção mensal (vendas de ações: Carteira ± + Swing) | R$ 20.000 | `DARF_MONTHLY_LIMIT = 20000.0` |
| Alerta (warn) do card Vendido no mês | 90% → R$ 18.000 | `DARF_WARN_RATIO = 0.9` |
| Alerta de stop | preço ≤ stop | `position_alerts` (op. aberta) |
| Alerta de alvo | preço ≥ target | `position_alerts` (op. aberta) |

### Carteira — Operações ± (compra/venda na custódia)

| Parâmetro | Valor | Constante |
|---|---|---|
| Backups da planilha mantidos | 30 | `CUSTODY_BACKUP_KEEP = 30` |
| Tempo máximo do LibreOffice por gravação | 60 s | `CUSTODY_LO_TIMEOUT_SECONDS = 60` |
| Tolerância da conferência pós-gravação | R$ 0,000001 | `CUSTODY_FLOAT_TOLERANCE = 1e-6` |

### Saneamento Contábil, Cambial, Proventos & Contexto Macro (Etapas 1 & 2)

| Regra / Cálculo | Especificação | Constante / Módulo |
|---|---|---|
| **Janela `dividends_sum_12m`** | Corte exato de `365 dias` corridos (`index >= now - 365d`), excluindo o 13º mês residual | `history_fetcher.py`, `dividend_service.py` |
| **`owner_earnings_positivo` Tri-State** | `True` (`> 0`), `False` (`<= 0`, aplica `× 0.85` no `BRank`) ou `None` (insumo indisponível, sem penalidade injusta) | `buffett_fetcher.py`, `decision_service.py` |
| **Conversão Cambial `USD → BRL`** | Detectada quando linhas consolidadas (`Receita` e `FCO`/`Investing`) exibem mediana em `[3.0, 8.5]` frente ao StatusInvest (`BRL`); multiplica séries monetárias pela razão auditada do exercício | `FX_DETECT_RATIO_MIN = 3.0`, `FX_DETECT_RATIO_MAX = 8.5` (`fx_sanitizer.py`) |
| **Saneamento de `EBITDA` e `D&A`** | Corrige distorções de soma YTD do StatusInvest garantindo `EBIT <= ebitda_saneado <= 0.92 × Receita` (`0.98 × Receita` p/ transmissoras de energia RAP) | `EBITDA_MAX_REV_RATIO = 0.92`, `EBITDA_MAX_REV_RATIO_RAP = 0.98` |
| **`dividend_growing` Blindado** | Neutraliza picos extraordinários de reservas nos anos anteriores (`> 1.40 × mediana_5a`), comparando o último ano contra `0.90 × máx_orgânico_anterior` | `BAZIN_SPIKE_TRUNC_MULT = 1.40` (`fx_sanitizer.py`) |
| **`payout` Efetivo** | Usa `payout` do StatusInvest se `5% <= payout_si <= 150%` e `|payout_si - payout_calc| <= 35 p.p.`; senão calcula `(div_ref / LPA) × 100` | `PAYOUT_SI_VALID_MIN = 5.0`, `PAYOUT_SI_VALID_MAX = 150.0` |
| **Taxa Real Livre de Risco (`rf_ntnb_real`)** | Média das `NTN-B` (`Tesouro IPCA+` 8–18a sem juros semestrais) em `[4,0%, 8,5%]`; cache anti-403 de `30 dias` e fallback Fisher amortecido `clamp(0.35 × fisher(Selic, IPCA) + 0.65 × 0.065, 4,5%, 8,0%)` | `MACRO_RF_REAL_MIN = 0.040`, `MACRO_RF_REAL_MAX = 0.085` (`market_service.py`) |
