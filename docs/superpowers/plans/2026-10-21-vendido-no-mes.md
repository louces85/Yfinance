# Vendido no mês — card único (Carteira + Swing) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Card "Vendido no mês" na Carteira → Ações e no Swing com **o mesmo valor**: a soma das vendas de ações do mês registradas pelo botão ± (`portfolio_operations.json`) e pelo diário de swing (`swing_positions.json`), contra o limite de isenção de IR de R$ 20.000.

**Architecture:** `services/darf_service.py` (novo) tem `monthly_summary()` pura (regra da soma: só ações, sem operações desfeitas) e `current_month()`, que lê os dois diários e o `stocks_list` via `stock_repository`. Rota `GET /api/darf`. O `swing_journal_service` deixa de calcular DARF. No `index.html`, um só estado `_darf` (`loadDarf()`) é desenhado por `_renderDarfCard()` em `#swDarfCard` e no novo `#ptDarfCard`. Spec: `docs/superpowers/specs/2026-10-21-vendido-no-mes-design.md`.

**Tech Stack:** Python 3.8 (Flask), pytest, JS vanilla no `index.html`; verificação de tela com Playwright (Python, já instalado) numa cópia do app.

---

## Regras desta execução (ler antes de qualquer task)

1. **Nunca gravar nos dados reais.** `src/backend/data/B3/Custodia*.xls`, `data/portfolio_operations.json` e `data/swing_positions.json` não são tocados: testes usam monkeypatch; a verificação de tela (Task 6) roda numa cópia do app no scratchpad com dados sintéticos. A Task 0 anota os `sha256` e a Task 7 confere.
2. **Python 3.8:** sem walrus (`:=`), sem f-strings com expressões complexas.
3. **Commits:** `git add` só dos arquivos listados na task. O worktree tem dados do usuário sem commit (`data/*.json`, `Custodia*.xls`) que nunca entram.
4. **Testes** rodam de `src/backend/` (lá estão `pytest.ini` e `tests/conftest.py`). Falhas ambientais conhecidas, que não são regressão: `tests/test_price_service.py` (4) e `tests/test_history_dashboard_service.py::TestArquivoReal` (3).
5. **graphify:** antes de editar cada arquivo de código, `impact` no símbolo alterado, se o servidor MCP `graphify-ts` estiver conectado (regra do projeto).
6. `$SCRATCH` = `/tmp/claude-1000/-home-fabiano-Documents-Yfinance/a1be34fe-0ebd-4e44-ac82-eb05a2916fc2/scratchpad`.

## File Map

| Arquivo | Ação | Responsabilidade |
|---|---|---|
| `src/backend/config/rules.py` | Modificar | `DARF_MONTHLY_LIMIT`, `DARF_WARN_RATIO` (renomeadas de `SWING_DARF_*`) |
| `src/backend/services/darf_service.py` | Criar | `monthly_summary()` (pura) e `current_month()` |
| `src/backend/tests/test_darf_service.py` | Criar | regra da soma + `current_month()` |
| `src/backend/api_server.py` | Modificar | `GET /api/darf`; comentário da seção do diário de swing |
| `src/backend/tests/test_darf_api.py` | Criar | rota `GET /api/darf` |
| `src/frontend/index.html` | Modificar | `#ptDarfCard`; `_darf`, `loadDarf()`, `renderDarfCards()`, `_renderDarfCard()`; chamadas nos pontos de atualização |
| `src/backend/services/swing_journal_service.py` | Modificar | sai `darf_summary()` e o `darf` de `list_positions()` |
| `src/backend/tests/test_swing_journal_service.py` | Modificar | testes de DARF saem; `list_positions()` sem `darf` |
| `src/brain/brain_calculations.md`, `brain_frontend.md`, `brain_architecture.md` | Modificar | documentação |

---

### Task 0: Linha de base

- [ ] **Step 1: hashes dos dados reais**

```bash
cd /home/fabiano/Documents/Yfinance/src/backend
SCRATCH=/tmp/claude-1000/-home-fabiano-Documents-Yfinance/a1be34fe-0ebd-4e44-ac82-eb05a2916fc2/scratchpad
sha256sum data/B3/Custodia*.xls data/portfolio_operations.json data/swing_positions.json > "$SCRATCH/real-data.sha256"
cat "$SCRATCH/real-data.sha256"
```

- [ ] **Step 2: testes dos módulos tocados**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && python3 -m pytest tests/test_swing_journal_service.py tests/test_portfolio_operations_api.py -q`
Expected: `32 passed`.

---

### Task 1: `darf_service` + constantes renomeadas

**Files:**
- Create: `src/backend/services/darf_service.py`
- Create: `src/backend/tests/test_darf_service.py`
- Modify: `src/backend/config/rules.py:170-174`
- Modify: `src/backend/services/swing_journal_service.py:94-95` (só o nome das constantes; a função sai na Task 4)

- [ ] **Step 1: Escrever os testes (falham)**

Criar `src/backend/tests/test_darf_service.py`:

```python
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
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && python3 -m pytest tests/test_darf_service.py -q`
Expected: erro de coleta `ModuleNotFoundError: No module named 'services.darf_service'`.

- [ ] **Step 3: Renomear as constantes em `config/rules.py`**

Trocar o bloco (linhas 170-174):

```python
# --- Diário de operações de swing: controle de DARF ---
# Swing trade comum (mercado à vista): vendas de ações até este limite no mês
# são ISENTAS de IR. Acima disso, o lucro é tributado em 15%.
SWING_DARF_MONTHLY_LIMIT = 20000.0  # limite de isenção mensal (R$)
SWING_DARF_WARN_RATIO    = 0.9      # alerta a partir de 90% do limite (R$ 18.000)
```

por:

```python
# --- Vendido no mês: limite de isenção de IR (Carteira ± + Swing) ---
# Mercado à vista: vendas de AÇÕES até este limite no mês (somando o botão ± da
# Carteira e o diário de swing) são ISENTAS de IR. Acima disso, o lucro é
# tributado em 15%. FIIs e ETFs não entram.
DARF_MONTHLY_LIMIT = 20000.0  # limite de isenção mensal (R$)
DARF_WARN_RATIO    = 0.9      # alerta a partir de 90% do limite (R$ 18.000)
```

E em `services/swing_journal_service.py` (linhas 94-95), só os nomes:

```python
    limit = rules.DARF_MONTHLY_LIMIT
    warn = round(limit * rules.DARF_WARN_RATIO, 2)
```

- [ ] **Step 4: Criar `src/backend/services/darf_service.py`**

```python
"""
DARF service — vendas de ações do mês contra o limite de isenção de IR. É o dado
do card "Vendido no mês", o mesmo na Carteira → Ações e no Swing.

Soma as vendas registradas pelo app nos dois diários:
  - Carteira (botão ±): ``data/portfolio_operations.json`` — vendas não desfeitas;
  - Swing: ``data/swing_positions.json`` — operações fechadas.
Só AÇÕES entram (ticker em ``stocks_list.json``, a mesma regra com que a Carteira
separa Ações × FIIs): FIIs e ETFs têm regime próprio e não contam para o limite.

``monthly_summary`` é pura; só ``current_month`` toca o repositório.
"""

from datetime import date

from config import rules
from repositories import stock_repository as repo

SOURCE_CARTEIRA = "carteira"
SOURCE_SWING    = "swing"


def _today():
    return date.today()


# ---------------------------------------------------------------------------
# Cálculo puro
# ---------------------------------------------------------------------------

def monthly_summary(month, swing_positions, portfolio_ops, is_stock):
    """Soma as vendas de ações do ``month`` (YYYY-MM) nas duas fontes e compara
    com o limite de isenção. ``is_stock(ticker)`` diz se o ticker é ação."""
    candidates = []   # (fonte, ticker, data, qtd, preço de venda)
    for op in portfolio_ops:
        if op.get("side") == "sell" and not op.get("undone_at"):
            candidates.append((SOURCE_CARTEIRA, op.get("ticker"), op.get("date"),
                               op.get("qty"), op.get("price")))
    for p in swing_positions:
        if p.get("status") == "closed":
            candidates.append((SOURCE_SWING, p.get("ticker"), p.get("exit_date"),
                               p.get("qty"), p.get("exit_price")))

    by_source = {SOURCE_CARTEIRA: 0.0, SOURCE_SWING: 0.0}
    sales = []
    for source, ticker, sale_date, qty, price in candidates:
        if not sale_date or sale_date[:7] != month or not is_stock(ticker):
            continue
        value = float(qty) * float(price)
        by_source[source] += value
        sales.append({"source": source, "ticker": ticker, "date": sale_date,
                      "qty": qty, "price": price, "value": round(value, 2)})
    sales.sort(key=lambda s: (s["date"], s["source"], s["ticker"]))

    limit = rules.DARF_MONTHLY_LIMIT
    warn = round(limit * rules.DARF_WARN_RATIO, 2)
    total = round(sum(by_source.values()), 2)
    if total >= limit:
        status = "over"
    elif total >= warn:
        status = "warn"
    else:
        status = "ok"

    return {
        "month": month,
        "total_sales": total,
        "by_source": {k: round(v, 2) for k, v in by_source.items()},
        "sales": sales,
        "limit": limit,
        "warn_threshold": warn,
        "pct": round(total / limit * 100, 2) if limit else 0.0,
        "status": status,
    }


# ---------------------------------------------------------------------------
# Orquestração (toca o repositório)
# ---------------------------------------------------------------------------

def current_month():
    """Resumo do mês corrente: lê os dois diários e o stocks_list."""
    today = _today()
    month = "%04d-%02d" % (today.year, today.month)
    stocks = set(repo.get_tickers_list())
    return monthly_summary(month, repo.load_swing_positions(),
                           repo.load_portfolio_operations(),
                           lambda t: str(t or "").upper() in stocks)
```

- [ ] **Step 5: Rodar e ver passar**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && python3 -m pytest tests/test_darf_service.py tests/test_swing_journal_service.py -q`
Expected: `39 passed` (13 do darf + 26 do swing).

- [ ] **Step 6: Commit**

```bash
cd /home/fabiano/Documents/Yfinance
git add src/backend/services/darf_service.py src/backend/tests/test_darf_service.py src/backend/config/rules.py src/backend/services/swing_journal_service.py
git commit -m "feat(darf): darf_service — vendas de ações do mês somando Carteira ± e Swing

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: Rota `GET /api/darf`

**Files:**
- Create: `src/backend/tests/test_darf_api.py`
- Modify: `src/backend/api_server.py` (import ~linha 39; rota nova antes da seção "Scheduler", ~linha 590)

- [ ] **Step 1: Escrever os testes (falham)**

Criar `src/backend/tests/test_darf_api.py`:

```python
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
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && python3 -m pytest tests/test_darf_api.py -q`
Expected: 2 falhas (`assert 404 == 200` e `assert 404 == 500`).

- [ ] **Step 3: Implementar a rota**

Em `api_server.py`, depois de `from services import portfolio_operations_service`:

```python
from services import darf_service
```

E logo antes do bloco

```python
# ---------------------------------------------------------------------------
# Scheduler — roda decision_service a cada 1 hora em background
# ---------------------------------------------------------------------------
```

inserir:

```python
# ---------------------------------------------------------------------------
# API — vendido no mês (vendas de ações: Carteira ± + Swing) vs. limite de isenção
# ---------------------------------------------------------------------------

@app.route("/api/darf")
def get_darf():
    """Card "Vendido no mês" — o mesmo dado para a Carteira → Ações e o Swing."""
    try:
        return jsonify(darf_service.current_month())
    except Exception as e:
        return jsonify({"error": "Não foi possível somar as vendas do mês: %s" % e}), 500


```

- [ ] **Step 4: Rodar e ver passar**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && python3 -m pytest tests/test_darf_api.py tests/test_portfolio_operations_api.py -q`
Expected: `8 passed` (2 da rota nova + 6 das rotas do ±).

- [ ] **Step 5: Commit**

```bash
cd /home/fabiano/Documents/Yfinance
git add src/backend/api_server.py src/backend/tests/test_darf_api.py
git commit -m "feat(darf): rota GET /api/darf

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: Frontend — um só card, desenhado no Swing e na Carteira

**Files:**
- Modify: `src/frontend/index.html` (CSS ~816; HTML ~1048 e ~1302; JS ~3505, ~4223-4316, ~4854, ~5029, ~5611)

- [ ] **Step 1: CSS** — depois da regra `.sw-darf { margin:12px 16px 0; … }` (linha ~816), acrescentar:

```css
.sw-darf:empty { display:none; }   /* sem dados (erro em /api/darf) → o card some */
#ptDarfCard { margin:10px 12px; }  /* Carteira → Ações: alinhado à tabela (padding 12px) */
```

- [ ] **Step 2: HTML do card na Carteira** — trocar

```html
  <div id="acoesSection">
    <div class="table-wrap" id="acoesTableWrap">
```

por

```html
  <div id="acoesSection">
    <!-- Card "Vendido no mês" (vendas de ações: Carteira ± + Swing) — mesmo dado do #swDarfCard -->
    <div id="ptDarfCard" class="sw-darf"></div>
    <div class="table-wrap" id="acoesTableWrap">
```

(sem espaço nem quebra de linha dentro do `div` — o `:empty` depende disso)

- [ ] **Step 3: Comentário do card do Swing** — trocar

```html
  <!-- Card de DARF (vendas do mês) — visível em Operações/Histórico -->
```

por

```html
  <!-- Card "Vendido no mês" (vendas de ações: Carteira ± + Swing) — visível em Operações/Histórico -->
```

- [ ] **Step 4: Aba Carteira recarrega o card ao voltar** — trocar

```js
    if (tab === 'carteira')  { if (!_portfolioLoaded) loadPortfolio(); }
```

por

```js
    if (tab === 'carteira')  { if (!_portfolioLoaded) loadPortfolio(); else loadDarf(); }
```

- [ ] **Step 5: Estado do Swing sem `darf`** — trocar

```js
let _swingPositions = { open: [], closed: [], darf: null };
```

por

```js
let _swingPositions = { open: [], closed: [] };
```

- [ ] **Step 6: Sub-abas do Swing recarregam o card** — trocar

```js
    if (tab !== 'sinais') {
      if (!_swingPositionsLoaded) loadSwingPositions();
      else renderSwingPositions();
    }
```

por

```js
    if (tab !== 'sinais') {
      if (!_swingPositionsLoaded) loadSwingPositions();
      else { renderSwingPositions(); loadDarf(); }   // card fresco: pode ter havido venda pelo ± da Carteira
    }
```

- [ ] **Step 7: `loadSwingPositions()` carrega o card** (é chamada também depois de adicionar/vender/editar/excluir) — trocar

```js
async function loadSwingPositions() {
  try {
    var res = await fetch('/api/swing/positions');
```

por

```js
async function loadSwingPositions() {
  loadDarf();   // também roda depois de adicionar/vender/editar/excluir
  try {
    var res = await fetch('/api/swing/positions');
```

- [ ] **Step 8: Trocar `renderSwDarf()` pelo desenho único** — substituir o trecho que vai de `function renderSwingPositions() {` até o fim de `function renderSwDarf() { … }` (o `}` logo antes de `function renderSwOpen() {`) por:

```js
function renderSwingPositions() {
  renderSwOpen();
  renderSwHist();
}

// ═══ Card "Vendido no mês" — vendas de ações do mês (Carteira ± + Swing) ═══
// Um só dado (GET /api/darf) desenhado no Swing (#swDarfCard) e na Carteira → Ações (#ptDarfCard)
let _darf = null;

async function loadDarf() {
  try {
    var res = await fetch('/api/darf');
    _darf = res.ok ? await res.json() : null;
  } catch (e) { _darf = null; }
  renderDarfCards();
}

function renderDarfCards() {
  _renderDarfCard(document.getElementById('swDarfCard'), _darf);
  _renderDarfCard(document.getElementById('ptDarfCard'), _darf);
}

// "09/10 BMEB4 2 × 74,92 = R$ 149,84 (Swing)" — uma linha do title do valor
function _darfSaleLine(s) {
  return _swDateBr(s.date).slice(0, 5) + ' ' + s.ticker + ' ' +
    Number(s.qty).toLocaleString('pt-BR') + ' × ' +
    Number(s.price).toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) +
    ' = ' + _swMoney(s.value) + ' (' + (s.source === 'swing' ? 'Swing' : 'Carteira') + ')';
}

function _renderDarfCard(el, d) {
  if (!d) { el.innerHTML = ''; return; }
  var pct = Math.min(100, d.pct);
  var fill = d.status === 'over' ? 'var(--red)' : (d.status === 'warn' ? 'var(--yellow)' : 'var(--green)');
  var badgeTxt = d.status === 'over' ? 'Atenção: pode haver IR' : (d.status === 'warn' ? 'Perto do limite' : 'Isento');
  var src = d.by_source || {};
  var tip = (d.sales || []).map(_darfSaleLine).join('\n') || 'Nenhuma venda de ações neste mês';
  el.innerHTML =
    '<div class="sw-darf-main">' +
      '<span class="sw-darf-lbl">Vendido no mês (' + _ymLong(d.month) + ')</span>' +
      '<span class="sw-darf-val" title="' + _ptEsc(tip) + '">' + _swMoney(d.total_sales) +
        ' <span style="font-size:11px;color:var(--muted)">de ' + _swMoney(d.limit) + '</span></span>' +
    '</div>' +
    '<div class="sw-darf-bar"><div class="sw-darf-fill" style="width:' + pct + '%;background:' + fill + '"></div></div>' +
    '<span class="sw-darf-badge sw-badge-' + d.status + '">' + badgeTxt + '</span>' +
    '<div style="flex-basis:100%;font-size:10px;color:var(--muted);margin-top:2px">' +
      'Carteira ' + _swMoney(src.carteira || 0) + ' · Swing ' + _swMoney(src.swing || 0) +
      ' — vendas de ações; FIIs não entram no limite.' +
    '</div>';
}
```

(`_ymLong` e `_ptEsc` são `const` declaradas mais abaixo no script; como `_renderDarfCard` só roda depois de um `await fetch`, já estão inicializadas — o `renderSwDarf` antigo já usava `_ymLong` assim.)

- [ ] **Step 9: Carga da Carteira dispara o card** — trocar

```js
async function loadPortfolio() {
  _startPortfolioProgress();
  let json;
```

por

```js
async function loadPortfolio() {
  _startPortfolioProgress();
  loadDarf();   // card "Vendido no mês" da aba Ações, em paralelo com a carteira
  let json;
```

- [ ] **Step 10: Voltar para a sub-aba Ações recarrega o card** — trocar

```js
    if (isHist) {
      if (!_historicoLoaded) loadHistorico();
      else requestAnimationFrame(syncStickyOffsets);
    } else {
      renderPortfolioSummary(tab === 'acoes' ? _acoesSummary : _fiisSummary);
    }
```

por

```js
    if (isHist) {
      if (!_historicoLoaded) loadHistorico();
      else requestAnimationFrame(syncStickyOffsets);
    } else {
      renderPortfolioSummary(tab === 'acoes' ? _acoesSummary : _fiisSummary);
      if (tab === 'acoes') loadDarf();   // card fresco: pode ter havido venda no Swing
    }
```

- [ ] **Step 11: Depois do ± e do desfazer** — trocar

```js
async function _ptReloadAfterChange() {
  try {
```

por

```js
async function _ptReloadAfterChange() {
  loadDarf();   // venda pelo ± (ou desfazer) muda o "Vendido no mês"
  try {
```

- [ ] **Step 12: Conferir que não sobrou referência antiga**

Run: `cd /home/fabiano/Documents/Yfinance/src/frontend && grep -n "renderSwDarf\|_swingPositions.darf\|darf: null" index.html`
Expected: nenhuma linha.

- [ ] **Step 13: Checar a sintaxe do JS**

```bash
SCRATCH=/tmp/claude-1000/-home-fabiano-Documents-Yfinance/a1be34fe-0ebd-4e44-ac82-eb05a2916fc2/scratchpad
cd /home/fabiano/Documents/Yfinance/src/frontend
python3 - "$SCRATCH/index-inline.js" <<'EOF'
import re, sys
html = open("index.html", encoding="utf-8").read()
blocks = re.findall(r"<script>(.*?)</script>", html, re.S)
open(sys.argv[1], "w", encoding="utf-8").write("\n;\n".join(blocks))
print(len(blocks), "bloco(s) de script inline")
EOF
node --check "$SCRATCH/index-inline.js" && echo SINTAXE_OK
```

Expected: `SINTAXE_OK`.

- [ ] **Step 14: Commit**

```bash
cd /home/fabiano/Documents/Yfinance
git add src/frontend/index.html
git commit -m "feat(darf): card Vendido no mês na Carteira → Ações, mesmo dado do Swing

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: Diário de swing sem DARF

**Files:**
- Modify: `src/backend/services/swing_journal_service.py` (docstring 1-17; import 21; `darf_summary` 90-120; `list_positions` 160-182)
- Modify: `src/backend/tests/test_swing_journal_service.py` (docstring 1-10; seção 3 em 105-150; cabeçalhos das seções 4-6; teste do `list_positions` em 212-231)
- Modify: `src/backend/api_server.py:544` (comentário da seção)

- [ ] **Step 1: Ajustar os testes (falham)**

Docstring do arquivo de teste vira:

```python
"""
Testes unitários para swing_journal_service (diário de operações de swing).

Cobertura (funções puras, determinísticas):
  1. enrich_open    — P&L flutuante, %, dias na carteira, distância stop/alvo
  2. enrich_closed  — P&L realizado, %, valor da venda, dias entre compra e venda
  3. add/close/update/delete — orquestração + validação (repo em memória)
  4. list_positions — separa abertas/fechadas e enriquece
  5. position_alerts — alertas de stop/alvo
As vendas do mês (limite de isenção) ficam em test_darf_service.py.
"""
```

Apagar a seção inteira `# 3. darf_summary — vendas do mês vs. limite de isenção` (separador, cabeçalho e a classe `TestDarfSummary` com seus 5 testes). Renumerar os cabeçalhos seguintes:
- `# 4. add / close / update / delete — orquestração` → `# 3. add / close / update / delete — orquestração`
- `# 5. list_positions — orquestração completa` → `# 4. list_positions — orquestração completa`
- `# 6. position_alerts — alertas de stop/alvo p/ operações abertas` → `# 5. position_alerts — alertas de stop/alvo p/ operações abertas`

Trocar o teste `test_separa_abertas_fechadas_e_calcula_darf` por:

```python
    def test_separa_abertas_e_fechadas(self, mem_repo, monkeypatch):
        mem_repo["positions"] = [
            _open_pos(id="A", ticker="PETR4", entry_date="2026-06-01"),
            _closed_pos(id="B", ticker="VALE3", qty=100, entry_price=60.0,
                        exit_price=66.0, exit_date="2026-06-15"),
        ]
        monkeypatch.setattr(svc.repo, "get_all_prices",
                            lambda: {"PETR4": {"price_now": 17.0}})
        monkeypatch.setattr(svc.repo, "load_swing_data", lambda: [])

        out = svc.list_positions()
        assert len(out["open"]) == 1
        assert len(out["closed"]) == 1
        assert out["open"][0]["current_price"] == 17.0
        assert out["open"][0]["unrealized_pl"] == 100.0
        assert out["closed"][0]["sale_value"] == 6600.0
        assert "darf" not in out          # vendas do mês: darf_service (GET /api/darf)
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && python3 -m pytest tests/test_swing_journal_service.py -q`
Expected: 1 falha em `test_separa_abertas_e_fechadas` (`assert 'darf' not in {...}`).

- [ ] **Step 3: Tirar o DARF do serviço**

Docstring do módulo vira:

```python
"""
Swing journal service — diário de operações de swing trade do usuário.

Diferente de ``swing_service`` (que gera SINAIS automáticos), aqui ficam as
operações que o usuário efetivamente registrou: o que comprou (posições abertas)
e o que já vendeu (histórico). Persistido em ``data/swing_positions.json`` via
``stock_repository`` (escrita atômica).

A camada de cálculo é pura e testável isoladamente:
  - ``enrich_open``   → P&L flutuante (preço atual), %, dias na carteira, distância
                        do stop/alvo;
  - ``enrich_closed`` → P&L realizado, %, valor da venda, dias entre compra e venda.

As vendas do mês contra o limite de isenção de IR ficam no ``darf_service``, que
soma este diário com as vendas do botão ± da Carteira.

Só ``list_positions``/``add``/``close``/``update``/``delete`` tocam o repositório.
"""
```

Remover a linha `from config import rules` (só o `darf_summary` usava). Remover a função `darf_summary` inteira. `list_positions` vira:

```python
def list_positions():
    """Lista operações abertas (com P&L ao vivo) e fechadas (histórico)."""
    positions = repo.load_swing_positions()
    prices = repo.get_all_prices()
    fallback = {d.get("ticker"): d.get("price") for d in repo.load_swing_data()}
    today = _today()

    open_list, closed_list = [], []
    for p in positions:
        if p.get("status") == "closed":
            closed_list.append(enrich_closed(p))
        else:
            cur = _current_price(p["ticker"], prices, fallback)
            open_list.append(enrich_open(p, cur, today))

    return {
        "open": open_list,
        "closed": closed_list,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }
```

Em `api_server.py`, o comentário da seção:

```python
# API — diário de operações de swing (compras/vendas + controle de DARF)
```

vira:

```python
# API — diário de operações de swing (compras/vendas; vendas do mês em /api/darf)
```

- [ ] **Step 4: Rodar e ver passar + nenhuma referência antiga**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && python3 -m pytest tests/test_swing_journal_service.py tests/test_darf_service.py tests/test_darf_api.py -q && grep -rn "darf_summary\|SWING_DARF" --include=*.py . | grep -v __pycache__`
Expected: `36 passed` (21 do swing + 13 do darf + 2 da rota); o `grep` não imprime nada.

- [ ] **Step 5: Commit**

```bash
cd /home/fabiano/Documents/Yfinance
git add src/backend/services/swing_journal_service.py src/backend/tests/test_swing_journal_service.py src/backend/api_server.py
git commit -m "refactor(swing): vendas do mês saem do diário de swing — card lê GET /api/darf

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5: Brain

**Files:**
- Modify: `src/brain/brain_calculations.md` (§7.13 ~631-665; §7.15 nova antes de `### 7.10`; tabela ~1027-1029)
- Modify: `src/brain/brain_frontend.md` (§9.2, depois do bloco do botão ±; §9.5.1 ~332-336)
- Modify: `src/brain/brain_architecture.md` (árvore ~178-180; endpoints ~634-637; parágrafo ~639)

- [ ] **Step 1: `brain_calculations.md`**

Título `### 7.13 Diário de Operações de Swing — P&L, Dias, DARF e Alertas` → `### 7.13 Diário de Operações de Swing — P&L, Dias e Alertas`.

Substituir o bloco que começa em `**DARF — vendas do mês** (\`darf_summary\`)` e termina em `FIIs e day trade têm regime próprio e **não** entram nessa conta.` por:

```markdown
**Vendas do mês (limite de isenção):** as vendas fechadas deste diário entram no card "Vendido no mês" junto com as vendas do botão ± da Carteira — ver §7.15.
```

Antes do `---` que precede `### 7.10 DCF — Valor Intrínseco (VI)`, inserir:

````markdown
---

### 7.15 Vendido no Mês — Limite de Isenção de IR (Carteira ± + Swing)

**Implementação:** `darf_service.py` (`monthly_summary` pura + `current_month`; testes em `tests/test_darf_service.py`). Servido em `GET /api/darf` e exibido no mesmo card na Carteira → Ações (`#ptDarfCard`) e no Swing (`#swDarfCard`).

Soma as vendas de **ações** do mês corrente registradas pelo app nas duas fontes:

| Fonte | Entra quando | Valor |
|---|---|---|
| Carteira (`portfolio_operations.json`) | `side == "sell"`, `undone_at` vazio, `date` no mês | `qty × price` |
| Swing (`swing_positions.json`) | `status == "closed"`, `exit_date` no mês | `qty × exit_price` |

```python
total_sales = round(Σ valores, 2)     # by_source = {carteira, swing}, cada um com 2 casas
limit  = DARF_MONTHLY_LIMIT           # 20000.0
warn   = limit × DARF_WARN_RATIO      # 0.9 → 18000.0
status = "over" se total_sales ≥ limit
         "warn" se total_sales ≥ warn
         "ok"   caso contrário
```

- **Só ações:** ticker em `stocks_list.json` (mesma regra que separa Ações × FIIs na Carteira; `valuations.json` ⊂ `stocks_list`). FIIs (20%, sem isenção) e ETFs ficam de fora nas duas fontes.
- Compras, swing aberto e operação desfeita (`undone_at`) não entram.
- **Regra fiscal:** vendas de ações no mercado à vista até R$ 20.000 no mês (todas as vendas do CPF) são **isentas de IR**; acima disso, o lucro é tributado em 15%. Day trade tem regime próprio e não entra.
- **Limitações:** venda registrada nos dois diários conta duas vezes; venda lançada à mão no Calc (sem o ±) não entra.

**Exemplo** (out/2026): GOAU4 200 × 11,83 (±) + BMEB4 2 × 74,92 (swing) = R$ 2.515,84 → 12,58% do limite, `ok`.

````

Na tabela de limiares, trocar:

```markdown
| **Diário / DARF** | | |
| Limite de isenção mensal | R$ 20.000 | `SWING_DARF_MONTHLY_LIMIT = 20000.0` |
| Alerta (warn) do DARF | 90% → R$ 18.000 | `SWING_DARF_WARN_RATIO = 0.9` |
```

por:

```markdown
| **Diário / Vendido no mês** | | |
| Limite de isenção mensal (vendas de ações: Carteira ± + Swing) | R$ 20.000 | `DARF_MONTHLY_LIMIT = 20000.0` |
| Alerta (warn) do card Vendido no mês | 90% → R$ 18.000 | `DARF_WARN_RATIO = 0.9` |
```

- [ ] **Step 2: `brain_frontend.md`**

Em §9.2, logo antes de `#### Cards de Resumo da Carteira (\`#portfolioSummary\`)`, inserir:

```markdown
#### Card "Vendido no mês" (`#ptDarfCard`)

No topo da sub-aba Ações (acima da tabela, fora do bloco sticky): o **mesmo card do Swing** (`#swDarfCard`), com o mesmo dado de `GET /api/darf` — soma das vendas de ações do mês feitas pelo ± e pelo diário de swing (regra em `brain_calculations.md` §7.15).

- Desenho único: `renderDarfCards()` pinta os dois cards com `_renderDarfCard(el, d)` a partir do estado `_darf`, carregado por `loadDarf()`.
- Linha de cima: "Vendido no mês (mês/ano)", "R$ X de R$ 20.000,00", barra e badge `Isento` / `Perto do limite` / `Atenção: pode haver IR`. Rodapé: "Carteira R$ A · Swing R$ B — vendas de ações; FIIs não entram no limite." O `title` do valor lista as vendas ("dd/mm TICKER qtd × preço = valor (fonte)").
- `loadDarf()` roda ao abrir a Carteira (1ª carga e cada volta à aba), ao voltar para a sub-aba Ações e em `_ptReloadAfterChange()` (depois do ± e do desfazer). Sem dados (erro na API) o card some (`.sw-darf:empty`).

```

Em §9.5.1, trocar:
- `**Fonte de dados:** \`GET /api/swing/positions\` → \`{ open, closed, darf }\` (ver §endpoints no brain_architecture).` → `**Fonte de dados:** \`GET /api/swing/positions\` → \`{ open, closed }\` (ver §endpoints no brain_architecture); o card de vendas do mês vem de \`GET /api/darf\`.`
- A linha `**Estado JS:** …` inteira por: `**Estado JS:** \`_swingPositions = { open, closed }\`, \`_swingPositionsLoaded\`. Carregado *lazy* na 1ª visita às sub-abas Operações/Histórico via \`loadSwingPositions()\` (que também chama \`loadDarf()\`). Renderização: \`renderSwingPositions()\` → \`renderSwOpen()\` + \`renderSwHist()\`; o card usa \`renderDarfCards()\`.`
- O parágrafo `**Card de DARF (\`#swDarfCard\`):** …` inteiro por:

```markdown
**Card "Vendido no mês" (`#swDarfCard`):** o mesmo card da Carteira → Ações (`#ptDarfCard`, ver §9.2), com o mesmo dado de `GET /api/darf`: soma das vendas de **ações** do mês feitas pelo botão ± da Carteira **e** por este diário (FIIs fora), contra o limite de R$ 20.000 (`rules.DARF_MONTHLY_LIMIT` / `DARF_WARN_RATIO`). Rodapé com o detalhamento "Carteira R$ A · Swing R$ B". `loadDarf()` roda ao abrir Operações/Histórico e depois de adicionar, vender, editar ou excluir. Revisão de 2026-10-21: antes o card somava só este diário (não havia fonte de vendas de longo prazo); desde o botão ± o diário `portfolio_operations.json` é essa fonte.
```

- [ ] **Step 3: `brain_architecture.md`**

Na árvore, depois de `│   ├── portfolio_operations_service.py ← Botão ± da Carteira: prévia, gravação, diário e desfazer`, inserir:

```
│   ├── darf_service.py         ← Vendido no mês: vendas de ações (Carteira ± + Swing) vs. limite de isenção
```

e trocar `│   └── swing_journal_service.py ← Diário de operações de swing (compra/venda + P&L + DARF)` por `│   └── swing_journal_service.py ← Diário de operações de swing (compra/venda + P&L)`.

Na tabela de endpoints, trocar a linha `| \`/api/swing/positions\` | GET | swing_journal_service | \`{open, closed, darf}\` — P&L ao vivo + vendas do mês |` por `| \`/api/swing/positions\` | GET | swing_journal_service | \`{open, closed}\` — P&L ao vivo |` e, depois da linha `| \`/api/swing/positions/<id>\` | PUT/DELETE | … |`, inserir:

```markdown
| `/api/darf` | GET | darf_service | Vendido no mês: vendas de ações do mês (Carteira ± + Swing) vs. limite de isenção — `{month, total_sales, by_source, sales, limit, warn_threshold, pct, status}` |
```

Trocar o parágrafo `**Diário de swing (DARF):** …` inteiro por:

```markdown
**Diário de swing:** `swing_journal_service` enriquece operações abertas com preço atual (`get_all_prices()`, fallback p/ `swing_data.json`) e calcula P&L flutuante/realizado.

**Vendido no mês:** `darf_service` soma as vendas de **ações** do mês corrente dos dois diários — botão ± da Carteira (`portfolio_operations.json`, sem as desfeitas) e swing (`swing_positions.json`, fechadas) — vs. o limite de isenção (`DARF_MONTHLY_LIMIT` = R$ 20.000; alerta em `DARF_WARN_RATIO` = 90%). Status `ok`/`warn`/`over`. Fórmula em `brain_calculations.md` §7.15.
```

- [ ] **Step 4: Conferir que não sobrou menção antiga**

Run: `cd /home/fabiano/Documents/Yfinance/src/brain && grep -n "SWING_DARF\|darf_summary\|renderSwDarf\|closed, darf" *.md`
Expected: nenhuma linha.

- [ ] **Step 5: Commit**

```bash
cd /home/fabiano/Documents/Yfinance
git add src/brain/brain_calculations.md src/brain/brain_frontend.md src/brain/brain_architecture.md
git commit -m "docs(darf): brain — card Vendido no mês único (Carteira ± + Swing)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: Verificação de tela numa cópia do app (dados sintéticos)

**Files:** nenhum do repositório — tudo em `$SCRATCH/verify/` e `$SCRATCH/app/`.

- [ ] **Step 1: Montar a cópia com dados sintéticos**

Criar `$SCRATCH/verify/setup_copy.sh`:

```bash
#!/bin/bash
# Cópia do app com custódia e diários SINTÉTICOS — nunca toca nos dados reais
set -e
SCRATCH=/tmp/claude-1000/-home-fabiano-Documents-Yfinance/a1be34fe-0ebd-4e44-ac82-eb05a2916fc2/scratchpad
APP="$SCRATCH/app"
rm -rf "$APP"
mkdir -p "$APP"
rsync -a --exclude '__pycache__' --exclude 'backend/data/B3' --exclude 'backend/data/History' \
      --exclude 'backend/data/portfolio_operations.json' --exclude 'backend/data/swing_positions.json' \
      /home/fabiano/Documents/Yfinance/src/ "$APP/src/"
mkdir -p "$APP/src/backend/data/B3"
cd "$APP/src/backend"
python3 - <<'EOF'
import json
import sys
from datetime import date
sys.path.insert(0, ".")
from tests.custody_fixtures import make_custody_xls

make_custody_xls("data/B3/Custodia000$.xls")      # SHUL4 (Inter 1697, BTG 90) e BRAP4
today = date.today().isoformat()
with open("data/portfolio_operations.json", "w") as f:
    json.dump([], f)
with open("data/swing_positions.json", "w") as f:
    json.dump([
        {"id": "S1-PETR4", "ticker": "PETR4", "qty": 10.0, "entry_date": today,
         "entry_price": 38.0, "stop": 36.0, "target": 42.0, "exit_date": today,
         "exit_price": 40.0, "status": "closed", "source": "manual", "notes": "",
         "created_at": today + "T10:00:00"},
        {"id": "S2-VALE3", "ticker": "VALE3", "qty": 5.0, "entry_date": today,
         "entry_price": 60.0, "stop": 55.0, "target": 70.0, "exit_date": None,
         "exit_price": None, "status": "open", "source": "manual", "notes": "",
         "created_at": today + "T10:00:00"},
    ], f, indent=2)
print("cópia pronta")
EOF
```

Run: `bash "$SCRATCH/verify/setup_copy.sh"` → Expected: `cópia pronta`.

- [ ] **Step 2: Subir a cópia sem os schedulers, na porta 5057**

Run (em background): `cd "$SCRATCH/app/src/backend" && python3 -c "import api_server; api_server.app.run(host='127.0.0.1', port=5057)" > "$SCRATCH/verify/server.log" 2>&1`

Depois: `curl -s 127.0.0.1:5057/api/darf | python3 -m json.tool`
Expected: `total_sales` 400.0, `by_source` `{"carteira": 0.0, "swing": 400.0}` (PETR4 10 × 40,00), `status` `ok`.

- [ ] **Step 3: Script Playwright**

Criar `$SCRATCH/verify/check_cards.py`:

```python
"""Verificação de tela do card "Vendido no mês" numa cópia do app (dados sintéticos)."""
import sys

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5057"
OUT = sys.argv[1]   # pasta dos screenshots


def wait_card(page, sel):
    page.wait_for_function(
        "s => { const el = document.querySelector(s + ' .sw-darf-val'); return !!el; }",
        arg=sel, timeout=60000)
    return page.inner_text(sel + " .sw-darf-val")


def wait_value(page, sel, value, equal=True):
    js = ("([s, v]) => { const el = document.querySelector(s + ' .sw-darf-val');"
          " return !!el && (el.innerText === v) === %s; }" % ("true" if equal else "false"))
    page.wait_for_function(js, arg=[sel, value], timeout=60000)
    return page.inner_text(sel + " .sw-darf-val")


with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(BASE)

    # 1) Carteira → Ações
    page.click('.tab-btn[data-tab="carteira"]')
    page.wait_for_selector("#ptbody tr", timeout=180000)
    v1 = wait_card(page, "#ptDarfCard")
    page.screenshot(path=OUT + "/1-carteira.png")

    # 2) Swing → Minhas Operações: mesmo valor
    page.click('.tab-btn[data-tab="swing"]')
    page.click('.swtab-btn[data-swtab="operacoes"]')
    assert wait_card(page, "#swDarfCard") == v1, "cards divergem na carga"
    page.screenshot(path=OUT + "/2-swing.png")
    print("inicial: %r" % v1)

    # 3) Venda no swing (VALE3 5 × 62,00) → card do swing muda
    page.click("#swOpenTbody .sw-actbtn.sell")
    page.fill("#swf_exit_price", "62")
    page.click("#swPosSubmit")
    v2 = wait_value(page, "#swDarfCard", v1, equal=False)
    print("após venda no swing: %r" % v2)

    # 4) Volta à Carteira → mesmo valor novo
    page.click('.tab-btn[data-tab="carteira"]')
    wait_value(page, "#ptDarfCard", v2)

    # 5) Venda pelo ± (SHUL4 100 × 5,40) → card da Carteira muda
    page.click('button[aria-label="Comprar ou vender SHUL4"]')
    page.click(".pt-op-side.sell")
    page.fill("#pto_qty", "100")
    page.fill("#pto_price", "5.40")
    page.click("#ptOpAction")                                   # Revisar
    page.wait_for_selector("#ptOpSummary .pt-op-summary", timeout=30000)
    page.click("#ptOpAction")                                   # Confirmar e gravar na planilha
    v3 = wait_value(page, "#ptDarfCard", v2, equal=False)
    page.screenshot(path=OUT + "/3-carteira-apos-venda.png")
    print("após venda pelo ±: %r" % v3)

    # 6) Swing → Histórico: mesmo valor novo
    page.click('.tab-btn[data-tab="swing"]')
    page.click('.swtab-btn[data-swtab="historico"]')
    wait_value(page, "#swDarfCard", v3)
    page.screenshot(path=OUT + "/4-swing-historico.png")
    print("rodapé: %r" % page.inner_text("#swDarfCard > div:last-child"))
    print("title:\n" + page.get_attribute("#swDarfCard .sw-darf-val", "title"))

    assert not errors, errors
    browser.close()
    print("OK")
```

- [ ] **Step 4: Rodar e conferir**

Run: `python3 "$SCRATCH/verify/check_cards.py" "$SCRATCH/verify"`
Expected:
- `inicial: 'R$ 400,00 de R$ 20.000,00'`
- `após venda no swing: 'R$ 710,00 de R$ 20.000,00'` (400 + 5 × 62)
- `após venda pelo ±: 'R$ 1.250,00 de R$ 20.000,00'` (+ 100 × 5,40)
- rodapé `Carteira R$ 540,00 · Swing R$ 710,00 — vendas de ações; FIIs não entram no limite.`
- `title` com 3 linhas (PETR4 e VALE3 Swing, SHUL4 Carteira)
- `OK`, sem `pageerror`.

Abrir os 4 PNGs e conferir o visual: card da Carteira alinhado à tabela, igual ao do Swing; cabeçalho sticky da tabela continua grudando abaixo das abas ao rolar.

- [ ] **Step 5: Derrubar o servidor da cópia**

Run: `pkill -f "port=5057"` e conferir `curl -s 127.0.0.1:5057/api/darf` falhando.

---

### Task 7: Fechamento

- [ ] **Step 1: Suite completa**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && python3 -m pytest -q 2>&1 | tail -20`
Expected: só as 7 falhas ambientais conhecidas (`test_price_service.py` 4, `TestArquivoReal` 3).

- [ ] **Step 2: Dados reais intactos**

Run: `cd /home/fabiano/Documents/Yfinance/src/backend && sha256sum -c "$SCRATCH/real-data.sha256"`
Expected: os 3 arquivos `OK` (se algum mudou, conferir se foi uma operação do próprio usuário pela tela — entrada nova no diário — e não desta execução).

- [ ] **Step 3: `git status`**

Expected: só os arquivos de dados que já estavam modificados no início (`Custodia*.xls`, `decision_stocks.json`, `market_data.json`, `stock_prices.json`, `swing_data.json`, `portfolio_operations.json` não rastreado); nenhum arquivo de código pendente.
