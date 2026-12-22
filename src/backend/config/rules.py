"""
Thresholds e regras de valuation.
Baseado em Barsi, Bazin, Graham, Greenblatt e Lynch.
"""

# --- Barsi / Bazin ---
# Taxa de retorno mínima esperada via dividendos (6% = compra moderada)
BASIN_BASE    = 0.06   # yield-alvo base (compra moderada)
BASIN_MIN     = 0.05   # yield-alvo mínimo (só monitorar)
BASIN_MAX     = 0.08   # yield-alvo agressivo (compra forte)

DIVIDEND_YIELD_MIN    = 6.0   # DY% mínimo para aprovação
PAYOUT_MIN            = 40.0  # Payout% mínimo saudável (Bazin)
PAYOUT_MAX            = 80.0  # Payout% máximo saudável (Bazin)
DIVIDEND_YEARS_MIN    = 5     # Anos consecutivos mínimos com dividendos

# --- Graham ---
P_L_MAX       = 15.0   # P/L máximo
P_VP_MAX      = 1.5    # P/VP máximo
GRAHAM_COMBO  = 22.5   # P/L × P/VP máximo (regra combinada Graham)
LIQUIDEZ_CORRENTE_MIN = 2.0   # Liquidez corrente mínima (Graham: >= 2.0)

# --- Dívida ---
DL_PL_MAX     = 1.0    # Dívida Líquida / Patrimônio Líquido máximo
DL_EBITDA_MAX = 3.0    # Dívida Líquida / EBITDA máximo
PASSIVO_ATIVO_MAX = 0.65  # Passivo / Ativo máximo (não-financeiras; Graham ~0.6)
FINANCIAL_PL_ATIVO_MAX = 0.20  # Proxy setor financeiro: PL/Ativo <= 20% → banco/seguradora

# --- Rentabilidade ---
MARGEM_EBIT_MIN   = 10.0   # Margem EBIT mínima (%)
MARGEM_LIQ_MIN    = 10.0   # Margem Líquida mínima (%)
ROE_MIN           = 10.0   # ROE mínimo (%)
ROIC_MIN          = 10.0   # ROIC mínimo (%)

# --- Crescimento ---
CAGR_RECEITA_MIN  = 5.0    # CAGR Receita 5 anos mínimo (%)
CAGR_LUCRO_MIN    = 5.0    # CAGR Lucro 5 anos mínimo (%)

# --- Barsi: acumulação silenciosa ---
ACCUMULATION_SCORE_MIN = 50.0  # % mínimo de dias com preço E volume abaixo da média

# --- Lynch (PEG) ---
PEG_MAX       = 1.0    # PEG ajustado por dividendos máximo

# --- Liquidez de mercado ---
LIQUIDEZ_DIARIA_MIN = 200000.0  # R$ 200k/dia mínimo

# --- Score Ponderado ---
# Pesos por critério: qualidade > crescimento > dívida > preço > dividendos > técnico
# Total máximo: 40 pontos → normalizado para 0-100
WEIGHTED_SCORE_WEIGHTS = {
    # Qualidade/Rentabilidade (peso 3) — maior impacto no score
    "roe_ok":                 3.0,
    "roic_ok":                3.0,
    "margem_ebit_ok":         3.0,
    "margem_liq_ok":          3.0,
    # Crescimento (peso 2)
    "cagr_receita_ok":        2.0,
    "cagr_lucro_ok":          2.0,
    "dividendo_crescente_ok": 2.0,
    # Dívida/Segurança (peso 2)
    "dl_pl_ok":               2.0,
    "dl_ebitda_ok":           2.0,
    "passivo_ativo_ok":       2.0,
    "liquidez_corrente_ok":   2.0,
    # Preço/Valuation (peso 1.5)
    "p_l_ok":                 1.5,
    "p_vp_ok":                1.5,
    "graham_combo_ok":        1.5,
    "abaixo_vpa":             1.5,
    # Dividendos/Renda (peso 1.5)
    "dy_ok":                  1.5,
    "abaixo_target_6pct":     1.5,
    "abaixo_target_8pct":     1.5,
    "payout_ok":              1.5,
    # Técnico/Liquidez (peso 1)
    "liquidez_diaria_ok":     1.0,
    "accumulation_ok":        1.0,
}
WEIGHTED_SCORE_MAX = sum(WEIGHTED_SCORE_WEIGHTS.values())  # 40.0

# --- Piotroski F-Score (adaptado) ---
# 9 sinais de saúde financeira — adaptados aos dados disponíveis (sem balanço histórico)
PIOTROSKI_STRONG_MIN          = 7     # >= 7 = empresa financeiramente forte
PIOTROSKI_MODERATE_MIN        = 4     # 4–6 = saúde moderada
PIOTROSKI_ROE_FORTE           = 15.0  # ROE forte (sinal P9): acima do mínimo básico
PIOTROSKI_DL_PL_CONSERVADOR   = 0.5   # Alavancagem conservadora (sinal P4): metade do limite principal
PIOTROSKI_LIQ_CORRENTE_MIN    = 1.5   # Liq. corrente mínima (sinal P5): entre Graham (2.0) e zero
PIOTROSKI_PASSIVO_ATIVO_MAX   = 0.4   # Balanço conservador (sinal P6): abaixo de 40%

# --- Buffett Cashflow (Fase 2) ---
BUFFETT_FCF_QUALITY_MIN = 0.80   # FCF/Lucro mínimo (lucro de alta qualidade)
BUFFETT_CAPEX_MOAT_MAX  = 0.25   # CapEx/Lucro máximo (moat — baixo reinvestimento)

# --- Buffett Moat: modificadores de tendência (Fase 3) ---
MOAT_TREND_PENALTY = -0.5  # critério aprovado + tendência CAINDO (moat erodindo)
MOAT_TREND_BONUS   =  0.5  # critério reprovado + tendência CRESCENDO (moat se construindo)

# --- Validade do ticker ---
# Número de falhas consecutivas antes de marcar como inválido
CONSECUTIVE_FAILURES_INVALID = 3
# Intervalo mínimo entre validações (em dias)
VALIDATION_INTERVAL_DAYS = 7
# Intervalo mínimo entre atualizações de preço (em horas)
PRICE_UPDATE_INTERVAL_HOURS = 0.5
# Intervalo mínimo entre atualizações de histórico (em dias)
HISTORY_UPDATE_INTERVAL_DAYS = 7

# --- Proventos do ano (yfinance, data ex) — dividend_service ---
# Validade do cache em memória lido pela mini-coluna da Carteira → Ações e pelo
# gráfico "Dividendos por ano" do modal
DIV_YTD_CACHE_HOURS = 6

# --- Histórico de proventos (Carteira → Histórico) ---
DIVIDEND_MILESTONE_STEP      = 10000.0  # cada marco de proventos acumulados (R$)
FORECAST_WINDOW_SHORT_MONTHS = 6        # janela "otimista" p/ prever próximo marco
FORECAST_WINDOW_LONG_MONTHS  = 12       # janela "conservadora"

# --- DCF Buffett ---
DCF_DISCOUNT_RATE    = 0.10   # taxa mínima Buffett (independe da Selic)
DCF_TERMINAL_GROWTH  = 0.035  # crescimento perpétuo terminal (inflação + PIB longo prazo)
DCF_PROJECTION_YEARS = 10     # horizonte de projeção em anos
DCF_MOAT_CAP_FORTE    = 0.15  # crescimento máx. fase 1 — moat FORTE
DCF_MOAT_CAP_MODERADO = 0.10  # crescimento máx. fase 1 — moat MODERADO
DCF_MOAT_CAP_FRACO    = 0.05  # crescimento máx. fase 1 — moat FRACO

# --- Demonstrativos Financeiros Históricos ---
# Intervalo mínimo entre atualizações (demonstrativos são anuais — 30 dias é suficiente)
FINANCIALS_UPDATE_INTERVAL_DAYS = 30
# Quantidade de anos de histórico a buscar no StatusInvest
FINANCIALS_YEARS = 10

# --- Swing Trade: indicadores e setups ---
RSI_OVERSOLD             = 30     # RSI abaixo disso = sobrevenda (reversão)
PULLBACK_RSI_LO          = 35     # faixa de recuo saudável (pullback) — mínimo
PULLBACK_RSI_HI          = 50     # faixa de recuo saudável (pullback) — máximo
PULLBACK_RECENT_LOOKBACK = 5      # janela p/ detectar recuo/gatilho do pullback
REVERSAL_RECENT_LOOKBACK = 3      # janela p/ sobrevenda + reconquista (reversão)
BREAKOUT_LOOKBACK        = 20     # nº de pregões da resistência rompida
SWING_LOW_LOOKBACK       = 10     # fundo recente p/ stop estrutural
PULLBACK_TARGET_LOOKBACK = 30     # máxima anterior usada como alvo do pullback
MA50_SLOPE_LOOKBACK      = 10     # pregões p/ medir inclinação da MA50
PRICE_AVG_SHORT_DAYS     = 21     # média de preço/volume de 1 mês (pregões)
PRICE_AVG_MID_DAYS       = 63     # média de preço/volume de 3 meses (pregões)
PRICE_AVG_LONG_DAYS      = 126    # média de preço de 6 meses (pregões)
VOL_SURGE_MULT           = 1.5    # volume > mult × média(20) = confirmação
RR_MIN                   = 1.5    # R:R mínimo p/ qualificar como setup
RR_STRONG                = 2.0    # R:R a partir do qual a nota ganha bônus cheio
ATR_STOP_MIN             = 1.0    # distância mínima do stop em múltiplos de ATR
ATR_STOP_MAX             = 3.0    # distância máxima do stop em múltiplos de ATR
ATR_TARGET_MAX           = 3.0    # teto do alvo em múltiplos de ATR
ATR_PCT_MIN              = 0.005  # piso de volatilidade: ATR/preço mínimo (0,5%) p/ o
                                  # setup ser tradável — descarta papéis quase-planos/ilíquidos
# Pesos do score de qualidade (0–100) e cortes de nota
W_TREND_ALTA             = 30
W_TREND_LATERAL          = 12
W_TRIGGER_PER            = 8      # por motivo de gatilho (cap 3)
W_VOLUME                 = 15
W_RR_HIGH                = 20     # R:R >= RR_STRONG
W_RR_OK                  = 10     # RR_MIN <= R:R < RR_STRONG
W_BELOW_AVG_PER          = 4      # por média (1m/3m/6m) que o preço está abaixo — máx. 12;
                                  # só pontua em tendência de ALTA (recuo saudável = dip);
                                  # em LATERAL é fraqueza, não desconto. Rompimento nunca pontua.
W_VOL_RISING             = 8      # volume médio 1m > volume médio 3m (acumulação) — todos os setups
GRADE_A                  = 70     # score >= 70 → nota A
GRADE_B                  = 50     # score >= 50 → nota B (senão C)

# Regime de mercado (amplitude): rebaixa a nota de setups de contra-tendência
# (REVERSAL fora de ALTA) quando a maioria do universo está em queda — evita
# recomendar faca-caindo com nota alta em mercado fraco. Medido pela própria base,
# não pelo índice (o IBOV mascara a fraqueza interna).
REGIME_WEAK_BAIXA_RATIO  = 0.50   # fração de ativos em BAIXA p/ o mercado ser "fraco"
W_REGIME_PENALTY         = 20     # pontos subtraídos do REVERSAL contra-tendência em regime fraco

# --- Vendido no mês: limite de isenção de IR (Carteira ± + Swing) ---
# Mercado à vista: vendas de AÇÕES até este limite no mês (somando o botão ± da
# Carteira e o diário de swing) são ISENTAS de IR. Acima disso, o lucro é
# tributado em 15%. FIIs e ETFs não entram.
DARF_MONTHLY_LIMIT = 20000.0  # limite de isenção mensal (R$)
DARF_WARN_RATIO    = 0.9      # alerta a partir de 90% do limite (R$ 18.000)

# --- Carteira: operações ± (compra/venda) gravadas na planilha de custódia ---
CUSTODY_BACKUP_KEEP        = 30    # backups da planilha mantidos em data/B3/backups/
CUSTODY_LO_TIMEOUT_SECONDS = 60    # tempo máximo do LibreOffice headless por gravação
CUSTODY_FLOAT_TOLERANCE    = 1e-6  # tolerância (R$) na conferência pós-gravação

# --- Classificação setorial (derivada do all_indicators.json) ---
# O export do StatusInvest troca a vírgula por ponto em alguns nomes e usa
# variantes antigas de nome de setor. Correção por mapa explícito — regex
# genérica de ponto→vírgula não serve: quebra abreviações legítimas
# ("Máq. e Equip. Industriais", "Soc. Crédito e Financiamento").
SECTOR_NAME_FIXES = {
    # ponto usado no lugar de vírgula
    "Petróleo. Gás e Biocombustíveis":          "Petróleo, Gás e Biocombustíveis",
    "Exploração. Refino e Distribuição":        "Exploração, Refino e Distribuição",
    "Motores . Compressores e Outros":          "Motores, Compressores e Outros",
    "Tecidos. Vestuário e Calçados":            "Tecidos, Vestuário e Calçados",
    "Jornais. Livros e Revistas":               "Jornais, Livros e Revistas",
    "Serv.Méd.Hospit..Análises e Diagnósticos": "Serv. Méd. Hospit., Análises e Diagnósticos",
    # nomes de setor antigos no export → nomenclatura usada na UI
    "Financeiro e Outros":                      "Financeiro",
    "Comunicações":                             "Telecomunicações",
}

# --- Cofre JSON, Smart Merge & Split Guard (Etapa 1) ---
VAULT_SANITY_MAX_DROP_PCT = 0.05   # aborta batch se cobertura cair > 5%
VAULT_GFS_RECENT_KEEP     = 7      # últimos N snapshots recentes por arquivo
VAULT_GFS_WEEKLY_KEEP     = 4      # últimas N semanas retidas por arquivo
SPLIT_GUARD_MIN_YEARS     = 3      # mínimo de anos comuns p/ detectar split uniforme
SPLIT_GUARD_MAX_CV        = 0.03   # coef. variação máx. das razões num split/grupamento

# --- Macro, Câmbio, Saneamento Contábil & Bazin (Etapa 2) ---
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

FX_DETECT_RATIO_MIN       = 3.0    # piso razão BRL/USD (ou EUR/CAD) p/ detectar moeda estrangeira
FX_DETECT_RATIO_MAX       = 8.5    # teto razão BRL/moeda estrangeira
FX_DEFAULT_USD_BRL        = 5.45   # fallback conservador se série cambial ausente
EBITDA_MAX_REV_RATIO      = 0.92   # teto contábil EBITDA / Receita Líquida (geral)
EBITDA_MAX_REV_RATIO_RAP  = 0.98   # teto contábil p/ transmissoras de energia (RAP IFRS 15)
EBITDA_MIN_EBIT_RATIO     = 0.98   # tolerância numérica p/ invariante EBITDA >= EBIT
DA_MAX_IMOB_RATIO         = 0.35   # teto razoável D&A anual / (Imobilizado + Intangível)
DA_FALLBACK_REV_CAP       = 0.12   # cap de D&A reconstruída como % da Receita
DA_FALLBACK_IMOB_CAP      = 0.15   # cap de D&A reconstruída como % de Imob+Intangível

BAZIN_SPIKE_TRUNC_MULT    = 1.40   # truncamento de pico extraordinário sobre a mediana 5a
PAYOUT_SI_VALID_MIN       = 5.0    # faixa aceitável p/ payout vindo do StatusInvest (%)
PAYOUT_SI_VALID_MAX       = 150.0
PAYOUT_SI_MAX_DIFF        = 35.0   # divergência máx. (p.p.) aceita vs payout calculado por LPA

# --- Custo de Capital Real, Arquétipos Setoriais & Valuation (Etapa 3) ---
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
FAIR_BAND_KE_STRESS_DELTA = 0.0125   # +1.25 p.p. no Ke/WACC para o Piso conservador
FAIR_BAND_KE_BULL_DELTA   = -0.0100  # -1.00 p.p. no Ke/WACC para o Teto otimista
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

BAZIN_DETERIORATION_RATIO = 0.80
BRANK_CASH_PENALTY        = 0.85
BRANK_UTILITY_CAPEX_PEN   = 0.92
BRANK_PULSE_PENALTY       = 0.85
BRANK_RNR_PENALTY         = 0.92
BRANK_MIN_PENALTY_MULT    = 0.72

# --- Pulso do Ano Corrente & Fila Trimestral (Etapa 4) ---
RNR_SPIKE_TTM_MULT        = 1.75
RNR_SPIKE_Y0_MULT         = 1.80
QUARTERLY_QUEUE_BATCH_DAY = 12
PULSE_YOY_SEVERE_DROP     = -0.25
PULSE_YOY_WARN_DROP       = -0.05

# --- Timing Institucional (IAS), Deduplicação & Tranches (Etapa 5) ---
SWING_RUN_HOUR_BRT        = 18
SWING_RUN_MINUTE_BRT      = 30
SWING_CLOSE_CUTOFF_HOUR   = 18
SWING_CLOSE_CUTOFF_MINUTE = 15
SWING_MAX_WORKERS         = 6
IAS_VOL_WINSOR_MULT       = 3.0
IAS_ACCUMULATION_MIN      = 55.0
CLASS_DEDUP_LIQ_FLOOR     = 1_000_000.0
CLASS_DEDUP_DY_ADV_MIN    = 0.25
POSITION_TARGET_WEIGHTS   = {"CORE": 0.075, "SOLID": 0.050, "CYCLICAL": 0.030}
TRANCHE_SPLITS            = (0.30, 0.40, 0.30)
TRANCHE_ATR_WEEKLY_MULT   = 1.5

