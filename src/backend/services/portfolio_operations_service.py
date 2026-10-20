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
