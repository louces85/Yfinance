"""
Serviço de coleta de histórico via yfinance + StatusInvest.
Persiste em data/stock_history.json via stock_repository.

Inclui:
  - Janela exata de 365 dias p/ `dividends_sum_12m` (compatível tz-aware/naive)
  - Fallback no StatusInvest (`/acao/companytickerprovents`) para recuperar elétricas
    com buracos na série `.dividends` do yfinance (ex.: ISAE4, CPFE3, CPLE3)
  - `dividend_growing` truncado em 1.40x mediana p/ neutralizar reservas extraordinárias
  - Conversão cambial determinística USD -> BRL em `net_income_per_year` (PRIO3, VALE3, EMBJ3)
  - Cálculo de `payout` efetivo quando `/acao/payoutresult` vier None ou distorcido
  - Escrita em lote via `repo.save_history_batch()`
"""

import math
import os
import sys
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional

import httpx
import yfinance

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.rules import DIVIDEND_YEARS_MIN, HISTORY_UPDATE_INTERVAL_DAYS
from repositories import stock_repository as repo
from services import fx_sanitizer
from services.buffett_fetcher import fetch_cashflow, fetch_trends

_STATUSINVEST_PAYOUT_URL = "https://statusinvest.com.br/acao/payoutresult?code={ticker}"
_STATUSINVEST_PROVENTS_URL = (
    "https://statusinvest.com.br/acao/companytickerprovents?ticker={ticker}&chartProventsType=2"
)
_STATUSINVEST_HEADERS = {
    "user-agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/134.0.0.0 Safari/537.36",
    "accept": "application/json, text/plain, */*",
    "referer": "https://statusinvest.com.br/",
}


def _needs_update(ticker: str) -> bool:
    entry = repo.get_history(ticker)
    if entry is None:
        return True
    last_updated_str = entry.get("last_updated")
    if not last_updated_str:
        return True
    last_updated = datetime.fromisoformat(last_updated_str)
    return datetime.now() - last_updated > timedelta(days=HISTORY_UPDATE_INTERVAL_DAYS)


def fetch_payout(ticker: str) -> Optional[float]:
    """Busca o payout ratio mais recente do StatusInvest."""
    url = _STATUSINVEST_PAYOUT_URL.format(ticker=ticker.lower())
    try:
        timeout = httpx.Timeout(5.0, read=10.0)
        with httpx.Client(headers=_STATUSINVEST_HEADERS, timeout=timeout, follow_redirects=True) as client:
            response = client.get(url)

        if response.status_code != 200:
            return None

        data = response.json()
        if not data or not isinstance(data, dict):
            return None

        actual = data.get("actual")
        if actual is None:
            return None

        value = float(actual)
        return round(value, 2) if value > 0 else None
    except Exception:
        return None


def fetch_statusinvest_dividends_fallback(ticker: str, target_years: List[str]) -> Dict[str, float]:
    """Busca soma anual de proventos no StatusInvest para suprir buracos de yfinance (.dividends).
    Aceita tanto `assetEarningsYearlyModels` quanto `assetEarningsModels` agrupado por data-com (`ed`)."""
    url = _STATUSINVEST_PROVENTS_URL.format(ticker=ticker.upper())
    target_set = set(str(y) for y in target_years)
    out: Dict[str, float] = {}
    try:
        headers = dict(_STATUSINVEST_HEADERS)
        headers["referer"] = "https://statusinvest.com.br/acoes/%s" % ticker.lower()
        timeout = httpx.Timeout(6.0, read=12.0)
        with httpx.Client(headers=headers, timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url)

        if resp.status_code != 200:
            return {}
        payload = resp.json()
        if not isinstance(payload, dict):
            return {}

        yearly_models = payload.get("assetEarningsYearlyModels")
        if isinstance(yearly_models, list) and yearly_models:
            for item in yearly_models:
                yr_str = str(item.get("rank", ""))
                val = item.get("value")
                if yr_str in target_set and val is not None:
                    fval = float(val)
                    if fval > 0 and not math.isnan(fval):
                        out[yr_str] = round(fval, 4)

        if not out:
            raw_models = payload.get("assetEarningsModels")
            if isinstance(raw_models, list):
                acc: Dict[str, float] = {}
                for ev in raw_models:
                    ed = str(ev.get("ed") or "")  # DD/MM/YYYY
                    val = ev.get("v")
                    parts = ed.split("/")
                    if len(parts) == 3 and val is not None:
                        yr_str = parts[2]
                        if yr_str in target_set:
                            fv = float(val)
                            if fv > 0 and not math.isnan(fv):
                                acc[yr_str] = acc.get(yr_str, 0.0) + fv
                for yr_str, total_v in acc.items():
                    out[yr_str] = round(total_v, 4)

        return out
    except Exception:
        return {}


def fetch_history(ticker: str) -> Optional[dict]:
    """Busca histórico de preços 6m, dividendos 5a (c/ fallback SI), lucro 5a (BRL), payout efetivo e Buffett."""
    t_up = ticker.upper()
    yf_ticker_str = "%s.SA" % t_up
    current_year = datetime.now().year
    target_years = [str(current_year - i) for i in range(1, DIVIDEND_YEARS_MIN + 1)]

    try:
        yf_ticker = yfinance.Ticker(yf_ticker_str)

        # --- Preço: min/max 6 meses ---
        hist_price = yf_ticker.history(period="6mo")
        if hist_price.empty:
            return None

        low_series = hist_price["Low"].dropna()
        high_series = hist_price["High"].dropna()
        low_series = low_series[low_series > 0]
        high_series = high_series[high_series > 0]

        if low_series.empty or high_series.empty:
            return None

        price_max_6m = float(high_series.max())
        if math.isnan(price_max_6m) or price_max_6m <= 0:
            return None

        threshold = price_max_6m * 0.05
        low_series = low_series[low_series >= threshold]
        if low_series.empty:
            return None

        price_min_6m = float(low_series.min())
        if math.isnan(price_min_6m):
            return None

        # --- Score de acumulação silenciosa legado (mantido p/ retrocompatibilidade até Etapa 5) ---
        close_avg = float(hist_price["Close"].mean())
        volume_col = hist_price["Volume"] if "Volume" in hist_price.columns else None
        if volume_col is not None and not volume_col.empty:
            vol_nonzero = volume_col[volume_col > 0]
            volume_avg = float(vol_nonzero.mean()) if not vol_nonzero.empty else 0.0
            if volume_avg > 0:
                cond = (hist_price["Close"] < close_avg) & (volume_col < volume_avg)
                accumulation_score = round(float(cond.sum()) / len(hist_price) * 100, 1)
            else:
                accumulation_score = None
        else:
            volume_avg = 0.0
            accumulation_score = None

        # --- Dividendos: últimos 5 anos via yfinance ---
        dividends = yf_ticker.dividends
        dividends_per_year: Dict[str, float] = {}
        years_with_dividends = 0

        for year in target_years:
            if dividends is not None and len(dividends) > 0:
                year_divs = dividends[dividends.index.year == int(year)].dropna()
                year_divs = year_divs[year_divs > 0]
                year_total = float(year_divs.sum()) if not year_divs.empty else 0.0
            else:
                year_total = 0.0
            if math.isnan(year_total):
                year_total = 0.0
            dividends_per_year[year] = round(year_total, 4)
            if year_total > 0:
                years_with_dividends += 1

        paid_dividends_5_years = years_with_dividends == DIVIDEND_YEARS_MIN
        dividends_source = "yfinance"

        ind = repo.get_indicators_by_ticker(t_up) or {}
        try:
            ind_dy = float(ind.get("dy") or 0.0)
        except (TypeError, ValueError):
            ind_dy = 0.0
        try:
            ind_lpa = float(ind.get("lpa")) if ind.get("lpa") is not None else None
        except (TypeError, ValueError):
            ind_lpa = None

        # Fallback StatusInvest p/ resgatar elétricas/pagadoras c/ buraco no yfinance (ex: ISAE4, CPFE3, CPLE3)
        if not paid_dividends_5_years and ind_dy > 0 and (ind_lpa is not None and ind_lpa > 0):
            si_divs = fetch_statusinvest_dividends_fallback(t_up, target_years)
            patched_any = False
            for y in target_years:
                if dividends_per_year.get(y, 0.0) <= 0.0 and si_divs.get(y, 0.0) > 0.0:
                    dividends_per_year[y] = round(float(si_divs[y]), 4)
                    patched_any = True
            if patched_any:
                dividends_source = "yfinance+statusinvest_fallback"
                years_with_dividends = sum(1 for v in dividends_per_year.values() if v > 0)
                paid_dividends_5_years = years_with_dividends == DIVIDEND_YEARS_MIN

        _years_asc = sorted(dividends_per_year.keys())
        _weights = list(range(1, len(_years_asc) + 1))
        avg_dividends_5y = round(
            sum(dividends_per_year[y] * w for y, w in zip(_years_asc, _weights))
            / sum(_weights),
            4,
        )

        # --- Soma de dividendos dos últimos 365 dias exatos ---
        if dividends is not None and len(dividends) > 0:
            idx_tz = getattr(dividends.index, "tz", None)
            cutoff_dt = (
                datetime.now(tz=idx_tz) - timedelta(days=365)
                if idx_tz is not None
                else datetime.now() - timedelta(days=365)
            )
            recent_divs = dividends[dividends.index >= cutoff_dt].dropna()
            dividends_sum_12m = round(float(recent_divs[recent_divs > 0].sum()), 4)
        else:
            dividends_sum_12m = 0.0

        # Dividendo crescente blindado contra spikes extraordinários de reservas (1.40x mediana)
        dividend_growing = fx_sanitizer.compute_dividend_growing_capped(dividends_per_year)

        # --- Lucro líquido: últimos 5 anos (convertido p/ BRL se moeda funcional estrangeira) ---
        net_income_per_year: Dict[str, Optional[float]] = {}
        yf_rev_map: Dict[str, float] = {}

        try:
            financials = yf_ticker.financials
            if financials is not None and not financials.empty:
                for col in financials.columns:
                    yr_s = str(col.year)
                    if "Total Revenue" in financials.index:
                        rv = financials.loc["Total Revenue", col]
                        if rv is not None and not math.isnan(float(rv)):
                            yf_rev_map[yr_s] = float(rv)
                for year in target_years:
                    year_int = int(year)
                    matching = [col for col in financials.columns if col.year == year_int]
                    if matching and "Net Income" in financials.index:
                        value = financials.loc["Net Income", matching[0]]
                        if value is not None and not math.isnan(float(value)):
                            net_income_per_year[year] = round(float(value), 2)
                        else:
                            net_income_per_year[year] = None
                    else:
                        net_income_per_year[year] = None
            else:
                net_income_per_year = {year: None for year in target_years}
        except Exception:
            net_income_per_year = {year: None for year in target_years}

        fin_si = repo.get_financials(t_up) or {}
        fx_map = fx_sanitizer.infer_fx_rates_by_year(
            ticker=t_up,
            si_dre=fin_si.get("dre"),
            si_cf=fin_si.get("fluxo_caixa"),
            yf_inc_map={"revenue": yf_rev_map, "net_income": net_income_per_year},
        )
        fx_converted = bool(fx_map)
        if fx_map:
            net_income_per_year = fx_sanitizer.convert_series_to_brl(net_income_per_year, fx_map)

        years_with_positive_income = sum(
            1 for v in net_income_per_year.values() if v is not None and v > 0
        )
        years_with_data = sum(1 for v in net_income_per_year.values() if v is not None)
        positive_income_5_years = (
            years_with_positive_income == years_with_data
            and years_with_data >= DIVIDEND_YEARS_MIN - 1
        )

        # --- Payout efetivo (StatusInvest validado ou calculado por LPA) ---
        payout_si = fetch_payout(t_up)
        div_ref_annual = dividends_sum_12m if dividends_sum_12m > 0 else avg_dividends_5y
        payout, payout_source = fx_sanitizer.compute_effective_payout(
            payout_si, div_ref_annual, ind_lpa
        )

        buffett_cf = fetch_cashflow(t_up)
        buffett_tr = fetch_trends(t_up)
        if buffett_cf.get("fx_converted") or buffett_tr.get("fx_converted"):
            fx_converted = True

        return {
            "price_min_6m":               round(price_min_6m, 2),
            "price_max_6m":               round(price_max_6m, 2),
            "close_avg_6m":               round(close_avg, 2),
            "volume_avg_6m":              round(volume_avg, 0),
            "accumulation_score":         accumulation_score,
            "dividends_per_year":         dividends_per_year,
            "dividends_source":           dividends_source,
            "years_with_dividends":       years_with_dividends,
            "paid_dividends_5_years":     paid_dividends_5_years,
            "avg_dividends_5y":           avg_dividends_5y,
            "dividends_sum_12m":          dividends_sum_12m,
            "dividend_growing":           dividend_growing,
            "net_income_per_year":        net_income_per_year,
            "years_with_positive_income": years_with_positive_income,
            "positive_income_5_years":    positive_income_5_years,
            "payout":                     payout,
            "payout_raw_si":              payout_si,
            "payout_source":              payout_source,
            "fx_converted":               fx_converted,
            "buffett_cashflow":           buffett_cf,
            "buffett_trends":             buffett_tr,
        }
    except Exception:
        return None


def update_ticker(ticker: str, force: bool = False) -> Optional[dict]:
    """Busca e persiste o histórico de um ticker individual."""
    if not repo.is_ticker_valid(ticker):
        return None
    if not force and not _needs_update(ticker):
        return repo.get_history(ticker)

    data = fetch_history(ticker)
    if data is not None:
        repo.save_history(ticker, data)
    return data


def update_all(tickers: Optional[List[str]] = None, force: bool = False, delay: float = 0.5) -> dict:
    """Atualiza históricos em lote gravando via `repo.save_history_batch()`."""
    if tickers is None:
        tickers = repo.get_valid_tickers()
        if not tickers:
            tickers = repo.get_tickers_list()

    results = {}
    batch_to_save: Dict[str, dict] = {}
    total = len(tickers)
    for i, ticker in enumerate(tickers, 1):
        if not repo.is_ticker_valid(ticker):
            results[ticker] = None
            print(f"[{i:4d}/{total}] {ticker:<12} SKIP (inválido)")
            continue

        if not force and not _needs_update(ticker):
            entry = repo.get_history(ticker)
            results[ticker] = entry
        else:
            entry = fetch_history(ticker)
            results[ticker] = entry
            if entry is not None:
                batch_to_save[ticker.upper()] = entry

        if entry:
            div_years = entry.get("years_with_dividends", 0)
            avg_div = entry.get("avg_dividends_5y", 0.0)
            inc_years = entry.get("years_with_positive_income", 0)
            inc_data = sum(1 for v in (entry.get("net_income_per_year") or {}).values() if v is not None)
            payout = entry.get("payout")
            payout_str = "%.1f%%" % payout if payout is not None else "N/A"
            print(
                f"[{i:4d}/{total}] {ticker:<12} "
                f"min={entry['price_min_6m']:6.2f}  max={entry['price_max_6m']:6.2f}  "
                f"div={div_years}/{DIVIDEND_YEARS_MIN} avg=R${avg_div:.4f}  "
                f"income={inc_years}/{inc_data}(req>={DIVIDEND_YEARS_MIN - 1})  payout={payout_str}"
            )
        else:
            print(f"[{i:4d}/{total}] {ticker:<12} FALHA")
        if delay > 0:
            time.sleep(delay)

    if batch_to_save:
        repo.save_history_batch(batch_to_save, allow_shrink=False)

    success = sum(1 for v in results.values() if v is not None)
    print("\nConcluído: %d/%d históricos atualizados." % (success, total))
    return results


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    force = "--force" in sys.argv

    tickers_arg = [t.upper() for t in args] if args else None
    update_all(tickers=tickers_arg, force=force)
