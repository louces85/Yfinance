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
import importlib.util
import json
import math
import os
import platform
import shutil
import subprocess
import sys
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
# Descoberta multiplataforma do LibreOffice (Linux system, Linux .venv e macOS)
# ---------------------------------------------------------------------------

_MACOS_SOFFICE_CANDIDATES = (
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    os.path.expanduser("~/Applications/LibreOffice.app/Contents/MacOS/soffice"),
)

_EXTERNAL_UNO_PYTHON_CANDIDATES = (
    "/Applications/LibreOffice.app/Contents/Resources/python",
    os.path.expanduser("~/Applications/LibreOffice.app/Contents/Resources/python"),
    "/usr/bin/python3",
)


def _find_soffice() -> Optional[str]:
    """Localiza o binário `soffice` no PATH ou no bundle padrão do macOS."""
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    for cand in _MACOS_SOFFICE_CANDIDATES:
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def _find_external_uno_python() -> Optional[str]:
    """Quando o Python atual (ex.: .venv ou macOS) não possui `uno`, localiza o Python
    embutido do LibreOffice (macOS) ou `/usr/bin/python3` com `python3-uno` (Linux)."""
    for cand in _EXTERNAL_UNO_PYTHON_CANDIDATES:
        if not (os.path.isfile(cand) and os.access(cand, os.X_OK)):
            continue
        if os.path.abspath(cand) == os.path.abspath(sys.executable):
            continue
        try:
            proc = subprocess.run(
                [cand, "-c", "import uno"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
            if proc.returncode == 0:
                return cand
        except Exception:
            continue
    return None


def _missing_lo_hint() -> str:
    if platform.system() == "Darwin":
        return (
            "LibreOffice não encontrado no macOS. Instale com: "
            "brew install --cask libreoffice"
        )
    return (
        "LibreOffice (python3-uno) não encontrado. No Linux instale com: "
        "sudo apt install libreoffice-calc python3-uno"
    )


_EXTERNAL_UNO_APPEND_SCRIPT = r"""
import json, os, shutil, subprocess, sys, tempfile, threading, time
from datetime import date
import uno
from com.sun.star.beans import PropertyValue
from com.sun.star.connection import NoConnectException

payload = json.loads(sys.argv[1])
soffice = payload["soffice"]
src_copy = payload["src_copy"]
dst = payload["dst"]
new_index = int(payload["new_index"])
timeout = float(payload["timeout"])
val_date = date.fromisoformat(payload["date"])
broker = payload["broker"]
ticker = payload["ticker"]
qty = int(payload["qty"])
price = float(payload["price"])
sale_price = payload.get("sale_price")
sale_header = payload["sale_header"]
lo_filter = payload["lo_filter"]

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
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
)
out = {"ok": False, "kind": "write", "msg": "erro desconhecido"}

def _worker():
    try:
        local = uno.getComponentContext()
        resolver = local.ServiceManager.createInstanceWithContext(
            "com.sun.star.bridge.UnoUrlResolver", local)
        ctx = None
        while ctx is None:
            try:
                ctx = resolver.resolve("uno:pipe,name=%s;urp;StarOffice.ComponentContext" % pipe)
            except NoConnectException:
                if proc.poll() is not None:
                    raise
                time.sleep(0.1)
        desktop = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
        try:
            doc = desktop.loadComponentFromURL(
                uno.systemPathToFileUrl(src_copy), "_blank", 0, (make_prop("Hidden", True),))
            try:
                sheet = doc.Sheets.getByIndex(0)
                for c in range(8):
                    if sheet.getCellByPosition(c, new_index).getType().value != "EMPTY":
                        out.update({"ok": False, "kind": "write", "msg": "a linha %d da planilha não está vazia" % (new_index + 1)})
                        return
                if new_index > 1:
                    src_range = sheet.getCellRangeByPosition(0, new_index - 1, 6, new_index - 1).getRangeAddress()
                    sheet.copyRange(sheet.getCellByPosition(0, new_index).getCellAddress(), src_range)
                null = doc.NullDate
                serial = (val_date - date(null.Year, null.Month, null.Day)).days
                n = new_index + 1
                sheet.getCellByPosition(0, new_index).setValue(serial)
                sheet.getCellByPosition(1, new_index).setString(broker)
                sheet.getCellByPosition(2, new_index).setString(ticker)
                sheet.getCellByPosition(3, new_index).setValue(qty)
                sheet.getCellByPosition(4, new_index).setValue(price)
                sheet.getCellByPosition(5, new_index).setFormula("=D%d*E%d" % (n, n))
                sheet.getCellByPosition(6, new_index).setValue(0)
                if sale_price is not None:
                    header = sheet.getCellByPosition(7, 0)
                    if header.getString() not in ("", sale_header):
                        out.update({"ok": False, "kind": "conflict", "msg": "A coluna H da planilha já é usada (cabeçalho '%s')." % header.getString()})
                        return
                    header.setString(sale_header)
                    sheet.getCellByPosition(7, new_index).setValue(float(sale_price))
                doc.calculateAll()
                doc.storeToURL(
                    uno.systemPathToFileUrl(dst),
                    (make_prop("FilterName", lo_filter), make_prop("Overwrite", True))
                )
                out.update({"ok": True, "kind": "ok", "msg": ""})
            finally:
                doc.close(True)
        finally:
            try:
                desktop.terminate()
            except Exception:
                pass
    except Exception as e:
        out.update({"ok": False, "kind": "write", "msg": "Falha no LibreOffice: %s %s" % (type(e).__name__, e)})

t = threading.Thread(target=_worker, daemon=True)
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
    out = {"ok": False, "kind": "write", "msg": "LibreOffice não respondeu em %ds." % int(timeout)}
print(json.dumps(out))
"""


def _append_via_external_uno(
    uno_py: str,
    soffice: str,
    src_copy: str,
    dst: str,
    values: dict,
    new_index: int,
    timeout: float,
) -> None:
    payload = {
        "soffice":     soffice,
        "src_copy":    src_copy,
        "dst":         dst,
        "new_index":   new_index,
        "timeout":     timeout,
        "date":        values["date"].isoformat(),
        "broker":      values["broker"],
        "ticker":      values["ticker"],
        "qty":         int(values["qty"]),
        "price":       float(values["price"]),
        "sale_price":  float(values["sale_price"]) if values.get("sale_price") is not None else None,
        "sale_header": SALE_PRICE_HEADER,
        "lo_filter":   LO_FILTER,
    }
    try:
        proc = subprocess.run(
            [uno_py, "-c", _EXTERNAL_UNO_APPEND_SCRIPT, json.dumps(payload)],
            capture_output=True,
            text=True,
            timeout=timeout + 20,
        )
    except subprocess.TimeoutExpired:
        raise CustodyWriteError("LibreOffice não respondeu em %ds." % int(timeout))

    stdout_lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
    if not stdout_lines:
        stderr_msg = (proc.stderr or "").strip()
        raise CustodyWriteError(
            "Falha ao executar Python UNO do LibreOffice: %s" % (stderr_msg or ("exit %d" % proc.returncode))
        )
    try:
        res = json.loads(stdout_lines[-1])
    except ValueError:
        raise CustodyWriteError("Resposta inválida do LibreOffice UNO: %s" % stdout_lines[-1])

    if not res.get("ok"):
        if res.get("kind") == "conflict":
            raise CustodyConflict(res.get("msg") or "Conflito na planilha.")
        raise CustodyWriteError(res.get("msg") or "Falha no LibreOffice.")


# ---------------------------------------------------------------------------
# LibreOffice headless (em processo quando `uno` está disponível no Python atual)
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
        raise CustodyWriteError(_missing_lo_hint())
    soffice = _find_soffice()
    if not soffice:
        raise CustodyWriteError(_missing_lo_hint())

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
            has_inproc_uno = importlib.util.find_spec("uno") is not None
            soffice_bin = _find_soffice()
            if has_inproc_uno and soffice_bin:
                _run_in_soffice(
                    _lo_append_work(work_copy, tmp, values, new_index),
                    rules.CUSTODY_LO_TIMEOUT_SECONDS,
                )
            else:
                uno_py = _find_external_uno_python() if soffice_bin else None
                if soffice_bin and uno_py:
                    _append_via_external_uno(
                        uno_py,
                        soffice_bin,
                        work_copy,
                        tmp,
                        values,
                        new_index,
                        rules.CUSTODY_LO_TIMEOUT_SECONDS,
                    )
                else:
                    raise CustodyWriteError(_missing_lo_hint())
            _verify_append(before, tmp, values, new_index)
            if verify is not None:
                verify(read_rows(tmp))
            sha = file_sha256(tmp)
            shutil.copymode(path, tmp)   # mkstemp cria 0600; a planilha mantém a permissão dela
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
            shutil.copymode(path, tmp)
            os.replace(tmp, path)
        except Exception:
            _unlink_quiet(tmp)
            raise
        return file_sha256(path)
