# Carteira: mini-coluna de proventos do ano ao lado do ticker — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Na Carteira → Ações, logo após o ticker, uma mini-coluna empilhada (igual à barra do ano corrente no gráfico *Dividendos por ano* do modal) mostrando quanto a ação já pagou de proventos no ano frente à média de 5 anos.

**Architecture:** `services/dividend_service.py` (novo) soma os proventos por ação com data ex no ano corrente (`yfinance .dividends`) e guarda em cache de memória por `DIV_YTD_CACHE_HOURS`. `portfolio_service.load()` grava o resultado em `div_ytd` em cada posição de ação; `GET /api/dividends_ytd/<ticker>` (modal) passa a ler o mesmo cache. O frontend desenha a mini-coluna com `ptDivYtdCol(p)` a partir de `div_ytd` e `avg_dividends_5y`. Spec: `docs/superpowers/specs/2026-12-03-carteira-proventos-ano-design.md`.

**Tech Stack:** Python 3.8 (Flask, yfinance 0.2.61, pandas 2.0.3), pytest, JS vanilla no `index.html`. Verificação: Node 20 (helper JS) e Playwright em Python (tela), numa instância de teste do app.

---

## Regras desta execução (ler antes de qualquer task)

1. **Python 3.8:** sem walrus (`:=`), sem f-strings com expressões complexas.
2. **Commits:** `git add` só dos arquivos listados na task. Nunca adicionar `src/backend/data/*.json`, `Custodia*.xls`, `portfolio_operations.json` (WIP do usuário / mudam sozinhos com o app rodando).
3. **Falhas ambientais conhecidas** (não são regressão): `tests/test_price_service.py` (4) e `tests/test_history_dashboard_service.py::TestArquivoReal` (3).
4. **Comandos de teste** rodam de `src/backend/` (lá estão `pytest.ini` e `tests/conftest.py`).
5. **Servidor do usuário:** `python3 api_server.py` roda no terminal dele (porta 5000, `debug=False`, sem auto-reload). **Não matar nem reiniciar.** A verificação de tela usa uma instância de teste na porta 5099 importando `api_server.app` sem o bloco `__main__` (sem schedulers). Ao final, avisar o usuário para reiniciar o servidor dele.
6. **`$SCRATCH`** = scratchpad da sessão, fora do repositório: `/tmp/claude-1000/s/887882905449/scratchpad`.

## File Map

| Arquivo | Ação | Responsabilidade |
|---|---|---|
| `src/backend/config/rules.py` | Modificar | `DIV_YTD_CACHE_HOURS = 6` |
| `src/backend/services/dividend_service.py` | Criar | `ytd_paid(ticker)`, `ytd_paid_many(tickers)`, cache em memória |
| `src/backend/tests/test_dividend_service.py` | Criar | 9 testes (soma do ano, série vazia/erro, cache, virada de ano, lote) |
| `src/backend/api_server.py` | Modificar | `GET /api/dividends_ytd/<ticker>` lê o `dividend_service` |
| `src/backend/tests/test_dividends_ytd_api.py` | Criar | 2 testes da rota |
| `src/backend/services/portfolio_service.py` | Modificar | `div_ytd` nas posições de ação em `load()` |
| `src/backend/tests/test_portfolio_div_ytd.py` | Criar | 2 testes de `load()` |
| `src/frontend/index.html` | Modificar | CSS `.pt-divcol`, helper `ptDivYtdCol(p)`, célula Ativo em `renderPortfolioTable()` |
| `src/brain/brain_frontend.md`, `src/brain/brain_architecture.md` | Modificar | Documentação |

---

### Task 0: Linha de base

- [ ] **Step 1: Rodar a suíte antes de mexer**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && pytest -q 2>&1 | tail -15`
Expected: só as 7 falhas ambientais da regra 3 (anotar o total de passed para comparar na Task 6).

- [ ] **Step 2: Conferir o worktree**

Run: `cd /home/fabiano/Documents/Yfinance && git status --short`
Expected: só arquivos de `src/backend/data/` (WIP do usuário). Nenhum dos arquivos do File Map aparece como modificado.

---

### Task 1: `dividend_service` com cache + `DIV_YTD_CACHE_HOURS`

**Files:**
- Create: `src/backend/services/dividend_service.py`
- Create: `src/backend/tests/test_dividend_service.py`
- Modify: `src/backend/config/rules.py` (logo após `HISTORY_UPDATE_INTERVAL_DAYS = 7`)

- [ ] **Step 1: Escrever os testes**

Criar `src/backend/tests/test_dividend_service.py`:

```python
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
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && pytest tests/test_dividend_service.py -q 2>&1 | tail -5`
Expected: erro de coleta `ImportError: cannot import name 'dividend_service' from 'services'`.

- [ ] **Step 3: Constante em `rules.py`**

Em `src/backend/config/rules.py`, logo após a linha `HISTORY_UPDATE_INTERVAL_DAYS = 7`, inserir:

```python

# --- Proventos do ano (yfinance, data ex) — dividend_service ---
# Validade do cache em memória lido pela mini-coluna da Carteira → Ações e pelo
# gráfico "Dividendos por ano" do modal
DIV_YTD_CACHE_HOURS = 6
```

- [ ] **Step 4: Implementar o serviço**

Criar `src/backend/services/dividend_service.py`:

```python
"""
Dividend service — proventos por ação pagos no ano corrente (YTD), via yfinance.

O yfinance indexa os proventos pela DATA EX: "pago no ano" = proventos com data
ex no ano corrente (um provento com data ex em dezembro pode cair no caixa só no
ano seguinte). Usado pelo gráfico "Dividendos por ano" do modal
(GET /api/dividends_ytd/<ticker>) e pela mini-coluna da Carteira → Ações (campo
``div_ytd`` de GET /api/portfolio): os dois leem o mesmo cache.

Cache em memória por ticker: vale enquanto o ano for o mesmo e a idade for menor
que ``rules.DIV_YTD_CACHE_HOURS``. Falha do yfinance não entra no cache.
"""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Dict, Iterable, Optional

import yfinance as yf

from config import rules

_cache = {}               # ticker → (ano, valor, instante da busca em segundos)
_lock = threading.Lock()


def _now() -> float:
    return time.time()


def _current_year() -> int:
    return datetime.now().year


def _fetch(ticker: str, year: int) -> Optional[float]:
    """Soma por ação dos proventos com data ex em `year`.

    None quando o yfinance falha. Série vazia também é falha: o yfinance devolve
    série vazia, sem exceção, quando a consulta falha em silêncio — e ação com
    média de 5 anos sempre tem série.
    """
    try:
        divs = yf.Ticker(ticker + ".SA").dividends
    except Exception:
        return None
    if divs is None or len(divs) == 0:
        return None
    return round(float(divs[divs.index.year == year].sum()), 4)


def ytd_paid(ticker: str) -> Optional[float]:
    """Proventos por ação com data ex no ano corrente; None se o yfinance falhou."""
    year = _current_year()
    now = _now()
    with _lock:
        hit = _cache.get(ticker)
    if hit and hit[0] == year and now - hit[2] < rules.DIV_YTD_CACHE_HOURS * 3600:
        return hit[1]
    value = _fetch(ticker, year)
    if value is not None:
        with _lock:
            _cache[ticker] = (year, value, now)
    return value


def ytd_paid_many(tickers: Iterable[str]) -> Dict[str, Optional[float]]:
    """``ytd_paid`` em paralelo (8 threads) → {ticker: valor ou None}."""
    tickers = list(tickers)
    if not tickers:
        return {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(zip(tickers, pool.map(ytd_paid, tickers)))
```

- [ ] **Step 5: Rodar e ver passar**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && pytest tests/test_dividend_service.py -q 2>&1 | tail -5`
Expected: `9 passed`.

- [ ] **Step 6: Commit**

```bash
cd /home/fabiano/Documents/Yfinance
git add src/backend/services/dividend_service.py src/backend/tests/test_dividend_service.py src/backend/config/rules.py
git commit -m "$(cat <<'EOF'
feat(dividendos): dividend_service — proventos do ano por ação com cache em memória

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 2: `GET /api/dividends_ytd/<ticker>` lê o `dividend_service`

**Files:**
- Modify: `src/backend/api_server.py` (imports; rota `dividends_ytd`)
- Create: `src/backend/tests/test_dividends_ytd_api.py`

- [ ] **Step 1: Escrever os testes**

Criar `src/backend/tests/test_dividends_ytd_api.py`:

```python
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
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && pytest tests/test_dividends_ytd_api.py -q 2>&1 | tail -8`
Expected: `test_devolve_o_valor_do_servico` FAIL (a rota antiga cai no `except` e responde `paid: 0.0`; `pedidos == []`). O outro pode passar (já respondia 0.0).

- [ ] **Step 3: Implementar**

Em `src/backend/api_server.py`, nos imports, logo após `from services import darf_service`, inserir:

```python
from services import dividend_service
```

Substituir a rota inteira:

```python
@app.route("/api/dividends_ytd/<ticker>")
def dividends_ytd(ticker):
    current_year = datetime.now().year
    try:
        yf_ticker = yfinance.Ticker(f"{ticker.upper()}.SA")
        divs = yf_ticker.dividends
        ytd = float(divs[divs.index.year == current_year].sum())
        return jsonify({"year": current_year, "paid": round(ytd, 4)})
    except Exception as e:
        return jsonify({"year": current_year, "paid": 0.0})
```

por:

```python
@app.route("/api/dividends_ytd/<ticker>")
def dividends_ytd(ticker):
    """Gráfico "Dividendos por ano" do modal. Lê o mesmo cache da mini-coluna da
    Carteira (dividend_service); falha do yfinance → 0.0, como sempre foi."""
    paid = dividend_service.ytd_paid(ticker.upper())
    return jsonify({"year": datetime.now().year, "paid": paid if paid is not None else 0.0})
```

(`import yfinance` continua: outras rotas do arquivo usam.)

- [ ] **Step 4: Rodar e ver passar**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && pytest tests/test_dividends_ytd_api.py tests/test_dividend_service.py -q 2>&1 | tail -5`
Expected: `11 passed`.

- [ ] **Step 5: Commit**

```bash
cd /home/fabiano/Documents/Yfinance
git add src/backend/api_server.py src/backend/tests/test_dividends_ytd_api.py
git commit -m "$(cat <<'EOF'
refactor(dividendos): /api/dividends_ytd lê o dividend_service (mesmo cache da Carteira)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 3: `div_ytd` nas ações de `GET /api/portfolio`

**Files:**
- Modify: `src/backend/services/portfolio_service.py` (imports; `load()`)
- Create: `src/backend/tests/test_portfolio_div_ytd.py`

- [ ] **Step 1: Escrever os testes**

Criar `src/backend/tests/test_portfolio_div_ytd.py`:

```python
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
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && pytest tests/test_portfolio_div_ytd.py -q 2>&1 | tail -8`
Expected: os 2 testes FAIL — `KeyError: 'div_ytd'` no primeiro e `assert [] == ['RECV3', 'ROMI3']` no segundo.

- [ ] **Step 3: Implementar**

Em `src/backend/services/portfolio_service.py`, nos imports, logo após `from services import valuation_calculator`, inserir:

```python
from services import dividend_service
```

Em `load()`, logo após as duas linhas

```python
    prices_cache = {t: (all_prices.get(t) or {}).get("price_now") for t in tickers_needed}
    price_unavailable = {t for t in tickers_needed if (all_prices.get(t) or {}).get("fetch_failed")}
```

inserir:

```python

    # ── Proventos do ano por ação (mini-coluna da Carteira → Ações) ──
    # Mesmo cache do gráfico do modal; None quando o yfinance falha para o ticker
    div_ytd = dividend_service.ytd_paid_many([r[0] for r in rows])
```

E logo após a linha `        position["brokers"] = consolidated[ticker]["brokers"]`, inserir:

```python
        position["div_ytd"] = div_ytd.get(ticker)
```

- [ ] **Step 4: Rodar e ver passar (com as suítes vizinhas)**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && pytest tests/test_portfolio_div_ytd.py tests/test_portfolio_price_derived.py tests/test_portfolio_consolidation.py tests/test_portfolio_tickers.py tests/test_portfolio_operations_api.py -q 2>&1 | tail -5`
Expected: tudo passa (`2 passed` novos + os existentes, 0 failed).

- [ ] **Step 5: Commit**

```bash
cd /home/fabiano/Documents/Yfinance
git add src/backend/services/portfolio_service.py src/backend/tests/test_portfolio_div_ytd.py
git commit -m "$(cat <<'EOF'
feat(carteira): div_ytd (proventos do ano por ação) nas ações de GET /api/portfolio

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 4: Mini-coluna na Carteira → Ações

**Files:**
- Modify: `src/frontend/index.html` — CSS (após a regra `#portfolioTable th.col-ticker, #fiiTable th.col-ticker`), helper (após `const _ptOpLabel = ...`), célula Ativo em `renderPortfolioTable()`

- [ ] **Step 1: CSS**

Logo após a linha

```css
#portfolioTable th.col-ticker, #fiiTable th.col-ticker { padding-left:38px; }   /* "Ativo" alinhado ao ticker: 8 + 22 + 8 */
```

inserir:

```css
/* Carteira → Ações: mini-coluna de proventos do ano — mesmo empilhamento da barra do ano no modal */
.pt-ticker-name { display:inline-flex; align-items:center; gap:6px; }
.pt-ticker-name .ticker-link { min-width:52px; }   /* mini-colunas alinhadas umas sob as outras */
.pt-divcol { display:inline-flex; flex-direction:column-reverse; flex:none; width:10px; height:22px; border:1px solid var(--border); border-radius:3px; overflow:hidden; cursor:help; }
.pt-divseg { display:block; flex:none; width:100%; }
.pt-divseg.paid   { background:rgba(255,165,0,.75); }  /* laranja: pago no ano */
.pt-divseg.rest   { background:rgba(56,139,253,.3); }  /* azul: falta para a média de 5 anos */
.pt-divseg.proj   { background:rgba(57,211,83,.5); }   /* verde: média atingida */
.pt-divseg.excess { background:rgba(255,215,0,.75); }  /* dourado: excedente sobre a média */
```

- [ ] **Step 2: Helper `ptDivYtdCol(p)`**

Logo após a linha

```js
const _ptOpLabel = op => op.ticker + ' ' + (op.side === 'buy' ? 'compra' : 'venda') + ' ' + op.qty + ' (' + _swDateBr(op.date) + ')';
```

inserir:

```js

// Mini-coluna de proventos do ano (Carteira → Ações): o mesmo empilhamento da barra
// do ano corrente no gráfico "Dividendos por ano" do modal (renderDivChart).
//   pago < média → laranja (pago ÷ média) + azul (falta)
//   pago ≥ média → verde (média ÷ pago) + dourado (excedente)
//   sem média    → toda laranja;  nada a mostrar ou falha do yfinance → ''
function ptDivYtdCol(p) {
  const paid = p.div_ytd;
  const avg  = p.avg_dividends_5y > 0 ? p.avg_dividends_5y : 0;
  if (paid == null || (!avg && !(paid > 0))) return '';
  const lines = ['Proventos ' + new Date().getFullYear() + ' (por ação)'];
  let segs;
  if (!avg) {
    segs = [['paid', 100]];
    lines.push('Pago: ' + fmtBRL(paid), 'Sem média de 5 anos para comparar');
  } else if (paid >= avg) {
    const projPct = avg / paid * 100;
    segs = [['proj', projPct], ['excess', 100 - projPct]];
    lines.push('Pago: ' + fmtBRL(paid) + ' — superou a média',
               'Excedente: +' + fmtBRL(paid - avg) + ' (+' + ((paid / avg - 1) * 100).toFixed(0) + '%)',
               'Média 5 anos: ' + fmtBRL(avg));
  } else {
    const paidPct = paid / avg * 100;
    segs = [['paid', paidPct], ['rest', 100 - paidPct]];
    lines.push('Pago: ' + fmtBRL(paid) + ' (' + Math.floor(paidPct) + '% da média)',
               'Falta: ' + fmtBRL(avg - paid),
               'Média 5 anos: ' + fmtBRL(avg));
  }
  lines.push('Pela data ex (yfinance), como no modal');
  const html = segs.filter(s => s[1] > 0)
    .map(s => '<span class="pt-divseg ' + s[0] + '" style="height:' + s[1].toFixed(1) + '%"></span>')
    .join('');
  return '<span class="pt-divcol" data-tip="' + _ptEsc(lines.join('\n')) + '">' + html + '</span>';
}
```

- [ ] **Step 3: Célula Ativo em `renderPortfolioTable()`**

Substituir a linha (só a da tabela de Ações — a de FIIs usa `f.ticker` e fica como está):

```js
      <td class="col-ticker"><span class="pt-ticker-cell">${ptOpButton(p.ticker)}<span><span class="ticker-link">${p.ticker}</span>${priceUnavailableIcon(p)}</span></span></td>
```

por:

```js
      <td class="col-ticker"><span class="pt-ticker-cell">${ptOpButton(p.ticker)}<span class="pt-ticker-name"><span class="ticker-link">${p.ticker}</span>${ptDivYtdCol(p)}${priceUnavailableIcon(p)}</span></span></td>
```

- [ ] **Step 4: Conferir o helper no Node (casos da spec)**

Criar `$SCRATCH/check_divcol.js`:

```js
// Confere ptDivYtdCol (index.html) nos casos da spec, sem navegador.
const fs = require('fs');
const assert = require('assert');
const html = fs.readFileSync(process.argv[2], 'utf8');
const m = html.match(/function ptDivYtdCol\(p\) \{[\s\S]*?\n\}\n/);
if (!m) { console.error('ptDivYtdCol não encontrada'); process.exit(1); }
// cópias de fmtBRL e _ptEsc do index.html (o helper depende delas)
const fmtBRL = v => v != null ? 'R$ ' + v.toLocaleString('pt-BR', {minimumFractionDigits: 2, maximumFractionDigits: 2}) : '—';
const _ptEsc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const ptDivYtdCol = eval('(' + m[0] + ')');
const year = new Date().getFullYear();

let h = ptDivYtdCol({ div_ytd: 0.52, avg_dividends_5y: 0.7104 });          // pago < média
assert.ok(h.includes('pt-divseg paid" style="height:73.2%"'), h);
assert.ok(h.includes('pt-divseg rest" style="height:26.8%"'), h);
assert.ok(h.includes('Proventos ' + year + ' (por ação)\nPago: R$ 0,52 (73% da média)\nFalta: R$ 0,19\nMédia 5 anos: R$ 0,71\nPela data ex (yfinance), como no modal'), h);

h = ptDivYtdCol({ div_ytd: 0.85, avg_dividends_5y: 0.7104 });              // pago ≥ média
assert.ok(h.includes('pt-divseg proj" style="height:83.6%"'), h);
assert.ok(h.includes('pt-divseg excess" style="height:16.4%"'), h);
assert.ok(h.includes('Pago: R$ 0,85 — superou a média\nExcedente: +R$ 0,14 (+20%)\nMédia 5 anos: R$ 0,71'), h);

h = ptDivYtdCol({ div_ytd: 0, avg_dividends_5y: 0.7104 });                 // nada pago ainda
assert.ok(h.includes('pt-divseg rest" style="height:100.0%"') && !h.includes('divseg paid'), h);

h = ptDivYtdCol({ div_ytd: 0.3, avg_dividends_5y: null });                 // sem média
assert.ok(h.includes('pt-divseg paid" style="height:100.0%"') && h.includes('Sem média de 5 anos para comparar'), h);

assert.strictEqual(ptDivYtdCol({ div_ytd: 0, avg_dividends_5y: null }), '');     // sem nada
assert.strictEqual(ptDivYtdCol({ div_ytd: null, avg_dividends_5y: 0.7104 }), ''); // falha yfinance
console.log('ptDivYtdCol: 6 casos OK');
```

Run: `node $SCRATCH/check_divcol.js /home/fabiano/Documents/Yfinance/src/frontend/index.html`
Expected: `ptDivYtdCol: 6 casos OK`

- [ ] **Step 5: Subir a instância de teste (porta 5099, sem schedulers)**

Run (em background): `cd /home/fabiano/Documents/Yfinance/src/backend && python3 -c "import api_server; api_server.app.run(host='127.0.0.1', port=5099)"`

Depois: `curl -s --retry 15 --retry-connrefused --retry-delay 1 -o /dev/null -w '%{http_code}\n' http://127.0.0.1:5099/`
Expected: `200`.

- [ ] **Step 6: Conferir os dados (API)**

Run:

```bash
curl -s http://127.0.0.1:5099/api/portfolio | python3 -c "
import json, sys
d = json.load(sys.stdin)
for p in d['positions']:
    print(p['ticker'], p.get('avg_dividends_5y'), p.get('div_ytd'))
print('FIIs com div_ytd:', [f['ticker'] for f in d['fiis'] if 'div_ytd' in f])
"
curl -s http://127.0.0.1:5099/api/dividends_ytd/ROMI3
```

Expected: uma linha por ação com `div_ytd` numérico (ROMI3 ≈ 0.52, o valor que o modal mostrava); `FIIs com div_ytd: []`; o `paid` de `/api/dividends_ytd/ROMI3` igual ao `div_ytd` da ROMI3 (mesmo cache).

- [ ] **Step 7: Conferir a tela (Playwright)**

Criar `$SCRATCH/check_carteira.py`:

```python
"""Abre a Carteira → Ações na instância de teste e confere as mini-colunas."""
import sys

from playwright.sync_api import sync_playwright

url, out = sys.argv[1], sys.argv[2]
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1660, "height": 1000})
    page.goto(url)
    page.click('button.tab-btn[data-tab="carteira"]')
    page.wait_for_selector("#ptbody tr", timeout=120000)
    rows = page.eval_on_selector_all("#ptbody tr", """trs => trs.map(tr => {
        const t = tr.querySelector('.ticker-link'), c = tr.querySelector('.pt-divcol');
        return {ticker: t.textContent, tickerW: Math.round(t.getBoundingClientRect().width),
                colX: c ? Math.round(c.getBoundingClientRect().left) : null,
                segs: c ? [...c.children].map(s => s.className.replace('pt-divseg ', '') + ' ' + s.style.height) : [],
                tip: c ? c.dataset.tip.split('\\n')[1] : null};
    })""")
    for r in rows:
        print(r)
    print("x das mini-colunas:", sorted({r["colX"] for r in rows if r["colX"] is not None}))
    print("maior ticker (px):", max(r["tickerW"] for r in rows))
    box = page.locator("#portfolioTable").bounding_box()
    page.screenshot(path=out, full_page=True,
                    clip={"x": box["x"], "y": box["y"], "width": 460, "height": min(box["height"], 760)})
    page.click("#ptbody tr:has-text('ROMI3') .ticker-link")
    page.wait_for_function("() => divChartInst && divChartInst.data.datasets[1].label.indexOf('aguardando') < 0",
                           timeout=60000)
    print("modal ROMI3:", page.evaluate("() => divChartInst.data.datasets[1].label"))
    browser.close()
```

Run: `python3 $SCRATCH/check_carteira.py http://127.0.0.1:5099/ $SCRATCH/carteira.png`
Expected:
- uma linha por ação; `segs` coerente com `div_ytd`/`avg_dividends_5y` (ROMI3: `paid 73.2%`, `rest 26.8%`; `tip` = `Pago: R$ 0,52 (73% da média)`);
- `x das mini-colunas` com **um único valor** (colunas alinhadas). Se houver mais de um, é porque algum ticker passou de 52px: aumentar o `min-width` de `.pt-ticker-name .ticker-link` para o valor de `maior ticker (px)` e rodar de novo;
- `modal ROMI3: Pago em 2026: R$0.52` (o mesmo valor da tabela).

Abrir `$SCRATCH/carteira.png` (Read) e conferir: coluninhas de 10×22 px logo após o ticker, mesma altura do ±, cores do modal.

- [ ] **Step 8: Derrubar a instância de teste**

Run: `pkill -f "port=5099" ; curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:5099/ || true`
Expected: `000` (nada respondendo na 5099). O servidor do usuário (5000) continua de pé.

- [ ] **Step 9: Commit**

```bash
cd /home/fabiano/Documents/Yfinance
git add src/frontend/index.html
git commit -m "$(cat <<'EOF'
feat(carteira): mini-coluna de proventos do ano ao lado do ticker (Ações)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 5: Documentação (brain)

**Files:**
- Modify: `src/brain/brain_frontend.md` (§9.2)
- Modify: `src/brain/brain_architecture.md` (Intervalos, árvore, §5.1, §5.10, §5.11, nova §5.13, Diagrama 3)

- [ ] **Step 1: `brain_frontend.md` — linha Ativo da sub-aba Ações**

Substituir:

```markdown
| `Ativo` | `ticker` | Ticker (+ ⚠ se `price_unavailable`) |
```

por:

```markdown
| `Ativo` | `ticker`, `div_ytd` | Ticker + mini-coluna de proventos do ano (ver abaixo) + ⚠ se `price_unavailable` |
```

- [ ] **Step 2: `brain_frontend.md` — subseção nova**

Logo antes da linha `#### Botão ± — Comprar / vender (grava na planilha de custódia)`, inserir:

```markdown
#### Mini-coluna de proventos do ano (coluna Ativo)

Logo após o ticker (antes do ⚠) há uma coluninha de 10×22 px (`.pt-divcol`, helper `ptDivYtdCol(p)`) com o mesmo empilhamento da barra do ano corrente no gráfico *Dividendos por ano* do modal:

| Situação | Mini-coluna (de baixo para cima) |
|---|---|
| pago < média 5a | laranja (pago ÷ média) + azul (falta) |
| pago ≥ média 5a | verde (média ÷ pago) + dourado (excedente) |
| sem média e pago > 0 | toda laranja |
| sem média e nada pago, ou falha do yfinance | sem mini-coluna |

- **Dados:** `div_ytd` (proventos por ação com **data ex** no ano corrente, yfinance) e `avg_dividends_5y`, os dois de `GET /api/portfolio`. `div_ytd` vem do `dividend_service`, o mesmo cache (6 h) que o gráfico do modal lê em `/api/dividends_ytd/<ticker>`; por isso tabela e modal mostram o mesmo valor. `null` quando o yfinance falhou.
- **Tooltip** (`data-tip`): "Proventos AAAA (por ação)", pago (com % da média), falta ou excedente, média 5 anos e "Pela data ex (yfinance), como no modal".
- **Alinhamento:** o ticker tem largura mínima (`.pt-ticker-name .ticker-link`), então as mini-colunas ficam umas sob as outras.
- Só na sub-aba Ações (FIIs não têm média de 5 anos). Clicar na mini-coluna abre o modal, como o resto da linha.

```

- [ ] **Step 3: `brain_architecture.md` — Intervalos de Atualização**

Logo após a linha

```markdown
| swing/chart on-demand | por clique | `GET /api/swing/chart/<ticker>` busca yfinance na hora (~1–2s) |
```

inserir:

```markdown
| Proventos do ano (`div_ytd`) | 6 h (cache em memória) | `dividend_service`: a mini-coluna da Carteira → Ações e o gráfico do modal leem o mesmo cache; a recarga de 30 min da Carteira não consulta o yfinance de novo |
```

- [ ] **Step 4: `brain_architecture.md` — árvore de arquivos**

Logo após a linha

```
    │   ├── darf_service.py         ← Vendido no mês: vendas de ações (Carteira ± + Swing) vs. limite de isenção
```

inserir:

```
    │   ├── dividend_service.py     ← Proventos do ano por ação (yfinance, data ex) com cache em memória — Carteira + modal
```

- [ ] **Step 5: `brain_architecture.md` — §5.1 (exemplos de constantes)**

Substituir:

```python
WEIGHTED_SCORE_MAX = 40.0  # Soma dos pesos → normalizado para 100
```

por:

```python
WEIGHTED_SCORE_MAX = 40.0  # Soma dos pesos → normalizado para 100
DIV_YTD_CACHE_HOURS = 6    # Validade do cache de proventos do ano (dividend_service)
```

- [ ] **Step 6: `brain_architecture.md` — §5.10, processo do `portfolio_service`**

Substituir:

```markdown
5. **Para ações**: busca valuation pré-calculado + preços em paralelo (10 workers)
6. **Para FIIs**: busca `dividends_sum_12m` via yfinance em paralelo (8 workers)
7. Calcula: valor_atual, retorno R$/%, DY s/PM, `unified_rank`
```

por:

```markdown
5. **Para ações**: busca valuation pré-calculado + preços em paralelo (10 workers)
6. **Para ações**: proventos do ano por ação via `dividend_service.ytd_paid_many()` (8 workers, cache 6 h) → campo `div_ytd` (mini-coluna da Carteira)
7. **Para FIIs**: busca `dividends_sum_12m` via yfinance em paralelo (8 workers)
8. Calcula: valor_atual, retorno R$/%, DY s/PM, `unified_rank`
```

- [ ] **Step 7: `brain_architecture.md` — §5.11, tabela de endpoints**

Substituir:

```markdown
| `/api/portfolio` | GET | B3 XLS + valuations | Carteira com análise (+ `brokers` por posição, `known_brokers`, `last_operation`) |
```

por:

```markdown
| `/api/portfolio` | GET | B3 XLS + valuations | Carteira com análise (+ `brokers` e `div_ytd` por posição, `known_brokers`, `last_operation`) |
```

E substituir:

```markdown
| `/api/dividends_ytd/<ticker>` | GET | yfinance (live) | Dividendos acumulados no ano |
```

por:

```markdown
| `/api/dividends_ytd/<ticker>` | GET | yfinance via `dividend_service` (cache 6 h) | Proventos por ação com data ex no ano (gráfico do modal); falha → `paid: 0.0` |
```

- [ ] **Step 8: `brain_architecture.md` — nova §5.13**

Logo antes da linha `## 6. Diagramas de Sequência`, inserir:

```markdown
### 5.13 `services/dividend_service.py` — Proventos do Ano (YTD)

Proventos **por ação** com data ex no ano corrente, via `yfinance.Ticker("<T>.SA").dividends`. O yfinance indexa pela data ex: "pago no ano" pode incluir provento que só cai no caixa no ano seguinte.

| Função | Retorno |
|---|---|
| `ytd_paid(ticker)` | soma do ano (4 casas); `0.0` se ainda não houve provento no ano; `None` se o yfinance falhou **ou devolveu série vazia** (é assim que ele falha em silêncio: `raise_errors=False`) |
| `ytd_paid_many(tickers)` | `{ticker: valor ou None}`, em paralelo (8 threads) |

**Cache em memória** por ticker `(ano, valor, instante)`, com lock: vale enquanto o ano for o mesmo e a idade for menor que `rules.DIV_YTD_CACHE_HOURS` (6 h). Falha não entra no cache. Reiniciar o servidor esvazia.

**Quem usa:** `portfolio_service.load()` (campo `div_ytd` das ações → mini-coluna da Carteira) e `GET /api/dividends_ytd/<ticker>` (gráfico do modal). Como o cache é o mesmo, os dois mostram o mesmo número.

---

```

- [ ] **Step 9: `brain_architecture.md` — Diagrama 3**

Substituir:

```
   │           │               │  [8 workers paralelos — FII dividendos]         │
```

por:

```
   │           │               │  [8 workers — proventos do ano das ações (dividend_service, cache 6 h)]
   │           │               │  [8 workers paralelos — FII dividendos]         │
```

- [ ] **Step 10: Commit**

```bash
cd /home/fabiano/Documents/Yfinance
git add src/brain/brain_frontend.md src/brain/brain_architecture.md
git commit -m "$(cat <<'EOF'
docs(carteira): brain — mini-coluna de proventos do ano e dividend_service

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 6: Verificação final

- [ ] **Step 1: Suíte completa**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && pytest -q 2>&1 | tail -15`
Expected: as mesmas 7 falhas ambientais da Task 0 e **13 testes a mais** passando (9 + 2 + 2).

- [ ] **Step 2: Worktree e histórico**

Run: `cd /home/fabiano/Documents/Yfinance && git status --short && git log --oneline -7`
Expected: worktree só com os arquivos de `src/backend/data/` do início; 5 commits novos (um por task, Tasks 1 a 5) acima do commit do plano.

- [ ] **Step 3: Avisar o usuário**

O servidor dele (porta 5000) ainda roda o código antigo: reiniciar `python3 api_server.py` para o campo `div_ytd` aparecer. O `index.html` é servido do disco, mas sem o campo a mini-coluna não aparece (o helper devolve `''` com `div_ytd` ausente).
