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
