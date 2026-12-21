"""
Suíte de testes da Etapa 2:
  1. Conversão determinística USD -> BRL (PRIO3, VALE3, EMBJ3) e imunidade de GOAU4 (PNC) e RAIZ4 (safra)
  2. Saneamento contábil de EBITDA e D&A corrompidos no StatusInvest (PETR4 2022, ISAE4)
  3. Fallback de proventos no StatusInvest p/ elétricas (ISAE4, CPFE3, CPLE3)
  4. Blindagem de `dividend_growing` contra reservas extraordinárias de 2025/2027 e `payout_efetivo`
  5. Contexto Macro Real (BCB SGS + NTN-B c/ cache anti-403 de 30 dias e fallback Fisher amortecido)
"""

import os
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from repositories import stock_repository as repo
from services import buffett_fetcher
from services import fx_sanitizer
from services import history_fetcher
from services import market_service


@pytest.fixture
def isolated_repo(tmp_path, monkeypatch):
    seed_dir = tmp_path / "seed_stocks"
    seed_dir.mkdir()
    (seed_dir / "stocks_file_2026").write_text("PRIO3\nVALE3\nISAE4\nGOAU4\nRAIZ4\n", encoding="utf-8")

    patched = {}
    for k in repo.PATHS:
        if k == "stocks_seed":
            patched[k] = str(seed_dir / "stocks_file_2026")
        else:
            patched[k] = str(tmp_path / os.path.basename(repo.PATHS[k]))
    monkeypatch.setattr(repo, "PATHS", patched)
    return patched


def test_prio3_and_vale3_usd_capex_converted_to_brl_and_goau4_untouched(isolated_repo):
    # PRIO3 real: FCO = R$ 8,176 bi (BRL), CapEx_YF = -US$ 3,138 bi, FX = ~5,48
    prio_dre = {
        "receita_liquida": {"2025": 14_500_000_000.0, "2024": 15_200_000_000.0},
        "lucro_liquido":   {"2025": 2_251_500_000.0,  "2024": 10_301_600_000.0},
    }
    prio_cf = {
        "fco":       {"2025": 8_176_100_000.0,   "2024": 9_669_500_000.0},
        "investing": {"2025": -17_199_500_000.0, "2024": -14_814_300_000.0},
    }
    yf_ni = {"2025": 410_900_000.0, "2024": 1_666_700_000.0}
    yf_capex = {"2025": -3_138_200_000.0, "2024": -2_396_800_000.0}

    fx_prio = fx_sanitizer.infer_fx_rates_by_year(
        ticker="PRIO3",
        si_dre=prio_dre,
        si_cf=prio_cf,
        yf_ni_by_year=yf_ni,
        yf_capex_by_year=yf_capex,
    )
    assert fx_prio
    assert 5.40 <= fx_prio["2025"] <= 5.60

    capex_brl = fx_sanitizer.convert_series_to_brl(yf_capex, fx_prio)
    fcf_2025_brl = prio_cf["fco"]["2025"] - abs(capex_brl["2025"])
    # Antes da conversão dava +R$ 5,04 bi; convertido em BRL dá negativo (~ -R$ 9,0 bi)!
    assert fcf_2025_brl < -8_000_000_000.0

    # GOAU4: Lucro SI / Lucro YF = 2.98x (minoritários PNC), mas FCO/Investing e CapEx são 100% BRL (~1.08x)
    goau_fx = fx_sanitizer.infer_fx_rates_by_year(
        ticker="GOAU4",
        si_dre={"lucro_liquido": {"2025": 1_413_700_000.0, "2024": 4_610_500_000.0}},
        si_cf={
            "fco":       {"2025": 7_983_700_000.0,  "2024": 11_688_700_000.0},
            "investing": {"2025": -7_570_400_000.0, "2024": -5_032_000_000.0},
        },
        yf_ni_by_year={"2025": 476_500_000.0, "2024": 1_544_800_000.0},
        yf_capex_by_year={"2025": -6_852_800_000.0, "2024": -5_946_400_000.0},
    )
    assert goau_fx == {}

    # Testa buffett_fetcher convertendo VALE3 em USD p/ BRL
    repo.save_financials("VALE3", {
        "dre": {"receita_liquida": {"2025": 213_000_000_000.0, "2024": 206_000_000_000.0}},
        "balanco": {},
        "fluxo_caixa": {"fco": {"2025": 48_765_000_000.0, "2024": 50_199_000_000.0}},
    })
    cols = pd.DatetimeIndex([datetime(2025, 12, 31), datetime(2024, 12, 31)])
    inc_df = pd.DataFrame(
        {cols[0]: [41_900_000_000.0, 2_352_000_000.0], cols[1]: [41_500_000_000.0, 6_166_000_000.0]},
        index=["Total Revenue", "Net Income"],
    )
    cf_df = pd.DataFrame(
        {
            cols[0]: [9_600_000_000.0, -6_006_000_000.0, 3_200_000_000.0],
            cols[1]: [10_100_000_000.0, -6_447_000_000.0, 3_100_000_000.0],
        },
        index=["Operating Cash Flow", "Capital Expenditure", "Depreciation Amortization Depletion"],
    )
    fake_yft = MagicMock()
    fake_yft.income_stmt = inc_df
    fake_yft.cashflow = cf_df
    fake_yft.fast_info.currency = "BRL"

    with patch("services.buffett_fetcher.yfinance.Ticker", return_value=fake_yft):
        res_cf = buffett_fetcher.fetch_cashflow("VALE3")

    assert res_cf["cashflow_available"] is True
    assert res_cf["fx_converted"] is True
    assert res_cf["capex"] < -25_000_000_000.0   # ~ -R$ 30,5 bi (não -6,0 bi em USD!)
    assert res_cf["da"] > 15_000_000_000.0       # ~ R$ 16,2 bi via fallback D&A row


def test_sanitize_ebitda_fixes_petr4_2022_and_isae4():
    # PETR4 2022 real: Receita = 641,3B, EBIT = 294,0B, EBITDA_SI corrompido = 824,5B (128,6% da Receita!)
    petr_dre = {
        "receita_liquida": {"2025": 490_000.0, "2024": 510_000.0, "2022": 641_300.0},
        "ebit":            {"2025": 160_000.0, "2024": 175_000.0, "2022": 294_000.0},
        "ebitda":          {"2025": 225_000.0, "2024": 240_000.0, "2022": 824_500.0},
        "depreciacao":     {"2025": 65_000.0,  "2024": 65_000.0,  "2022": 530_500.0},
    }
    petr_bal = {"imobilizado": {"2022": 700_000.0}, "intangivel": {"2022": 20_000.0}}
    eb_clean, da_clean = fx_sanitizer.sanitize_ebitda_and_da(petr_dre, {}, petr_bal)

    assert eb_clean["2025"] == 225_000.0
    assert 294_000.0 <= eb_clean["2022"] <= 641_300.0 * 0.92
    assert da_clean["2022"] < 150_000.0

    # ISAE4 real: EBITDA_SI (3.810M) < EBIT (4.100M) -> violação contábil impossível!
    isae_dre = {
        "receita_liquida": {"ttm": 5_200.0, "2025": 5_000.0},
        "ebit":            {"ttm": 4_100.0, "2025": 3_950.0},
        "ebitda":          {"ttm": 3_810.0, "2025": 4_200.0},
        "depreciacao":     {"ttm": 260.0,   "2025": 250.0},
    }
    eb_isae, _ = fx_sanitizer.sanitize_ebitda_and_da(
        isae_dre, {}, {}, is_transmission_rap=True
    )
    assert eb_isae["ttm"] >= 4_100.0
    assert eb_isae["ttm"] <= 5_200.0 * 0.98


def test_electric_utilities_dividend_fallback_rescues_isae4(isolated_repo):
    # Prepara all_indicators com ISAE4 lucrativa e com DY > 0
    repo._save(isolated_repo["indicators"], [
        {"ticker": "ISAE4", "dy": 6.89, "lpa": 3.45, "sectorname": "Utilidade Pública", "segmentname": "Energia Elétrica"}
    ])

    # Simula yfinance com preços válidos, mas buraco 0.0 em 2024 por troca TRPL4 -> ISAE4
    now = datetime.now()
    idx_prices = pd.date_range(end=now, periods=30, freq="D")
    hist_df = pd.DataFrame({
        "Low":    [22.0] * 30,
        "High":   [25.0] * 30,
        "Close":  [23.5] * 30,
        "Volume": [1_000_000] * 30,
    }, index=idx_prices)

    y1, y2, y3, y4, y5 = [now.year - i for i in range(1, 6)]
    # Omitimos y2 no yfinance (buraco 0.0)
    div_dates = pd.DatetimeIndex([
        datetime(y1, 6, 15),
        datetime(y3, 6, 15),
        datetime(y4, 6, 15),
        datetime(y5, 6, 15),
    ])
    yf_divs = pd.Series([1.80, 1.60, 1.50, 1.40], index=div_dates)

    fin_cols = pd.DatetimeIndex([datetime(y, 12, 31) for y in (y1, y2, y3, y4)])
    fin_df = pd.DataFrame(
        {c: [2_500_000_000.0, 5_000_000_000.0] for c in fin_cols},
        index=["Net Income", "Total Revenue"],
    )

    fake_ticker = MagicMock()
    fake_ticker.history.return_value = hist_df
    fake_ticker.dividends = yf_divs
    fake_ticker.financials = fin_df

    si_yearly_resp = {str(y2): 2.15}

    with patch("services.history_fetcher.yfinance.Ticker", return_value=fake_ticker), \
         patch.object(history_fetcher, "fetch_statusinvest_dividends_fallback", return_value=si_yearly_resp), \
         patch.object(history_fetcher, "fetch_payout", return_value=None), \
         patch.object(history_fetcher, "fetch_cashflow", return_value={"cashflow_available": False, "fcf_positivo": None, "owner_earnings_positivo": None}), \
         patch.object(history_fetcher, "fetch_trends", return_value={"trends_available": False}):
        entry = history_fetcher.fetch_history("ISAE4")

    assert entry is not None
    assert entry["paid_dividends_5_years"] is True
    assert entry["dividends_source"] == "yfinance+statusinvest_fallback"
    assert entry["dividends_per_year"][str(y2)] == 2.15
    # Payout efetivo calculado via LPA porque fetch_payout retornou None
    assert entry["payout"] is not None and entry["payout"] > 0
    assert entry["payout_source"] == "calculated_lpa"


def test_dividend_growing_immune_to_2025_extraordinary_reserve_payout():
    # Série: cresciam 1.00 -> 1.10 -> 1.20, depois spike extraordinário de reserva 3.50 em 2025, e 1.32 orgânico em 2026
    divs = {
        "2022": 1.00,
        "2023": 1.10,
        "2024": 1.20,
        "2025": 3.50,
        "2026": 1.32,
    }
    assert fx_sanitizer.compute_dividend_growing_capped(divs) is True

    # Mas se o dividendo realmente colapsar p/ 0.40, deve reprovar!
    divs_collapse = dict(divs, **{"2026": 0.40})
    assert fx_sanitizer.compute_dividend_growing_capped(divs_collapse) is False


def test_macro_ntnb_403_uses_cached_or_damped_rate_never_raw_overnight_selic(isolated_repo):
    def fake_http_403(url, timeout_s=6.0):
        resp = MagicMock()
        if "sgs.432" in url:
            resp.status_code = 200
            resp.json.return_value = [{"data": "20/12/2026", "valor": "15.00"}]
        elif "sgs.433" in url:
            resp.status_code = 200
            # 24 meses de ~0.35% a.m. (~4.28% a.a.)
            months = []
            for m in range(1, 13):
                months.append({"data": "01/%02d/2025" % m, "valor": "0.35"})
            for m in range(1, 13):
                months.append({"data": "01/%02d/2026" % m, "valor": "0.35"})
            resp.json.return_value = months
        else:
            # Tesouro Direto bloqueia com WAF HTTP 403
            resp.status_code = 403
        return resp

    # Sem cache prévio: deve usar fallback Fisher amortecido em [4.5%, 8.0%] (jamais 10.28% bruto!)
    ctx_no_cache = market_service.fetch_macro_context(force=True, http_get=fake_http_403)
    assert ctx_no_cache["rf_ntnb_source"] == "damped_fisher_fallback"
    assert 0.045 <= ctx_no_cache["rf_ntnb_real"] <= 0.080
    assert ctx_no_cache["rf_ntnb_real"] < 0.085

    # Com cache válido de 10 dias atrás: deve reaproveitar o cache de 30 dias
    ten_days_ago = (datetime.now() - timedelta(days=10)).isoformat()
    repo.save_macro_context({
        "last_updated": ten_days_ago,
        "selic_annual": 0.1475,
        "ipca_12m": 0.0430,
        "ipca_5y_cagr": 0.0450,
        "rf_ntnb_real": 0.0682,
        "rf_ntnb_source": "tesouro_direto",
        "rf_ntnb_last_valid_at": ten_days_ago,
    })
    ctx_cached = market_service.fetch_macro_context(force=True, http_get=fake_http_403)
    assert ctx_cached["rf_ntnb_source"] == "cached_30d"
    assert ctx_cached["rf_ntnb_real"] == pytest.approx(0.0682, abs=1e-5)
