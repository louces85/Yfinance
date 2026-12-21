"""
Buffett Fetcher — Fase 2 (qualidade de caixa) e Fase 3 (tendências 4 anos).

Integrado com `fx_sanitizer` para converter automaticamente demonstrativos em
moeda estrangeira (ex.: PRIO3, VALE3, EMBJ3 em USD no yfinance) para BRL, e
com estados tri-state (`True` | `False` | `None`) para FCF e Owner Earnings.
"""

import math
import os
import sys
from typing import Dict, List, Optional

import numpy as np
import yfinance

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import rules
from repositories import stock_repository as repo
from services import fx_sanitizer

_DA_ROW_CANDIDATES = (
    "Depreciation And Amortization",
    "Depreciation Amortization Depletion",
    "Reconciled Depreciation",
    "Depreciation",
)


def _safe_row(df, name: str) -> Optional[float]:
    if df is None or df.empty or name not in df.index:
        return None
    try:
        val = df.loc[name].iloc[0]
        f = float(val)
        return None if math.isnan(f) else f
    except (TypeError, ValueError, IndexError):
        return None


def _safe_da_row(df) -> Optional[float]:
    for cand in _DA_ROW_CANDIDATES:
        v = _safe_row(df, cand)
        if v is not None:
            return v
    return None


def _extract_year_map(df, row_names) -> Dict[str, float]:
    if df is None or df.empty:
        return {}
    if isinstance(row_names, str):
        row_names = (row_names,)
    chosen = None
    for rn in row_names:
        if rn in df.index:
            chosen = rn
            break
    if chosen is None:
        return {}
    out: Dict[str, float] = {}
    for i, col in enumerate(df.columns):
        try:
            yr = str(col.year)
            v = float(df.loc[chosen].iloc[i])
            if not math.isnan(v):
                out[yr] = v
        except (AttributeError, TypeError, ValueError, IndexError):
            pass
    return out


def _resolve_ticker_fx_map(ticker: str, yf_Ticker_obj, inc_df, cf_df) -> Dict[str, float]:
    fin_curr = None
    try:
        fi = getattr(yf_Ticker_obj, "fast_info", None)
        if fi is not None:
            fin_curr = getattr(fi, "currency", None)
    except Exception:
        fin_curr = None

    fin_si = repo.get_financials(ticker) or {}
    si_dre = fin_si.get("dre") or {}
    si_cf = fin_si.get("fluxo_caixa") or {}

    yf_inc_map = {
        "revenue":    _extract_year_map(inc_df, "Total Revenue"),
        "net_income": _extract_year_map(inc_df, "Net Income"),
    }
    yf_cf_map = {
        "fco":   _extract_year_map(cf_df, "Operating Cash Flow"),
        "capex": _extract_year_map(cf_df, "Capital Expenditure"),
    }
    # Nota: fast_info.currency em .SA é 'BRL' (moeda de pregão), por isso não
    # passamos 'BRL' como bloqueador de financialCurrency — infer_fx_rates_by_year
    # confronta diretamente Receita_SI_BRL e FCO_SI_BRL contra os DataFrames!
    explicit_fc = fin_curr if (fin_curr and str(fin_curr).upper() != "BRL") else None
    return fx_sanitizer.infer_fx_rates_by_year(
        ticker=ticker,
        si_dre=si_dre,
        si_cf=si_cf,
        yf_inc_map=yf_inc_map,
        yf_cf_map=yf_cf_map,
        financial_currency=explicit_fc,
    )


def fetch_cashflow(ticker: str) -> dict:
    """Busca FCF e Owner Earnings do exercício mais recente via yfinance (convertendo p/ BRL se necessário)."""
    try:
        yft = yfinance.Ticker("%s.SA" % ticker.upper())
        cf = yft.cashflow
        inc = yft.income_stmt

        capex = _safe_row(cf, "Capital Expenditure")
        da = _safe_da_row(cf)
        fco = _safe_row(cf, "Operating Cash Flow")
        net_income = _safe_row(inc, "Net Income")

        fx_map = _resolve_ticker_fx_map(ticker, yft, inc, cf)
        fx_converted = bool(fx_map)
        if fx_map:
            latest_yr = None
            if cf is not None and not cf.empty:
                try:
                    latest_yr = str(cf.columns[0].year)
                except Exception:
                    latest_yr = None
            fx_rate = fx_map.get(str(latest_yr)) or fx_map.get("_default", rules.FX_DEFAULT_USD_BRL)
            if capex is not None:
                capex = round(capex * fx_rate, 2)
            if da is not None:
                da = round(da * fx_rate, 2)
            if fco is not None:
                fco = round(fco * fx_rate, 2)
            if net_income is not None:
                net_income = round(net_income * fx_rate, 2)

        fcf = None
        if fco is not None and capex is not None:
            fcf = round(fco - abs(capex), 2)

        owner_earnings = None
        if net_income is not None and da is not None and capex is not None:
            owner_earnings = round(net_income + da - abs(capex), 2)

        fcf_lucro_ratio = None
        if fcf is not None and net_income is not None and net_income > 0:
            fcf_lucro_ratio = round(fcf / net_income, 4)

        capex_lucro_ratio = None
        if capex is not None and net_income is not None and net_income > 0:
            capex_lucro_ratio = round(abs(capex) / net_income, 4)

        return {
            "cashflow_available":      True,
            "fx_converted":            fx_converted,
            "capex":                   capex,
            "da":                      da,
            "fco":                     fco,
            "net_income_cf":           net_income,
            "fcf":                     fcf,
            "owner_earnings":          owner_earnings,
            "fcf_lucro_ratio":         fcf_lucro_ratio,
            "capex_lucro_ratio":       capex_lucro_ratio,
            "fcf_positivo":            (fcf > 0) if fcf is not None else None,
            "owner_earnings_positivo": (owner_earnings > 0) if owner_earnings is not None else None,
            "fcf_quality_ok": (
                fcf_lucro_ratio is not None
                and fcf_lucro_ratio >= rules.BUFFETT_FCF_QUALITY_MIN
            ),
            "capex_moat_ok": (
                capex_lucro_ratio is not None
                and capex_lucro_ratio <= rules.BUFFETT_CAPEX_MOAT_MAX
            ),
        }
    except Exception:
        return {
            "cashflow_available":      False,
            "fcf_positivo":            None,
            "owner_earnings_positivo": None,
        }


def _safe_series(df, name: str, n: int = 4) -> List[Optional[float]]:
    if df is None or df.empty or name not in df.index:
        return []
    result: List[Optional[float]] = []
    for i in range(min(n, len(df.columns))):
        try:
            val = df.loc[name].iloc[i]
            f = float(val)
            result.append(None if math.isnan(f) else f)
        except (TypeError, ValueError, IndexError):
            result.append(None)
    return result


def _calc_tendencia(valores: list, threshold_rel: float = 0.05) -> str:
    pares = [(i, v) for i, v in enumerate(reversed(valores)) if v is not None]
    if len(pares) < 2:
        return "INDEFINIDO"

    xs = np.array([p[0] for p in pares], dtype=float)
    ys = np.array([p[1] for p in pares], dtype=float)

    slope = np.polyfit(xs, ys, 1)[0]
    mean_abs = np.mean(np.abs(ys))
    if mean_abs == 0:
        return "INDEFINIDO"

    rel_slope = slope / mean_abs
    if rel_slope > threshold_rel:
        return "CRESCENDO"
    if rel_slope < -threshold_rel:
        return "CAINDO"
    return "ESTAVEL"


def _extrair_anos(df, n: int = 4) -> List[str]:
    if df is None or df.empty:
        return []
    anos: List[str] = []
    for i in range(min(n, len(df.columns))):
        try:
            col = df.columns[i]
            anos.append(str(col.year))
        except (AttributeError, IndexError):
            anos.append("Ano%d" % (i + 1))
    return anos


def fetch_trends(ticker: str) -> dict:
    """Busca tendências históricas (até 4 anos) convertendo séries monetárias p/ BRL se necessário."""
    try:
        yft = yfinance.Ticker("%s.SA" % ticker.upper())
        cf = yft.cashflow
        inc = yft.income_stmt
        bs = yft.balance_sheet

        anos = _extrair_anos(inc)
        if not anos:
            return {"trends_available": False}

        fx_map = _resolve_ticker_fx_map(ticker, yft, inc, cf)
        def_fx = fx_map.get("_default", rules.FX_DEFAULT_USD_BRL) if fx_map else 1.0

        gross_profit = _safe_series(inc, "Gross Profit")
        revenue      = _safe_series(inc, "Total Revenue")
        net_income   = _safe_series(inc, "Net Income")
        sga_series   = _safe_series(inc, "Selling General And Administration")
        fco_series   = _safe_series(cf,  "Operating Cash Flow")
        capex_series = _safe_series(cf,  "Capital Expenditure")
        equity       = _safe_series(bs,  "Stockholders Equity")

        net_debt = _safe_series(bs, "Net Debt")
        if not any(v is not None for v in net_debt):
            net_debt = _safe_series(bs, "Long Term Debt")

        n = min(len(anos), 4)

        def _pct(num, den):
            if num is None or den is None or den == 0:
                return None
            return round(num / den * 100, 2)

        def _val(lst, i):
            return lst[i] if i < len(lst) else None

        def _fx_for(i):
            if not fx_map:
                return 1.0
            yk = anos[i] if i < len(anos) else "_default"
            return fx_map.get(str(yk), def_fx)

        mb_hist  = [_pct(_val(gross_profit, i), _val(revenue, i)) for i in range(n)]
        ml_hist  = [_pct(_val(net_income, i), _val(revenue, i)) for i in range(n)]
        roe_hist = [_pct(_val(net_income, i), _val(equity, i)) for i in range(n)]

        fcf_hist = []
        for i in range(n):
            fco_i = _val(fco_series, i)
            capex_i = _val(capex_series, i)
            if fco_i is not None and capex_i is not None:
                fcf_hist.append(round((fco_i - abs(capex_i)) * _fx_for(i)))
            else:
                fcf_hist.append(None)

        dl_hist = [
            round(_val(net_debt, i) * _fx_for(i)) if _val(net_debt, i) is not None else None
            for i in range(n)
        ]

        cr_hist = []
        for i in range(n):
            cx = _val(capex_series, i)
            rev = _val(revenue, i)
            cr_hist.append(_pct(abs(cx) if cx is not None else None, rev))

        sga_hist = [
            _pct(abs(_val(sga_series, i)) if _val(sga_series, i) is not None else None, _val(revenue, i))
            for i in range(n)
        ]

        return {
            "trends_available":     True,
            "fx_converted":         bool(fx_map),
            "anos":                 anos,
            "margem_bruta_hist":    mb_hist,
            "margem_bruta_trend":   _calc_tendencia(mb_hist),
            "margem_liquida_hist":  ml_hist,
            "margem_liquida_trend": _calc_tendencia(ml_hist),
            "roe_hist":             roe_hist,
            "roe_trend":            _calc_tendencia(roe_hist),
            "fcf_hist":             fcf_hist,
            "fcf_trend":            _calc_tendencia(fcf_hist),
            "divida_liq_hist":      dl_hist,
            "divida_trend":         _calc_tendencia(dl_hist),
            "capex_receita_hist":   cr_hist,
            "capex_receita_trend":  _calc_tendencia(cr_hist),
            "sga_receita_hist":     sga_hist,
            "sga_receita_trend":    _calc_tendencia(sga_hist),
        }
    except Exception:
        return {"trends_available": False}
