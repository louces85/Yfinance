"""
Market & Macro service — busca índices de mercado via yfinance e contexto
macroeconômico real brasileiro (Selic Meta, IPCA acumulado e NTN-B longa).

Índices:
    IBOV  → ^BVSP    (Ibovespa — pontos)
    USD   → BRL=X    (Dólar / Real)
    SP500 → ^GSPC    (S&P 500)
    OURO  → GC=F     (Ouro — USD/oz)

Contexto Macro (`macro_context.json` e espelho em `market_data.json["macro"]`):
    selic_annual          → BCB SGS 432
    ipca_12m / ipca_5y    → BCB SGS 433 + fatores acumulados por ano
    rf_ntnb_real          → Tesouro IPCA+ (8–15a) c/ corredor [4,0%, 8,5%],
                            cache anti-403 de 30 dias e fallback Fisher amortecido
"""

import csv
import io
import os
import re
import sys
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional, Tuple

import httpx
import yfinance as yf

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import rules
from repositories import stock_repository as repo

_SYMBOLS = {
    "IBOV":  "^BVSP",
    "USD":   "BRL=X",
    "SP500": "^GSPC",
    "OURO":  "GC=F",
}

_BCB_SELIC_URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.432/dados/ultimos/1?formato=json"
_BCB_IPCA_URL  = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.433/dados/ultimos/120?formato=json"
_TESOURO_JSON_URL = (
    "https://www.tesourodireto.com.br/json/br/com/b3/tesourodireto/service/api/"
    "treasurybondsinfo.json"
)
_TESOURO_CSV_URL = (
    "https://www.tesourotransparente.gov.br/ckan/dataset/"
    "df56aa42-484a-4a59-8184-7676580c81e3/resource/"
    "796d2059-14e9-44e3-80c9-2d9e30b405c1/download/PrecoTaxaTesouroDireto.csv"
)

_HTTP_HEADERS = {
    "user-agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
    ),
    "accept": "application/json, text/csv, */*",
}


def fisher_real(r_nom: float, ipca: float) -> float:
    """Equação Exata de Fisher: converte taxa nominal anual para taxa real constante."""
    if (1.0 + ipca) <= 0:
        return r_nom
    return (1.0 + r_nom) / (1.0 + ipca) - 1.0


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _default_http_get(url: str, timeout_s: float = 6.0) -> httpx.Response:
    timeout = httpx.Timeout(timeout_s, read=timeout_s)
    with httpx.Client(headers=_HTTP_HEADERS, timeout=timeout, follow_redirects=True) as client:
        return client.get(url)


def _bcb_sgs_range_url(series_id: int, days_back: int) -> str:
    now_dt = datetime.now()
    start_dt = now_dt - timedelta(days=days_back)
    return (
        "https://api.bcb.gov.br/dados/serie/bcdata.sgs.%d/dados"
        "?formato=json&dataInicial=%s&dataFinal=%s"
        % (series_id, start_dt.strftime("%d/%m/%Y"), now_dt.strftime("%d/%m/%Y"))
    )


def _fetch_selic_bcb(http_get: Callable) -> Optional[float]:
    try:
        resp = http_get(_bcb_sgs_range_url(432, 30), 5.0)
        if resp.status_code != 200:
            return None
        arr = resp.json()
        if isinstance(arr, list) and arr:
            raw_v = str(arr[-1].get("valor", "")).replace(",", ".")
            val = float(raw_v) / 100.0
            if 0.01 <= val <= 0.40:
                return round(val, 6)
    except Exception:
        pass
    return None


def _fetch_ipca_bcb(http_get: Callable) -> Optional[Tuple[float, float, Dict[str, float]]]:
    """Retorna `(ipca_12m, ipca_5y_cagr, ipca_factors_to_today)` a partir do BCB SGS 433."""
    try:
        resp = http_get(_bcb_sgs_range_url(433, 3650), 6.0)
        if resp.status_code != 200:
            return None
        arr = resp.json()
        if not isinstance(arr, list) or len(arr) < 12:
            return None

        parsed_months: List[Tuple[int, int, float]] = []
        for item in arr:
            dt_str = str(item.get("data", ""))  # DD/MM/YYYY
            val_str = str(item.get("valor", "")).replace(",", ".")
            parts = dt_str.split("/")
            if len(parts) == 3:
                month_i = int(parts[1])
                year_i = int(parts[2])
                rate_m = float(val_str) / 100.0
                parsed_months.append((year_i, month_i, rate_m))

        if len(parsed_months) < 12:
            return None

        # IPCA acumulado 12 meses
        prod_12 = 1.0
        for _, _, rm in parsed_months[-12:]:
            prod_12 *= (1.0 + rm)
        ipca_12m = round(prod_12 - 1.0, 6)

        # IPCA anualizado composto de 5 anos (60 meses ou janela disponível)
        win_60 = parsed_months[-60:]
        prod_60 = 1.0
        for _, _, rm in win_60:
            prod_60 *= (1.0 + rm)
        years_span = len(win_60) / 12.0
        ipca_5y_cagr = round((prod_60 ** (1.0 / years_span)) - 1.0, 6) if years_span > 0 else ipca_12m

        # Fator acumulado de fim de cada ano até hoje (>= 1.0)
        current_year = datetime.now().year
        min_year = min(y for y, _, _ in parsed_months)
        factors: Dict[str, float] = {}
        for y in range(min_year, current_year + 1):
            if y == current_year:
                factors[str(y)] = 1.0
                continue
            acc = 1.0
            for ym, _, rm in parsed_months:
                if ym > y:
                    acc *= (1.0 + rm)
            factors[str(y)] = round(max(1.0, acc), 4)

        return ipca_12m, ipca_5y_cagr, factors
    except Exception:
        return None


def _parse_tesouro_json(payload: dict, current_year: int) -> List[float]:
    rates: List[float] = []
    tr_list = ((payload.get("response") or {}).get("TrsrBdTradgList")) or []
    for entry in tr_list:
        bd = entry.get("TrsrBd") or {}
        name = str(bd.get("nm") or "")
        nm_up = name.upper()
        if "IPCA+" not in nm_up:
            continue
        if "SEMESTRAIS" in nm_up or "RENDA+" in nm_up or "EDUCA+" in nm_up:
            continue
        mat_str = str(bd.get("mtrtyDt") or "")
        m_year = re.match(r"^(\d{4})", mat_str)
        if not m_year:
            continue
        yr = int(m_year.group(1))
        if not (current_year + 8 <= yr <= current_year + 18):
            continue
        rate_val = bd.get("anulInvstmtRate") or bd.get("anulRedRate")
        if rate_val is not None:
            r_dec = float(rate_val) / 100.0
            if rules.MACRO_RF_REAL_MIN <= r_dec <= rules.MACRO_RF_REAL_MAX:
                rates.append(r_dec)
    return rates


def _fetch_ntnb_real(http_get: Callable) -> Optional[float]:
    """Busca taxa real da NTN-B longa (Tesouro IPCA+ 8-18 anos sem juros semestrais)."""
    current_year = datetime.now().year
    # Tentativa 1: JSON público de negociação do Tesouro Direto (leve, ~40 KB)
    try:
        resp = http_get(_TESOURO_JSON_URL, 6.0)
        if resp.status_code == 200:
            rates = _parse_tesouro_json(resp.json(), current_year)
            if rates:
                return round(sum(rates) / float(len(rates)), 6)
    except Exception:
        pass
    return None


def _build_default_ipca_factors(annual_ipca: float) -> Dict[str, float]:
    current_year = datetime.now().year
    factors: Dict[str, float] = {}
    for y in range(current_year - 10, current_year + 1):
        diff = current_year - y
        factors[str(y)] = round(((1.0 + annual_ipca) ** diff), 4) if diff > 0 else 1.0
    return factors


def fetch_macro_context(force: bool = False, http_get: Optional[Callable] = None) -> dict:
    """Obtém e persiste `macro_context.json` com TTL de 24h e blindagem anti-403 de 30 dias."""
    prev = repo.get_macro_context() or {}
    now_dt = datetime.now()

    if not force and prev.get("last_updated"):
        try:
            last_dt = datetime.fromisoformat(prev["last_updated"])
            if now_dt - last_dt < timedelta(hours=rules.MACRO_CACHE_TTL_HOURS):
                return prev
        except ValueError:
            pass

    getter = http_get or _default_http_get

    selic = _fetch_selic_bcb(getter)
    ipca_tuple = _fetch_ipca_bcb(getter)
    ntnb_live = _fetch_ntnb_real(getter)

    live_hits = sum(1 for x in (selic, ipca_tuple, ntnb_live) if x is not None)
    source_status = "live" if live_hits >= 2 else ("partial" if live_hits == 1 else "fallback")

    if selic is None:
        selic = float(prev.get("selic_annual") or rules.MACRO_SELIC_DEFAULT)

    if ipca_tuple is not None:
        ipca_12m, ipca_5y_cagr, ipca_factors = ipca_tuple
    else:
        ipca_12m = float(prev.get("ipca_12m") or rules.MACRO_IPCA_EXP_DEFAULT)
        ipca_5y_cagr = float(prev.get("ipca_5y_cagr") or ipca_12m)
        ipca_factors = prev.get("ipca_factors_to_today") or _build_default_ipca_factors(ipca_5y_cagr)

    now_iso = now_dt.isoformat()

    # Seleção blindada de Rf_real (NTN-B longa)
    if ntnb_live is not None and rules.MACRO_RF_REAL_MIN <= ntnb_live <= rules.MACRO_RF_REAL_MAX:
        rf_ntnb_real = ntnb_live
        rf_source = "tesouro_direto"
        rf_valid_at = now_iso
    else:
        cached_rf = prev.get("rf_ntnb_real")
        cached_at_str = prev.get("rf_ntnb_last_valid_at")
        cache_usable = False
        if (
            cached_rf is not None
            and rules.MACRO_RF_REAL_MIN <= float(cached_rf) <= rules.MACRO_RF_REAL_MAX
            and cached_at_str
        ):
            try:
                cached_dt = datetime.fromisoformat(cached_at_str)
                if now_dt - cached_dt <= timedelta(days=rules.MACRO_NTNB_CACHE_MAX_DAYS):
                    cache_usable = True
            except ValueError:
                cache_usable = False

        if cache_usable:
            rf_ntnb_real = round(float(cached_rf), 6)
            rf_source = "cached_30d"
            rf_valid_at = cached_at_str
        else:
            # Fallback amortecido via Fisher (jamais aplica Selic curta pura sem amortecimento!)
            selic_real = fisher_real(selic, ipca_12m)
            damped = 0.35 * selic_real + 0.65 * rules.MACRO_RF_REAL_DEFAULT
            rf_ntnb_real = round(
                _clamp(damped, rules.MACRO_RF_FALLBACK_FLOOR, rules.MACRO_RF_FALLBACK_CEIL),
                6,
            )
            rf_source = "damped_fisher_fallback"
            rf_valid_at = prev.get("rf_ntnb_last_valid_at")

    ctx = {
        "last_updated":          now_iso,
        "source_status":         source_status,
        "selic_annual":          round(float(selic), 6),
        "ipca_12m":              round(float(ipca_12m), 6),
        "ipca_5y_cagr":          round(float(ipca_5y_cagr), 6),
        "rf_ntnb_real":          round(float(rf_ntnb_real), 6),
        "rf_ntnb_source":        rf_source,
        "rf_ntnb_last_valid_at": rf_valid_at,
        "erp_br_real":           rules.ERP_BR_REAL,
        "ipca_factors_to_today": ipca_factors,
    }
    repo.save_macro_context(ctx)
    return ctx


def _fetch_one(symbol: str) -> dict:
    try:
        fi = yf.Ticker(symbol).fast_info
        price = fi.last_price
        prev = fi.previous_close
        change_pct = round((price - prev) / prev * 100, 2) if prev else None
        return {"price": round(price, 2) if price else None, "change_pct": change_pct}
    except Exception:
        return {"price": None, "change_pct": None}


def fetch() -> dict:
    """Busca índices globais/locais + contexto macro e persiste em market_data.json
    (preservando a última cotação válida de cada índice caso a rede falhe)."""
    prev = repo.get_market_data() or {}
    prev_data = prev.get("data") if isinstance(prev.get("data"), dict) else {}
    data = {}
    for name, sym in _SYMBOLS.items():
        fresh = _fetch_one(sym)
        if fresh.get("price") is not None:
            data[name] = fresh
        elif name in prev_data and isinstance(prev_data[name], dict) and prev_data[name].get("price") is not None:
            data[name] = prev_data[name]
        else:
            data[name] = fresh

    macro = fetch_macro_context(force=False)
    payload = {
        "last_updated": datetime.now().isoformat(),
        "data":         data,
        "macro":        macro,
    }
    repo.save_market_data(payload)
    return payload


def load() -> Optional[dict]:
    """Carrega market_data.json do repositório (anexando macro_context se já existir)."""
    payload = repo.get_market_data()
    if payload is None:
        return None
    if "macro" not in payload:
        macro = repo.get_macro_context()
        if macro is not None:
            payload = dict(payload)
            payload["macro"] = macro
    return payload
