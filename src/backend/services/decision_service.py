"""
Serviço de decisão de compra (Etapa 3).

Lê os ativos qualificados de monitoring_stocks.json, atualiza o preço via
Google Finance / yfinance, recalcula métricas ao vivo via
`valuation_calculator.refresh_live_valuation_metrics()` e calcula medalhas,
Selo Buffett adaptado por arquétipo e `BRank` (`unified_rank`).
Persiste em data/decision_stocks.json via `stock_repository`.

Compatível estritamente com Python 3.8+.
"""

import statistics
import sys
import os
import time
from typing import Dict, List, Optional

import yfinance

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import rules
from repositories import stock_repository as repo
from services.price_service import PriceService
from services import valuation_calculator


def _lookup_sector(ticker: str, sectors: dict) -> dict:
    """Busca a classificação setorial do ticker no mapa de repo.get_all_sectors()."""
    return sectors.get(ticker.upper(), {})


def _is_best(sector_info: dict) -> bool:
    """
    Barsi BEST: Bancos · Elétricas · Seguradoras · Transmissão de Energia.
    Classificação via subsetor/segmento vindos do all_indicators.json.
    """
    sub = sector_info.get("subsetor", "")
    seg = sector_info.get("segmento", "")
    # B — Bancos
    if seg == "Bancos":
        return True
    # E + T — Energia Elétrica (geração, distribuição, transmissão)
    if sub == "Energia Elétrica":
        return True
    # Saneamento — utilidade pública essencial (Barsi: SAPR11, SBSP3, CSMG3)
    if sub == "Água e Saneamento":
        return True
    # S — Seguradoras e resseguradoras
    if sub == "Previdência e Seguros" or "Segur" in seg or "Ressegur" in seg:
        return True
    return False


def _calc_zone(price_now: float, target_6: float, target_8: float, target_5: float) -> str:
    """Recalcula a zona com o preço atual — paridade exata com valuation_calculator."""
    if target_8 and price_now <= target_8:
        return "COMPRA_FORTE"
    if target_6 and price_now <= target_6:
        return "COMPRA"
    if target_5 and price_now <= target_5:
        return "MONITORAR"
    return "CARO"


def _safe_float(value, default=None) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _calc_accumulation_30d(ticker: str, close_avg: float, volume_avg: float) -> dict:
    """
    Busca ~21 pregões via yfinance (period='1mo') e conta quantos dias
    tiveram preço de fechamento E volume ambos abaixo da média dos 6 meses.
    """
    empty = {"accumulation_30d_days": None, "accumulation_30d_total": None}
    if not close_avg or not volume_avg:
        return empty
    try:
        df = yfinance.Ticker("%s.SA" % ticker).history(period="1mo")
        df = df[df["Volume"] > 0].dropna(subset=["Close", "Volume"])
        if df.empty:
            return empty
        cond = (df["Close"] < close_avg) & (df["Volume"] < volume_avg)
        return {
            "accumulation_30d_days":  int(cond.sum()),
            "accumulation_30d_total": len(df),
        }
    except Exception:
        return empty


def compute_archetype_medians(
    valuations_map: dict,
    prices_map: Optional[Dict[str, float]] = None,
) -> Dict[str, float]:
    """Calcula a mediana positiva de múltiplo por arquétipo deduplicando classes (`ticker[:4]`)
    pela maior liquidez diária:
      - FIN_BANCOS_SEG / FIN_FEE_HOLDING -> mediana de P/VP ao vivo
      - Demais arquétipos                -> mediana de EV/EBIT ao vivo
    """
    by_prefix: Dict[str, tuple] = {}
    for ticker, val in (valuations_map or {}).items():
        if not isinstance(val, dict):
            continue
        t_up = ticker.upper()
        prefix = t_up[:4]
        liq_m = _safe_float((val.get("indicators") or {}).get("liquidez_diaria_milhoes"), 0.0) or 0.0
        prev = by_prefix.get(prefix)
        if prev is None or liq_m > prev[0]:
            by_prefix[prefix] = (liq_m, t_up, val)

    buckets: Dict[str, List[float]] = {}
    for _, t_up, val in by_prefix.values():
        arq = val.get("archetype") or "COMPOUNDERS_GERAL"
        p_live = _safe_float((prices_map or {}).get(t_up)) or _safe_float(val.get("price_now"))
        if not p_live or p_live <= 0:
            continue

        inds = val.get("indicators") or {}
        fvb = val.get("fair_value_band") or {}
        bridge = fvb.get("bridge") or {}

        if arq in ("FIN_BANCOS_SEG", "FIN_FEE_HOLDING"):
            vpa_econ = _safe_float(inds.get("vpa_econ"), _safe_float(inds.get("vpa")))
            if vpa_econ and vpa_econ > 0:
                p_vp = p_live / vpa_econ
                if 0.1 < p_vp < 20.0:
                    buckets.setdefault(arq, []).append(p_vp)
        else:
            n_eq = _safe_float(bridge.get("n_eq"))
            phi_ctrl = _safe_float(bridge.get("phi_ctrl"), 1.0) or 1.0
            dl_ttm = _safe_float(bridge.get("dl_ttm"), 0.0) or 0.0
            ebit_ttm = _safe_float(bridge.get("ebit_ttm"))
            if ebit_ttm and ebit_ttm > 0 and n_eq and n_eq > 0:
                vm_live = (p_live * n_eq) / max(0.15, phi_ctrl)
                ev_live = vm_live + dl_ttm
                if ev_live > 0:
                    ev_ebit = ev_live / ebit_ttm
                    if 0.5 < ev_ebit < 50.0:
                        buckets.setdefault(arq, []).append(ev_ebit)

    return {
        arq: round(float(statistics.median(vals)), 4)
        for arq, vals in buckets.items()
        if vals
    }


def build_unified_rank_input(
    live_val: dict,
    history: Optional[dict] = None,
) -> dict:
    """Monta o dicionário padronizado de entrada para `_calc_unified_rank()`
    (compartilhado entre `decision_service` e `portfolio_service`)."""
    moat = live_val.get("buffett_moat") or {}
    pio = live_val.get("piotroski") or {}
    ws = live_val.get("weighted_score") or {}
    inds = live_val.get("indicators") or {}
    cf_vals = moat.get("cashflow_values") or {}
    tv = moat.get("trends_values") or {}

    oe_pos = None
    fco_pos = None
    if history:
        bcf = history.get("buffett_cashflow") or {}
        if "owner_earnings_positivo" in bcf:
            oe_pos = bcf.get("owner_earnings_positivo")
        fcf_v = _safe_float(bcf.get("fcf"))
        capex_v = _safe_float(bcf.get("capex"))
        if fcf_v is not None and capex_v is not None:
            fco_pos = (fcf_v + abs(capex_v)) > 0
    if oe_pos is None:
        mflags = moat.get("flags") or {}
        if bool(mflags.get("cashflow_available")):
            oe_pos = mflags.get("moat_owner_earnings_ok")

    curr_yr = live_val.get("current_year") or {}

    return {
        "archetype":                live_val.get("archetype"),
        "weighted_score":           ws.get("score"),
        "buffett_moat_score":       moat.get("score"),
        "piotroski_score":          pio.get("score"),
        "fcf_lucro_ratio":          cf_vals.get("fcf_lucro_ratio"),
        "dy_real":                  live_val.get("dy_real"),
        "payout":                   live_val.get("payout"),
        "roe":                      inds.get("roe"),
        "dl_ebitda_real":           inds.get("dl_ebitda_real"),
        "owner_earnings_positivo":  oe_pos,
        "fco_positivo":             fco_pos,
        "resultado_nao_recorrente": bool(tv.get("resultado_nao_recorrente")),
        "current_year_status":      curr_yr.get("status"),
    }


def _build_entry(
    ticker: str,
    price_now: float,
    valuation: dict,
    history: dict,
    sectors: dict,
    archetype_medians: Optional[Dict[str, float]] = None,
) -> dict:
    """Constrói a entrada de decisão ao vivo para um ticker."""
    live_val = valuation_calculator.refresh_live_valuation_metrics(
        valuation, price_now, archetype_medians=archetype_medians
    )

    target_6 = _safe_float(live_val.get("price_target_6pct"))
    target_8 = _safe_float(live_val.get("price_target_8pct"))
    target_5 = _safe_float(live_val.get("price_target_5pct"))
    price_min = _safe_float(history.get("price_min_6m"))
    price_max = _safe_float(history.get("price_max_6m"))
    avg_div = _safe_float(live_val.get("avg_dividends_5y"), 0)
    div_sust = _safe_float(live_val.get("dividend_sustainable"))

    p_now_p_min = live_val.get("p_now_p_min")
    if p_now_p_min is None and price_min and price_min > 0:
        p_now_p_min = round(price_now / price_min, 4)

    gain_pct = live_val.get("gain_pct_to_target")
    dy_real = live_val.get("dy_real")
    dy_12m = live_val.get("dy_12m")
    accumulation_score = _safe_float(history.get("accumulation_score"))

    close_avg_6m = _safe_float(history.get("close_avg_6m"))
    volume_avg_6m = _safe_float(history.get("volume_avg_6m"))
    recent_30d = _calc_accumulation_30d(ticker, close_avg_6m, volume_avg_6m)

    indicators = live_val.get("indicators", {})
    vpa_ref = _safe_float(indicators.get("vpa_econ"), _safe_float(indicators.get("vpa")))
    below_vpa = vpa_ref is not None and vpa_ref > 0 and price_now <= vpa_ref
    below_target = target_6 is not None and price_now <= target_6
    is_below_vpa_target = below_vpa and below_target

    dividend_growing = bool(history.get("dividend_growing", False))
    is_gold = is_below_vpa_target and dividend_growing
    is_bronze = below_target and not below_vpa

    sector_info = _lookup_sector(ticker, sectors)
    archetype = live_val.get("archetype") or "COMPOUNDERS_GERAL"

    weighted = live_val.get("weighted_score", {})
    piotroski = live_val.get("piotroski", {})
    buffett_moat = live_val.get("buffett_moat", {})

    buffett_cf = history.get("buffett_cashflow") or {}
    oe_positivo = buffett_cf.get("owner_earnings_positivo")
    roe_val = _safe_float(indicators.get("roe"), 0.0) or 0.0

    if archetype in ("FIN_BANCOS_SEG", "FIN_FEE_HOLDING"):
        is_buffett_seal = bool(
            (buffett_moat.get("score") or 0) >= 7
            and roe_val >= 18.0
            and dividend_growing
        )
    else:
        is_buffett_seal = bool(
            (buffett_moat.get("score") or 0) >= 7
            and buffett_cf.get("fcf_quality_ok", False)
            and (oe_positivo is True)
        )

    fcf_lucro_ratio = (buffett_moat.get("cashflow_values") or {}).get("fcf_lucro_ratio")
    dcf = live_val.get("dcf") or {}
    fvb = live_val.get("fair_value_band") or {}
    rdcf = live_val.get("reverse_dcf") or {}
    conv = live_val.get("convergence") or {}
    curr_yr = live_val.get("current_year") or {}

    rank_in = build_unified_rank_input(live_val, history=history)
    u_rank = _calc_unified_rank(rank_in)

    entry = {
        "ticker":                  ticker.upper(),
        "archetype":               archetype,
        "price_now":               round(price_now, 2),
        "price_target_6pct":       target_6,
        "price_target_8pct":       target_8,
        "price_target_5pct":       target_5,
        "intrinsic_value":         dcf.get("intrinsic_value"),
        "fair_floor":              fvb.get("floor"),
        "fair_ceiling":            fvb.get("ceiling"),
        "margin_of_safety":        dcf.get("margin_of_safety"),
        "g_implied_real_pct":      rdcf.get("g_implied_real_pct"),
        "convergence_score":       conv.get("score"),
        "gain_pct":                gain_pct,
        "price_min_6m":            price_min,
        "price_max_6m":            price_max,
        "p_now_p_min":             p_now_p_min,
        "rank":                    live_val.get("rank"),
        "rank_max":                live_val.get("rank_max"),
        "weighted_score":          weighted.get("score"),
        "piotroski_score":         piotroski.get("score"),
        "piotroski_label":         piotroski.get("label"),
        "buffett_moat_score":      buffett_moat.get("score"),
        "buffett_moat_label":      buffett_moat.get("label"),
        "fcf_lucro_ratio":         fcf_lucro_ratio,
        "zone":                    live_val.get("zone"),
        "dy_real":                 dy_real,
        "dy_12m":                  dy_12m,
        "avg_dividends_5y":        avg_div,
        "dividend_sustainable":    div_sust,
        "payout":                  live_val.get("payout"),
        "payout_fcf":              live_val.get("payout_fcf"),
        "payout_divergencia":      live_val.get("payout_divergencia"),
        "accumulation_score":      accumulation_score,
        "accumulation_30d_days":   recent_30d["accumulation_30d_days"],
        "accumulation_30d_total":  recent_30d["accumulation_30d_total"],
        "sector":                  sector_info.get("setor", "-"),
        "segmento":                sector_info.get("segmento", "-"),
        "is_best":                 _is_best(sector_info),
        "dividend_growing":        dividend_growing,
        "is_below_vpa_target":     is_below_vpa_target,
        "is_gold":                 is_gold,
        "is_bronze":               is_bronze,
        "is_buffett_seal":         is_buffett_seal,
        "owner_earnings_positivo": oe_positivo,
        "veto_ano_corrente":       bool(live_val.get("veto_ano_corrente")),
        "current_year_status":     curr_yr.get("status"),
        "current_year_state":      curr_yr.get("state"),
        "current_year_label":      curr_yr.get("period_label"),
        "current_year_yoy_pct":    curr_yr.get("lucro_ytd_yoy_pct"),
        "unified_rank":            u_rank,
    }
    return entry


def _calc_unified_rank(e: dict):
    """
    Ranking unificado Buffett × Barsi × Bazin (0-100) com equidade setorial
    e teto anti-colapso de penalidades (`BRANK_MIN_PENALTY_MULT = 0.72`).
    """
    archetype = e.get("archetype")
    score_n = (e.get("weighted_score") or 0) / 100.0
    moat_n = (e.get("buffett_moat_score") or 0) / 10.0
    pio_n = (e.get("piotroski_score") or 0) / 9.0

    fcf_r = _safe_float(e.get("fcf_lucro_ratio"))
    if archetype == "FIN_BANCOS_SEG":
        roe_v = _safe_float(e.get("roe"))
        fcf_n = min(max(roe_v / 25.0, 0.0), 1.0) if roe_v is not None else 0.3
    elif fcf_r is not None:
        fcf_n = min(max(fcf_r, 0.0), 1.5) / 1.5
    elif archetype == "FIN_FEE_HOLDING":
        roe_v = _safe_float(e.get("roe"))
        fcf_n = min(max(roe_v / 25.0, 0.0), 1.0) if roe_v is not None else 0.3
    else:
        fcf_n = 0.3

    dy_n = min((e.get("dy_real") or 0) / 12.0, 1.0)

    pw = _safe_float(e.get("payout"))
    if pw is None or pw < 0:
        payout_n = 0.0
    elif archetype in ("UTILITIES_CONCESSOES", "FIN_FEE_HOLDING"):
        if pw <= 60.0:
            payout_n = pw / 60.0
        elif pw <= 85.0:
            payout_n = 1.0
        elif pw <= 105.0:
            payout_n = (105.0 - pw) / 20.0
        else:
            payout_n = 0.0
    else:
        if pw <= 60.0:
            payout_n = pw / 60.0
        elif pw <= 100.0:
            payout_n = (100.0 - pw) / 40.0
        else:
            payout_n = 0.0

    base = (
        0.30 * score_n +
        0.20 * moat_n +
        0.20 * pio_n +
        0.15 * dy_n +
        0.10 * fcf_n +
        0.05 * payout_n
    )

    cash_gate = 1.0
    if archetype == "FIN_BANCOS_SEG":
        cash_gate = 1.0
    elif (
        archetype == "UTILITIES_CONCESSOES"
        and e.get("fco_positivo") is True
        and (_safe_float(e.get("dl_ebitda_real")) or 0.0) <= rules.UTILITIES_DL_EBITDA_MAX
    ):
        if e.get("owner_earnings_positivo") is False or (fcf_r is not None and fcf_r < 0):
            cash_gate = rules.BRANK_UTILITY_CAPEX_PEN
    else:
        if e.get("owner_earnings_positivo") is False:
            cash_gate *= rules.BRANK_CASH_PENALTY
        if fcf_r is not None and fcf_r < 0:
            cash_gate *= rules.BRANK_CASH_PENALTY

    pulse_gate = 1.0
    if e.get("current_year_status") == "DETERIORANDO":
        pulse_gate *= rules.BRANK_PULSE_PENALTY

    penalty = max(rules.BRANK_MIN_PENALTY_MULT, cash_gate * pulse_gate)
    return round(base * penalty * 100.0, 1)


def run(tickers: Optional[List[str]] = None, force: bool = False, delay: float = 0.3) -> List[dict]:
    """Processa os tickers qualificados e gera decision_stocks.json."""
    svc = PriceService()
    sectors = repo.get_all_sectors()
    all_valuations = repo.get_all_valuations()

    if tickers is None:
        monitoring = repo.get_monitoring_stocks()
        tickers = [m["ticker"] for m in monitoring]

    if not tickers:
        print("Nenhum ticker em monitoring_stocks.json. Rode valuation_calculator.py primeiro.")
        return []

    live_prices_map: Dict[str, float] = {}
    total = len(tickers)

    for i, ticker in enumerate(tickers, 1):
        t_up = ticker.upper()
        price_now = svc.update(t_up, force=force)
        if price_now is not None and price_now > 0:
            live_prices_map[t_up] = price_now
        else:
            print("[%4d/%d] %-12s FALHA (sem preço)" % (i, total, t_up))
        if delay > 0:
            time.sleep(delay)

    archetype_medians = compute_archetype_medians(all_valuations, prices_map=live_prices_map)

    entries = []
    for i, ticker in enumerate(tickers, 1):
        t_up = ticker.upper()
        price_now = live_prices_map.get(t_up)
        if price_now is None or price_now <= 0:
            continue

        valuation = all_valuations.get(t_up) or repo.get_valuation(t_up)
        if valuation is None:
            print("[%4d/%d] %-12s FALHA (sem valuation)" % (i, total, t_up))
            continue

        history = repo.get_history(t_up)
        if history is None:
            print("[%4d/%d] %-12s FALHA (sem histórico)" % (i, total, t_up))
            continue

        entry = _build_entry(
            t_up,
            price_now,
            valuation,
            history,
            sectors,
            archetype_medians=archetype_medians,
        )
        entries.append(entry)

        rd = entry["accumulation_30d_days"]
        rt = entry["accumulation_30d_total"]
        recent_str = ("%d/%dd" % (rd, rt)) if rd is not None else "-"
        print(
            "[%4d/%d] %-12s R$%6.2f  pNow/pMin=%7s  gain=%7s%%  VI=%-7s  BRank=%5s  zone=%-14s  recente=%s"
            % (
                i,
                total,
                t_up,
                price_now,
                entry["p_now_p_min"] if entry["p_now_p_min"] is not None else "-",
                entry["gain_pct"] if entry["gain_pct"] is not None else "-",
                entry["intrinsic_value"] if entry["intrinsic_value"] is not None else "-",
                entry["unified_rank"] if entry["unified_rank"] is not None else "-",
                entry["zone"] or "-",
                recent_str,
            )
        )

    entries.sort(key=lambda x: (x["p_now_p_min"] is None, x["p_now_p_min"] or 9999))
    _save_decision_stocks(entries)

    success = len(entries)
    print("\nConcluído: %d/%d tickers processados → decision_stocks.json atualizado." % (success, total))
    return entries


def _save_decision_stocks(entries: List[dict]) -> None:
    repo.save_decision_stocks(entries)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    force = "--force" in sys.argv

    tickers_arg = [t.upper() for t in args] if args else None
    run(tickers=tickers_arg, force=force)
