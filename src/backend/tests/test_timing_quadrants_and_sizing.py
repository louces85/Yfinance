"""
Suíte dedicada à Etapa 5:
  1. `_split_closed_bars`: descarta candle intraday incompleto antes das `18:15 BRT` e inclui após `18:20 BRT`
  2. `calc_ias`: proteção contra `ZeroDivisionError` em candle sem amplitude (`High == Low`) e winsorização de leilão `15x` volume
  3. `classify_entry_quadrant`: partição exaustiva 100% determinística e bloqueio estrito de facas caindo (`Q1_FACA_CAINDO`)
  4. `select_canonical_class`: regra Barsi (`SAPR4` vs `SAPR11`, `ITUB4` vs `ITUB3`), regra de liquidez em amplitude e proteção `Carteira/Favoritos/Radar`
  5. `build_position_plan`: escada de 3 tranches (`30% / 40% / 30%`), separação lote padrão (`BBAS3`) + fracionário (`BBAS3F`) e guarda fiscal DARF `R$ 20.000`
"""

from datetime import datetime, timedelta, timezone

import pandas as pd

from services import decision_service
from services import position_sizing_service
from services import swing_service

_BRT = timezone(timedelta(hours=-3))


# ---------------------------------------------------------------------------
# 1. Separação EOD vs Intraday (`_split_closed_bars`)
# ---------------------------------------------------------------------------

def test_split_closed_bars_drops_incomplete_intraday_session_before_1815_brt():
    dates = pd.to_datetime(["2026-12-18", "2026-12-21", "2026-12-22"])
    df = pd.DataFrame(
        {
            "Close":  [20.0, 20.5, 20.2],
            "High":   [20.4, 20.8, 20.3],
            "Low":    [19.8, 20.1, 20.0],
            "Volume": [1_000_000, 1_100_000, 140_000],  # pregão parcial das 14:00
        },
        index=dates,
    )

    # Às 14:00 BRT de 2026-12-22 -> candle de hoje está aberto, deve ser separado!
    now_14h = datetime(2026, 12, 22, 14, 0, tzinfo=_BRT)
    closed_14h, intra_14h = swing_service._split_closed_bars(df, now_brt=now_14h)
    assert len(closed_14h) == 2
    assert str(closed_14h.index[-1].date()) == "2026-12-21"
    assert intra_14h is not None

    # Às 18:20 BRT de 2026-12-22 -> pregão encerrado, todos os 3 candles são fechados!
    now_1820 = datetime(2026, 12, 22, 18, 20, tzinfo=_BRT)
    closed_1820, intra_1820 = swing_service._split_closed_bars(df, now_brt=now_1820)
    assert len(closed_1820) == 3
    assert intra_1820 is None


# ---------------------------------------------------------------------------
# 2. IAS (0–100): High == Low sem ZeroDivisionError e winsorização de leilão 15x
# ---------------------------------------------------------------------------

def test_ias_zero_range_candle_and_volume_outlier_winsorization():
    # 70 pregões sem amplitude (High == Low == Close): jamais pode disparar ZeroDivisionError
    n = 70
    flat_c = [15.0] * n
    res_flat = swing_service.calc_ias(flat_c, list(flat_c), list(flat_c), [500_000.0] * n)
    assert 0.0 <= res_flat["ias_score"] <= 100.0

    # Simula acumulação institucional moderada + 1 dia de queda c/ leilão MSCI 15x o volume médio
    closes = [20.0 + (0.04 * (i % 5)) for i in range(n)]
    highs = [c + 0.25 for c in closes]
    lows = [c - 0.10 for c in closes]  # fechamentos perto da máxima (CMF positivo)
    vols = [1_000_000.0] * n

    # Último dia: leve queda com volume anômalo 15x (rebalanceamento de índice) vs 3x normal
    closes[-1] = closes[-2] - 0.15
    vols_15x = list(vols)
    vols_15x[-1] = 15_000_000.0
    vols_3x = list(vols)
    vols_3x[-1] = 3_000_000.0

    ias_15x = swing_service.calc_ias(closes, highs, lows, vols_15x)
    ias_3x = swing_service.calc_ias(closes, highs, lows, vols_3x)
    # Graças à winsorização em 3.0 * mediana(V_63d), o leilão 15x produz EXATAMENTE o mesmo IAS de 3x!
    assert ias_15x["ias_score"] == ias_3x["ias_score"]


# ---------------------------------------------------------------------------
# 3. Partição exaustiva dos Quadrantes e bloqueio de facas caindo
# ---------------------------------------------------------------------------

def test_quadrant_partition_is_exhaustive_and_blocks_falling_knives():
    valid_states = {
        "VETO_FUNDAMENTAL",
        "CARO",
        "Q1_FACA_CAINDO",
        "Q3_GATILHO_IDEAL",
        "Q2_ACUMULACAO",
        "Q4_TENDENCIA",
        "NEUTRO_AGUARDAR",
    }

    for zone in ("COMPRA_FORTE", "COMPRA", "MONITORAR", "CARO"):
        for mos in (None, -15.0, 8.0, 22.0):
            for trend in ("ALTA", "LATERAL", "BAIXA"):
                for ias in (25.0, 65.0):
                    for cy in ("FORTE", "ATENCAO", "DETERIORANDO"):
                        e = {
                            "zone": zone,
                            "margin_of_safety": mos,
                            "convergence_score": 2 if (mos and mos >= 20) else 0,
                            "price_now": 10.0,
                            "current_year_status": cy,
                        }
                        sw = {
                            "trend": trend,
                            "ma20": 11.0 if trend == "BAIXA" else 9.5,
                            "ma50": 9.0,
                            "ma20_rising": trend == "ALTA",
                            "macd_hist": 0.10 if trend == "ALTA" else -0.10,
                            "ias_score": ias,
                            "is_setup": False,
                            "grade": None,
                        }
                        q, prio = decision_service.classify_entry_quadrant(e, sw)
                        assert q in valid_states
                        assert 1 <= prio <= 6

                        # Invariante anti-faca-caindo: em BAIXA + Close < MA20 + IAS=25 sem setup (e fora de Veto/Caro),
                        # JAMAIS pode receber Q3_GATILHO_IDEAL ou Q2_ACUMULACAO!
                        if cy != "DETERIORANDO" and not (zone == "CARO" and (mos is None or mos < 5.0)):
                            if trend == "BAIXA" and ias < 55.0:
                                assert q == "Q1_FACA_CAINDO"


# ---------------------------------------------------------------------------
# 4. Deduplicação determinística ON / PN / UNT (regra Barsi vs regra liquidez)
# ---------------------------------------------------------------------------

def test_canonical_class_selection_barsi_rule_and_breadth_rule():
    sample = [
        # SAPR4 tem DY maior (+0.45 p.p.) que SAPR11 e liquidez >= R$ 1M/dia -> Barsi escolhe SAPR4 na UI,
        # enquanto market_breadth escolhe SAPR11 (maior liquidez absoluta)!
        {"ticker": "SAPR11", "dy_real": 6.10, "liquidez_diaria_milhoes": 45.0, "price_now": 26.0},
        {"ticker": "SAPR4",  "dy_real": 6.55, "liquidez_diaria_milhoes": 12.0, "price_now": 5.2},
        {"ticker": "SAPR3",  "dy_real": 6.80, "liquidez_diaria_milhoes": 0.3,  "price_now": 4.9},  # ilíquida < 1M
        # ITUB4 vs ITUB3
        {"ticker": "ITUB4",  "dy_real": 6.40, "liquidez_diaria_milhoes": 950.0, "price_now": 34.0},
        {"ticker": "ITUB3",  "dy_real": 7.10, "liquidez_diaria_milhoes": 18.0,  "price_now": 29.5},
    ]

    breadth = decision_service.select_canonical_class(sample, context="market_breadth")
    breadth_tickers = {x["ticker"] for x in breadth}
    assert breadth_tickers == {"SAPR11", "ITUB4"}

    annotated = decision_service.select_canonical_class(
        sample,
        context="screening_ui",
        protected_tickers={"SAPR11"},
    )
    by_t = {x["ticker"]: x for x in annotated}
    assert by_t["SAPR4"]["is_canonical_class"] is True
    assert by_t["SAPR11"]["is_canonical_class"] is False
    assert by_t["SAPR11"]["is_protected_holding"] is True  # protegida pois está na Carteira/Favoritos!
    assert by_t["SAPR3"]["is_canonical_class"] is False    # descartada por liquidez < R$ 1M/dia
    assert len(by_t["SAPR4"]["sibling_classes"]) == 2


# ---------------------------------------------------------------------------
# 5. Calculadora de 3 Tranches (`30%/40%/30%`), Lote Padrão/Fracionário e Guarda DARF 20k
# ---------------------------------------------------------------------------

def test_position_plan_3_tranches_standard_fractional_lots_and_darf_20k_guard():
    val_bbas = {
        "archetype": "FIN_BANCOS_SEG",
        "is_best": True,
        "price_now": 15.00,
        "price_target_6pct": 18.00,
        "fair_value_band": {"base": 22.71},
        "dcf": {"intrinsic_value": 22.71, "margin_of_safety": 33.9},
        "buffett_moat": {"score": 7.5},
    }
    sw_bbas = {"atr_weekly": 0.80, "ma20": 15.10}
    darf_state = {"limit": 20_000.0, "total_sales": 17_500.0}

    # Carteira de R$ 100.000, meta 6% (R$ 6.000), custódia atual 133 ações = R$ 1.995 (~R$ 2.000)
    # Usamos 100 ações a R$ 20,00 ou 200 ações a R$ 10,00 p/ dar exatos R$ 2.000:
    val_exact = dict(val_bbas, price_now=10.00)
    plan = position_sizing_service.build_position_plan(
        ticker="BBAS3",
        val=val_exact,
        dec_entry={"quadrant": "Q2_ACUMULACAO", "unified_rank": 78.0, "is_best": True},
        swing_entry={"atr_weekly": 0.50, "ma20": 10.00},
        total_portfolio_brl=100_000.0,
        current_qty=200,               # R$ 2.000 em custódia atual
        current_avg_price=8.50,        # lucro latente positivo
        darf_summary=darf_state,       # R$ 17.500 já vendidos no mês
        target_weight_override=0.06,   # meta 6% = R$ 6.000 -> saldo R$ 4.000
        proposed_sell_brl=3_000.0,     # R$ 17.500 + R$ 3.000 = R$ 20.500 > R$ 20.000!
    )

    assert plan["target_value_brl"] == 6_000.0
    assert plan["current_value_brl"] == 2_000.0
    assert plan["remaining_allocation_brl"] == 4_000.0

    t1, t2, t3 = plan["tranches"]
    assert (t1["allocation_brl"], t2["allocation_brl"], t3["allocation_brl"]) == (1_200.0, 1_600.0, 1_200.0)

    # A R$ 10,00 na Tranche 1 (R$ 1.200 -> 120 ações): separa 100 em BBAS3 + 20 em BBAS3F!
    assert t1["total_shares"] == 120
    assert t1["standard_shares"] == 100
    assert t1["standard_ticker"] == "BBAS3"
    assert t1["fractional_shares"] == 20
    assert t1["fractional_ticker"] == "BBAS3F"

    # Guarda Fiscal DARF: R$ 17.500 vendidos + R$ 3.000 propostos > R$ 20.000 -> alerta ativo!
    dg = plan["darf_guard"]
    assert dg["exempt_remaining_brl"] == 2_500.0
    assert dg["would_exceed_limit"] is True
    assert dg["alert"] == "FRACIONAR_VENDA_PROX_MES"


def test_portfolio_positions_inherit_quadrant_and_ias_signals(monkeypatch):
    from types import SimpleNamespace
    from services import dividend_service, portfolio_service

    monkeypatch.setattr(portfolio_service, "PriceService", lambda: SimpleNamespace(needs_update=lambda t: False))
    monkeypatch.setattr(dividend_service, "ytd_paid_many", lambda tickers: {})
    monkeypatch.setattr(dividend_service, "rolling_12m_paid_many", lambda tickers: {})

    data = portfolio_service.load()
    positions = data.get("positions") or []
    if positions:
        for p in positions:
            assert "quadrant" in p
            assert "entry_priority" in p
            assert "ias_score" in p

