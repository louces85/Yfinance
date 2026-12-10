"""
Testes do darf_service — vendas de ações do mês (botão ± da Carteira + diário
de swing) contra o limite de isenção de IR.

Cobertura:
  1. monthly_summary — soma das duas fontes, filtros (compra, swing aberto,
     outro mês, operação desfeita, FII), status nos limiares, lista de vendas
  2. current_month   — lê os dois diários e o stocks_list (repo monkeypatchado)
"""

from datetime import date

import pytest

from services import darf_service as svc

STOCKS = {"GOAU4", "BMEB4", "PETR4", "TAEE11"}


def is_stock(ticker):
    return ticker in STOCKS


def _sell(**kw):
    """Venda do botão ± (entrada de portfolio_operations.json)."""
    base = {"id": "1-GOAU4", "ticker": "GOAU4", "side": "sell", "qty": 200,
            "price": 11.83, "date": "2026-10-20", "broker": "Inter", "undone_at": None}
    base.update(kw)
    return base


def _closed(**kw):
    """Operação de swing fechada (entrada de swing_positions.json)."""
    base = {"id": "X1", "ticker": "BMEB4", "qty": 2.0,
            "entry_date": "2026-06-10", "entry_price": 77.29,
            "exit_date": "2026-10-09", "exit_price": 74.92, "status": "closed"}
    base.update(kw)
    return base


# ---------------------------------------------------------------------------
# 1. monthly_summary — regra da soma
# ---------------------------------------------------------------------------

class TestMonthlySummary:

    def test_soma_carteira_e_swing(self):
        # outubro/2026: GOAU4 200 × 11,83 (±) + BMEB4 2 × 74,92 (swing)
        d = svc.monthly_summary("2026-10", [_closed()], [_sell()], is_stock)
        assert d["month"] == "2026-10"
        assert d["total_sales"] == 2515.84
        assert d["by_source"] == {"carteira": 2366.0, "swing": 149.84}
        assert d["limit"] == 20000.0
        assert d["warn_threshold"] == 18000.0
        assert d["pct"] == 12.58
        assert d["status"] == "ok"

    def test_lista_as_vendas_em_ordem_de_data(self):
        d = svc.monthly_summary("2026-10", [_closed()], [_sell()], is_stock)
        assert d["sales"] == [
            {"source": "swing", "ticker": "BMEB4", "date": "2026-10-09",
             "qty": 2.0, "price": 74.92, "value": 149.84},
            {"source": "carteira", "ticker": "GOAU4", "date": "2026-10-20",
             "qty": 200, "price": 11.83, "value": 2366.0},
        ]

    def test_ignora_compra_e_operacao_desfeita(self):
        ops = [_sell(side="buy"), _sell(undone_at="2026-10-20T17:30:00")]
        d = svc.monthly_summary("2026-10", [], ops, is_stock)
        assert d["total_sales"] == 0.0
        assert d["sales"] == []

    def test_ignora_swing_aberto(self):
        aberta = _closed(status="open", exit_date=None, exit_price=None)
        d = svc.monthly_summary("2026-10", [aberta], [], is_stock)
        assert d["total_sales"] == 0.0

    def test_considera_so_o_mes_pedido(self):
        d = svc.monthly_summary(
            "2026-10",
            [_closed(exit_date="2026-09-30")],
            [_sell(date="2026-11-01"), _sell(qty=10, price=10.0, date="2026-10-01")],
            is_stock)
        assert d["total_sales"] == 100.0
        assert d["by_source"] == {"carteira": 100.0, "swing": 0.0}

    def test_ignora_fii_nas_duas_fontes(self):
        d = svc.monthly_summary(
            "2026-10",
            [_closed(ticker="MXRF11", qty=100.0, exit_price=10.0)],
            [_sell(ticker="HGLG11", qty=10, price=160.0),
             _sell(ticker="TAEE11", qty=10, price=40.0)],
            is_stock)
        assert d["total_sales"] == 400.0          # só a unit TAEE11 (ação) entra
        assert [s["ticker"] for s in d["sales"]] == ["TAEE11"]

    @pytest.mark.parametrize("price,status", [
        (17999.99, "ok"),
        (18000.0, "warn"),
        (19999.99, "warn"),
        (20000.0, "over"),
    ])
    def test_status_nos_limiares(self, price, status):
        d = svc.monthly_summary("2026-10", [], [_sell(qty=1, price=price)], is_stock)
        assert d["status"] == status

    def test_mes_sem_vendas(self):
        d = svc.monthly_summary("2026-10", [], [], is_stock)
        assert d["total_sales"] == 0.0
        assert d["by_source"] == {"carteira": 0.0, "swing": 0.0}
        assert d["pct"] == 0.0
        assert d["status"] == "ok"
        assert d["sales"] == []


# ---------------------------------------------------------------------------
# 2. current_month — orquestração (repositório monkeypatchado)
# ---------------------------------------------------------------------------

@pytest.fixture
def mem_repo(monkeypatch):
    """Diários e stocks_list em memória; hoje = 21/10/2026."""
    store = {"swing": [], "ops": [], "stocks": ["GOAU4", "BMEB4"]}
    monkeypatch.setattr(svc, "_today", lambda: date(2026, 10, 21))
    monkeypatch.setattr(svc.repo, "load_swing_positions", lambda: store["swing"])
    monkeypatch.setattr(svc.repo, "load_portfolio_operations", lambda: store["ops"])
    monkeypatch.setattr(svc.repo, "get_tickers_list", lambda: store["stocks"])
    return store


class TestCurrentMonth:

    def test_le_os_dois_diarios_no_mes_de_hoje(self, mem_repo):
        mem_repo["swing"] = [_closed()]
        mem_repo["ops"] = [_sell()]
        d = svc.current_month()
        assert d["month"] == "2026-10"
        assert d["total_sales"] == 2515.84

    def test_ticker_fora_do_stocks_list_nao_conta(self, mem_repo):
        mem_repo["ops"] = [_sell(ticker="MXRF11", qty=100, price=10.0)]
        assert svc.current_month()["total_sales"] == 0.0
