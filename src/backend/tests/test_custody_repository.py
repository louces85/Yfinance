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
import stat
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


def _mode(path):
    return stat.S_IMODE(os.stat(str(path)).st_mode)


def test_restore_backup_keeps_file_permissions(b3):
    path = b3 / "Custodia1$.xls"
    path.write_bytes(b"depois")
    os.chmod(str(path), 0o664)
    backup = b3 / "backups" / "b.xls"
    backup.parent.mkdir()
    backup.write_bytes(b"antes")
    custody_repository.restore_backup(
        str(backup), custody_repository.file_sha256(str(path)), "Custodia1$.xls")
    assert _mode(path) == 0o664   # o temporário nasce 0600; a planilha não pode herdar isso


def test_missing_lo_hint_and_external_uno_discovery(b3, monkeypatch):
    """Garante mensagem acionável quando LibreOffice não existe e delegação ao Python UNO externo no macOS/.venv."""
    (b3 / "Custodia1$.xls").write_bytes(b"x")
    monkeypatch.setattr(custody_repository, "_cells", lambda _p: [["Data", "Corretora"]])
    monkeypatch.setattr(custody_repository.importlib.util, "find_spec", lambda _n: None)
    monkeypatch.setattr(custody_repository, "_find_soffice", lambda: None)

    with pytest.raises(custody_repository.CustodyWriteError, match="LibreOffice"):
        custody_repository.append_row({
            "date": date(2026, 12, 30), "broker": "Inter", "ticker": "LEVE3",
            "qty": 45, "price": 32.02, "sale_price": None,
        })

    called = {}

    def _fake_ext(uno_py, soffice, src_copy, dst, values, new_index, timeout):
        called["uno_py"] = uno_py
        called["soffice"] = soffice
        called["ticker"] = values["ticker"]
        with open(dst, "wb") as fh:
            fh.write(b"written")

    monkeypatch.setattr(custody_repository, "_find_soffice", lambda: "/Applications/LibreOffice.app/Contents/MacOS/soffice")
    monkeypatch.setattr(custody_repository, "_find_external_uno_python", lambda: "/Applications/LibreOffice.app/Contents/Resources/python")
    monkeypatch.setattr(custody_repository, "_append_via_external_uno", _fake_ext)
    monkeypatch.setattr(custody_repository, "_verify_append", lambda *a, **k: None)

    out = custody_repository.append_row({
        "date": date(2026, 12, 30), "broker": "Inter", "ticker": "LEVE3",
        "qty": 45, "price": 32.02, "sale_price": None,
    })
    assert called["ticker"] == "LEVE3"
    assert called["uno_py"].endswith("Resources/python")
    assert out["row"] == 1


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
def test_append_keeps_file_permissions(custody):
    os.chmod(str(custody), 0o664)
    custody_repository.append_row({
        "date": date(2026, 10, 20), "broker": "Inter", "ticker": "SHUL4",
        "qty": 100, "price": 5.10, "sale_price": None})
    assert _mode(custody) == 0o664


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
