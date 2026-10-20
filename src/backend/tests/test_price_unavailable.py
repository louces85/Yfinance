"""
Testes do sinal "preço indisponível" (ticker provavelmente desabilitado na B3).

Quando Google Finance E yfinance falham, o ticker é marcado com
`fetch_failed: true` em stock_prices.json — o último preço válido é preservado.
Qualquer leitura bem-sucedida posterior limpa a marca.

Cobertura:
  1. repo.mark_prices_failed — marca entrada existente / cria entrada sem preço
  2. repo.save_price e save_prices_batch limpam a marca
  3. PriceService.update — marca só quando as duas fontes falham
"""

import json
from unittest.mock import MagicMock, patch

import pytest

from repositories import stock_repository as repo
from services.price_service import PriceService


@pytest.fixture
def paths(tmp_path, monkeypatch):
    patched = dict(repo.PATHS)
    patched["prices"] = str(tmp_path / "stock_prices.json")
    monkeypatch.setattr(repo, "PATHS", patched)
    return patched


# ---------------------------------------------------------------------------
# 1. Repositório
# ---------------------------------------------------------------------------

def test_mark_prices_failed_preserva_preco_existente(paths):
    repo.save_price("OIBR3", 0.42)
    last_updated = repo.get_all_prices()["OIBR3"]["last_updated"]

    repo.mark_prices_failed(["oibr3"])

    entry = repo.get_all_prices()["OIBR3"]
    assert entry["fetch_failed"] is True
    assert entry["fetch_failed_at"]
    assert entry["price_now"] == 0.42
    assert entry["last_updated"] == last_updated  # segue "stale" → nova tentativa
    assert repo.get_price("OIBR3") == 0.42


def test_mark_prices_failed_cria_entrada_sem_preco(paths):
    repo.mark_prices_failed(["XPTO3"])

    entry = repo.get_all_prices()["XPTO3"]
    assert entry["fetch_failed"] is True
    assert entry["price_now"] is None
    assert repo.get_price("XPTO3") is None


def test_mark_prices_failed_lista_vazia_nao_escreve(paths):
    repo.mark_prices_failed([])

    assert repo.get_all_prices() == {}


def test_save_price_limpa_marca(paths):
    repo.mark_prices_failed(["WEGE3"])

    repo.save_price("WEGE3", 42.5)

    assert "fetch_failed" not in repo.get_all_prices()["WEGE3"]


def test_save_prices_batch_limpa_marca(paths):
    repo.mark_prices_failed(["WEGE3", "OIBR3"])

    repo.save_prices_batch({"WEGE3": 42.5, "OIBR3": None})

    prices = repo.get_all_prices()
    assert "fetch_failed" not in prices["WEGE3"]
    assert prices["OIBR3"]["fetch_failed"] is True  # None não sobrescreve


# ---------------------------------------------------------------------------
# 2. PriceService.update
# ---------------------------------------------------------------------------

def _svc(google_price, yf_price):
    mock_repo = MagicMock()
    mock_repo.is_ticker_valid.return_value = True
    mock_repo.get_all_prices.return_value = {}
    mock_repo.get_price.return_value = None
    svc = PriceService(repository=mock_repo)
    svc.fetch_from_google = MagicMock(return_value=google_price)
    svc.fetch_from_yfinance = MagicMock(return_value=yf_price)
    return svc, mock_repo


def test_update_marca_quando_google_e_yfinance_falham():
    svc, mock_repo = _svc(None, None)

    assert svc.update("OIBR3") is None
    mock_repo.mark_prices_failed.assert_called_once_with(["OIBR3"])


def test_update_nao_marca_quando_google_ok():
    svc, mock_repo = _svc(10.0, None)

    assert svc.update("WEGE3") == 10.0
    mock_repo.mark_prices_failed.assert_not_called()


def test_update_nao_marca_quando_yfinance_ok():
    svc, mock_repo = _svc(None, 9.5)

    assert svc.update("WEGE3") == 9.5
    mock_repo.mark_prices_failed.assert_not_called()


def test_update_ticker_invalido_nao_marca():
    svc, mock_repo = _svc(None, None)
    mock_repo.is_ticker_valid.return_value = False

    assert svc.update("OSXB3") is None
    mock_repo.mark_prices_failed.assert_not_called()
