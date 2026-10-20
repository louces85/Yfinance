"""
Testes das rotas das operações ± (api_server) — só o mapeamento HTTP; a lógica
fica nos testes do serviço. Importar o api_server não sobe o scheduler (ele só
roda em __main__).

Cobertura:
  1. preview/apply devolvem o JSON do serviço (200)
  2. ValueError → 400, CustodyConflict → 409, CustodyWriteError → 500 com aviso
  3. undo devolve {undone}
  4. GET /api/portfolio inclui last_operation, e um diário ilegível vira None
"""

import pytest

import api_server
from repositories import custody_repository
from services import portfolio_operations_service as ops_svc


@pytest.fixture
def client():
    api_server.app.config["TESTING"] = True
    return api_server.app.test_client()


def test_preview_and_apply_return_service_json(client, monkeypatch):
    monkeypatch.setattr(ops_svc, "preview", lambda body: {"echo": body["ticker"]})
    monkeypatch.setattr(ops_svc, "apply", lambda body: {"applied": body["ticker"]})
    r = client.post("/api/portfolio/operations/preview", json={"ticker": "SHUL4"})
    assert r.status_code == 200 and r.get_json() == {"echo": "SHUL4"}
    r = client.post("/api/portfolio/operations", json={"ticker": "SHUL4"})
    assert r.status_code == 200 and r.get_json() == {"applied": "SHUL4"}


@pytest.mark.parametrize("exc,status", [
    (ValueError("Quantidade inválida."), 400),
    (custody_repository.CustodyConflict("A planilha está aberta no LibreOffice."), 409),
    (custody_repository.CustodyWriteError("conferência: o total da linha nova não confere"), 500),
])
def test_errors_are_mapped(client, monkeypatch, exc, status):
    def boom(body):
        raise exc

    monkeypatch.setattr(ops_svc, "apply", boom)
    r = client.post("/api/portfolio/operations", json={})
    assert r.status_code == status
    assert str(exc) in r.get_json()["error"]
    if status == 500:
        assert "a planilha não foi alterada" in r.get_json()["error"]


def test_undo_returns_undone_entry(client, monkeypatch):
    monkeypatch.setattr(ops_svc, "undo_last", lambda: {"id": "1-SHUL4"})
    r = client.post("/api/portfolio/operations/undo", json={})
    assert r.status_code == 200 and r.get_json() == {"undone": {"id": "1-SHUL4"}}


def test_portfolio_includes_last_operation(client, monkeypatch):
    monkeypatch.setattr(api_server.portfolio_service, "load", lambda: {"positions": []})
    monkeypatch.setattr(ops_svc, "last_operation", lambda: {"id": "1-SHUL4", "undoable": True})
    assert client.get("/api/portfolio").get_json()["last_operation"] == {"id": "1-SHUL4", "undoable": True}

    def broken():
        raise ValueError("diário corrompido")

    monkeypatch.setattr(ops_svc, "last_operation", broken)
    assert client.get("/api/portfolio").get_json()["last_operation"] is None
