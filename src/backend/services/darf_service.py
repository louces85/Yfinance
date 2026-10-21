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
