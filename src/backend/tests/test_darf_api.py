"""
Testes da rota GET /api/darf (api_server) — só o mapeamento HTTP; a soma das
vendas fica nos testes do darf_service. Importar o api_server não sobe o
scheduler (ele só roda em __main__).
"""

import pytest

import api_server
from services import darf_service


@pytest.fixture
def client():
    api_server.app.config["TESTING"] = True
    return api_server.app.test_client()


def test_devolve_o_resumo_do_servico(client, monkeypatch):
    monkeypatch.setattr(darf_service, "current_month",
                        lambda: {"month": "2026-10", "total_sales": 2515.84})
    r = client.get("/api/darf")
    assert r.status_code == 200
    assert r.get_json() == {"month": "2026-10", "total_sales": 2515.84}


def test_diario_ilegivel_vira_500(client, monkeypatch):
    def broken():
        raise ValueError("diário corrompido")

    monkeypatch.setattr(darf_service, "current_month", broken)
    r = client.get("/api/darf")
    assert r.status_code == 500
    assert "diário corrompido" in r.get_json()["error"]
