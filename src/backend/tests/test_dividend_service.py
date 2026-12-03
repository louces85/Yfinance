"""
Testes do dividend_service — proventos por ação com data ex no ano corrente
(YTD), com cache em memória. O yfinance é simulado: nenhum teste vai à rede.

Cobertura:
  1. ytd_paid      — soma só o ano corrente; ano sem provento → 0.0;
                     série vazia ou erro → None (fora do cache)
  2. cache         — dentro da validade não consulta; vencido ou ano novo consulta
  3. ytd_paid_many — um valor por ticker, None para a falha
"""

from types import SimpleNamespace

import pandas as pd
import pytest

from config import rules
from services import dividend_service as svc

ROMI3 = {"2025-03-10": 0.30, "2025-11-20": 0.24, "2026-03-12": 0.30, "2026-08-14": 0.22}


def _series(events):
    """Série no formato do yfinance: datas ex (tz São Paulo) → valor por ação."""
    idx = pd.DatetimeIndex(pd.to_datetime(list(events.keys()))).tz_localize("America/Sao_Paulo")
    return pd.Series(list(events.values()), index=idx, dtype=float, name="Dividends")


class _FakeTicker:
    def __init__(self, divs):
        self._divs = divs

    @property
    def dividends(self):
        if isinstance(self._divs, Exception):
            raise self._divs
        return self._divs


@pytest.fixture
def fake_yf(monkeypatch):
    """yf.Ticker simulado: state["data"][ticker] = série ou exceção;
    state["calls"] registra as consultas; relógio e ano controlados pelo teste."""
    state = {"data": {}, "calls": [], "now": 1000000.0, "year": 2026}

    def ticker(symbol):
        t = symbol[:-3] if symbol.endswith(".SA") else symbol
        state["calls"].append(t)
        return _FakeTicker(state["data"][t])

    monkeypatch.setattr(svc, "yf", SimpleNamespace(Ticker=ticker))
    monkeypatch.setattr(svc, "_cache", {})
    monkeypatch.setattr(svc, "_now", lambda: state["now"])
    monkeypatch.setattr(svc, "_current_year", lambda: state["year"])
    return state


def test_soma_so_os_proventos_do_ano_corrente(fake_yf):
    fake_yf["data"]["ROMI3"] = _series(ROMI3)
    assert svc.ytd_paid("ROMI3") == pytest.approx(0.52)


def test_ano_sem_provento_ainda_da_zero(fake_yf):
    fake_yf["data"]["ROMI3"] = _series({"2025-03-10": 0.30})
    assert svc.ytd_paid("ROMI3") == 0.0


def test_serie_vazia_e_falha_e_nao_entra_no_cache(fake_yf):
    # o yfinance devolve série vazia, sem exceção, quando a consulta falha em silêncio
    fake_yf["data"]["ROMI3"] = _series({})
    assert svc.ytd_paid("ROMI3") is None
    fake_yf["data"]["ROMI3"] = _series(ROMI3)
    assert svc.ytd_paid("ROMI3") == pytest.approx(0.52)
    assert fake_yf["calls"] == ["ROMI3", "ROMI3"]


def test_erro_do_yfinance_devolve_none_e_nao_entra_no_cache(fake_yf):
    fake_yf["data"]["ROMI3"] = RuntimeError("rede caiu")
    assert svc.ytd_paid("ROMI3") is None
    fake_yf["data"]["ROMI3"] = _series(ROMI3)
    assert svc.ytd_paid("ROMI3") == pytest.approx(0.52)
    assert fake_yf["calls"] == ["ROMI3", "ROMI3"]


def test_dentro_da_validade_nao_consulta_de_novo(fake_yf):
    fake_yf["data"]["ROMI3"] = _series(ROMI3)
    svc.ytd_paid("ROMI3")
    fake_yf["now"] += rules.DIV_YTD_CACHE_HOURS * 3600 - 1
    assert svc.ytd_paid("ROMI3") == pytest.approx(0.52)
    assert fake_yf["calls"] == ["ROMI3"]


def test_validade_vencida_consulta_de_novo(fake_yf):
    fake_yf["data"]["ROMI3"] = _series(ROMI3)
    svc.ytd_paid("ROMI3")
    fake_yf["data"]["ROMI3"] = _series({**ROMI3, "2026-11-25": 0.10})
    fake_yf["now"] += rules.DIV_YTD_CACHE_HOURS * 3600
    assert svc.ytd_paid("ROMI3") == pytest.approx(0.62)
    assert fake_yf["calls"] == ["ROMI3", "ROMI3"]


def test_virada_de_ano_descarta_o_valor_guardado(fake_yf):
    fake_yf["data"]["ROMI3"] = _series({**ROMI3, "2027-01-05": 0.05})
    assert svc.ytd_paid("ROMI3") == pytest.approx(0.52)
    fake_yf["year"] = 2027
    fake_yf["now"] += 60                      # 1 minuto depois: ainda dentro da validade
    assert svc.ytd_paid("ROMI3") == pytest.approx(0.05)
    assert fake_yf["calls"] == ["ROMI3", "ROMI3"]


def test_ytd_paid_many_devolve_um_valor_por_ticker(fake_yf):
    fake_yf["data"]["ROMI3"] = _series(ROMI3)
    fake_yf["data"]["BBAS3"] = _series({"2026-06-02": 0.41})
    fake_yf["data"]["XXXX3"] = RuntimeError("falhou")
    got = svc.ytd_paid_many(["ROMI3", "BBAS3", "XXXX3"])
    assert set(got) == {"ROMI3", "BBAS3", "XXXX3"}
    assert got["ROMI3"] == pytest.approx(0.52)
    assert got["BBAS3"] == pytest.approx(0.41)
    assert got["XXXX3"] is None


def test_ytd_paid_many_lista_vazia_nao_consulta(fake_yf):
    assert svc.ytd_paid_many([]) == {}
    assert fake_yf["calls"] == []
