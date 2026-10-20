"""
Testes de portfolio_service.consolidate — fonte única do preço médio da custódia.

Cobertura:
  1. soma Qtd e Total por ticker; PM = Σ Total ÷ Σ Qtd (corretoras somadas)
  2. linha de venda (Qtd negativa, Total = −qtd × PM) reduz qtd e investido sem mudar o PM
  3. venda total → ticker some
  4. quantidade por corretora (só as com saldo > 0)
  5. linhas inválidas (sem ticker, qtd 0/ilegível, total ilegível) são ignoradas
  6. Retorno ilegível conta como 0
  7. load_tickers/load_avg_prices respeitam as vendas da planilha
"""

from services import portfolio_service
from services.portfolio_service import consolidate


def _row(ticker, qty, total, broker="Inter", retorno=0.0):
    return {"row": 0, "date": None, "broker": broker, "ticker": ticker, "qty": qty,
            "price": None, "total": total, "retorno": retorno, "sale_price": None}


def test_sums_rows_and_brokers_into_weighted_pm():
    out = consolidate([
        _row("SHUL4", 1597, 7809.33),
        _row("SHUL4", 90, 470.70, broker="Banco BTG"),
        _row("SHUL4", 100, 491.00),
        _row("BRAP4", 606, 10841.34),
    ])
    assert out["SHUL4"]["qtd"] == 1787
    assert abs(out["SHUL4"]["total_inv"] - 8771.03) < 1e-9
    assert abs(out["SHUL4"]["preco_medio"] - 8771.03 / 1787) < 1e-12
    assert out["SHUL4"]["brokers"] == {"Inter": 1697, "Banco BTG": 90}
    assert round(out["BRAP4"]["preco_medio"], 2) == 17.89


def test_sale_row_reduces_qty_and_total_but_keeps_pm():
    pm = 1000.0 / 300
    out = consolidate([_row("POMO4", 300, 1000.0), _row("POMO4", -100, -100 * pm)])
    assert out["POMO4"]["qtd"] == 200
    assert abs(out["POMO4"]["preco_medio"] - pm) < 1e-12


def test_full_sale_removes_ticker():
    out = consolidate([
        _row("TASA4", 600, 3948.0), _row("TASA4", -600, -3948.0), _row("CMIG4", 10, 100.0),
    ])
    assert list(out) == ["CMIG4"]


def test_brokers_keep_only_positive_balances():
    out = consolidate([
        _row("SHUL4", 100, 500.0),
        _row("SHUL4", 90, 470.7, broker="Banco BTG"),
        _row("SHUL4", -90, -90 * (970.7 / 190), broker="Banco BTG"),
    ])
    assert out["SHUL4"]["brokers"] == {"Inter": 100}


def test_ignores_invalid_rows():
    out = consolidate([
        _row("", 10, 50.0),          # sem ticker
        _row("UNIP6", 0, 0.0),       # qtd zero
        _row("VALE3", None, 70.0),   # qtd ilegível
        _row("LREN3", 30, None),     # total ilegível
        _row("ITSA4", 10, 100.0),
    ])
    assert list(out) == ["ITSA4"]


def test_unreadable_retorno_counts_as_zero():
    out = consolidate([_row("ITSA4", 10, 100.0, retorno=None), _row("ITSA4", 5, 50.0, retorno=2.5)])
    assert out["ITSA4"]["retorno"] == 2.5


def test_readers_respect_sales(monkeypatch):
    pm = 1000.0 / 300
    rows = [
        _row("POMO4", 300, 1000.0), _row("POMO4", -100, -100 * pm),   # venda parcial
        _row("TASA4", 600, 3948.0), _row("TASA4", -600, -3948.0),     # venda total
    ]
    monkeypatch.setattr(portfolio_service.custody_repository, "find_file", lambda: "/fake/custodia.xls")
    monkeypatch.setattr(portfolio_service.custody_repository, "read_rows", lambda path=None: rows)
    assert portfolio_service.load_tickers() == ["POMO4"]
    assert portfolio_service.load_avg_prices() == {"POMO4": 3.33}
