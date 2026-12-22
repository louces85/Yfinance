"""
Serviço de decisão de compra (Etapas 3, 4 e 5).

Combina:
  - Preço ao vivo em lote paralelo (`PriceService` + `ThreadPoolExecutor`)
  - Recálculo ao vivo de Valuation Real (`refresh_live_valuation_metrics`)
  - Confluência Valor × Momento com snapshot EOD de `swing_data.json` (`IAS 0-100` + `classify_entry_quadrant`)
  - Deduplicação determinística de classes `ON / PN / UNT` (`select_canonical_class`)
  - `BRank` (`unified_rank`) com equidade setorial e teto de penalidade `>= 0.72`

Persiste em `data/decision_stocks.json` ordenado por:
  `(entry_priority ASC, -unified_rank DESC, p_now_p_min ASC)`.

Compatível estritamente com Python 3.8+.
"""

import re
import statistics
import sys
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Set, Tuple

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
    """Compatibilidade legada (substituída no loop de 30m pelo IAS 0-100 EOD)."""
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


def classify_entry_quadrant(entry: dict, swing_entry: Optional[dict] = None) -> Tuple[str, int]:
    """Partição exaustiva e determinística Valor × Momento (Seção 3.5.3).

    Todo ativo recebe exatamente 1 estado e 1 `entry_priority` (`1` = maior prioridade):
      1. VETO_FUNDAMENTAL (priority=6)
      2. CARO             (priority=5)
      3. Q1_FACA_CAINDO   (priority=4)
      4. Q3_GATILHO_IDEAL (priority=1)
      5. Q2_ACUMULACAO    (priority=2)
      6. Q4_TENDENCIA     (priority=3)
      7. NEUTRO_AGUARDAR  (priority=4)
    """
    sw = swing_entry or {}
    cy_status = entry.get("current_year_status")
    zone = entry.get("zone") or "SEM_PRECO"
    mos = _safe_float(entry.get("margin_of_safety"))
    conv_score = int(entry.get("convergence_score") or 0)
    price_now = _safe_float(entry.get("price_now")) or _safe_float(sw.get("price")) or 0.0

    trend = sw.get("trend") or entry.get("swing_trend")
    ma20 = _safe_float(sw.get("ma20"))
    ma50 = _safe_float(sw.get("ma50"))
    ma20_rising = bool(sw.get("ma20_rising", False))
    macd_hist = _safe_float(sw.get("macd_hist"))
    is_setup = bool(sw.get("is_setup", False))
    grade = sw.get("grade") or entry.get("swing_grade")
    ias_score = _safe_float(sw.get("ias_score"), _safe_float(entry.get("ias_score"), 0.0)) or 0.0
    rsi_bull_div = bool(sw.get("rsi_bull_div", False))

    # 1. Veto fundamental no ano corrente
    if cy_status == "DETERIORANDO":
        return "VETO_FUNDAMENTAL", 6

    # 2. Ativo caro tanto por Bazin quanto por Valor Intrínseco
    if zone == "CARO" and (mos is None or mos < 5.0):
        return "CARO", 5

    # 3. Faca caindo: tendência de baixa abaixo da MA20 sem setup e sem absorção institucional
    if (
        trend == "BAIXA"
        and (ma20 is None or (price_now > 0 and price_now < ma20))
        and not is_setup
        and ias_score < rules.IAS_ACCUMULATION_MIN
    ):
        return "Q1_FACA_CAINDO", 4

    # 4. Q3 — Gatilho Ideal (Barato + Ignição Técnica confirmada)
    cheap_for_trigger = (mos is not None and mos >= 15.0) or zone in ("COMPRA", "COMPRA_FORTE")
    has_ignition = (is_setup and grade in ("A", "B")) or (
        ma20 is not None
        and price_now >= ma20
        and ma20_rising
        and (macd_hist is not None and macd_hist > 0.0)
    )
    if cheap_for_trigger and has_ignition:
        return "Q3_GATILHO_IDEAL", 1

    # 5. Q2 — Acumulação Silenciosa Institucional (Desconto relevante + absorção/estabilização)
    deep_value = (mos is not None and mos >= 20.0) or (conv_score >= 2) or (zone == "COMPRA_FORTE")
    has_absorption = (
        ias_score >= rules.IAS_ACCUMULATION_MIN
        or rsi_bull_div
        or (trend is not None and trend != "BAIXA")
    )
    if deep_value and has_absorption:
        return "Q2_ACUMULACAO", 2

    # 6. Q4 — Tendência Confirmada com margem razoável
    ok_value = (mos is not None and mos >= 5.0) or zone in ("COMPRA", "COMPRA_FORTE", "MONITORAR")
    if ok_value and trend == "ALTA" and ma20 is not None and ma50 is not None and ma20 > ma50:
        return "Q4_TENDENCIA", 3

    # 7. Demais casos intermediários (nunca deixa ativo órfão)
    return "NEUTRO_AGUARDAR", 4


def _emitter_prefix(ticker: str) -> str:
    t = str(ticker or "").strip().upper()
    m = re.match(r"^[A-Z]{4}", t)
    return m.group(0) if m else t[:4]


def _entry_liquidity(entry: dict) -> float:
    liq = _safe_float(entry.get("liquidezmediadiaria"))
    if liq is not None:
        return liq
    liq_m = _safe_float(entry.get("liquidez_diaria_milhoes"))
    if liq_m is None:
        inds = entry.get("indicators") or {}
        liq_m = _safe_float(inds.get("liquidez_diaria_milhoes"))
    return (liq_m or 0.0) * 1_000_000.0


def select_canonical_class(
    entries: List[dict],
    context: str = "screening_ui",
    protected_tickers: Optional[Set[str]] = None,
) -> List[dict]:
    """Deduplicação determinística de classes `ON / PN / UNT` (Etapa 5).

    - Em `context in ('market_breadth', 'sector_median')`: vence estritamente a maior
      liquidez diária, retornando apenas 1 representante por emissor (`ticker[:4]`).
    - Em `context == 'screening_ui'`: aplica a regra Barsi (entre as classes com
      liquidez >= R$ 1M/dia, vence a de maior `dy_real` sustentável se superar a mais
      líquida em >= 0,25 p.p., desempatando pela liquidez) e anota `emitter_code`,
      `is_canonical_class`, `is_protected_holding` e `sibling_classes` em todas as entradas.
    """
    prot = set(t.upper() for t in (protected_tickers or set()))
    groups: Dict[str, List[dict]] = {}
    for e in entries:
        code = _emitter_prefix(e.get("ticker", ""))
        groups.setdefault(code, []).append(e)

    if context in ("market_breadth", "sector_median"):
        winners: List[dict] = []
        for code, grp in groups.items():
            best = max(grp, key=lambda x: (_entry_liquidity(x), str(x.get("ticker") or "")))
            winners.append(best)
        return winners

    # context == "screening_ui"
    winners_by_code: Dict[str, str] = {}
    for code, grp in groups.items():
        if len(grp) == 1:
            winners_by_code[code] = str(grp[0].get("ticker") or "").upper()
            continue

        most_liquid = max(grp, key=lambda x: (_entry_liquidity(x), str(x.get("ticker") or "")))
        ml_dy = _safe_float(most_liquid.get("dy_real"), 0.0) or 0.0

        liquid_cands = [x for x in grp if _entry_liquidity(x) >= rules.CLASS_DEDUP_LIQ_FLOOR]
        if not liquid_cands:
            winners_by_code[code] = str(most_liquid.get("ticker") or "").upper()
            continue

        best_barsi = max(
            liquid_cands,
            key=lambda x: (_safe_float(x.get("dy_real"), 0.0) or 0.0, _entry_liquidity(x)),
        )
        best_dy = _safe_float(best_barsi.get("dy_real"), 0.0) or 0.0
        if (
            best_barsi.get("ticker") != most_liquid.get("ticker")
            and (best_dy - ml_dy) >= rules.CLASS_DEDUP_DY_ADV_MIN
        ):
            winners_by_code[code] = str(best_barsi.get("ticker") or "").upper()
        else:
            winners_by_code[code] = str(most_liquid.get("ticker") or "").upper()

    for e in entries:
        t_up = str(e.get("ticker") or "").upper()
        code = _emitter_prefix(t_up)
        grp = groups.get(code, [])
        e["emitter_code"] = code
        e["is_canonical_class"] = (t_up == winners_by_code.get(code))
        e["is_protected_holding"] = (t_up in prot)
        e["sibling_classes"] = [
            {
                "ticker":    str(s.get("ticker") or "").upper(),
                "price_now": s.get("price_now"),
                "dy_real":   s.get("dy_real"),
            }
            for s in grp
            if str(s.get("ticker") or "").upper() != t_up
        ]
    return entries


def compute_archetype_medians(
    valuations_map: dict,
    prices_map: Optional[Dict[str, float]] = None,
) -> Dict[str, float]:
    """Calcula a mediana positiva de múltiplo por arquétipo deduplicando classes (`ticker[:4]`)
    pela maior liquidez diária."""
    by_prefix: Dict[str, tuple] = {}
    for ticker, val in (valuations_map or {}).items():
        if not isinstance(val, dict):
            continue
        t_up = ticker.upper()
        prefix = _emitter_prefix(t_up)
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
    """Monta o dicionário padronizado de entrada para `_calc_unified_rank()`."""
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
    swing_entry: Optional[dict] = None,
    prev_30d: Optional[dict] = None,
) -> dict:
    """Constrói a entrada de decisão ao vivo cruzando fundamentos e snapshot EOD de timing."""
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

    # Preserva acumulação 30d legada em cache sem fazer 120 chamadas lentas ao yfinance!
    rec_days = (prev_30d or {}).get("accumulation_30d_days")
    rec_tot = (prev_30d or {}).get("accumulation_30d_total")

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
    sw = swing_entry or {}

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
        "accumulation_30d_days":   rec_days,
        "accumulation_30d_total":  rec_tot,
        "ias_score":               sw.get("ias_score"),
        "ias_components":          sw.get("ias_components"),
        "swing_trend":             sw.get("trend"),
        "swing_setup":             sw.get("setup_type") if sw.get("is_setup") else None,
        "swing_grade":             sw.get("grade") if sw.get("is_setup") else None,
        "liquidez_diaria_milhoes": indicators.get("liquidez_diaria_milhoes"),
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

    quadrant, priority = classify_entry_quadrant(entry, swing_entry=sw)
    entry["quadrant"] = quadrant
    entry["entry_priority"] = priority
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


def _get_protected_user_tickers() -> Set[str]:
    """Retorna `Carteira ∪ Favoritos ∪ Radar` para nunca ocultar ativos acompanhados pelo usuário."""
    prot: Set[str] = set()
    try:
        from services import portfolio_service
        prot.update(t.upper() for t in portfolio_service.load_tickers())
    except Exception:
        pass
    try:
        prot.update(t.upper() for t in ((repo.get_favoritos() or {}).get("tickers") or []))
    except Exception:
        pass
    try:
        prot.update(
            str(r.get("ticker") or "").upper()
            for r in ((repo.get_radar() or {}).get("items") or [])
            if isinstance(r, dict) and r.get("ticker")
        )
    except Exception:
        pass
    return prot


def run(tickers: Optional[List[str]] = None, force: bool = False, delay: float = 0.0) -> List[dict]:
    """Processa os tickers qualificados em lote paralelo (~8s; < 1s com cache quente)
    e gera `decision_stocks.json` com confluência Valor × Momento e classes canônicas."""
    svc = PriceService()
    sectors = repo.get_all_sectors()
    all_valuations = repo.get_all_valuations()
    all_prices = repo.get_all_prices()
    swing_map = {
        str(s.get("ticker") or "").upper(): s
        for s in (repo.load_swing_data() or [])
        if isinstance(s, dict) and s.get("ticker")
    }
    old_dec_map = {
        str(s.get("ticker") or "").upper(): s
        for s in (repo.get_decision_stocks() or [])
        if isinstance(s, dict) and s.get("ticker")
    }

    if tickers is None:
        monitoring = repo.get_monitoring_stocks()
        tickers = [m["ticker"] for m in monitoring]

    if not tickers:
        print("Nenhum ticker em monitoring_stocks.json. Rode valuation_calculator.py primeiro.")
        return []

    target_tickers = [t.upper() for t in tickers]
    stale = [t for t in target_tickers if force or svc.needs_update(t)]

    if stale:
        def _fetch_one(tk: str):
            p = svc.fetch_from_google(tk)
            if p is None or p <= 0:
                p = svc.fetch_from_yfinance(tk)
            return tk, p

        with ThreadPoolExecutor(max_workers=8) as pool:
            fetched_pairs = dict(pool.map(_fetch_one, stale))

        valid_fetched = {t: p for t, p in fetched_pairs.items() if p and p > 0}
        failed_fetched = [t for t, p in fetched_pairs.items() if not (p and p > 0)]
        if valid_fetched:
            repo.save_prices_batch(valid_fetched)
            for t, p in valid_fetched.items():
                all_prices[t] = {"price_now": p}
        if failed_fetched:
            repo.mark_prices_failed(failed_fetched)

    live_prices_map: Dict[str, float] = {}
    for t in target_tickers:
        p = _safe_float((all_prices.get(t) or {}).get("price_now"))
        if p and p > 0:
            live_prices_map[t] = p

    archetype_medians = compute_archetype_medians(all_valuations, prices_map=live_prices_map)

    entries: List[dict] = []
    total = len(target_tickers)

    for i, t_up in enumerate(target_tickers, 1):
        price_now = live_prices_map.get(t_up)
        if price_now is None or price_now <= 0:
            print("[%4d/%d] %-12s FALHA (sem preço)" % (i, total, t_up))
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
            swing_entry=swing_map.get(t_up),
            prev_30d=old_dec_map.get(t_up),
        )
        entries.append(entry)

        print(
            "[%4d/%d] %-10s R$%6.2f  quad=%-18s IAS=%4s  VI=%-7s  BRank=%5s  zone=%-14s"
            % (
                i,
                total,
                t_up,
                price_now,
                entry["quadrant"],
                entry["ias_score"] if entry["ias_score"] is not None else "-",
                entry["intrinsic_value"] if entry["intrinsic_value"] is not None else "-",
                entry["unified_rank"] if entry["unified_rank"] is not None else "-",
                entry["zone"] or "-",
            )
        )

    protected = _get_protected_user_tickers()
    select_canonical_class(entries, context="screening_ui", protected_tickers=protected)

    # Ordenação canônica Etapa 5: (entry_priority ASC, -unified_rank DESC, p_now_p_min ASC)
    entries.sort(key=lambda x: (
        x.get("entry_priority", 9),
        -(x.get("unified_rank") or 0.0),
        x.get("p_now_p_min") is None,
        x.get("p_now_p_min") or 9999.0,
    ))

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
