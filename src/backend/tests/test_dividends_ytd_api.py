"""
Testes da rota GET /api/dividends_ytd/<ticker> (api_server) — só o mapeamento
HTTP; a soma e o cache ficam nos testes do dividend_service. Importar o
api_server não sobe o scheduler (ele só roda em __main__).
"""

from datetime import datetime

import pytest

import api_server
from services import dividend_service


@pytest.fixture
def client():
    api_server.app.config["TESTING"] = True
    return api_server.app.test_client()


@pytest.fixture(autouse=True)
def sem_yfinance_direto(monkeypatch):
    """A rota não pode consultar o yfinance direto: tudo passa pelo dividend_service."""
    def proibido(*args, **kwargs):
        raise AssertionError("a rota consultou o yfinance direto")

    monkeypatch.setattr(api_server.yfinance, "Ticker", proibido)


def test_devolve_o_valor_do_servico(client, monkeypatch):
    pedidos = []

    def ytd_paid(ticker):
        pedidos.append(ticker)
        return 0.52

    monkeypatch.setattr(dividend_service, "ytd_paid", ytd_paid)
    r = client.get("/api/dividends_ytd/romi3")
    assert r.status_code == 200
    assert r.get_json() == {"year": datetime.now().year, "paid": 0.52}
    assert pedidos == ["ROMI3"]


def test_falha_do_servico_vira_zero_como_antes(client, monkeypatch):
    monkeypatch.setattr(dividend_service, "ytd_paid", lambda ticker: None)
    r = client.get("/api/dividends_ytd/ROMI3")
    assert r.status_code == 200
    assert r.get_json()["paid"] == 0.0
