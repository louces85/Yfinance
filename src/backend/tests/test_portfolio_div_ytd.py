"""
Testes do campo div_ytd (proventos por ação com data ex no ano) em
portfolio_service.load(): presente nas ações — qualificada e FORA_CRITERIOS —
e ausente nos FIIs. Custódia, valuations, preços, FIIs e dividend_service são
simulados: o teste não lê a planilha nem vai à rede.
"""

from types import SimpleNamespace

import pandas as pd
import pytest

from services import dividend_service
from services import portfolio_service as ps

# ROMI3: qualificada (está no valuations); RECV3: FORA_CRITERIOS (só no
# stocks_list); MXRF11: FII (fora dos dois)
ROWS = [
    {"ticker": "ROMI3",  "qty": 323, "total": 3230.0, "retorno": 0.0, "broker": "Inter"},
    {"ticker": "RECV3",  "qty": 255, "total": 3825.0, "retorno": 0.0, "broker": "Inter"},
    {"ticker": "MXRF11", "qty": 100, "total": 1000.0, "retorno": 0.0, "broker": "Inter"},
]

VAL_ROMI3 = {"avg_dividends_5y": 0.7104, "price_target_6pct": 11.84,
             "price_target_8pct": 8.88, "price_min_6m": 5.8, "rank": 10, "rank_max": 21}


@pytest.fixture
def pedidos(monkeypatch):
    """load() com tudo simulado; devolve os tickers pedidos ao dividend_service."""
    asked = []

    def ytd_paid_many(tickers):
        asked.extend(tickers)
        return {"ROMI3": 0.52, "RECV3": None}

    monkeypatch.setattr(ps.custody_repository, "find_file", lambda: "/fake/custodia.xls")
    monkeypatch.setattr(ps.custody_repository, "read_rows", lambda path=None: ROWS)
    monkeypatch.setattr(ps.repo, "get_tickers_list", lambda: ["ROMI3", "RECV3"])
    monkeypatch.setattr(ps.repo, "get_all_valuations", lambda: {"ROMI3": dict(VAL_ROMI3)})
    monkeypatch.setattr(ps.repo, "get_all_prices", lambda: {
        "ROMI3": {"price_now": 5.78}, "RECV3": {"price_now": 13.5}, "MXRF11": {"price_now": 9.6}})
    monkeypatch.setattr(ps, "PriceService", lambda: SimpleNamespace(needs_update=lambda t: False))
    monkeypatch.setattr(ps.valuation_calculator, "calculate",
                        lambda ticker, force=False: {"avg_dividends_5y": 1.2, "price_target_6pct": 20.0})
    monkeypatch.setattr(ps, "yf", SimpleNamespace(
        Ticker=lambda symbol: SimpleNamespace(dividends=pd.Series(dtype=float))))
    monkeypatch.setattr(dividend_service, "ytd_paid_many", ytd_paid_many)
    return asked


def test_div_ytd_nas_acoes_qualificada_e_fora_criterios(pedidos):
    pos = {p["ticker"]: p for p in ps.load()["positions"]}
    assert pos["ROMI3"]["div_ytd"] == 0.52
    assert pos["RECV3"]["recommendation"] == "FORA_CRITERIOS"
    assert pos["RECV3"]["div_ytd"] is None          # yfinance falhou para o ticker


def test_fiis_nao_recebem_div_ytd_nem_sao_consultados(pedidos):
    data = ps.load()
    assert [f["ticker"] for f in data["fiis"]] == ["MXRF11"]
    assert "div_ytd" not in data["fiis"][0]
    assert sorted(pedidos) == ["RECV3", "ROMI3"]
