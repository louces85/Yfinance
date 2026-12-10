# Carteira: Botão ± de compra/venda gravando na custódia — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Botão **±** antes do ticker na Carteira (Ações e FIIs) que registra compra ou venda de um ativo em custódia anexando uma linha à planilha `data/B3/Custodia*.xls`, com o preço médio recalculado, prévia em dois passos, backup, conferência pós-gravação e desfazer.

**Architecture:** `repositories/custody_repository.py` (novo) cuida só do arquivo: lê com xlrd e grava **pelo LibreOffice headless via python3-uno** (a coluna F tem fórmulas `=D*E` que xlrd→xlwt destruiria), com backup, temporário, conferência e `os.replace`. `portfolio_service.consolidate(rows)` vira a fonte única do PM (compras e vendas, todas as corretoras). `services/portfolio_operations_service.py` (novo) valida, planeja (`_plan`, comum à prévia e à gravação), grava, registra o diário `data/portfolio_operations.json` e desfaz por hash. Três rotas POST no `api_server`; modal no `index.html`. Spec: `docs/superpowers/specs/2026-10-20-carteira-operacoes-design.md`.

**Tech Stack:** Python 3.8 (Flask, xlrd 2.0.1, LibreOffice 6.4 + `python3-uno` do sistema), pytest, JS vanilla no `index.html`. Verificação de tela com Playwright (Python, já instalado) numa **cópia** do app.

---

## Regras desta execução (ler antes de qualquer task)

1. **Nunca gravar na planilha real** `src/backend/data/B3/Custodia*.xls`. Testes usam `tmp_path`; a verificação de tela (Task 7) roda numa cópia do app no scratchpad com planilha sintética. A Task 0 anota o `sha256` da planilha real e a Task 9 confere que não mudou. A primeira operação real é do usuário, pela tela.
2. **Python 3.8:** sem walrus (`:=`), sem f-strings com expressões complexas.
3. **Commits:** `git add` só dos arquivos listados na task. Nunca adicionar `src/backend/data/*.json`, `Custodia*.xls`, `History/B3.xlsx` (mudam sozinhos com o app rodando).
4. **Falhas ambientais conhecidas** (não são regressão): `tests/test_price_service.py` (4) e `tests/test_history_dashboard_service.py::TestArquivoReal` (3).
5. **Comandos de teste** rodam de `src/backend/` (lá estão `pytest.ini` e `tests/conftest.py`).
6. **`$SCRATCH`** = diretório temporário da sessão (scratchpad), fora do repositório. Ex.: `export SCRATCH=/tmp/claude-1000/-home-fabiano-Documents-Yfinance/<sessão>/scratchpad`.

## File Map

| Arquivo | Ação | Responsabilidade |
|---|---|---|
| `src/backend/config/rules.py` | Modificar | `CUSTODY_BACKUP_KEEP`, `CUSTODY_LO_TIMEOUT_SECONDS`, `CUSTODY_FLOAT_TOLERANCE` |
| `src/backend/repositories/custody_repository.py` | Criar | Localizar/ler a planilha; gravar 1 linha via LibreOffice com backup + conferência + troca atômica; restaurar backup |
| `src/backend/services/portfolio_service.py` | Modificar | `consolidate()` (fonte única do PM); `load()`, `load_tickers()`, `load_avg_prices()` leem via `custody_repository`; `brokers` por posição e `known_brokers` |
| `src/backend/repositories/stock_repository.py` | Modificar | `PATHS["portfolio_operations"]`, `load/save_portfolio_operations()` |
| `src/backend/services/portfolio_operations_service.py` | Criar | `preview`, `apply`, `last_operation`, `undo_last`; validações e regra do PM |
| `src/backend/api_server.py` | Modificar | `POST /api/portfolio/operations/preview`, `POST /api/portfolio/operations`, `POST /api/portfolio/operations/undo`; `last_operation` em `GET /api/portfolio` |
| `.gitignore` | Modificar | `src/backend/data/B3/backups/` |
| `src/frontend/index.html` | Modificar | Botão ±, modal `#ptOpModal`, aviso + desfazer no cabeçalho, `_applyPortfolioJson` |
| `src/backend/tests/custody_fixtures.py` | Criar | Gera `.xls` sintético pelo LibreOffice; conta registros FORMULA |
| `src/backend/tests/test_custody_repository.py` | Criar | 13 testes |
| `src/backend/tests/test_portfolio_consolidation.py` | Criar | 7 testes |
| `src/backend/tests/test_portfolio_tickers.py` | Modificar | Mesmos 6 cenários, patch no novo ponto de leitura |
| `src/backend/tests/test_portfolio_operations_service.py` | Criar | 30 testes |
| `src/backend/tests/test_portfolio_operations_api.py` | Criar | 6 testes |
| `src/brain/brain_architecture.md`, `brain_frontend.md`, `brain_calculations.md` | Modificar | Documentação |

---

### Task 0: Pré-requisitos (WIP do usuário + hash da planilha real)

O working tree tem WIP do usuário — a feature "⚠ preço indisponível" — nos mesmos arquivos que este plano altera (`portfolio_service.load()`, células de ticker no `index.html`, `api_server.py`, `stock_repository.py`, brain files). Ele precisa estar commitado antes, em commit próprio.

**Files:** nenhum arquivo novo.

- [ ] **Step 1: Confirmar com o usuário** que o WIP pode ser commitado (ou que ele mesmo commite). Arquivos do WIP: `src/backend/api_server.py`, `src/backend/repositories/stock_repository.py`, `src/backend/services/portfolio_service.py`, `src/backend/services/price_service.py`, `src/brain/brain_architecture.md`, `src/brain/brain_frontend.md`, `src/frontend/index.html`, `src/backend/tests/test_price_unavailable.py` (novo). **Não** incluir nada de `src/backend/data/`.

- [ ] **Step 2: Commitar o WIP (com o ok do usuário)**

```bash
cd /home/fabiano/Documents/Yfinance
git add src/backend/api_server.py src/backend/repositories/stock_repository.py \
        src/backend/services/portfolio_service.py src/backend/services/price_service.py \
        src/brain/brain_architecture.md src/brain/brain_frontend.md \
        src/frontend/index.html src/backend/tests/test_price_unavailable.py
git commit -m "feat: ícone ⚠ de preço indisponível (Google Finance e yfinance falharam)"
git status --short
```

Esperado: `git status` só lista arquivos de `src/backend/data/`.

- [ ] **Step 3: Anotar o hash da planilha real** (conferido de novo na Task 9)

```bash
sha256sum "src/backend/data/B3/Custodia1775687144\$.xls" | tee "$SCRATCH/custodia_real.sha256"
```

---

### Task 1: `custody_repository` — leitura e gravação segura da planilha

**Files:**
- Modify: `src/backend/config/rules.py` (após `SWING_DARF_WARN_RATIO`)
- Create: `src/backend/repositories/custody_repository.py`
- Create: `src/backend/tests/custody_fixtures.py`
- Test: `src/backend/tests/test_custody_repository.py`

- [ ] **Step 1: Criar o helper de testes `src/backend/tests/custody_fixtures.py`**

```python
"""
Helpers de teste para a planilha de custódia: gera um .xls sintético com a
estrutura da planilha real (aba template_operation, datas dd/mm/yy, Total com
fórmula =Dn*En em parte das linhas) pelo próprio LibreOffice — sem copiar dados
pessoais. Também conta os registros FORMULA do arquivo BIFF (o xlrd não expõe
fórmulas).
"""

import importlib.util
import shutil
import struct
from datetime import date

import pytest

from repositories import custody_repository

HAS_LO = shutil.which("soffice") is not None and importlib.util.find_spec("uno") is not None
needs_lo = pytest.mark.skipif(not HAS_LO, reason="LibreOffice/python3-uno indisponível")

HEADER = ["Data", "Corretora", "Ativo", "Qtd", "Preço médio", "Total investido", "Retorno"]

# (data, corretora, ativo, qtd, preço, total, retorno) — total "=" vira fórmula =Dn*En
FIXTURE_ROWS = [
    (date(2026, 4, 8),  "Inter",     "SHUL4", 1597, 4.89,  7809.33,  463.13),
    (date(2026, 4, 8),  "Banco BTG", "SHUL4",   90, 5.23,  "=",       -4.5),
    (date(2026, 4, 8),  "Inter",     "BRAP4",  606, 17.89, 10841.34, 3872.34),
    (date(2026, 9, 10), "Inter",     "SHUL4",  100, 4.91,  "=",        0.0),
]


def make_custody_xls(path, rows=None):
    """Grava em `path` um .xls (MS Excel 97) com HEADER + rows."""
    rows = FIXTURE_ROWS if rows is None else rows

    def work(desktop, uno, prop):
        doc = desktop.loadComponentFromURL(
            "private:factory/scalc", "_blank", 0, (prop("Hidden", True),))
        try:
            sheet = doc.Sheets.getByIndex(0)
            sheet.Name = "template_operation"
            for c, h in enumerate(HEADER):
                sheet.getCellByPosition(c, 0).setString(h)
            formats = doc.NumberFormats
            locale = uno.createUnoStruct("com.sun.star.lang.Locale")
            locale.Language, locale.Country = "en", "US"   # códigos de formato em inglês
            key = formats.queryKey("DD/MM/YY", locale, False)
            if key == -1:
                key = formats.addNew("DD/MM/YY", locale)
            null = doc.NullDate
            base = date(null.Year, null.Month, null.Day)
            for i, (d, broker, ticker, qty, price, total, ret) in enumerate(rows, start=1):
                a = sheet.getCellByPosition(0, i)
                a.setValue((d - base).days)
                a.NumberFormat = key
                sheet.getCellByPosition(1, i).setString(broker)
                sheet.getCellByPosition(2, i).setString(ticker)
                sheet.getCellByPosition(3, i).setValue(qty)
                sheet.getCellByPosition(4, i).setValue(price)
                f = sheet.getCellByPosition(5, i)
                if total == "=":
                    f.setFormula("=D%d*E%d" % (i + 1, i + 1))
                else:
                    f.setValue(total)
                sheet.getCellByPosition(6, i).setValue(ret)
            doc.calculateAll()
            doc.storeToURL(uno.systemPathToFileUrl(str(path)),
                           (prop("FilterName", "MS Excel 97"), prop("Overwrite", True)))
        finally:
            doc.close(True)

    custody_repository._run_in_soffice(work, 60)


def count_formula_records(path):
    """Quantidade de registros FORMULA (0x0006) no stream Workbook do .xls."""
    olefile = pytest.importorskip("olefile")
    data = olefile.OleFileIO(str(path)).openstream("Workbook").read()
    pos, n = 0, 0
    while pos + 4 <= len(data):
        rid, ln = struct.unpack("<HH", data[pos:pos + 4])
        n += rid == 0x0006
        pos += 4 + ln
    return n
```

- [ ] **Step 2: Escrever os testes `src/backend/tests/test_custody_repository.py`**

```python
"""
Testes do custody_repository — mecânica da planilha de custódia (data/B3).

Nenhum teste toca a planilha real: B3_DIR aponta para tmp_path.

Sem LibreOffice:
  1. read_rows interpreta data, quantidade (inteira, truncada), números e texto
  2. find_files ignora ocultos, temporários, travas e pastas
  3. gravação exige exatamente um .xls e recusa planilha aberta no Calc
  4. rotação mantém só os CUSTODY_BACKUP_KEEP backups mais recentes
  5. restore_backup só restaura com o mesmo arquivo e o hash esperado
Com LibreOffice (pulados se indisponível):
  6. append_row de compra preserva células e fórmulas; data dd/mm/yy; H intocada
  7. append_row de venda grava o preço em H e o cabeçalho H1
  8. conferência reprovada deixa a planilha intacta, sem temporário nem backup
  9. append numa cópia da planilha real (pulado se ela não existir)
"""

import glob
import os
import shutil
from datetime import date

import pytest
import xlrd

from repositories import custody_repository
from tests.custody_fixtures import count_formula_records, make_custody_xls, needs_lo

REAL_B3_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "B3")


class _FakeSheet:
    def __init__(self, rows):
        self._rows = rows
        self.nrows = len(rows)

    def row_values(self, i):
        return self._rows[i]


class _FakeBook:
    datemode = 0

    def __init__(self, rows):
        self._sheet = _FakeSheet(rows)

    def sheet_by_index(self, i):
        return self._sheet


@pytest.fixture
def b3(tmp_path, monkeypatch):
    monkeypatch.setattr(custody_repository, "B3_DIR", str(tmp_path))
    return tmp_path


def _leftovers(d):
    return [n for n in os.listdir(str(d)) if n.endswith(".tmp") or n.startswith(".~lock")]


# ── leitura ────────────────────────────────────────────────────────

def test_read_rows_parses_columns(monkeypatch):
    monkeypatch.setattr(custody_repository.xlrd, "open_workbook", lambda path: _FakeBook([
        ["Data", "Corretora", "Ativo", "Qtd", "Preço médio", "Total investido", "Retorno"],
        [46120.0, " Inter ", " shul4 ", 1597.0, 4.89, 7809.33, 463.13],
        [46315.0, "Inter", "SHUL4", -50.0, 4.8964, -244.82, 0.0, 5.4],
        ["20/10/2026", "Inter", "TESOURO", 0.01, 176.8, 1.768, 0.0],
        ["", "", "VALE3", "n/d", "", "x", ""],
        ["Total"],
    ]))
    rows = custody_repository.read_rows("/fake/custodia.xls")
    assert rows[0] == {
        "row": 1, "date": date(2026, 4, 8), "broker": "Inter", "ticker": "SHUL4",
        "qty": 1597, "price": 4.89, "total": 7809.33, "retorno": 463.13, "sale_price": None,
    }
    assert (rows[1]["date"], rows[1]["qty"], rows[1]["sale_price"]) == (date(2026, 10, 20), -50, 5.4)
    assert (rows[2]["date"], rows[2]["qty"]) == (date(2026, 10, 20), 0)   # 0,01 trunca p/ 0
    assert rows[3]["qty"] is None and rows[3]["total"] is None and rows[3]["date"] is None
    assert rows[4]["ticker"] == "" and rows[4]["qty"] is None


def test_read_rows_without_file_is_empty(b3):
    assert custody_repository.read_rows() == []


def test_find_files_ignores_hidden_temp_and_dirs(b3):
    (b3 / "Custodia1$.xls").write_bytes(b"x")
    (b3 / ".Custodia1$.xls.abc.tmp").write_bytes(b"x")
    (b3 / ".~lock.Custodia1$.xls#").write_bytes(b"x")
    (b3 / "backups").mkdir()
    (b3 / "notas.txt").write_bytes(b"x")
    assert [os.path.basename(f) for f in custody_repository.find_files()] == ["Custodia1$.xls"]
    assert os.path.basename(custody_repository.find_file()) == "Custodia1$.xls"


# ── pré-condições de gravação ──────────────────────────────────────

def test_write_needs_a_file(b3):
    with pytest.raises(custody_repository.CustodyConflict, match="Nenhuma planilha"):
        custody_repository._single_file_for_write()


def test_write_refuses_two_files(b3):
    (b3 / "A.xls").write_bytes(b"x")
    (b3 / "B.xls").write_bytes(b"x")
    with pytest.raises(custody_repository.CustodyConflict, match="Há 2 planilhas"):
        custody_repository._single_file_for_write()


def test_write_refuses_xlsx(b3):
    (b3 / "Custodia.xlsx").write_bytes(b"x")
    with pytest.raises(custody_repository.CustodyConflict, match="só aceita planilha .xls"):
        custody_repository._single_file_for_write()


def test_write_refuses_file_open_in_libreoffice(b3):
    (b3 / "Custodia1$.xls").write_bytes(b"x")
    (b3 / ".~lock.Custodia1$.xls#").write_bytes(b"x")
    with pytest.raises(custody_repository.CustodyConflict, match="aberta no LibreOffice"):
        custody_repository._single_file_for_write()


def test_rotate_backups_keeps_most_recent(b3, monkeypatch):
    monkeypatch.setattr(custody_repository.rules, "CUSTODY_BACKUP_KEEP", 3)
    bdir = b3 / "backups"
    bdir.mkdir()
    for i in range(5):
        f = bdir / ("b%d.xls" % i)
        f.write_bytes(b"x")
        os.utime(str(f), (1000 + i, 1000 + i))
    custody_repository._rotate_backups()
    assert sorted(os.listdir(str(bdir))) == ["b2.xls", "b3.xls", "b4.xls"]


# ── desfazer ───────────────────────────────────────────────────────

def test_restore_backup_checks_file_and_hash(b3):
    path = b3 / "Custodia1$.xls"
    path.write_bytes(b"depois")
    backup = b3 / "backups" / "b.xls"
    backup.parent.mkdir()
    backup.write_bytes(b"antes")
    sha_depois = custody_repository.file_sha256(str(path))

    with pytest.raises(custody_repository.CustodyConflict, match="mudou"):
        custody_repository.restore_backup(str(backup), "0" * 64, "Custodia1$.xls")
    with pytest.raises(custody_repository.CustodyConflict, match="trocada"):
        custody_repository.restore_backup(str(backup), sha_depois, "Outra.xls")
    assert path.read_bytes() == b"depois"

    custody_repository.restore_backup(str(backup), sha_depois, "Custodia1$.xls")
    assert path.read_bytes() == b"antes"
    assert _leftovers(b3) == []


# ── gravação real pelo LibreOffice ─────────────────────────────────

@pytest.fixture
def custody(b3):
    path = b3 / "Custodia1775687144$.xls"   # mesmo nome (com $) da planilha real
    make_custody_xls(path)
    return path


@needs_lo
def test_append_buy_preserves_cells_and_formulas(custody):
    before = custody_repository._cells(str(custody))
    formulas = count_formula_records(custody)

    out = custody_repository.append_row({
        "date": date(2026, 10, 20), "broker": "Inter", "ticker": "SHUL4",
        "qty": 100, "price": 5.10, "sale_price": None})

    after = custody_repository._cells(str(custody))
    assert after[:len(before)] == before
    assert out["row"] == len(before)
    new = after[out["row"]]
    assert new[0][0] == xlrd.XL_CELL_DATE
    assert [v for (_t, v) in new[1:7]] == ["Inter", "SHUL4", 100.0, 5.1, 100 * 5.1, 0.0]
    assert len(new) == 7                                       # coluna H não foi criada
    assert count_formula_records(custody) == formulas + 1      # F nova também é fórmula
    book = xlrd.open_workbook(str(custody), formatting_info=True)
    sheet = book.sheet_by_index(0)

    def date_fmt(r):
        xf = book.xf_list[sheet.cell_xf_index(r, 0)]
        return book.format_map[xf.format_key].format_str.lower()

    assert date_fmt(out["row"]) == date_fmt(out["row"] - 1)    # herdou o formato da linha acima
    assert date_fmt(out["row"]).endswith("dd/mm/yy")
    assert os.path.isfile(out["backup"])
    assert out["sha256_after"] == custody_repository.file_sha256(str(custody))
    assert _leftovers(custody.parent) == []


@needs_lo
def test_append_sale_writes_sale_price_and_header(custody):
    pm = (7809.33 + 90 * 5.23 + 100 * 4.91) / 1787
    out = custody_repository.append_row({
        "date": date(2026, 10, 20), "broker": "Inter", "ticker": "SHUL4",
        "qty": -50, "price": pm, "sale_price": 5.40})

    after = custody_repository._cells(str(custody))
    assert after[0][7] == (xlrd.XL_CELL_TEXT, "Preço venda")
    row = after[out["row"]]
    assert row[3][1] == -50.0 and row[4][1] == pm and row[7][1] == 5.4
    assert abs(row[5][1] - (-50 * pm)) < 1e-9
    rows = custody_repository.read_rows(str(custody))
    assert rows[-1]["sale_price"] == 5.4 and rows[-1]["date"] == date(2026, 10, 20)


@needs_lo
def test_failed_verification_leaves_file_untouched(custody):
    original = custody.read_bytes()

    def reject(rows):
        raise custody_repository.CustodyWriteError("posição não confere")

    with pytest.raises(custody_repository.CustodyWriteError, match="não confere"):
        custody_repository.append_row({
            "date": date(2026, 10, 20), "broker": "Inter", "ticker": "SHUL4",
            "qty": 100, "price": 5.10, "sale_price": None}, verify=reject)
    assert custody.read_bytes() == original
    assert _leftovers(custody.parent) == []
    assert os.listdir(str(custody.parent / "backups")) == []


@needs_lo
def test_append_on_copy_of_real_custody(b3):
    real = sorted(glob.glob(os.path.join(REAL_B3_DIR, "*.xls")))
    if not real:
        pytest.skip("planilha real não encontrada")
    copy = b3 / os.path.basename(real[0])
    shutil.copyfile(real[0], str(copy))
    before = custody_repository._cells(str(copy))
    formulas = count_formula_records(copy)
    last = custody_repository.read_rows(str(copy))[-1]

    custody_repository.append_row({
        "date": date.today(), "broker": last["broker"], "ticker": last["ticker"],
        "qty": 1, "price": 1.0, "sale_price": None})

    assert custody_repository._cells(str(copy))[:len(before)] == before
    assert count_formula_records(copy) == formulas + 1
```

- [ ] **Step 3: Rodar e ver falhar**

Run: `cd src/backend && python3 -m pytest tests/test_custody_repository.py -q`
Expected: erro de coleta `ImportError: cannot import name 'custody_repository' from 'repositories'`.

- [ ] **Step 4: Constantes em `src/backend/config/rules.py`**

Trocar:

```python
SWING_DARF_WARN_RATIO    = 0.9      # alerta a partir de 90% do limite (R$ 18.000)
```

por:

```python
SWING_DARF_WARN_RATIO    = 0.9      # alerta a partir de 90% do limite (R$ 18.000)

# --- Carteira: operações ± (compra/venda) gravadas na planilha de custódia ---
CUSTODY_BACKUP_KEEP        = 30    # backups da planilha mantidos em data/B3/backups/
CUSTODY_LO_TIMEOUT_SECONDS = 60    # tempo máximo do LibreOffice headless por gravação
CUSTODY_FLOAT_TOLERANCE    = 1e-6  # tolerância (R$) na conferência pós-gravação
```

- [ ] **Step 5: Criar `src/backend/repositories/custody_repository.py`**

```python
"""
Repositório da planilha de custódia da B3 (data/B3/Custodia*.xls).

Só mecânica de arquivo — não conhece a regra do preço médio:
  - localizar a planilha (a leitura aceita o primeiro arquivo; gravar e
    desfazer exigem exatamente um);
  - ler as linhas A–H com xlrd;
  - anexar UMA linha pelo LibreOffice headless (python3-uno), com backup,
    conferência e troca atômica;
  - restaurar um backup (desfazer), só se o arquivo não mudou desde então.

A planilha tem fórmulas (=D*E na coluna F) que o xlrd não enxerga — ele só lê o
valor em cache. Por isso a gravação NÃO usa xlrd→xlwt/xlutils (as fórmulas
virariam números fixos): quem regrava o .xls é o próprio LibreOffice, como
quando o usuário salva no Calc.
"""

import hashlib
import math
import os
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import date, datetime
from typing import Callable, List, Optional

import xlrd

from config import rules

B3_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "B3")
BACKUP_SUBDIR     = "backups"
SALE_PRICE_HEADER = "Preço venda"
LO_FILTER         = "MS Excel 97"

# Colunas (0-based) da aba de custódia
COL_DATE, COL_BROKER, COL_TICKER, COL_QTY, COL_PRICE, COL_TOTAL, COL_RETORNO, COL_SALE = range(8)

_EMPTY_TYPES = (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK)

_write_lock = threading.Lock()


class CustodyConflict(Exception):
    """Gravação recusada por um estado que o usuário resolve: planilha aberta no
    Calc, mais de um arquivo, formato errado, planilha alterada desde a operação."""


class CustodyWriteError(Exception):
    """Falha ao gravar (LibreOffice ausente ou travado, conferência reprovada).
    A planilha original não é alterada."""


# ---------------------------------------------------------------------------
# Localização e leitura
# ---------------------------------------------------------------------------

def find_files() -> List[str]:
    """Planilhas .xls/.xlsx em B3_DIR (sem recursão, ignorando ocultos), por nome."""
    try:
        names = sorted(os.listdir(B3_DIR))
    except FileNotFoundError:
        return []
    return [
        os.path.join(B3_DIR, n) for n in names
        if not n.startswith(".")
        and n.lower().endswith((".xls", ".xlsx"))
        and os.path.isfile(os.path.join(B3_DIR, n))
    ]


def find_file() -> Optional[str]:
    """Primeira planilha de custódia (regra de leitura, igual à de antes)."""
    files = find_files()
    return files[0] if files else None


def _num(v) -> Optional[float]:
    if isinstance(v, bool) or v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _qty(v) -> Optional[int]:
    """Quantidade inteira, truncada como antes (0,01 de Tesouro vira 0 e é ignorada)."""
    f = _num(v)
    return int(f) if f is not None else None


def _to_date(v, datemode) -> Optional[date]:
    if isinstance(v, float) and v > 0:      # o xlrd devolve datas como serial float
        try:
            return xlrd.xldate.xldate_as_datetime(v, datemode).date()
        except Exception:
            return None
    if isinstance(v, str):
        for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
            try:
                return datetime.strptime(v.strip(), fmt).date()
            except ValueError:
                continue
    return None


def _cell(row, i):
    return row[i] if i < len(row) else ""


def read_rows(path: Optional[str] = None) -> List[dict]:
    """
    Linhas de dados (sem o cabeçalho) da 1ª aba, já interpretadas:
      {row, date, broker, ticker, qty, price, total, retorno, sale_price}
    `row` é o índice 0-based na aba. Campo ilegível vem como None e linha curta
    ou sem ticker vem com ticker "" — quem decide se a linha vale é o
    portfolio_service. Sem arquivo, devolve []; arquivo que não abre levanta.
    """
    path = path or find_file()
    if not path:
        return []
    book = xlrd.open_workbook(path)
    sh = book.sheet_by_index(0)
    datemode = getattr(book, "datemode", 0)
    out = []
    for i in range(1, sh.nrows):
        r = sh.row_values(i)
        out.append({
            "row":        i,
            "date":       _to_date(_cell(r, COL_DATE), datemode),
            "broker":     str(_cell(r, COL_BROKER)).strip(),
            "ticker":     str(_cell(r, COL_TICKER)).strip().upper(),
            "qty":        _qty(_cell(r, COL_QTY)),
            "price":      _num(_cell(r, COL_PRICE)),
            "total":      _num(_cell(r, COL_TOTAL)),
            "retorno":    _num(_cell(r, COL_RETORNO)),
            "sale_price": _num(_cell(r, COL_SALE)),
        })
    return out


# ---------------------------------------------------------------------------
# Pré-condições, backup e utilitários de gravação
# ---------------------------------------------------------------------------

def lock_file_path(path: str) -> str:
    """Trava que o LibreOffice cria ao abrir a planilha para edição."""
    return os.path.join(os.path.dirname(path), ".~lock." + os.path.basename(path) + "#")


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _single_file_for_write() -> str:
    files = find_files()
    if not files:
        raise CustodyConflict("Nenhuma planilha de custódia em data/B3/.")
    if len(files) > 1:
        raise CustodyConflict(
            "Há %d planilhas em data/B3/ (%s). Deixe só uma para o app gravar."
            % (len(files), ", ".join(os.path.basename(f) for f in files)))
    path = files[0]
    if not path.lower().endswith(".xls"):
        raise CustodyConflict(
            "A gravação só aceita planilha .xls (arquivo: %s)." % os.path.basename(path))
    if os.path.exists(lock_file_path(path)):
        raise CustodyConflict(
            "A planilha está aberta no LibreOffice. Feche-a no Calc e tente de novo "
            "(senão, ao salvar no Calc, a operação gravada pelo app seria apagada). "
            "Se o Calc não estiver aberto, apague o arquivo %s em data/B3/."
            % os.path.basename(lock_file_path(path)))
    return path


def _tmp_beside(path: str) -> str:
    """Temporário no mesmo diretório (os.replace atômico), com sufixo .tmp para o
    leitor nunca confundi-lo com a planilha."""
    fd, tmp = tempfile.mkstemp(
        dir=os.path.dirname(path), prefix="." + os.path.basename(path) + ".", suffix=".tmp")
    os.close(fd)
    return tmp


def _unlink_quiet(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


def _make_backup(path: str) -> str:
    bdir = os.path.join(B3_DIR, BACKUP_SUBDIR)
    os.makedirs(bdir, exist_ok=True)
    stem, ext = os.path.splitext(os.path.basename(path))
    dst = os.path.join(bdir, "%s.%s%s" % (stem, datetime.now().strftime("%Y%m%d-%H%M%S-%f"), ext))
    shutil.copyfile(path, dst)   # copyfile (não copy2): mtime = hora do backup, usado na rotação
    return dst


def _rotate_backups() -> None:
    """Mantém só os CUSTODY_BACKUP_KEEP backups mais recentes."""
    bdir = os.path.join(B3_DIR, BACKUP_SUBDIR)
    try:
        names = os.listdir(bdir)
    except FileNotFoundError:
        return
    files = [os.path.join(bdir, n) for n in names if os.path.isfile(os.path.join(bdir, n))]
    files.sort(key=os.path.getmtime, reverse=True)
    for old in files[rules.CUSTODY_BACKUP_KEEP:]:
        _unlink_quiet(old)


def _cells(path: str) -> List[list]:
    """(tipo, valor) de todas as células da 1ª aba, linha a linha (para conferência)."""
    sh = xlrd.open_workbook(path).sheet_by_index(0)
    return [[(sh.cell_type(r, c), sh.cell_value(r, c)) for c in range(sh.ncols)]
            for r in range(sh.nrows)]


def _a1(r: int, c: int) -> str:
    return "%s%d" % (chr(ord("A") + c), r + 1)


# ---------------------------------------------------------------------------
# LibreOffice headless
# ---------------------------------------------------------------------------

def _run_in_soffice(work: Callable, timeout: float):
    """
    Sobe um LibreOffice headless descartável (perfil próprio num diretório
    temporário), roda work(desktop, uno, make_prop) numa thread com timeout e
    encerra o processo. Devolve o retorno de work. Levanta CustodyWriteError se o
    LibreOffice faltar, travar ou falhar; CustodyConflict/CustodyWriteError
    levantados pelo próprio work passam direto.
    """
    try:
        import uno
        from com.sun.star.beans import PropertyValue
        from com.sun.star.connection import NoConnectException
    except ImportError:
        raise CustodyWriteError("LibreOffice (python3-uno) não está disponível neste Python.")
    soffice = shutil.which("soffice")
    if not soffice:
        raise CustodyWriteError("LibreOffice (soffice) não encontrado no PATH.")

    def make_prop(name, value):
        p = PropertyValue()
        p.Name = name
        p.Value = value
        return p

    profile = tempfile.mkdtemp(prefix="yf_lo_profile_")
    pipe = "yf_custody_%d_%d" % (os.getpid(), int(time.time() * 1000000))
    proc = subprocess.Popen(
        [soffice, "-env:UserInstallation=" + uno.systemPathToFileUrl(profile),
         "--headless", "--invisible", "--nologo", "--norestore", "--nodefault",
         "--accept=pipe,name=%s;urp;" % pipe],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    result = {}

    def _target():
        try:
            local = uno.getComponentContext()
            resolver = local.ServiceManager.createInstanceWithContext(
                "com.sun.star.bridge.UnoUrlResolver", local)
            ctx = None
            while ctx is None:
                try:
                    ctx = resolver.resolve(
                        "uno:pipe,name=%s;urp;StarOffice.ComponentContext" % pipe)
                except NoConnectException:
                    if proc.poll() is not None:
                        raise
                    time.sleep(0.1)
            desktop = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
            try:
                result["value"] = work(desktop, uno, make_prop)
            finally:
                try:
                    desktop.terminate()
                except Exception:
                    pass
        except Exception as e:   # noqa: BLE001 — repassado à thread principal
            result["error"] = e

    t = threading.Thread(target=_target, daemon=True)
    t.start()
    t.join(timeout)
    timed_out = t.is_alive()
    if timed_out:
        proc.kill()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    t.join(5)
    shutil.rmtree(profile, ignore_errors=True)

    if timed_out:
        raise CustodyWriteError("LibreOffice não respondeu em %ds." % timeout)
    err = result.get("error")
    if isinstance(err, (CustodyConflict, CustodyWriteError)):
        raise err
    if err is not None:
        raise CustodyWriteError("Falha no LibreOffice: %s %s" % (type(err).__name__, err))
    return result.get("value")


def _lo_append_work(src_copy: str, dst: str, values: dict, new_index: int) -> Callable:
    """Trabalho UNO: abre a cópia de trabalho, anexa a linha e salva como .xls em dst."""
    def work(desktop, uno, make_prop):
        doc = desktop.loadComponentFromURL(
            uno.systemPathToFileUrl(src_copy), "_blank", 0, (make_prop("Hidden", True),))
        try:
            sheet = doc.Sheets.getByIndex(0)
            for c in range(COL_SALE + 1):
                if sheet.getCellByPosition(c, new_index).getType().value != "EMPTY":
                    raise CustodyWriteError(
                        "a linha %d da planilha não está vazia" % (new_index + 1))
            if new_index > 1:
                # formatação (data dd/mm/yy etc.) copiada da última linha de dados, A–G
                src_range = sheet.getCellRangeByPosition(
                    COL_DATE, new_index - 1, COL_RETORNO, new_index - 1).getRangeAddress()
                sheet.copyRange(sheet.getCellByPosition(COL_DATE, new_index).getCellAddress(), src_range)
            null = doc.NullDate
            serial = (values["date"] - date(null.Year, null.Month, null.Day)).days
            n = new_index + 1   # número da linha como no Calc (1-based)
            sheet.getCellByPosition(COL_DATE, new_index).setValue(serial)
            sheet.getCellByPosition(COL_BROKER, new_index).setString(values["broker"])
            sheet.getCellByPosition(COL_TICKER, new_index).setString(values["ticker"])
            sheet.getCellByPosition(COL_QTY, new_index).setValue(values["qty"])
            sheet.getCellByPosition(COL_PRICE, new_index).setValue(values["price"])
            sheet.getCellByPosition(COL_TOTAL, new_index).setFormula("=D%d*E%d" % (n, n))
            sheet.getCellByPosition(COL_RETORNO, new_index).setValue(0)
            if values.get("sale_price") is not None:
                header = sheet.getCellByPosition(COL_SALE, 0)
                if header.getString() not in ("", SALE_PRICE_HEADER):
                    raise CustodyConflict(
                        "A coluna H da planilha já é usada (cabeçalho '%s')." % header.getString())
                header.setString(SALE_PRICE_HEADER)
                sheet.getCellByPosition(COL_SALE, new_index).setValue(values["sale_price"])
            doc.calculateAll()
            doc.storeToURL(uno.systemPathToFileUrl(dst),
                           (make_prop("FilterName", LO_FILTER), make_prop("Overwrite", True)))
        finally:
            doc.close(True)
    return work


# ---------------------------------------------------------------------------
# Conferência do arquivo gravado
# ---------------------------------------------------------------------------

def _verify_append(before: List[list], tmp: str, values: dict, new_index: int) -> None:
    """Confere o temporário gravado pelo LibreOffice contra o original."""
    book = xlrd.open_workbook(tmp)
    sh = book.sheet_by_index(0)
    if sh.nrows != len(before) + 1:
        raise CustodyWriteError(
            "conferência: esperava %d linhas, veio %d" % (len(before) + 1, sh.nrows))
    old_ncols = len(before[0]) if before else 0
    for r, row in enumerate(before):
        for c, cell in enumerate(row):
            if (sh.cell_type(r, c), sh.cell_value(r, c)) != cell:
                raise CustodyWriteError("conferência: a célula %s mudou" % _a1(r, c))
        for c in range(old_ncols, sh.ncols):
            if r == 0 and c == COL_SALE:
                continue   # cabeçalho "Preço venda", conferido abaixo
            if sh.cell_type(r, c) not in _EMPTY_TYPES:
                raise CustodyWriteError("conferência: a célula %s apareceu preenchida" % _a1(r, c))

    r = new_index
    qty, price = float(values["qty"]), float(values["price"])
    sale = values.get("sale_price")

    def typ(c):
        return sh.cell_type(r, c) if c < sh.ncols else xlrd.XL_CELL_EMPTY

    def val(c):
        return sh.cell_value(r, c) if c < sh.ncols else ""

    checks = [
        (typ(COL_DATE) == xlrd.XL_CELL_DATE
         and xlrd.xldate.xldate_as_datetime(val(COL_DATE), book.datemode).date() == values["date"],
         "a data"),
        (val(COL_BROKER) == values["broker"], "a corretora"),
        (val(COL_TICKER) == values["ticker"], "o ativo"),
        (typ(COL_QTY) == xlrd.XL_CELL_NUMBER and val(COL_QTY) == qty, "a quantidade"),
        (typ(COL_PRICE) == xlrd.XL_CELL_NUMBER and val(COL_PRICE) == price, "o preço"),
        (typ(COL_TOTAL) == xlrd.XL_CELL_NUMBER
         and abs(val(COL_TOTAL) - qty * price) <= rules.CUSTODY_FLOAT_TOLERANCE, "o total"),
        (typ(COL_RETORNO) == xlrd.XL_CELL_NUMBER and val(COL_RETORNO) == 0, "o retorno"),
    ]
    if sale is None:
        checks.append((typ(COL_SALE) in _EMPTY_TYPES, "o preço de venda (vazio)"))
        if old_ncols <= COL_SALE and sh.ncols > COL_SALE:
            checks.append((sh.cell_type(0, COL_SALE) in _EMPTY_TYPES, "o cabeçalho H1"))
    else:
        checks.append((typ(COL_SALE) == xlrd.XL_CELL_NUMBER and val(COL_SALE) == float(sale),
                       "o preço de venda"))
        checks.append((sh.cell_value(0, COL_SALE) == SALE_PRICE_HEADER, "o cabeçalho H1"))
    for ok, what in checks:
        if not ok:
            raise CustodyWriteError("conferência: %s da linha nova não confere" % what)


# ---------------------------------------------------------------------------
# Gravação e desfazer
# ---------------------------------------------------------------------------

def append_row(values: dict, verify: Optional[Callable[[List[dict]], None]] = None) -> dict:
    """
    Anexa UMA linha à planilha de custódia.

    values: {date: date, broker: str, ticker: str, qty: int (negativo na venda),
             price: float, sale_price: float | None}
    A coluna F vira a fórmula =Dn*En e G = 0; H recebe sale_price (só na venda).
    verify(linhas_lidas_do_temporário) é a conferência de negócio do chamador e
    deve levantar exceção se a posição não for a esperada.

    Devolve {file, row, backup, sha256_after}. Em qualquer falha a planilha
    original fica intacta e o temporário/backup são descartados.
    """
    with _write_lock:
        path = _single_file_for_write()
        before = _cells(path)
        if values.get("sale_price") is not None and before and len(before[0]) > COL_SALE:
            h1 = before[0][COL_SALE][1]
            if h1 not in ("", SALE_PRICE_HEADER):
                raise CustodyConflict(
                    "A coluna H da planilha já é usada (cabeçalho '%s'); o app grava o "
                    "preço de venda nela." % h1)
        new_index = len(before)
        backup = _make_backup(path)
        workdir = tempfile.mkdtemp(prefix="yf_custody_")
        tmp = _tmp_beside(path)
        try:
            # o LibreOffice abre uma cópia fora de data/B3/ — a trava .~lock dele não
            # pode aparecer ao lado da planilha real
            work_copy = os.path.join(workdir, os.path.basename(path))
            shutil.copyfile(path, work_copy)
            _run_in_soffice(_lo_append_work(work_copy, tmp, values, new_index),
                            rules.CUSTODY_LO_TIMEOUT_SECONDS)
            _verify_append(before, tmp, values, new_index)
            if verify is not None:
                verify(read_rows(tmp))
            sha = file_sha256(tmp)
            os.replace(tmp, path)
        except Exception:
            _unlink_quiet(tmp)
            _unlink_quiet(backup)
            raise
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
        try:
            _rotate_backups()
        except OSError:
            pass
        return {"file": os.path.basename(path), "row": new_index,
                "backup": backup, "sha256_after": sha}


def restore_backup(backup: str, expected_sha: str, expected_file: str) -> str:
    """
    Desfazer: volta a planilha ao conteúdo do backup, só se o arquivo atual é
    exatamente o que o app deixou (mesmo nome e mesmo hash) — senão houve edição
    manual ou reexportação depois. Devolve o sha256 do arquivo restaurado.
    """
    with _write_lock:
        path = _single_file_for_write()
        if os.path.basename(path) != expected_file:
            raise CustodyConflict("A planilha de custódia foi trocada depois dessa operação.")
        if file_sha256(path) != expected_sha:
            raise CustodyConflict(
                "A planilha mudou depois dessa operação; não dá para desfazer automaticamente.")
        if not os.path.isfile(backup):
            raise CustodyConflict("O backup dessa operação não existe mais.")
        tmp = _tmp_beside(path)
        try:
            shutil.copyfile(backup, tmp)
            os.replace(tmp, path)
        except Exception:
            _unlink_quiet(tmp)
            raise
        return file_sha256(path)
```

- [ ] **Step 6: Rodar e ver passar**

Run: `cd src/backend && python3 -m pytest tests/test_custody_repository.py -q`
Expected: `13 passed` (~10 s; os 4 testes com LibreOffice gravam só em `tmp_path`). Sem LibreOffice/`python3-uno` seriam `9 passed, 4 skipped`.

- [ ] **Step 7: Conferir que a planilha real não foi tocada**

Run: `sha256sum -c "$SCRATCH/custodia_real.sha256"`
Expected: `OK`.

- [ ] **Step 8: Commit**

```bash
git add src/backend/config/rules.py src/backend/repositories/custody_repository.py \
        src/backend/tests/custody_fixtures.py src/backend/tests/test_custody_repository.py
git commit -m "feat(carteira): custody_repository — leitura e gravação da custódia via LibreOffice"
```

---

### Task 2: `portfolio_service` — consolidação única com vendas

**Files:**
- Modify: `src/backend/services/portfolio_service.py`
- Create: `src/backend/tests/test_portfolio_consolidation.py`
- Modify: `src/backend/tests/test_portfolio_tickers.py`

- [ ] **Step 1: Escrever `src/backend/tests/test_portfolio_consolidation.py`**

```python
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
```

- [ ] **Step 2: Apontar `test_portfolio_tickers.py` para o novo ponto de leitura** (mesmos cenários)

Trocar a linha de import:

```python
from services import portfolio_service
```

por:

```python
from repositories import custody_repository
from services import portfolio_service
```

Em `_patch_b3`, trocar:

```python
    monkeypatch.setattr(portfolio_service, "_find_b3_file", lambda: "/fake/custodia.xls")
    monkeypatch.setattr(portfolio_service.xlrd, "open_workbook", lambda path: _FakeBook(rows))
```

por:

```python
    monkeypatch.setattr(custody_repository, "find_file", lambda: "/fake/custodia.xls")
    monkeypatch.setattr(custody_repository.xlrd, "open_workbook", lambda path: _FakeBook(rows))
```

E trocar **as duas** ocorrências (Edit com `replace_all`) de:

```python
    monkeypatch.setattr(portfolio_service, "_find_b3_file", lambda: None)
```

por:

```python
    monkeypatch.setattr(custody_repository, "find_file", lambda: None)
```

- [ ] **Step 3: Rodar e ver falhar**

Run: `cd src/backend && python3 -m pytest tests/test_portfolio_consolidation.py tests/test_portfolio_tickers.py -q`
Expected: `ImportError: cannot import name 'consolidate' from 'services.portfolio_service'`.

- [ ] **Step 4: Imports — trocar `xlrd`/`_find_b3_file` pelo repositório**

Em `src/backend/services/portfolio_service.py`, trocar:

```python
import xlrd
import yfinance as yf

from repositories import stock_repository as repo
from services.price_service import PriceService
from services import valuation_calculator
from services.decision_service import _calc_unified_rank, _calc_zone, _safe_float
import json as _json

B3_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "B3")


def _find_b3_file() -> Optional[str]:
    """Retorna o primeiro arquivo .xls/.xlsx encontrado na pasta B3."""
    try:
        for fname in os.listdir(B3_DIR):
            if fname.lower().endswith(".xls") or fname.lower().endswith(".xlsx"):
                return os.path.join(B3_DIR, fname)
    except FileNotFoundError:
        pass
    return None
```

por:

```python
import yfinance as yf

from repositories import custody_repository
from repositories import stock_repository as repo
from services.price_service import PriceService
from services import valuation_calculator
from services.decision_service import _calc_unified_rank, _calc_zone, _safe_float
import json as _json
```

- [ ] **Step 5: `consolidate()` no lugar de `_custody_rows()`; leitores leves usam a consolidação**

Trocar o bloco inteiro de `def _custody_rows() -> list:` até o `return out` final de `load_avg_prices()` (o texto atual começa com `def _custody_rows() -> list:` e termina com `        out[ticker] = round(pm, 2)\n    return out`) por:

```python
def consolidate(rows: list) -> dict:
    """
    Consolida as linhas da custódia por ticker — fonte única do preço médio,
    usada por load(), load_tickers(), load_avg_prices() e pelas operações ±.

    Cada linha é um lançamento: compra (Qtd > 0) ou venda (Qtd < 0, com
    Total = −qtd × PM do momento). Por ticker:
        qtd       = Σ Qtd          total_inv = Σ Total        retorno = Σ Retorno
        preco_medio = total_inv ÷ qtd   (consolidado entre corretoras, por CPF)
        brokers   = {corretora: Σ Qtd} — só as com saldo > 0
    Linha válida: ticker, Qtd ≠ 0 e Total legível; Retorno ilegível conta 0.
    Ticker com qtd ≤ 0 (vendido por inteiro) fica de fora.
    """
    acc: dict = {}
    for r in rows:
        ticker = r.get("ticker")
        qtd    = r.get("qty")
        total  = r.get("total")
        if not ticker or not qtd or total is None:
            continue
        d = acc.setdefault(ticker, {"qtd": 0, "total_inv": 0.0, "retorno": 0.0, "brokers": {}})
        d["qtd"]       += qtd
        d["total_inv"] += total
        d["retorno"]   += r.get("retorno") or 0.0
        broker = r.get("broker") or ""
        d["brokers"][broker] = d["brokers"].get(broker, 0) + qtd

    out = {}
    for ticker, d in acc.items():
        if d["qtd"] <= 0:
            continue
        d["preco_medio"] = d["total_inv"] / d["qtd"]
        d["brokers"] = {b: q for b, q in d["brokers"].items() if q > 0}
        out[ticker] = d
    return out


def _consolidated() -> dict:
    """Posições consolidadas da custódia; sem arquivo ou com erro de leitura, {}."""
    path = custody_repository.find_file()
    if not path:
        return {}
    try:
        return consolidate(custody_repository.read_rows(path))
    except Exception:
        return {}


def load_tickers() -> list:
    """
    Lista leve dos tickers em custódia (quantidade > 0), sem buscar preços nem
    cruzar valuations. Usada pelo Screening para destacar as linhas da carteira.
    """
    return sorted(_consolidated())


def load_avg_prices() -> dict:
    """
    Preço médio por ticker em custódia { ticker: pm }, sem buscar preços.
    Usado pelo modal de detalhe para plotar a linha de PM no gráfico de preço.
    Mesma consolidação de load(); posição com PM zerado é ignorada.
    """
    return {
        ticker: round(d["preco_medio"], 2)
        for ticker, d in _consolidated().items()
        if d["preco_medio"] > 0
    }
```

- [ ] **Step 6: `load()` — leitura via repositório**

Trocar:

```python
    - FIIs e outros ativos fora do screening → retornados separadamente em "fiis"
    """
    b3_file = _find_b3_file()
    if not b3_file:
        return {"summary": {}, "positions": [], "error": "Arquivo B3 não encontrado"}

    try:
        wb = xlrd.open_workbook(b3_file)
        sh = wb.sheet_by_index(0)
    except Exception as e:
        return {"summary": {}, "positions": [], "error": str(e)}
```

por:

```python
    - FIIs e outros ativos fora do screening → retornados separadamente em "fiis"
    - Cada posição traz `brokers` {corretora: qtd}; o topo traz `known_brokers`
    """
    b3_file = custody_repository.find_file()
    if not b3_file:
        return {"summary": {}, "positions": [], "error": "Arquivo B3 não encontrado"}

    try:
        custody_rows = custody_repository.read_rows(b3_file)
    except Exception as e:
        return {"summary": {}, "positions": [], "error": str(e)}
```

- [ ] **Step 7: `load()` — consolidação única no lugar dos dois laços**

Trocar o trecho que vai de `    # ── Ler linhas válidas da planilha ─────────────────────────────` até o fim da montagem de `fii_list` (as linhas `    fii_list = [`, `        (t, d["qtd"], d["preco_medio"], d["total_inv"], d["retorno"])`, `        for t, d in fii_consolidated.items()`, `    ]`) por:

```python
    # ── Consolidar a custódia (compras + vendas, todas as corretoras) ──
    consolidated  = consolidate(custody_rows)
    known_brokers = sorted({r["broker"] for r in custody_rows if r["broker"]})

    # ── Separar Ações × FIIs ───────────────────────────────────────
    rows     = []
    fii_list = []
    for ticker, d in consolidated.items():
        val = all_valuations.get(ticker)
        if val is None and ticker not in known_tickers:
            fii_list.append((ticker, d["qtd"], d["preco_medio"], d["total_inv"], d["retorno"]))
        else:
            rows.append((ticker, d["qtd"], d["preco_medio"], d["total_inv"], d["retorno"], val))
```

- [ ] **Step 8: `brokers` nas posições e `known_brokers` no retorno**

Trocar:

```python
        position["price_unavailable"] = ticker in price_unavailable
        positions.append(position)
```

por:

```python
        position["price_unavailable"] = ticker in price_unavailable
        position["brokers"] = consolidated[ticker]["brokers"]
        positions.append(position)
```

Trocar (dict dos FIIs):

```python
            "price_unavailable": ticker in price_unavailable,
        })
```

por:

```python
            "price_unavailable": ticker in price_unavailable,
            "brokers":         consolidated[ticker]["brokers"],
        })
```

Trocar (retorno de `load()`):

```python
        "fiis_summary":  fiis_summary,
    }
```

por:

```python
        "fiis_summary":  fiis_summary,
        "known_brokers": known_brokers,
    }
```

- [ ] **Step 9: Rodar e ver passar**

Run: `cd src/backend && python3 -m pytest tests/test_portfolio_consolidation.py tests/test_portfolio_tickers.py tests/test_portfolio_price_derived.py -q`
Expected: `28 passed`.

- [ ] **Step 10: Paridade com o código antigo na planilha real (cópias, rede desligada)**

Salvar `$SCRATCH/parity_load.py`:

```python
"""
Paridade: roda portfolio_service.load()/load_tickers()/load_avg_prices() de um
backend (passado em argv[1]) com rede desligada e imprime JSON canônico.
Uso: python3 parity_load.py <backend_dir> <out.json>
"""
import json
import sys

backend = sys.argv[1]
sys.path.insert(0, backend)

from services import price_service                     # noqa: E402
price_service.PriceService.needs_update = lambda self, t: False

import yfinance                                        # noqa: E402


class _NoNet:
    def __init__(self, *a, **k):
        raise RuntimeError("rede desligada no teste de paridade")


yfinance.Ticker = _NoNet

from services import portfolio_service                 # noqa: E402

portfolio_service.yf.Ticker = _NoNet

out = {
    "load": portfolio_service.load(),
    "tickers": portfolio_service.load_tickers(),
    "avg_prices": portfolio_service.load_avg_prices(),
}
for p in out["load"].get("positions", []) + out["load"].get("fiis", []):
    p.pop("brokers", None)
out["load"].pop("known_brokers", None)
with open(sys.argv[2], "w") as f:
    json.dump(out, f, indent=1, sort_keys=True, ensure_ascii=False)
print("ok", len(out["load"].get("positions", [])), "acoes", len(out["load"].get("fiis", [])), "fiis")
```

Rodar (as duas cópias saem do mesmo instante → mesmos dados):

```bash
rm -rf "$SCRATCH/parity" && mkdir -p "$SCRATCH/parity"
cp -r src/backend "$SCRATCH/parity/new" && cp -r src/backend "$SCRATCH/parity/old"
git show HEAD:src/backend/services/portfolio_service.py > "$SCRATCH/parity/old/services/portfolio_service.py"
python3 "$SCRATCH/parity_load.py" "$SCRATCH/parity/old" "$SCRATCH/parity/old.json"
python3 "$SCRATCH/parity_load.py" "$SCRATCH/parity/new" "$SCRATCH/parity/new.json"
diff "$SCRATCH/parity/old.json" "$SCRATCH/parity/new.json" && echo "PARIDADE: idêntico"
```

Expected: duas linhas `ok N acoes M fiis` iguais e `PARIDADE: idêntico` (validado em 2026-10-20: 18 ações, 11 FIIs). Qualquer diff é bug — parar e investigar.

- [ ] **Step 11: Commit**

```bash
git add src/backend/services/portfolio_service.py \
        src/backend/tests/test_portfolio_consolidation.py src/backend/tests/test_portfolio_tickers.py
git commit -m "refactor(carteira): consolidate() como fonte única do PM, com vendas e corretoras"
```

---

### Task 3: Diário + `portfolio_operations_service`

**Files:**
- Modify: `src/backend/repositories/stock_repository.py`
- Create: `src/backend/services/portfolio_operations_service.py`
- Test: `src/backend/tests/test_portfolio_operations_service.py`

- [ ] **Step 1: Escrever `src/backend/tests/test_portfolio_operations_service.py`**

```python
"""
Testes do portfolio_operations_service — botão ± da Carteira.

Cobertura:
  1. prévia de compra: PM ponderado (exemplo SHUL4 da spec)
  2. prévia de venda: PM mantido, investido cai qtd × PM, lucro realizado
  3. exemplo da spec: compra 100 a 5,10 e depois venda 50 a 5,40
  4. venda total → ZERA_POSICAO
  5. validações de entrada (lado, ticker, qtd inteira ≥ 1, preço > 0, data, corretora)
  6. ticker fora da carteira; venda acima do saldo da corretora
  7. ordem cronológica (venda antes de operação existente; compra antes de venda)
  8. apply grava a linha planejada, confere a posição e registra o diário
  9. conferência reprovada → erro e diário intocado; falha no diário → SEM_DIARIO
 10. last_operation / undo_last: hash ok desfaz e encadeia; hash diferente recusa
 11. ponta a ponta com LibreOffice: vende, confere a planilha e desfaz
"""

import hashlib
from datetime import date

import pytest

from repositories import custody_repository
from repositories import stock_repository as repo
from services import portfolio_operations_service as ops_svc
from services.portfolio_service import consolidate
from tests.custody_fixtures import make_custody_xls, needs_lo

TODAY = date(2026, 10, 20)


def _row(i, d, broker, ticker, qty, total, sale=None):
    return {"row": i, "date": d, "broker": broker, "ticker": ticker, "qty": qty,
            "price": None, "total": total, "retorno": 0.0, "sale_price": sale}


def _base_rows():
    abr8 = date(2026, 4, 8)
    return [
        _row(1, abr8, "Inter",     "SHUL4", 1597, 7809.33),
        _row(2, abr8, "Banco BTG", "SHUL4",   90,  470.70),
        _row(3, abr8, "Inter",     "SHUL4",  100,  491.00),
        _row(4, abr8, "Inter",     "SHUL4",   34,  162.52),
        _row(5, abr8, "Inter",     "SHUL4",   90,  403.20),
        _row(6, abr8, "Inter",     "CMIG4",  226, 2910.88),
    ]


@pytest.fixture
def sheet(monkeypatch):
    """Planilha fake em memória: a lista devolvida pode ganhar linhas no teste."""
    rows = _base_rows()
    monkeypatch.setattr(custody_repository, "find_file", lambda: "/fake/Custodia.xls")
    monkeypatch.setattr(custody_repository, "read_rows", lambda path=None: list(rows))
    monkeypatch.setattr(ops_svc, "_today", lambda: TODAY)
    return rows


@pytest.fixture
def journal(tmp_path, monkeypatch):
    path = tmp_path / "portfolio_operations.json"
    monkeypatch.setitem(repo.PATHS, "portfolio_operations", str(path))
    return path


def _op(**kw):
    base = {"ticker": "SHUL4", "side": "buy", "qty": 100, "price": 5.10,
            "date": "2026-10-20", "broker": "Inter"}
    base.update(kw)
    return base


SHUL4_TOTAL = 7809.33 + 470.70 + 491.00 + 162.52 + 403.20   # 9336.75 em 1911 ações


# ── prévia ─────────────────────────────────────────────────────────

def test_preview_buy_weighted_pm(sheet):
    res = ops_svc.preview(_op())
    assert res["before"] == {"qtd": 1911, "preco_medio": round(SHUL4_TOTAL / 1911, 6), "total_inv": 9336.75}
    assert res["after"] == {"qtd": 2011, "preco_medio": 4.896445, "total_inv": 9846.75}
    assert res["realized"] is None and res["warnings"] == []
    assert res["row"] == {"date": "2026-10-20", "broker": "Inter", "ticker": "SHUL4",
                          "qty": 100, "price": 5.1, "sale_price": None}


def test_preview_sell_keeps_pm_and_reports_realized(sheet):
    res = ops_svc.preview(_op(side="sell", qty=50, price=5.40))
    pm = SHUL4_TOTAL / 1911
    assert res["after"]["qtd"] == 1861
    assert res["after"]["preco_medio"] == res["before"]["preco_medio"] == round(pm, 6)
    assert res["after"]["total_inv"] == round(SHUL4_TOTAL - 50 * pm, 2)
    assert res["realized"] == round((5.40 - pm) * 50, 2)
    assert res["row"]["qty"] == -50 and res["row"]["sale_price"] == 5.4
    assert abs(res["row"]["price"] - pm) < 1e-12           # PM em precisão total


def test_spec_example_buy_then_sell(sheet):
    sheet.append(_row(7, TODAY, "Inter", "SHUL4", 100, 510.0))   # a compra já gravada
    res = ops_svc.preview(_op(side="sell", qty=50, price=5.40))
    assert res["before"]["preco_medio"] == 4.896445
    assert res["after"] == {"qtd": 1961, "preco_medio": 4.896445, "total_inv": 9601.93}
    assert res["realized"] == 25.18


def test_full_sale_zeroes_position(sheet):
    res = ops_svc.preview(_op(ticker="CMIG4", side="sell", qty=226, price=13.0))
    assert res["after"] == {"qtd": 0, "preco_medio": None, "total_inv": 0.0}
    assert res["warnings"] == ["ZERA_POSICAO"]


# ── validações ─────────────────────────────────────────────────────

@pytest.mark.parametrize("field,value,msg", [
    ("side",   "hold",       "Compra ou Venda"),
    ("ticker", " ",          "Ticker obrigatório"),
    ("qty",    0,            "inteiro maior que zero"),
    ("qty",    -5,           "inteiro maior que zero"),
    ("qty",    1.5,          "inteiro maior que zero"),
    ("qty",    "dez",        "Quantidade inválida"),
    ("qty",    True,         "Quantidade inválida"),
    ("price",  0,            "preço deve ser maior que zero"),
    ("price",  None,         "Preço inválido"),
    ("date",   "2026-10-21", "não pode ser futura"),
    ("date",   "20/10/2026", "Data inválida"),
    ("broker", "  ",         "corretora"),
])
def test_input_validation(sheet, field, value, msg):
    with pytest.raises(ValueError, match=msg):
        ops_svc.preview(_op(**{field: value}))


def test_ticker_not_in_portfolio(sheet):
    with pytest.raises(ValueError, match="PETR4 não está na carteira"):
        ops_svc.preview(_op(ticker="PETR4"))


def test_sell_limited_to_broker_balance(sheet):
    with pytest.raises(ValueError, match="Banco BTG você tem 90 SHUL4"):
        ops_svc.preview(_op(side="sell", qty=100, price=5.0, broker="Banco BTG"))
    ops_svc.preview(_op(side="sell", qty=90, price=5.0, broker="Banco BTG"))   # no limite: ok


def test_sale_cannot_be_dated_before_existing_operation(sheet):
    sheet.append(_row(7, date(2026, 10, 15), "Inter", "SHUL4", 10, 50.0))
    with pytest.raises(ValueError, match="operação de SHUL4 em 15/10/2026"):
        ops_svc.preview(_op(side="sell", qty=10, price=5.0, date="2026-10-14"))
    ops_svc.preview(_op(side="sell", qty=10, price=5.0, date="2026-10-15"))   # mesmo dia: ok


def test_buy_cannot_be_dated_before_existing_sale(sheet):
    sheet.append(_row(7, date(2026, 10, 15), "Inter", "SHUL4", -10, -48.86, sale=5.0))
    with pytest.raises(ValueError, match="venda de SHUL4 em 15/10/2026"):
        ops_svc.preview(_op(date="2026-10-01"))
    ops_svc.preview(_op(date="2026-10-16"))


def test_buy_may_be_backdated_when_there_is_no_sale(sheet):
    ops_svc.preview(_op(date="2026-01-02"))   # antes das compras de 08/04, sem venda: ok


# ── gravação + diário ──────────────────────────────────────────────

def test_apply_writes_planned_row_and_journals(sheet, journal, monkeypatch):
    calls = {}

    def fake_append(values, verify=None):
        calls["values"] = values
        after = list(sheet) + [_row(7, values["date"], values["broker"], values["ticker"],
                                    values["qty"], values["qty"] * values["price"])]
        verify(after)   # a conferência do serviço tem que aprovar a posição gravada
        return {"file": "Custodia.xls", "row": 7,
                "backup": "/b3/backups/Custodia.20261020.xls", "sha256_after": "abc"}

    monkeypatch.setattr(custody_repository, "append_row", fake_append)
    monkeypatch.setattr(custody_repository, "B3_DIR", "/b3")

    res = ops_svc.apply(_op())

    assert calls["values"] == {"date": TODAY, "broker": "Inter", "ticker": "SHUL4",
                               "qty": 100, "price": 5.1, "sale_price": None}
    entry = res["operation"]
    assert (entry["ticker"], entry["side"], entry["qty"], entry["broker"]) == ("SHUL4", "buy", 100, "Inter")
    assert (entry["qtd_before"], entry["qtd_after"], entry["pm_after"]) == (1911, 2011, 4.896445)
    assert entry["backup"] == "backups/Custodia.20261020.xls"
    assert (entry["file"], entry["row"], entry["sha256_after"]) == ("Custodia.xls", 7, "abc")
    assert entry["undone_at"] is None and entry["date"] == "2026-10-20"
    assert repo.load_portfolio_operations() == [entry]
    assert res["after"]["qtd"] == 2011 and res["warnings"] == []


def test_apply_rejects_when_written_position_differs(sheet, journal, monkeypatch):
    def fake_append(values, verify=None):
        verify(list(sheet))   # "gravou" sem a linha nova → posição não confere
        return {}

    monkeypatch.setattr(custody_repository, "append_row", fake_append)
    with pytest.raises(custody_repository.CustodyWriteError, match="não confere"):
        ops_svc.apply(_op())
    assert not journal.exists()


def test_apply_without_journal_still_reports_success(sheet, monkeypatch):
    monkeypatch.setattr(custody_repository, "append_row", lambda values, verify=None: {
        "file": "C.xls", "row": 7, "backup": "/b3/backups/x.xls", "sha256_after": "abc"})
    monkeypatch.setattr(custody_repository, "B3_DIR", "/b3")
    monkeypatch.setattr(repo, "load_portfolio_operations", lambda: [])

    def boom(ops):
        raise OSError("disco cheio")

    monkeypatch.setattr(repo, "save_portfolio_operations", boom)
    res = ops_svc.apply(_op())
    assert res["warnings"] == ["SEM_DIARIO"]


# ── desfazer ───────────────────────────────────────────────────────

def _entry(**kw):
    e = {"id": "1-SHUL4", "ticker": "SHUL4", "side": "buy", "qty": 100, "date": "2026-10-20",
         "file": "Custodia.xls", "row": 7, "backup": "backups/b1.xls",
         "sha256_after": "h1", "undone_at": None}
    e.update(kw)
    return e


@pytest.fixture
def b3(tmp_path, monkeypatch):
    monkeypatch.setattr(custody_repository, "B3_DIR", str(tmp_path))
    (tmp_path / "Custodia.xls").write_bytes(b"atual")
    (tmp_path / "backups").mkdir()
    (tmp_path / "backups" / "b1.xls").write_bytes(b"antes1")
    (tmp_path / "backups" / "b0.xls").write_bytes(b"antes0")
    return tmp_path


def test_last_operation_none_without_journal(b3, journal):
    assert ops_svc.last_operation() is None


def test_last_operation_undoable_when_hash_matches(b3, journal):
    sha = custody_repository.file_sha256(str(b3 / "Custodia.xls"))
    repo.save_portfolio_operations([_entry(sha256_after=sha)])
    assert ops_svc.last_operation() == {"id": "1-SHUL4", "ticker": "SHUL4", "side": "buy",
                                        "qty": 100, "date": "2026-10-20",
                                        "undoable": True, "reason": None}


def test_manual_edit_blocks_undo(b3, journal):
    repo.save_portfolio_operations([_entry(sha256_after="outro")])
    last = ops_svc.last_operation()
    assert last["undoable"] is False and "linha 8" in last["reason"]
    with pytest.raises(custody_repository.CustodyConflict, match="linha 8"):
        ops_svc.undo_last()
    assert (b3 / "Custodia.xls").read_bytes() == b"atual"


def test_undo_restores_backup_and_chains(b3, journal):
    sha_atual  = custody_repository.file_sha256(str(b3 / "Custodia.xls"))
    sha_antes1 = hashlib.sha256(b"antes1").hexdigest()
    repo.save_portfolio_operations([
        _entry(id="0-SHUL4", backup="backups/b0.xls", sha256_after=sha_antes1, row=6),
        _entry(id="1-SHUL4", backup="backups/b1.xls", sha256_after=sha_atual),
    ])

    undone = ops_svc.undo_last()
    assert undone["id"] == "1-SHUL4" and undone["undone_at"]
    assert (b3 / "Custodia.xls").read_bytes() == b"antes1"
    last = ops_svc.last_operation()
    assert last["id"] == "0-SHUL4" and last["undoable"] is True

    ops_svc.undo_last()
    assert (b3 / "Custodia.xls").read_bytes() == b"antes0"
    assert ops_svc.last_operation() is None
    assert all(e["undone_at"] for e in repo.load_portfolio_operations())


def test_undo_without_operations(b3, journal):
    with pytest.raises(custody_repository.CustodyConflict, match="Não há operação"):
        ops_svc.undo_last()


# ── ponta a ponta (LibreOffice real, planilha sintética) ───────────

@needs_lo
def test_apply_and_undo_end_to_end(tmp_path, monkeypatch, journal):
    b3_dir = tmp_path / "B3"
    b3_dir.mkdir()
    monkeypatch.setattr(custody_repository, "B3_DIR", str(b3_dir))
    monkeypatch.setattr(ops_svc, "_today", lambda: TODAY)
    path = b3_dir / "Custodia1775687144$.xls"
    make_custody_xls(path)
    original = path.read_bytes()

    res = ops_svc.apply({"ticker": "SHUL4", "side": "sell", "qty": 50, "price": 5.40,
                         "date": "2026-10-20", "broker": "Inter"})

    pos = consolidate(custody_repository.read_rows(str(path)))["SHUL4"]
    assert pos["qtd"] == res["after"]["qtd"] == 1737
    assert round(pos["preco_medio"], 6) == res["before"]["preco_medio"] == res["after"]["preco_medio"]
    assert ops_svc.last_operation()["undoable"] is True

    ops_svc.undo_last()
    assert path.read_bytes() == original
    assert ops_svc.last_operation() is None
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `cd src/backend && python3 -m pytest tests/test_portfolio_operations_service.py -q`
Expected: `ImportError: cannot import name 'portfolio_operations_service' from 'services'`.

- [ ] **Step 3: Diário no `stock_repository.py`**

No dict `PATHS`, trocar:

```python
    "swing_positions":    os.path.join(DATA_DIR, "swing_positions.json"),
```

por:

```python
    "swing_positions":    os.path.join(DATA_DIR, "swing_positions.json"),
    "portfolio_operations": os.path.join(DATA_DIR, "portfolio_operations.json"),
```

E acrescentar ao **fim** do arquivo:

```python


# ---------------------------------------------------------------------------
# Diário das operações ± da Carteira (compras/vendas gravadas na custódia)
# ---------------------------------------------------------------------------

def save_portfolio_operations(operations):
    """Salva o diário de operações da Carteira — escrita atômica."""
    _save(PATHS["portfolio_operations"], operations)


def load_portfolio_operations():
    """Retorna o diário de operações da Carteira ou [] se o arquivo não existir."""
    path = PATHS["portfolio_operations"]
    if not os.path.exists(path):
        return []
    return _load(path)
```

- [ ] **Step 4: Criar `src/backend/services/portfolio_operations_service.py`**

```python
"""
Operações de compra/venda da Carteira (botão ±), gravadas na planilha de custódia.

Cada operação vira UMA linha nova na planilha (custody_repository.append_row):
  - compra: Qtd positiva e o preço pago;
  - venda : Qtd negativa, "Preço médio" = PM do momento (precisão total) e o
            preço de venda na coluna H.
  Nas duas o Total (F) é a fórmula =D*E — na venda dá −qtd × PM.

Regra do PM (consolidado entre corretoras, como a Receita — por CPF):
  - compra muda o PM: (investido + qtd × preço) ÷ (qtd_atual + qtd);
  - venda mantém o PM: o investido cai qtd × PM; lucro realizado = (venda − PM) × qtd.

preview() e apply() usam o mesmo cálculo (_plan): a prévia mostrada no modal é
exatamente o que será gravado. Cada operação gravada vai para o diário
(data/portfolio_operations.json) com o backup e o hash do arquivo resultante —
é isso que permite desfazer com segurança (undo_last).
"""

import math
import os
import threading
from datetime import date, datetime

from config import rules
from repositories import custody_repository
from repositories import stock_repository as repo
from services.portfolio_service import consolidate

SIDES = ("buy", "sell")
WARN_ZERA_POSICAO = "ZERA_POSICAO"
WARN_SEM_DIARIO   = "SEM_DIARIO"

_ops_lock = threading.Lock()   # ler → planejar → gravar sem outra operação no meio


def _today():
    return date.today()


# ---------------------------------------------------------------------------
# Validação da entrada (sem olhar a planilha)
# ---------------------------------------------------------------------------

def _parse_qty(v) -> int:
    if isinstance(v, bool):
        raise ValueError("Quantidade inválida.")
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError("Quantidade inválida.")
    if not math.isfinite(f) or f != int(f) or f < 1:
        raise ValueError("A quantidade deve ser um número inteiro maior que zero.")
    return int(f)


def _parse_price(v) -> float:
    if isinstance(v, bool):
        raise ValueError("Preço inválido.")
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError("Preço inválido.")
    if not math.isfinite(f):
        raise ValueError("Preço inválido.")
    if f <= 0:
        raise ValueError("O preço deve ser maior que zero.")
    return f


def _parse_date(v) -> date:
    try:
        d = datetime.strptime(str(v), "%Y-%m-%d").date()
    except ValueError:
        raise ValueError("Data inválida (use AAAA-MM-DD).")
    if d > _today():
        raise ValueError("A data não pode ser futura.")
    return d


def _parse_op(payload: dict) -> dict:
    side = payload.get("side")
    if side not in SIDES:
        raise ValueError("Escolha Compra ou Venda.")
    ticker = str(payload.get("ticker") or "").strip().upper()
    if not ticker:
        raise ValueError("Ticker obrigatório.")
    qty    = _parse_qty(payload.get("qty"))
    price  = _parse_price(payload.get("price"))
    op_date = _parse_date(payload.get("date"))
    broker = str(payload.get("broker") or "").strip()
    if not broker:
        raise ValueError("Escolha a corretora.")
    return {"side": side, "ticker": ticker, "qty": qty, "price": price,
            "date": op_date, "broker": broker}


# ---------------------------------------------------------------------------
# Cálculo (comum à prévia e à gravação)
# ---------------------------------------------------------------------------

def _check_chronology(op: dict, rows: list) -> None:
    """
    A venda grava o PM do momento. Inserir uma operação "antes" dela deixaria
    esse PM errado, então:
      - venda : data ≥ a de qualquer linha do ticker;
      - compra: data ≥ a de qualquer VENDA já registrada do ticker.
    """
    mine = [r for r in rows if r.get("ticker") == op["ticker"] and r.get("date") and r.get("qty")]
    if op["side"] == "sell":
        blockers, kind = mine, "operação"
    else:
        blockers, kind = [r for r in mine if r["qty"] < 0], "venda"
    if not blockers:
        return
    last = max(r["date"] for r in blockers)
    if op["date"] < last:
        raise ValueError(
            "Já existe %s de %s em %s, posterior a esta data. Registre na ordem ou "
            "ajuste a planilha manualmente." % (kind, op["ticker"], last.strftime("%d/%m/%Y")))


def _plan(op: dict, rows: list) -> dict:
    pos = consolidate(rows).get(op["ticker"])
    if pos is None:
        raise ValueError("%s não está na carteira." % op["ticker"])
    _check_chronology(op, rows)

    q, total, pm = pos["qtd"], pos["total_inv"], pos["preco_medio"]
    n, price = op["qty"], op["price"]
    if op["side"] == "buy":
        after_q     = q + n
        after_total = total + n * price
        after_pm    = after_total / after_q
        realized    = None
        row = {"qty": n, "price": price, "sale_price": None}
    else:
        held = pos["brokers"].get(op["broker"], 0)
        if n > held:
            raise ValueError("Na corretora %s você tem %d %s — não dá para vender %d."
                             % (op["broker"], held, op["ticker"], n))
        after_q     = q - n
        after_total = total - n * pm if after_q > 0 else 0.0
        after_pm    = pm if after_q > 0 else None
        realized    = (price - pm) * n
        row = {"qty": -n, "price": pm, "sale_price": price}
    row.update({"date": op["date"], "broker": op["broker"], "ticker": op["ticker"]})

    return {
        "op":       op,
        "before":   {"qtd": q, "preco_medio": round(pm, 6), "total_inv": round(total, 2)},
        "after":    {"qtd": after_q,
                     "preco_medio": round(after_pm, 6) if after_pm is not None else None,
                     "total_inv": round(after_total, 2)},
        "realized": round(realized, 2) if realized is not None else None,
        "warnings": [WARN_ZERA_POSICAO] if after_q == 0 else [],
        "row":      row,
        "_after_total_raw": after_total,
    }


def _public(plan: dict) -> dict:
    row = dict(plan["row"], date=plan["row"]["date"].isoformat())
    return {"before": plan["before"], "after": plan["after"], "realized": plan["realized"],
            "warnings": list(plan["warnings"]), "row": row}


def _read_custody() -> list:
    path = custody_repository.find_file()
    if not path:
        raise custody_repository.CustodyConflict("Nenhuma planilha de custódia em data/B3/.")
    return custody_repository.read_rows(path)


# ---------------------------------------------------------------------------
# API do serviço
# ---------------------------------------------------------------------------

def preview(payload: dict) -> dict:
    """Valida e calcula a operação sem gravar: {before, after, realized, warnings, row}."""
    op = _parse_op(payload)
    return _public(_plan(op, _read_custody()))


def apply(payload: dict) -> dict:
    """Mesma conta da prévia + gravação na planilha + diário. Devolve a prévia + operation."""
    op = _parse_op(payload)
    with _ops_lock:
        plan = _plan(op, _read_custody())

        def _verify(rows_after):
            got = consolidate(rows_after).get(op["ticker"])
            if plan["after"]["qtd"] == 0:
                ok = got is None
            else:
                ok = (got is not None and got["qtd"] == plan["after"]["qtd"]
                      and abs(got["total_inv"] - plan["_after_total_raw"]) <= rules.CUSTODY_FLOAT_TOLERANCE)
            if not ok:
                raise custody_repository.CustodyWriteError(
                    "conferência: a posição de %s depois da gravação não confere" % op["ticker"])

        written = custody_repository.append_row(plan["row"], verify=_verify)

        now = datetime.now()
        entry = {
            "id":           now.strftime("%Y%m%d%H%M%S%f") + "-" + op["ticker"],
            "created_at":   now.isoformat(timespec="seconds"),
            "ticker":       op["ticker"],
            "side":         op["side"],
            "qty":          op["qty"],
            "price":        op["price"],
            "date":         op["date"].isoformat(),
            "broker":       op["broker"],
            "qtd_before":   plan["before"]["qtd"],
            "pm_before":    plan["before"]["preco_medio"],
            "total_before": plan["before"]["total_inv"],
            "qtd_after":    plan["after"]["qtd"],
            "pm_after":     plan["after"]["preco_medio"],
            "total_after":  plan["after"]["total_inv"],
            "realized":     plan["realized"],
            "file":         written["file"],
            "row":          written["row"],
            "backup":       os.path.relpath(written["backup"], custody_repository.B3_DIR),
            "sha256_after": written["sha256_after"],
            "undone_at":    None,
        }
        result = _public(plan)
        try:
            ops = repo.load_portfolio_operations()
            ops.append(entry)
            repo.save_portfolio_operations(ops)
        except Exception:
            result["warnings"].append(WARN_SEM_DIARIO)
        result["operation"] = entry
        return result


def _last_active(ops: list):
    for entry in reversed(ops):
        if not entry.get("undone_at"):
            return entry
    return None


def _undoable(entry: dict):
    """(pode desfazer?, motivo) — a planilha tem que ser exatamente a que o app deixou."""
    files = custody_repository.find_files()
    if len(files) != 1:
        return False, "Há mais de uma planilha (ou nenhuma) em data/B3/."
    path = files[0]
    if os.path.basename(path) != entry.get("file"):
        return False, "A planilha de custódia foi trocada depois dessa operação."
    if not os.path.isfile(os.path.join(custody_repository.B3_DIR, entry.get("backup", ""))):
        return False, "O backup dessa operação não existe mais."
    if custody_repository.file_sha256(path) != entry.get("sha256_after"):
        return False, ("A planilha mudou depois dessa operação (edição manual?). Para desfazer, "
                       "apague a linha %d no Calc." % (int(entry.get("row", 0)) + 1))
    return True, None


def last_operation():
    """Resumo da última operação não desfeita (ou None) e se ela pode ser desfeita."""
    entry = _last_active(repo.load_portfolio_operations())
    if entry is None:
        return None
    ok, reason = _undoable(entry)
    return {"id": entry["id"], "ticker": entry["ticker"], "side": entry["side"],
            "qty": entry["qty"], "date": entry["date"], "undoable": ok, "reason": reason}


def undo_last() -> dict:
    """Desfaz a última operação (restaura o backup dela) e a marca com undone_at."""
    with _ops_lock:
        ops = repo.load_portfolio_operations()
        entry = _last_active(ops)
        if entry is None:
            raise custody_repository.CustodyConflict("Não há operação para desfazer.")
        ok, reason = _undoable(entry)
        if not ok:
            raise custody_repository.CustodyConflict(reason)
        custody_repository.restore_backup(
            os.path.join(custody_repository.B3_DIR, entry["backup"]),
            entry["sha256_after"], entry["file"])
        entry["undone_at"] = datetime.now().isoformat(timespec="seconds")
        repo.save_portfolio_operations(ops)
        return entry
```

- [ ] **Step 5: Rodar e ver passar**

Run: `cd src/backend && python3 -m pytest tests/test_portfolio_operations_service.py tests/test_price_unavailable.py -q`
Expected: `39 passed` (30 do serviço, incluindo o ponta a ponta com LibreOffice, + 9 de `test_price_unavailable.py`, que copia `repo.PATHS` e precisa continuar passando).

- [ ] **Step 6: Commit**

```bash
git add src/backend/repositories/stock_repository.py \
        src/backend/services/portfolio_operations_service.py \
        src/backend/tests/test_portfolio_operations_service.py
git commit -m "feat(carteira): serviço de operações ± — prévia, gravação, diário e desfazer"
```

---

### Task 4: Rotas no `api_server.py`

**Files:**
- Modify: `src/backend/api_server.py`
- Test: `src/backend/tests/test_portfolio_operations_api.py`

- [ ] **Step 1: Escrever `src/backend/tests/test_portfolio_operations_api.py`**

```python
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
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `cd src/backend && python3 -m pytest tests/test_portfolio_operations_api.py -q`
Expected: falhas com `404` nas rotas novas e `KeyError: 'last_operation'`.

- [ ] **Step 3: Imports**

Trocar:

```python
from repositories import stock_repository as repo
from services import decision_service
```

por:

```python
from repositories import custody_repository
from repositories import stock_repository as repo
from services import decision_service
```

E trocar:

```python
from services import portfolio_service
from services import history_dashboard_service
```

por:

```python
from services import portfolio_service
from services import portfolio_operations_service
from services import history_dashboard_service
```

- [ ] **Step 4: Rotas**

Trocar:

```python
@app.route("/api/portfolio")
def portfolio():
    return jsonify(portfolio_service.load())
```

por:

```python
@app.route("/api/portfolio")
def portfolio():
    data = portfolio_service.load()
    try:
        data["last_operation"] = portfolio_operations_service.last_operation()
    except Exception:
        data["last_operation"] = None   # diário ilegível não pode derrubar a carteira
    return jsonify(data)


def _portfolio_op_response(fn, *args):
    """Mapeia os erros das operações ± para HTTP: validação 400, conflito 409, gravação 500."""
    try:
        return jsonify(fn(*args))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except custody_repository.CustodyConflict as e:
        return jsonify({"error": str(e)}), 409
    except custody_repository.CustodyWriteError as e:
        return jsonify({"error": "%s — a planilha não foi alterada." % e}), 500
    except Exception as e:
        return jsonify({"error": "Erro inesperado: %s" % e}), 500


@app.route("/api/portfolio/operations/preview", methods=["POST"])
def portfolio_operation_preview():
    """Botão ± da Carteira: valida e calcula antes → depois, sem gravar."""
    return _portfolio_op_response(portfolio_operations_service.preview,
                                  request.get_json(force=True) or {})


@app.route("/api/portfolio/operations", methods=["POST"])
def portfolio_operation_apply():
    """Botão ± da Carteira: grava a compra/venda como linha nova na planilha de custódia."""
    return _portfolio_op_response(portfolio_operations_service.apply,
                                  request.get_json(force=True) or {})


@app.route("/api/portfolio/operations/undo", methods=["POST"])
def portfolio_operation_undo():
    """Desfaz a última operação ± (restaura o backup, se a planilha não mudou depois)."""
    return _portfolio_op_response(lambda: {"undone": portfolio_operations_service.undo_last()})
```

- [ ] **Step 5: Rodar e ver passar**

Run: `cd src/backend && python3 -m pytest tests/test_portfolio_operations_api.py -q`
Expected: `6 passed`.

- [ ] **Step 6: Commit**

```bash
git add src/backend/api_server.py src/backend/tests/test_portfolio_operations_api.py
git commit -m "feat(carteira): rotas POST de prévia, gravação e desfazer das operações ±"
```

---

### Task 5: Backups fora do git

**Files:**
- Modify: `.gitignore`

- [ ] **Step 1: Acrescentar ao fim de `.gitignore`**

```
# Backups da planilha de custódia (gravados pelo botão ± da Carteira)
src/backend/data/B3/backups/
```

- [ ] **Step 2: Conferir**

Run: `mkdir -p src/backend/data/B3/backups && touch src/backend/data/B3/backups/x.xls && git status --short src/backend/data/B3/ && rm src/backend/data/B3/backups/x.xls && rmdir src/backend/data/B3/backups`
Expected: a pasta `backups/` **não** aparece (só o `Custodia…xls` se estiver modificado).

- [ ] **Step 3: Commit**

```bash
git add .gitignore
git commit -m "chore: ignora backups da planilha de custódia"
```

---

### Task 6: Frontend — botão ±, modal e desfazer

**Files:**
- Modify: `src/frontend/index.html`

- [ ] **Step 1: CSS** — trocar:

```css
.sw-empty { text-align:center; color:var(--muted); padding:32px; }
```

por:

```css
.sw-empty { text-align:center; color:var(--muted); padding:32px; }
/* ─── Carteira: botão ± e modal de operação (compra / venda) ────── */
.pt-op-btn { background:none; border:1px solid var(--border); color:var(--muted); border-radius:4px; width:20px; height:20px; padding:0; margin-right:6px; font-size:12px; line-height:18px; cursor:pointer; font-family:inherit; vertical-align:middle; }
.pt-op-btn:hover { color:var(--blue); border-color:var(--blue); }
.pt-op-sides { display:flex; gap:8px; margin:12px 0 4px; }
.pt-op-side { flex:1; background:none; border:1px solid var(--border); color:var(--muted); border-radius:6px; padding:8px; font-size:13px; font-weight:600; cursor:pointer; font-family:inherit; }
.pt-op-side.buy.active  { background:rgba(63,185,80,.14); border-color:var(--green); color:var(--green); }
.pt-op-side.sell.active { background:rgba(248,81,73,.12); border-color:var(--red);   color:var(--red); }
.pt-op-summary { border:1px solid var(--border); border-radius:6px; padding:8px 12px; margin:0 0 12px; font-size:12px; }
.pt-op-line { display:flex; justify-content:space-between; padding:2px 0; }
.pt-op-warn { background:rgba(248,81,73,.12); border:1px solid var(--red); color:var(--red); border-radius:6px; padding:6px 10px; margin-bottom:10px; font-size:12px; font-weight:600; }
.pt-op-error { color:var(--red); font-size:12px; margin:0 0 10px; }
.sw-submit:disabled, .pt-op-side:disabled { opacity:.5; cursor:not-allowed; }
.pt-undo-btn { background:none; border:1px solid var(--border); color:var(--muted); border-radius:5px; padding:2px 8px; font-size:11px; cursor:pointer; font-family:inherit; }
.pt-undo-btn:hover { color:var(--yellow); border-color:var(--yellow); }
#ptOpStatus { font-size:11px; color:var(--green); }
```

- [ ] **Step 2: Cabeçalho da Carteira (aviso + desfazer)** — trocar:

```html
      <span id="portfolioHeaderMeta" style="font-size:11px;color:var(--muted)"></span>
```

por:

```html
      <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
        <span id="portfolioHeaderMeta" style="font-size:11px;color:var(--muted)"></span>
        <span id="ptOpStatus"></span>
        <button id="ptUndoBtn" class="pt-undo-btn" style="display:none" onclick="ptUndoLast()"></button>
      </div>
```

- [ ] **Step 3: Estado** — trocar:

```js
let _portfolioLoaded = false;
let _historicoLoaded = false;
```

por:

```js
let _portfolioLoaded = false;
let _ptLastOp        = null;   // última operação ± (GET /api/portfolio → last_operation)
let _ptKnownBrokers  = [];     // corretoras presentes na planilha de custódia
let _ptOp            = null;   // modal ±: { pos, side, reviewed }
let _historicoLoaded = false;
```

- [ ] **Step 4: `loadPortfolio()` usa `_applyPortfolioJson`** — trocar:

```js
    portfolioData    = json.positions    || [];
    fiiData          = json.fiis         || [];
    _acoesSummary    = json.acoes_summary  || {};
    _fiisSummary     = json.fiis_summary   || {};
    _portfolioTotal  = json.summary        || {};

    const nAcoes     = (_acoesSummary.count || 0);
    const nFiis      = (_fiisSummary.count  || 0);
    const totalAtual = (_portfolioTotal.total_atual || 0);
    const fmtTotal   = totalAtual.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    document.getElementById('portfolioHeaderMeta').textContent =
      `${nAcoes} ${nAcoes !== 1 ? 'ações' : 'ação'} · ${nFiis} ${nFiis !== 1 ? 'FIIs' : 'FII'} · Patrimônio total: R$ ${fmtTotal}`;

    _portfolioLoaded = true;
```

por:

```js
    _applyPortfolioJson(json);
    _portfolioLoaded = true;
```

- [ ] **Step 5: `silentRefresh()` usa os mesmos helpers** — trocar:

```js
      if (!pjson.error) {
        portfolioData   = pjson.positions     || [];
        fiiData         = pjson.fiis          || [];
        _acoesSummary   = pjson.acoes_summary || {};
        _fiisSummary    = pjson.fiis_summary  || {};
        _portfolioTotal = pjson.summary       || {};
        if (document.getElementById('portfolioView').style.display !== 'none') {
          const activePtab = document.querySelector('.ptab-btn.active');
          const ptab = activePtab ? activePtab.dataset.ptab : 'acoes';
          renderPortfolioSummary(ptab === 'fiis' ? _fiisSummary : _acoesSummary);
          renderPortfolioTable();
          renderFiiTable();
        }
      }
```

por:

```js
      if (!pjson.error) {
        _applyPortfolioJson(pjson);
        if (document.getElementById('portfolioView').style.display !== 'none') {
          _renderPortfolioActive();
        }
      }
```

- [ ] **Step 6: Botão ± nas tabelas** — em `renderPortfolioTable()`, trocar:

```js
      <td><span class="ticker-link">${p.ticker}</span>${priceUnavailableIcon(p)}</td>
```

por:

```js
      <td>${ptOpButton(p.ticker)}<span class="ticker-link">${p.ticker}</span>${priceUnavailableIcon(p)}</td>
```

Em `renderFiiTable()`, trocar:

```js
      <td>${f.ticker}${priceUnavailableIcon(f)}</td>
```

por:

```js
      <td>${ptOpButton(f.ticker)}${f.ticker}${priceUnavailableIcon(f)}</td>
```

- [ ] **Step 7: Lógica do modal** — trocar:

```js
// ─── Boot ─────────────────────────────────────────────────────────
loadDecision();
```

por (o bloco termina recolocando o Boot):

```js
// ─── Carteira: operações ± (compra / venda gravadas na planilha de custódia) ────
// A conta é do backend: o modal mostra a prévia (POST …/preview) e grava
// (POST …/operations) exatamente o que foi revisado — ver portfolio_operations_service.

// Estado da carteira a partir de GET /api/portfolio (carga inicial, refresh e operações ±)
function _applyPortfolioJson(json) {
  portfolioData   = json.positions      || [];
  fiiData         = json.fiis           || [];
  _acoesSummary   = json.acoes_summary  || {};
  _fiisSummary    = json.fiis_summary   || {};
  _portfolioTotal = json.summary        || {};
  _ptLastOp       = json.last_operation || null;
  _ptKnownBrokers = json.known_brokers  || [];

  const nAcoes     = (_acoesSummary.count || 0);
  const nFiis      = (_fiisSummary.count  || 0);
  const totalAtual = (_portfolioTotal.total_atual || 0);
  const fmtTotal   = totalAtual.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  document.getElementById('portfolioHeaderMeta').textContent =
    `${nAcoes} ${nAcoes !== 1 ? 'ações' : 'ação'} · ${nFiis} ${nFiis !== 1 ? 'FIIs' : 'FII'} · Patrimônio total: R$ ${fmtTotal}`;
  renderPtUndo();
}

function _renderPortfolioActive() {
  const activePtab = document.querySelector('.ptab-btn.active');
  const ptab = activePtab ? activePtab.dataset.ptab : 'acoes';
  renderPortfolioSummary(ptab === 'fiis' ? _fiisSummary : _acoesSummary);
  renderPortfolioTable();
  renderFiiTable();
}

const ptOpButton = ticker =>
  `<button class="pt-op-btn" title="Comprar / vender" onclick="event.stopPropagation();openPtOpModal('${ticker}')">±</button>`;
const _ptEsc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const _ptPm  = v => v != null ? 'R$ ' + v.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 4 }) : '—';
const _ptOpLabel = op => op.ticker + ' ' + (op.side === 'buy' ? 'compra' : 'venda') + ' ' + op.qty + ' (' + _swDateBr(op.date) + ')';

function renderPtUndo() {
  const btn  = document.getElementById('ptUndoBtn');
  const show = !!(_ptLastOp && _ptLastOp.undoable);
  btn.style.display = show ? '' : 'none';
  btn.textContent   = show ? '↶ Desfazer: ' + _ptOpLabel(_ptLastOp) : '';
  requestAnimationFrame(syncStickyOffsets);
}

function openPtOpModal(ticker) {
  const pos = portfolioData.find(p => p.ticker === ticker) || fiiData.find(p => p.ticker === ticker);
  if (!pos) return;
  _ptOp = { pos: pos, side: null, reviewed: null };
  document.getElementById('ptOpTitle').textContent = 'Movimentar ' + ticker;
  _renderPtOpBody();
  document.getElementById('ptOpModal').classList.add('open');
}

function closePtOpModal() {
  document.getElementById('ptOpModal').classList.remove('open');
  _ptOp = null;
}

function _ptBrokerOptions(pos, side) {
  const held  = pos.brokers || {};
  const names = side === 'sell'
    ? Object.keys(held)
    : Array.from(new Set(_ptKnownBrokers.concat(Object.keys(held))));
  let def = null;   // padrão: corretora com mais ações do ticker
  Object.keys(held).forEach(b => { if (def === null || held[b] > held[def]) def = b; });
  return names.map(b =>
    `<option value="${_ptEsc(b)}"${b === def ? ' selected' : ''}>${_ptEsc(b)}${held[b] ? ' (' + held[b].toLocaleString('pt-BR') + ')' : ''}</option>`
  ).join('');
}

function _renderPtOpBody() {
  const pos = _ptOp.pos, side = _ptOp.side;
  const held = pos.brokers || {};
  const brokersTxt = Object.keys(held).map(b => _ptEsc(b) + ' ' + held[b].toLocaleString('pt-BR')).join(' · ');
  const dis   = side ? '' : ' disabled';
  const today = _swToday();
  document.getElementById('ptOpBody').innerHTML =
    `<div style="font-size:12px;color:var(--muted)">Hoje: ${pos.qtd.toLocaleString('pt-BR')} · PM ${fmtBRL(pos.preco_medio)} · Investido ${fmtBRL(pos.total_investido)}${brokersTxt ? '<br>' + brokersTxt : ''}</div>
    <div class="pt-op-sides">
      <button class="pt-op-side buy${side === 'buy' ? ' active' : ''}" onclick="ptOpSetSide('buy')">Compra</button>
      <button class="pt-op-side sell${side === 'sell' ? ' active' : ''}" onclick="ptOpSetSide('sell')">Venda</button>
    </div>
    <div class="sw-form-grid">
      <div class="sw-field"><label>Quantidade</label><input class="sw-input" id="pto_qty" type="number" step="1" min="1" placeholder="100"${dis}></div>
      <div class="sw-field"><label>${side === 'sell' ? 'Preço de venda (R$)' : 'Preço pago (R$)'}</label><input class="sw-input" id="pto_price" type="number" step="0.01" min="0.01" placeholder="0,00"${dis}></div>
      <div class="sw-field"><label>Data</label><input class="sw-input" id="pto_date" type="date" max="${today}" value="${today}"${dis}></div>
      <div class="sw-field"><label>Corretora</label><select class="sw-input" id="pto_broker"${dis}>${side ? _ptBrokerOptions(pos, side) : ''}</select></div>
    </div>
    <div id="ptOpError" class="pt-op-error"></div>
    <div id="ptOpSummary"></div>
    <button class="sw-submit" id="ptOpAction"${dis}>Revisar</button>`;
  document.getElementById('ptOpAction').onclick = ptOpReview;
  ['pto_qty', 'pto_price', 'pto_date', 'pto_broker'].forEach(id => {
    const el = document.getElementById(id);
    el.addEventListener('input', _ptOpInvalidate);
    el.addEventListener('change', _ptOpInvalidate);
  });
}

function ptOpSetSide(side) {
  const keep = { qty: _swVal('pto_qty'), price: _swVal('pto_price'), date: _swVal('pto_date') };
  _ptOp.side = side;
  _ptOp.reviewed = null;
  _renderPtOpBody();
  if (keep.qty)   document.getElementById('pto_qty').value   = keep.qty;
  if (keep.price) document.getElementById('pto_price').value = keep.price;
  if (keep.date)  document.getElementById('pto_date').value  = keep.date;
}

// Qualquer campo alterado depois da revisão exige revisar de novo
function _ptOpInvalidate() {
  if (!_ptOp) return;
  _ptOp.reviewed = null;
  document.getElementById('ptOpSummary').innerHTML = '';
  document.getElementById('ptOpError').textContent = '';
  const btn = document.getElementById('ptOpAction');
  btn.disabled = false;
  btn.textContent = 'Revisar';
  btn.onclick = ptOpReview;
}

function _ptOpPayload() {
  return {
    ticker: _ptOp.pos.ticker,
    side:   _ptOp.side,
    qty:    _swNum('pto_qty'),
    price:  _swNum('pto_price'),
    date:   _swVal('pto_date'),
    broker: _swVal('pto_broker')
  };
}

async function ptOpReview() {
  if (!_ptOp || !_ptOp.side) return;
  const payload = _ptOpPayload();
  document.getElementById('ptOpError').textContent = '';
  try {
    const res = await _swSend('/api/portfolio/operations/preview', 'POST', payload);
    if (!_ptOp || JSON.stringify(_ptOpPayload()) !== JSON.stringify(payload)) return;   // campos mudaram no meio
    _ptOp.reviewed = payload;
    _renderPtOpSummary(res);
    const btn = document.getElementById('ptOpAction');
    btn.textContent = 'Confirmar e gravar na planilha';
    btn.onclick = ptOpConfirm;
  } catch (e) {
    if (_ptOp) document.getElementById('ptOpError').textContent = e.message;
  }
}

function _renderPtOpSummary(res) {
  const b = res.before, a = res.after, sell = _ptOp.side === 'sell';
  const line = (label, value) => `<div class="pt-op-line"><span>${label}</span><span>${value}</span></div>`;
  let html = '';
  if ((res.warnings || []).indexOf('ZERA_POSICAO') >= 0) {
    html += `<div class="pt-op-warn">Zera a posição — ${_ptOp.pos.ticker} sai da carteira</div>`;
  }
  html += '<div class="pt-op-summary">' +
    line('Qtd', b.qtd.toLocaleString('pt-BR') + ' → ' + a.qtd.toLocaleString('pt-BR')) +
    line('PM', sell ? _ptPm(b.preco_medio) + ' (mantido)' : _ptPm(b.preco_medio) + ' → ' + _ptPm(a.preco_medio)) +
    line('Investido', fmtBRL(b.total_inv) + ' → ' + fmtBRL(a.total_inv));
  if (sell && res.realized != null) {
    html += line('Lucro realizado',
      `<span class="${res.realized >= 0 ? 'pos' : 'neg'}">${res.realized >= 0 ? '+' : ''}${fmtBRL(res.realized)}</span>`);
  }
  html += '</div>';
  document.getElementById('ptOpSummary').innerHTML = html;
}

async function ptOpConfirm() {
  if (!_ptOp || !_ptOp.reviewed) return;
  const payload = _ptOp.reviewed;
  if (JSON.stringify(_ptOpPayload()) !== JSON.stringify(payload)) { _ptOpInvalidate(); return; }
  const btn = document.getElementById('ptOpAction');
  btn.disabled = true;
  btn.textContent = 'Gravando…';
  try {
    const res = await _swSend('/api/portfolio/operations', 'POST', payload);
    closePtOpModal();
    let msg = payload.ticker + ': ' + (payload.side === 'buy' ? 'compra' : 'venda') + ' de ' + payload.qty + ' gravada na planilha';
    if ((res.warnings || []).indexOf('SEM_DIARIO') >= 0) msg += ' (sem registro para desfazer)';
    _ptFlash(msg);
    await _ptReloadAfterChange();
  } catch (e) {
    btn.disabled = false;
    btn.textContent = 'Confirmar e gravar na planilha';
    document.getElementById('ptOpError').textContent = e.message;
  }
}

let _ptFlashTimer = null;
function _ptFlash(msg) {
  const el = document.getElementById('ptOpStatus');
  el.textContent = msg;
  clearTimeout(_ptFlashTimer);
  _ptFlashTimer = setTimeout(() => { el.textContent = ''; }, 6000);
}

// Recarrega a carteira sem trocar de sub-aba nem mostrar o overlay de carregamento
async function _ptReloadAfterChange() {
  try {
    const res  = await fetch('/api/portfolio');
    const json = await res.json();
    if (!json.error) {
      _applyPortfolioJson(json);
      _renderPortfolioActive();
    }
  } catch (_) { /* o refresh silencioso de 5 min recarrega */ }
  if (await loadPortfolioTickers()) renderTable();
}

async function ptUndoLast() {
  const op = _ptLastOp;
  if (!op || !op.undoable) return;
  const label = _ptOpLabel(op);
  if (!confirm('Desfazer a operação ' + label + '?\nA planilha volta ao estado de antes dela.')) return;
  try {
    await _swSend('/api/portfolio/operations/undo', 'POST', {});
    _ptFlash('Operação desfeita: ' + label);
  } catch (e) {
    alert('Não foi possível desfazer: ' + e.message);
  }
  await _ptReloadAfterChange();
}

// ─── Boot ─────────────────────────────────────────────────────────
loadDecision();
```

- [ ] **Step 8: HTML do modal** — trocar:

```html
    <div id="swPosModalBody"></div>
  </div>
</div>
</body>
```

por:

```html
    <div id="swPosModalBody"></div>
  </div>
</div>
<!-- ─── Carteira — modal de operação ± (compra / venda) ────────── -->
<div id="ptOpModal" class="modal-overlay" onclick="if(event.target===this)closePtOpModal()">
  <div class="modal" style="max-width:460px;padding:20px">
    <button class="modal-close" onclick="closePtOpModal()">✕</button>
    <div id="ptOpTitle" style="font-size:15px;font-weight:700;color:var(--blue);margin-bottom:4px">—</div>
    <div id="ptOpBody"></div>
  </div>
</div>
</body>
```

- [ ] **Step 9: Sintaxe do JS**

```bash
python3 -c "
import re, sys
html = open('src/frontend/index.html', encoding='utf-8').read()
open(sys.argv[1], 'w', encoding='utf-8').write('\n'.join(re.findall(r'<script>(.*?)</script>', html, re.S)))
" "$SCRATCH/inline.js" && node --check "$SCRATCH/inline.js" && echo "node --check OK"
```

Expected: `node --check OK`.

- [ ] **Step 10: Commit**

```bash
git add src/frontend/index.html
git commit -m "feat(carteira): botão ± com modal de compra/venda em dois passos e desfazer"
```

---

### Task 7: Verificação de tela numa CÓPIA do app (Playwright)

Nada aqui toca o repositório: o app roda de uma cópia em `$SCRATCH/ui/` com planilha **sintética** (`tests/custody_fixtures.py` + um FII). Números esperados: SHUL4 = Inter 1597 + Banco BTG 90 + Inter 100 = 1787; BRAP4 = 606 (só Inter); FII MXRF11.

- [ ] **Step 1: Salvar `$SCRATCH/ui_scratch_app.py`** (recusa rodar sobre o `src/backend` do repositório)

```python
"""
Sobe uma CÓPIA do app para o teste de tela: troca a custódia da cópia pela
planilha sintética (tests/custody_fixtures.py + um FII), apaga o diário da cópia
e roda sem rede e sem schedulers. Recusa rodar sobre o src/backend do repositório.
Uso: python3 ui_scratch_app.py <backend_copia> <porta>
"""
import glob
import os
import shutil
import sys
from datetime import date

backend, port = os.path.abspath(sys.argv[1]), int(sys.argv[2])
if os.path.exists(os.path.join(backend, "..", "..", ".git")):
    raise SystemExit("recusado: %s parece o backend do repositório — use uma cópia" % backend)
sys.path.insert(0, backend)

from tests.custody_fixtures import FIXTURE_ROWS, make_custody_xls   # noqa: E402

b3 = os.path.join(backend, "data", "B3")
for f in glob.glob(os.path.join(b3, "*.xls*")):
    os.remove(f)
shutil.rmtree(os.path.join(b3, "backups"), ignore_errors=True)
make_custody_xls(os.path.join(b3, "Custodia1775687144$.xls"),
                 FIXTURE_ROWS + [(date(2026, 4, 8), "Inter", "MXRF11", 455, 10.51, "=", 0.0)])
journal = os.path.join(backend, "data", "portfolio_operations.json")
if os.path.exists(journal):
    os.remove(journal)

from services import price_service   # noqa: E402

price_service.PriceService.needs_update = lambda self, t: False   # sem buscar cotação

import yfinance   # noqa: E402


class _NoNet:
    def __init__(self, *a, **k):
        raise RuntimeError("rede desligada no teste de tela")


yfinance.Ticker = _NoNet

import api_server   # noqa: E402

api_server.portfolio_service.yf.Ticker = _NoNet
print("pronto", flush=True)
api_server.app.run(host="127.0.0.1", port=port, debug=False)
```

- [ ] **Step 2: Salvar `$SCRATCH/ui_check.py`**

```python
"""
Pilota a tela da Carteira numa CÓPIA do app (nunca na planilha real) com Playwright.
A cópia usa a planilha sintética de tests/custody_fixtures.py + um FII:
  SHUL4 = Inter 1597 + Banco BTG 90 + Inter 100 = 1787 · BRAP4 = 606 (só Inter) · MXRF11 (FII)
Fluxo: compra → desfazer → venda (lucro realizado, coluna H) → desfazer → erro por
corretora → aviso de zerar posição → ± nos FIIs.
Uso: python3 ui_check.py <url> <dir_screenshots> <xls_da_copia>
"""
import sys
import time
import urllib.request

import xlrd
from playwright.sync_api import sync_playwright

url, shots, xls = sys.argv[1], sys.argv[2], sys.argv[3]

for _ in range(100):
    try:
        urllib.request.urlopen(url + "/api/portfolio/tickers", timeout=2)
        break
    except Exception:
        time.sleep(0.3)


def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond:
        raise SystemExit(1)


QTY_JS = ("t => { const r = [...document.querySelectorAll('#ptbody tr')]"
          ".find(tr => tr.children[1] && tr.children[1].innerText.includes(t));"
          " return r ? r.children[2].innerText : null }")


def wait_qty(page, ticker, qty):
    page.wait_for_function("([t, q]) => (%s)(t) === q" % QTY_JS, arg=[ticker, qty], timeout=60000)
    check(True, "%s com %s na tabela" % (ticker, qty))


def wait_undo(page, visible):
    cond = "!==" if visible else "==="
    page.wait_for_function("document.getElementById('ptUndoBtn').style.display %s 'none'" % cond,
                           timeout=60000)


def open_op(page, ticker, side):
    page.click("#ptbody tr:has-text('%s') .pt-op-btn" % ticker)
    page.click(".pt-op-side." + side)


def review(page, qty, price, broker=None):
    page.fill("#pto_qty", qty)
    page.fill("#pto_price", price)
    if broker:
        page.select_option("#pto_broker", broker)
    page.click("#ptOpAction")


def last_row():
    sh = xlrd.open_workbook(xls).sheet_by_index(0)
    return sh, sh.row_values(sh.nrows - 1)


with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1500, "height": 950})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda d: d.accept())
    page.goto(url)
    page.click('button.tab-btn[data-tab="carteira"]')
    page.wait_for_selector("#ptbody tr .pt-op-btn", timeout=60000)
    wait_qty(page, "SHUL4", "1787")

    # ── compra ──
    page.click("#ptbody tr:has-text('SHUL4') .pt-op-btn")
    check(page.is_visible("#ptOpModal.open"), "modal ± abre")
    check(not page.is_visible("#modalOverlay.open"), "± não abre o modal de detalhe")
    check(page.inner_text("#ptOpTitle") == "Movimentar SHUL4", "título Movimentar SHUL4")
    check(page.is_disabled("#pto_qty") and page.is_disabled("#ptOpAction"), "campos travados até escolher")
    page.screenshot(path=shots + "/1_modal_aberto.png")
    page.click(".pt-op-side.buy")
    review(page, "100", "5.10")
    page.wait_for_selector(".pt-op-summary")
    s = page.inner_text(".pt-op-summary")
    check("1.787 → 1.887" in s and "PM" in s and "→" in s, "prévia da compra: " + s.replace("\n", " | "))
    page.screenshot(path=shots + "/2_previa_compra.png")
    page.fill("#pto_qty", "101")
    check(page.inner_text("#ptOpSummary") == "" and page.inner_text("#ptOpAction") == "Revisar",
          "mudar campo exige revisar de novo")
    page.fill("#pto_qty", "100")
    page.click("#ptOpAction")
    page.wait_for_selector(".pt-op-summary")
    page.click("#ptOpAction")   # Confirmar e gravar na planilha
    page.wait_for_selector("#ptOpModal.open", state="hidden", timeout=60000)
    wait_undo(page, True)
    wait_qty(page, "SHUL4", "1887")
    check("SHUL4: compra de 100 gravada" in page.inner_text("#ptOpStatus"), "aviso de gravação")
    check(page.inner_text("#ptUndoBtn").startswith("↶ Desfazer: SHUL4 compra 100"),
          "botão desfazer: " + page.inner_text("#ptUndoBtn"))
    _sh, last = last_row()
    check(last[2] == "SHUL4" and last[3] == 100 and last[4] == 5.1, "linha gravada na cópia: %s" % last)
    page.screenshot(path=shots + "/3_apos_compra.png")
    page.click("#ptUndoBtn")
    wait_undo(page, False)
    wait_qty(page, "SHUL4", "1787")

    # ── venda ──
    open_op(page, "SHUL4", "sell")
    check(page.is_visible("label:has-text('Preço de venda')"), "rótulo muda para Preço de venda")
    review(page, "50", "5.40", "Inter")
    page.wait_for_selector(".pt-op-summary")
    s = page.inner_text(".pt-op-summary")
    check("(mantido)" in s and "Lucro realizado" in s and "1.787 → 1.737" in s,
          "prévia da venda: " + s.replace("\n", " | "))
    page.screenshot(path=shots + "/4_previa_venda.png")
    page.click("#ptOpAction")
    page.wait_for_selector("#ptOpModal.open", state="hidden", timeout=60000)
    wait_undo(page, True)
    wait_qty(page, "SHUL4", "1737")
    sh, last = last_row()
    check(sh.cell_value(0, 7) == "Preço venda" and last[3] == -50 and last[7] == 5.4,
          "venda gravada com a coluna H: %s" % last)
    page.click("#ptUndoBtn")
    wait_undo(page, False)
    wait_qty(page, "SHUL4", "1787")
    check(xlrd.open_workbook(xls).sheet_by_index(0).ncols == 7, "desfazer da venda removeu a coluna H")

    # ── erro por corretora ──
    open_op(page, "SHUL4", "sell")
    review(page, "100", "5", "Banco BTG")
    page.wait_for_function("document.getElementById('ptOpError').innerText.length > 0")
    check("Banco BTG você tem 90 SHUL4" in page.inner_text("#ptOpError"),
          "erro por corretora: " + page.inner_text("#ptOpError"))
    page.screenshot(path=shots + "/5_erro_corretora.png")
    page.click("#ptOpModal .modal-close")

    # ── zerar posição (só prévia, não grava) ──
    open_op(page, "BRAP4", "sell")
    review(page, "606", "20")
    page.wait_for_selector(".pt-op-warn")
    check("Zera a posição — BRAP4 sai da carteira" in page.inner_text(".pt-op-warn"), "aviso de zerar posição")
    page.screenshot(path=shots + "/6_zera_posicao.png")
    page.click("#ptOpModal .modal-close")

    # ── FIIs ──
    page.click('.ptab-btn[data-ptab="fiis"]')
    page.click("#fiibody tr:has-text('MXRF11') .pt-op-btn")
    check(page.inner_text("#ptOpTitle") == "Movimentar MXRF11", "± também nos FIIs")
    page.click("#ptOpModal .modal-close")

    check(errors == [], "sem erros de JS na página: %s" % errors)
    browser.close()
print("UI OK")
```

- [ ] **Step 3: Copiar o app e subir na porta 5051** (em background)

```bash
rm -rf "$SCRATCH/ui" && mkdir -p "$SCRATCH/ui" "$SCRATCH/shots"
cp -r src/backend "$SCRATCH/ui/backend" && cp -r src/frontend "$SCRATCH/ui/frontend"
python3 "$SCRATCH/ui_scratch_app.py" "$SCRATCH/ui/backend" 5051 > "$SCRATCH/ui_app.log" 2>&1   # run_in_background
```

- [ ] **Step 4: Pilotar a tela**

Run: `python3 "$SCRATCH/ui_check.py" http://127.0.0.1:5051 "$SCRATCH/shots" "$SCRATCH/ui/backend/data/B3/Custodia1775687144\$.xls"`
Expected: todas as linhas `OK …` e por fim `UI OK` (compra → desfazer → venda com coluna H → desfazer → erro por corretora → aviso de zerar → ± nos FIIs, sem erro de JS). Conferir visualmente os PNGs em `$SCRATCH/shots/` (modal, prévias, cabeçalho com "↶ Desfazer").

- [ ] **Step 5: Derrubar o app da cópia** (TaskStop do processo em background) e conferir a planilha real

Run: `sha256sum -c "$SCRATCH/custodia_real.sha256"`
Expected: `OK`.

---

### Task 8: Documentação (brain files)

**Files:**
- Modify: `src/brain/brain_architecture.md`, `src/brain/brain_frontend.md`, `src/brain/brain_calculations.md`

- [ ] **Step 1: `brain_architecture.md` — árvore (§4)**

Trocar:

```
    ├── repositories/
    │   ├── __init__.py
    │   └── stock_repository.py ← Camada de dados: leitura/escrita atômica dos JSONs
```

por:

```
    ├── repositories/
    │   ├── __init__.py
    │   ├── stock_repository.py ← Camada de dados: leitura/escrita atômica dos JSONs
    │   └── custody_repository.py ← Planilha de custódia B3: leitura + gravação via LibreOffice (botão ±)
```

Trocar:

```
    │   ├── portfolio_service.py    ← Lê B3 XLS e calcula posições
```

por:

```
    │   ├── portfolio_service.py    ← Lê B3 XLS e calcula posições (consolidate = fonte única do PM)
    │   ├── portfolio_operations_service.py ← Botão ± da Carteira: prévia, gravação, diário e desfazer
```

Trocar:

```
    │   ├── swing_positions.json    ← Diário de operações de swing (abertas + fechadas) — manual
    │   └── B3/
    │       └── Custodia*.xls       ← Arquivo de custódia exportado da B3
```

por:

```
    │   ├── swing_positions.json    ← Diário de operações de swing (abertas + fechadas) — manual
    │   ├── portfolio_operations.json ← Diário das operações ± da Carteira (backup + hash p/ desfazer)
    │   └── B3/
    │       ├── Custodia*.xls       ← Custódia B3 (+ linhas de compra/venda gravadas pelo botão ±)
    │       └── backups/            ← Cópia da planilha antes de cada gravação (30 últimas, fora do git)
```

- [ ] **Step 2: `brain_architecture.md` — §5.10 Processo**

Trocar:

```
1. Encontra o arquivo XLS mais recente em `data/B3/`
2. Parse com `xlrd` → {ticker, qtd, preco_medio, total_investido}
3. Consolida duplicatas (mesmo ticker em múltiplas corretoras)
```

por:

```
1. Encontra a planilha de custódia em `data/B3/` (`custody_repository.find_file()` — a primeira, por nome)
2. Lê as linhas A–H com `xlrd` (`custody_repository.read_rows()`)
3. Consolida por ticker com `consolidate(rows)`: compras (Qtd > 0) e vendas (Qtd < 0) de todas as corretoras; PM = Σ Total ÷ Σ Qtd; ticker com Qtd ≤ 0 sai da carteira
```

- [ ] **Step 3: `brain_architecture.md` — nova §5.10.1** (inserir logo antes da linha `### 5.11 \`api_server.py\` — Flask + Scheduler`, mantendo o `---` que a precede)

````markdown
### 5.10.1 Operações ± (compra/venda) — `custody_repository` + `portfolio_operations_service`

Botão **±** da Carteira (spec `docs/superpowers/specs/2026-10-20-carteira-operacoes-design.md`).
Cada operação **anexa uma linha** à planilha de custódia — linhas existentes nunca mudam:

| | D Qtd | E Preço médio | F Total | G | H Preço venda |
|---|---|---|---|---|---|
| Compra | +qtd | preço pago | `=Dn*En` | 0 | — |
| Venda | −qtd | PM do momento (precisão total) | `=Dn*En` | 0 | preço de venda |

**Por que LibreOffice:** a coluna F tem fórmulas `=D*E`; o xlrd só lê o valor em cache, então
xlrd→xlwt/xlutils transformaria as fórmulas em números fixos. A gravação usa o LibreOffice
headless via `python3-uno` (dependência de sistema: `libreoffice-calc` + `python3-uno`),
como se o usuário salvasse no Calc.

**`custody_repository.append_row()`** (sob `threading.Lock`):
1. exatamente **um** `.xls` em `data/B3/`; recusa se existir `.~lock.<arquivo>#` (planilha aberta no Calc) → `CustodyConflict` (HTTP 409)
2. backup em `data/B3/backups/` (`CUSTODY_BACKUP_KEEP` = 30; fora do git)
3. LibreOffice com perfil descartável abre uma **cópia de trabalho** (fora de `data/B3/`), anexa a linha (formatação copiada da linha acima), recalcula e salva "MS Excel 97" num `.tmp` em `data/B3/`
4. conferência com xlrd: células antigas idênticas, linha nova exata, H1 e posição consolidada do ticker (callback do serviço)
5. `os.replace` atômico → `{file, row, backup, sha256_after}`

Qualquer falha → `CustodyWriteError` (HTTP 500): temporário e backup descartados, planilha intacta.

**Regras** (`portfolio_operations_service`): só tickers em custódia; Qtd inteira ≥ 1; preço > 0;
data ≤ hoje; venda ≤ saldo **da corretora**; ordem cronológica (venda não pode ser anterior a
outra operação do ticker; compra não pode ser anterior a uma venda). `preview()` e `apply()`
usam o mesmo `_plan()`.

**Diário** `data/portfolio_operations.json` (`stock_repository.load/save_portfolio_operations`):
lado, qtd, preço, data, corretora, antes/depois, lucro realizado, `file`, `row`, `backup`
(relativo a `data/B3/`) e `sha256_after`. **Desfazer** (`undo_last`) restaura o backup da
última operação só se o hash atual da planilha for o `sha256_after` dela; encadeia para a anterior.

---

````

- [ ] **Step 4: `brain_architecture.md` — endpoints (§5.11)**

Trocar:

```
| `/api/portfolio` | GET | B3 XLS + valuations | Carteira com análise |
```

por:

```
| `/api/portfolio` | GET | B3 XLS + valuations | Carteira com análise (+ `brokers` por posição, `known_brokers`, `last_operation`) |
| `/api/portfolio/operations/preview` | POST | custódia (leitura) | Botão ±: valida e devolve antes/depois, lucro realizado e avisos, sem gravar |
| `/api/portfolio/operations` | POST | custódia + diário | Botão ±: grava a compra/venda como linha nova na planilha (400 validação, 409 conflito, 500 gravação) |
| `/api/portfolio/operations/undo` | POST | backup + diário | Desfaz a última operação ± (só se a planilha não mudou depois) |
```

- [ ] **Step 5: `brain_frontend.md` — §9.2** (inserir antes de `#### Cards de Resumo da Carteira (\`#portfolioSummary\`)`)

```markdown
#### Botão ± — Comprar / vender (grava na planilha de custódia)

Antes de cada ticker (Ações e FIIs) há um botão **±** (`.pt-op-btn`, helper `ptOpButton(ticker)`) que abre o modal `#ptOpModal` sem abrir o modal de detalhe (`stopPropagation`).

- Mostra a posição atual: qtd, PM, investido e quantidade por corretora (campo `brokers` da posição).
- Escolha obrigatória **Compra** / **Venda** (nada pré-selecionado; campos travados até escolher). Campos: Quantidade, Preço pago / Preço de venda, Data (padrão e máximo = hoje), Corretora (compra: `known_brokers`; venda: só corretoras com saldo do ticker; padrão = a de maior saldo).
- **Dois passos:** `Revisar` → `POST /api/portfolio/operations/preview` mostra Qtd/PM/Investido antes → depois (venda: "PM (mantido)" + lucro realizado; venda total: faixa vermelha "Zera a posição"). Mudar qualquer campo exige revisar de novo. `Confirmar e gravar na planilha` → `POST /api/portfolio/operations`.
- Depois de gravar: aviso por 6 s em `#ptOpStatus` e recarga silenciosa (`_ptReloadAfterChange`: `GET /api/portfolio` + `loadPortfolioTickers()`, sem trocar de sub-aba).
- **Desfazer:** `#ptUndoBtn` no cabeçalho ("↶ Desfazer: TICKER compra|venda N (dd/mm/aa)") aparece quando `last_operation.undoable`; pede confirmação e chama `POST /api/portfolio/operations/undo`.
- O estado vem de `GET /api/portfolio` (`known_brokers`, `last_operation` e `brokers` por posição) e é aplicado por `_applyPortfolioJson(json)`, usado também por `loadPortfolio()` e `silentRefresh()`.
- A conta do PM é sempre do backend (regra em `brain_calculations.md` §7.14).

```

- [ ] **Step 6: `brain_frontend.md` — §11.4 B3** — trocar:

```
Local: data/B3/Custodia*.xls
Leitura: xlrd (Python)
Campos: ticker, quantidade, preço médio, total investido
Atualização: manual (download do portal B3)
```

por:

```
Local: data/B3/Custodia*.xls (aba única template_operation, colunas A–H)
Leitura: xlrd (custody_repository.read_rows)
Campos: data, corretora, ticker, quantidade, preço médio, total investido (=D*E), retorno, preço venda (H)
Atualização: exportação da B3 + edição manual no Calc + botão ± da Carteira
             (gravação pelo LibreOffice headless, que preserva as fórmulas)
```

- [ ] **Step 7: `brain_calculations.md` — nova §7.14** (inserir logo antes da linha `### 7.10 DCF — Valor Intrínseco (VI)`)

````markdown
### 7.14 Carteira — Preço Médio nas Operações ± (compra/venda)

Cada linha da planilha de custódia é um lançamento; o PM sai de `portfolio_service.consolidate(rows)`:

```python
qtd         = Σ Qtd               # vendas entram com Qtd negativa
total_inv   = Σ Total             # venda: Total = −qtd × PM do momento
preco_medio = total_inv / qtd     # consolidado entre corretoras (por CPF, como a Receita)
```

**Compra** (muda o PM):
```python
pm_novo = (total_inv + qtd_compra * preco_pago) / (qtd + qtd_compra)
```

**Venda** (mantém o PM):
```python
total_inv_novo  = total_inv - qtd_venda * pm      # PM inalterado
lucro_realizado = (preco_venda - pm) * qtd_venda
```

A linha de venda grava o PM em **precisão total** (coluna E): arredondar desloca o PM que sobra
(3 ações com Total 10,00 → vender 1 com −3,33 deixaria PM 3,335).

**Exemplo** (SHUL4: 1.911 ações, Σ Total 9.336,75, PM 4,8858): compra 100 a 5,10 → 2.011 ações,
PM 4,896445; depois venda 50 a 5,40 → 1.961 ações, PM 4,896445 (mantido), lucro realizado +25,18.

**Validações:** venda ≤ saldo da corretora escolhida; venda não pode ter data anterior a outra
operação do ticker e compra não pode ter data anterior a uma venda (o PM gravado na venda ficaria
errado). Taxas/emolumentos não entram (lançar o preço já com a taxa, se quiser).

---

````

- [ ] **Step 8: `brain_calculations.md` — tabela de limiares (fim do arquivo)** — acrescentar:

```markdown

### Carteira — Operações ± (compra/venda na custódia)

| Parâmetro | Valor | Constante |
|---|---|---|
| Backups da planilha mantidos | 30 | `CUSTODY_BACKUP_KEEP = 30` |
| Tempo máximo do LibreOffice por gravação | 60 s | `CUSTODY_LO_TIMEOUT_SECONDS = 60` |
| Tolerância da conferência pós-gravação | R$ 0,000001 | `CUSTODY_FLOAT_TOLERANCE = 1e-6` |
```

- [ ] **Step 9: Commit**

```bash
git add src/brain/brain_architecture.md src/brain/brain_frontend.md src/brain/brain_calculations.md
git commit -m "docs(carteira): brain — operações ±, custody_repository e regra do PM"
```

---

### Task 9: Verificação final

- [ ] **Step 1: Suíte completa**

Run: `cd src/backend && python3 -m pytest tests/ -q -p no:cacheprovider 2>&1 | grep -E "^FAILED|Tests run|Passed|Failures|Errors"`
Expected: `Tests run : 281`, `Failures : 7` — exatamente as 7 ambientais conhecidas (`test_price_service.py` ×4, `TestArquivoReal` ×3). Qualquer outra falha é regressão.

- [ ] **Step 2: Planilha real intacta e sem diário criado**

Run: `sha256sum -c "$SCRATCH/custodia_real.sha256" && ls src/backend/data/portfolio_operations.json 2>&1 | tail -1`
Expected: `OK` e `No such file or directory` (o diário só nasce na primeira operação real).

- [ ] **Step 3: Working tree**

Run: `git status --short`
Expected: só arquivos de `src/backend/data/` (dados que o app atualiza sozinho).

- [ ] **Step 4: Avisar o usuário** que está pronto e que a primeira operação real é dele: reiniciar o `api_server.py`, abrir Carteira → ± → Compra/Venda → Revisar → Confirmar, com a planilha **fechada** no Calc.
