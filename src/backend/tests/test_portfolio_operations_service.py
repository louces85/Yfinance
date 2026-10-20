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
