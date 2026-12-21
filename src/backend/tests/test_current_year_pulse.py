"""
Suíte dedicada à Etapa 4:
  1. Destravamento de `'ttm'` em `_extract_dre_hist` sem quebrar `resultado_nao_recorrente` em `VULC3`
     (nem `ALLD3`, `BMGB4`, `CSED3`) e sem empilhar janelas sobrepostas em `_calc_tendencia`
  2. Máquina de Estados Sign-Safe do `YTD YoY` (`APROFUNDA_PREJUIZO`, `REDUZ_PREJUIZO`, `TURNAROUND`,
     `VIRA_PREJUIZO`, `0.0 -> +10M` sem ZeroDivisionError)
  3. Alinhamento de trimestres civis para empresas agrícolas fora do ano-calendário (`SMTO3` / `RAIZ4`)
  4. Teto combinado de penalidades `BRank >= 0.72` e isenção de FCO contábil para bancos (`BPAC11`)
  5. Endpoint `GET /api/financials/<ticker>` e trava `COMPRA_FORTE -> MONITORAR` em deterioração severa
"""

from datetime import datetime

import api_server
from repositories import stock_repository as repo
from services import decision_service
from services import financials_fetcher
from services import valuation_calculator


# ---------------------------------------------------------------------------
# 1. TTM destravado + preservação de VULC3/ALLD3/BMGB4/CSED3 + tendência sem sobreposição
# ---------------------------------------------------------------------------

def test_ttm_unlocked_without_breaking_vulc3_rnr_or_overlapping_trend():
    vulc_dre = {
        "receita_liquida": {"ttm": 3635000000.0, "2025": 3560000000.0, "2024": 3049000000.0},
        "margem_liquida": {
            "ttm": 31.34,
            "2025": 32.73,
            "2024": 18.69,
            "2023": 17.56,
            "2022": 18.52,
            "2021": 16.81,
        },
        "lucro_liquido": {
            "ttm": 1139380000.0,
            "2025": 1165310000.0,
            "2024": 569870000.0,
        },
    }

    anos, vals = valuation_calculator._extract_dre_hist(vulc_dre, "margem_liquida", include_ttm=True)
    assert anos[0] == "TTM"
    assert anos[1] == "2025"
    assert vals[0] == 31.34

    # A série de tendência substitui 2025 por TTM (não duplica duas janelas sobrepostas de 12m!)
    trend_series = valuation_calculator._series_for_trend(anos, vals)
    assert trend_series == [31.34, 18.69, 17.56, 18.52, 16.81]

    assert valuation_calculator._detect_resultado_nao_recorrente(vulc_dre) is True

    # Verifica os 4 casos reais do banco local citados no DoD da Etapa 4
    fins = repo.get_all_financials()
    for t in ["VULC3", "ALLD3", "BMGB4", "CSED3"]:
        dre_real = (fins.get(t) or {}).get("dre") or {}
        assert valuation_calculator._detect_resultado_nao_recorrente(dre_real) is True, "%s deveria ativar RNR" % t


# ---------------------------------------------------------------------------
# 2. Máquina de estados Sign-Safe para denominadores negativos e zero
# ---------------------------------------------------------------------------

def test_ytd_yoy_sign_safe_all_negative_and_zero_transitions():
    def _mk_fin(ll_prev: float, ll_curr: float, rec_prev: float = 500_000_000.0):
        return {
            "dre": {},
            "balanco": {"patrimonio_liquido": {"2025": 400_000_000.0}},
            "trimestral": {
                "quarters": ["2T2026", "1T2026", "2T2025", "1T2025"],
                "dre": {
                    "lucro_liquido": {
                        "1T2025": ll_prev * 0.5,
                        "2T2025": ll_prev * 0.5,
                        "1T2026": ll_curr * 0.5,
                        "2T2026": ll_curr * 0.5,
                    },
                    "receita_liquida": {
                        "1T2025": rec_prev * 0.5,
                        "2T2025": rec_prev * 0.5,
                        "1T2026": rec_prev * 0.5,
                        "2T2026": rec_prev * 0.5,
                    },
                },
            },
        }

    # -50M -> -100M = APROFUNDA_PREJUIZO (DETERIORANDO, variação negativa — jamais +100% 🟢!)
    p1 = valuation_calculator.calc_current_year_pulse(_mk_fin(-50_000_000.0, -100_000_000.0))
    assert p1["state"] == "APROFUNDA_PREJUIZO"
    assert p1["status"] == "DETERIORANDO"
    assert p1["lucro_ytd_yoy_pct"] < 0
    assert p1["period_label"] == "6M26"

    # -50M -> -20M = REDUZ_PREJUIZO (ATENCAO)
    p2 = valuation_calculator.calc_current_year_pulse(_mk_fin(-50_000_000.0, -20_000_000.0))
    assert p2["state"] == "REDUZ_PREJUIZO"
    assert p2["status"] == "ATENCAO"
    assert p2["lucro_ytd_yoy_pct"] > 0

    # -50M -> +80M = TURNAROUND (FORTE, variação positiva — jamais -260% 🔴!)
    p3 = valuation_calculator.calc_current_year_pulse(_mk_fin(-50_000_000.0, 80_000_000.0))
    assert p3["state"] == "TURNAROUND"
    assert p3["status"] == "FORTE"
    assert p3["lucro_ytd_yoy_pct"] > 0

    # +80M -> -15M = VIRA_PREJUIZO (DETERIORANDO)
    p4 = valuation_calculator.calc_current_year_pulse(_mk_fin(80_000_000.0, -15_000_000.0))
    assert p4["state"] == "VIRA_PREJUIZO"
    assert p4["status"] == "DETERIORANDO"
    assert p4["lucro_ytd_yoy_pct"] < 0

    # 0.0 -> +10M = sem ZeroDivisionError (TURNAROUND)
    p5 = valuation_calculator.calc_current_year_pulse(_mk_fin(0.0, 10_000_000.0, rec_prev=200_000_000.0))
    assert p5["state"] == "TURNAROUND"
    assert p5["status"] == "FORTE"


# ---------------------------------------------------------------------------
# 3. Alinhamento de trimestres civis p/ safras agrícolas fora do ano-calendário (SMTO3)
# ---------------------------------------------------------------------------

def test_off_calendar_agro_quarters_aligned_by_civil_quarter():
    q_2026 = financials_fetcher._normalize_calendar_quarter_label(datetime(2026, 6, 30))
    q_2025 = financials_fetcher._normalize_calendar_quarter_label("2025-06-30")
    assert q_2026 == "2T2026"
    assert q_2025 == "2T2025"

    smto_fin = {
        "dre": {},
        "balanco": {"patrimonio_liquido": {"2025": 6_000_000_000.0}},
        "trimestral": {
            "quarters": ["2T2026", "2T2025", "1T2025"],
            "dre": {
                "lucro_liquido": {
                    "2T2026": 240_000_000.0,
                    "2T2025": 200_000_000.0,
                    "1T2025": 150_000_000.0,  # 1T2025 não entra pois 1T2026 não está na amostra
                },
                "receita_liquida": {
                    "2T2026": 1_800_000_000.0,
                    "2T2025": 1_650_000_000.0,
                    "1T2025": 1_400_000_000.0,
                },
            },
        },
    }
    pulse = valuation_calculator.calc_current_year_pulse(smto_fin, archetype="CICLICAS_COMMODITIES")
    assert pulse["period_label"] == "2T26"
    assert pulse["status"] == "FORTE"
    assert pulse["lucro_ytd_yoy_pct"] == 20.0


# ---------------------------------------------------------------------------
# 4. Gates combinados do BRank respeitam piso 0.72 e isentam bancos de FCO contábil
# ---------------------------------------------------------------------------

def test_brank_combined_gates_respect_floor_072():
    # Ativo industrial com base = 100.0, OE < 0, FCF < 0 e DETERIORANDO -> piso 0.72 (72.0, jamais 57.8)
    ind_base = {
        "archetype":               "COMPOUNDERS_GERAL",
        "weighted_score":          100.0,
        "buffett_moat_score":      10.0,
        "piotroski_score":         9.0,
        "dy_real":                 12.0,
        "fcf_lucro_ratio":         1.5,
        "payout":                  60.0,
        "owner_earnings_positivo": True,
        "current_year_status":     "FORTE",
    }
    assert decision_service._calc_unified_rank(ind_base) == 100.0

    ind_stressed = dict(
        ind_base,
        fcf_lucro_ratio=-0.40,
        owner_earnings_positivo=False,
        current_year_status="DETERIORANDO",
    )
    # Com fcf_r < 0, fcf_n vira 0 (base = 0.90), e penalty trava em 0.72 -> 0.90 * 0.72 * 100 = 64.8 (vs 0.90 * 0.614 = 55.3)
    assert decision_service._calc_unified_rank(ind_stressed) == round(0.90 * 0.72 * 100.0, 1)

    # Banco (ex.: BPAC11) com FCO contábil negativo por expansão de crédito e FORTE no ano -> penalty == 1.00
    bank_entry = {
        "archetype":               "FIN_BANCOS_SEG",
        "weighted_score":          100.0,
        "buffett_moat_score":      10.0,
        "piotroski_score":         9.0,
        "dy_real":                 12.0,
        "roe":                     25.0,
        "fcf_lucro_ratio":         -0.80,
        "payout":                  60.0,
        "owner_earnings_positivo": False,
        "current_year_status":     "FORTE",
    }
    assert decision_service._calc_unified_rank(bank_entry) == 100.0


# ---------------------------------------------------------------------------
# 5. Endpoint GET /api/financials/<ticker> e trava COMPRA_FORTE -> MONITORAR
# ---------------------------------------------------------------------------

def test_financials_endpoint_and_deteriorating_zone_downgrade():
    client = api_server.app.test_client()
    resp = client.get("/api/financials/BBAS3")
    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload["ticker"] == "BBAS3"
    assert "dre" in payload and "current_year" in payload

    # Ativo barato pelo Bazin (preço <= target 8%), mas DETERIORANDO no ano -> rebaixa p/ MONITORAR
    deteriorating_snap = {
        "price_target_8pct": 20.0,
        "price_target_6pct": 25.0,
        "price_target_5pct": 30.0,
        "dividend_sustainable": 1.60,
        "current_year": {"status": "DETERIORANDO"},
    }
    refreshed = valuation_calculator.refresh_live_valuation_metrics(deteriorating_snap, 15.0)
    assert refreshed["zone"] == "MONITORAR"
    assert refreshed["veto_ano_corrente"] is True
