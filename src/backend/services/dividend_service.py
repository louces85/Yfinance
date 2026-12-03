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
