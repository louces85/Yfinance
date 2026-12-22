"""
Serviço puro de Dimensionamento de Posição em 3 Tranches & Guarda Fiscal DARF (Etapa 5).

Calcula:
  1. Perfil de convicção e meta de peso na carteira (`CORE = 7,5%`, `SOLID = 5,0%`, `CYCLICAL = 3,0%`)
  2. Desconto da posição já detida em custódia (`saldo_a_alocar`)
  3. Escada operacional de 3 Tranches (`30% / 40% / 30%`) espaçadas por `1,5 * ATR_semanal`
  4. Separação automática em Lote Padrão B3 (`múltiplos de 100`: `TICKER`) e Fracionário (`1..99`: `TICKERF`)
  5. Guarda Fiscal Mensal de Isenção de IR (`R$ 20.000/mês` em vendas de ações à vista)

Compatível estritamente com Python 3.8+.
"""

from typing import Dict, List, Optional, Tuple

from config import rules


def _safe_float(val, default: Optional[float] = None) -> Optional[float]:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _split_b3_lots(ticker: str, total_shares: int) -> dict:
    """Separa quantidade total em lote padrão (`100` un.) e mercado fracionário (`TICKERF`)."""
    t_up = str(ticker or "").strip().upper()
    qty = max(0, int(total_shares))
    std_shares = (qty // 100) * 100
    frac_shares = qty % 100
    frac_ticker = t_up if t_up.endswith("F") else ("%sF" % t_up)
    return {
        "total_shares":       qty,
        "standard_shares":    std_shares,
        "standard_ticker":    t_up,
        "fractional_shares":  frac_shares,
        "fractional_ticker":  frac_ticker,
    }


def determine_conviction_tier(val: dict, dec_entry: Optional[dict] = None) -> Tuple[str, float]:
    """Classifica o ativo em CORE (7,5%), SOLID (5,0%) ou CYCLICAL (3,0%)."""
    dec = dec_entry or {}
    arq = val.get("archetype") or dec.get("archetype") or "COMPOUNDERS_GERAL"
    is_best = bool(val.get("is_best") or dec.get("is_best"))
    u_rank = _safe_float(dec.get("unified_rank"), _safe_float(val.get("unified_rank"), 0.0)) or 0.0
    moat = _safe_float(((val.get("buffett_moat") or {}).get("score")), _safe_float(dec.get("buffett_moat_score"), 0.0)) or 0.0

    weights = rules.POSITION_TARGET_WEIGHTS
    if arq == "CICLICAS_COMMODITIES" or u_rank < 55.0:
        return "CYCLICAL", float(weights.get("CYCLICAL", 0.030))
    if (is_best and u_rank >= 68.0) or (u_rank >= 75.0 and moat >= 7.0):
        return "CORE", float(weights.get("CORE", 0.075))
    return "SOLID", float(weights.get("SOLID", 0.050))


def build_position_plan(
    ticker: str,
    val: dict,
    dec_entry: Optional[dict] = None,
    swing_entry: Optional[dict] = None,
    total_portfolio_brl: Optional[float] = None,
    current_qty: int = 0,
    current_avg_price: Optional[float] = None,
    darf_summary: Optional[dict] = None,
    target_weight_override: Optional[float] = None,
    proposed_sell_brl: Optional[float] = None,
) -> dict:
    """Constrói o plano operacional completo de montagem em 3 tranches + guarda DARF."""
    t_up = str(ticker or "").strip().upper()
    dec = dec_entry or {}
    sw = swing_entry or {}

    price_now = (
        _safe_float(val.get("price_now"))
        or _safe_float(dec.get("price_now"))
        or _safe_float(sw.get("price"))
        or 0.0
    )

    is_simulated = False
    port_brl = _safe_float(total_portfolio_brl, 0.0) or 0.0
    if port_brl <= 0.0:
        port_brl = 100_000.0
        is_simulated = True

    tier, default_w = determine_conviction_tier(val, dec)
    target_weight = (
        float(target_weight_override)
        if (target_weight_override is not None and target_weight_override > 0)
        else default_w
    )

    qty_held = max(0, int(current_qty or 0))
    current_value_brl = round(qty_held * price_now, 2) if price_now > 0 else 0.0
    current_weight_pct = round((current_value_brl / port_brl) * 100.0, 2) if port_brl > 0 else 0.0

    target_value_brl = round(port_brl * target_weight, 2)
    remaining_brl = round(max(0.0, target_value_brl - current_value_brl), 2)

    atr_w = _safe_float(sw.get("atr_weekly"))
    if atr_w is None or atr_w <= 0:
        atr14 = _safe_float(sw.get("atr14"))
        atr_w = (atr14 * 2.236068) if (atr14 and atr14 > 0) else (price_now * 0.045)
    step = round(rules.TRANCHE_ATR_WEEKLY_MULT * atr_w, 2) if price_now > 0 else 0.0

    fvb = val.get("fair_value_band") or {}
    fair_base = _safe_float(fvb.get("base"), _safe_float((val.get("dcf") or {}).get("intrinsic_value")))
    target_6 = _safe_float(val.get("price_target_6pct"))
    ma20 = _safe_float(sw.get("ma20"))
    quadrant = dec.get("quadrant") or val.get("quadrant") or "NEUTRO_AGUARDAR"

    # Preços-referência para as 3 tranches
    if price_now > 0:
        if quadrant in ("Q1_FACA_CAINDO", "CARO", "VETO_FUNDAMENTAL"):
            ref_anchor = min(
                [p for p in [price_now - step, fair_base, target_6] if p is not None and p > 0]
                or [max(0.01, price_now - step)]
            )
            p_t1 = round(max(0.01, ref_anchor), 2)
        else:
            p_t1 = round(price_now, 2)
        p_t2 = round(ma20, 2) if (ma20 and ma20 > 0 and abs(ma20 - p_t1) / p_t1 <= 0.15) else round(max(0.01, p_t1 - step), 2)
        p_t3 = round(max(0.01, p_t1 - (2.0 * step if p_t2 < p_t1 else step)), 2)
    else:
        p_t1 = p_t2 = p_t3 = 0.0

    s1, s2, s3 = rules.TRANCHE_SPLITS
    b1 = round(remaining_brl * s1, 2)
    b2 = round(remaining_brl * s2, 2)
    b3 = round(max(0.0, remaining_brl - b1 - b2), 2)

    tranches_spec = [
        (1, int(round(s1 * 100)), b1, p_t1, "Lote 1 (Acumulação / Valor): MoS >= 20% ou Absorção IAS >= 55"),
        (2, int(round(s2 * 100)), b2, p_t2, "Lote 2 (Gatilho Técnico): Reconquista MA20 subindo + MACD > 0 ou Setup A/B"),
        (3, int(round(s3 * 100)), b3, p_t3, "Lote 3 (Reforço / Tendência): Suporte -1,5x ATR semanal ou MA20 > MA50"),
    ]

    tranches: List[dict] = []
    for idx_t, pct_t, alloc_brl, ref_p, trig_desc in tranches_spec:
        raw_qty = int(alloc_brl // ref_p) if (ref_p and ref_p > 0) else 0
        lots = _split_b3_lots(t_up, raw_qty)
        est_cost = round(lots["total_shares"] * ref_p, 2) if ref_p > 0 else 0.0
        tranches.append({
            "tranche":           idx_t,
            "split_pct":         pct_t,
            "allocation_brl":    alloc_brl,
            "ref_price":         ref_p if ref_p > 0 else None,
            "estimated_cost":    est_cost,
            "trigger":           trig_desc,
            "total_shares":      lots["total_shares"],
            "standard_shares":   lots["standard_shares"],
            "standard_ticker":   lots["standard_ticker"],
            "fractional_shares": lots["fractional_shares"],
            "fractional_ticker": lots["fractional_ticker"],
        })

    # Guarda Fiscal Mensal de Isenção de IR (R$ 20.000/mês)
    darf = darf_summary or {}
    darf_limit = _safe_float(darf.get("limit"), rules.DARF_MONTHLY_LIMIT) or rules.DARF_MONTHLY_LIMIT
    sold_month_brl = _safe_float(darf.get("total_sales"), 0.0) or 0.0
    exempt_remaining_brl = round(max(0.0, darf_limit - sold_month_brl), 2)
    max_exempt_sell_shares = int(exempt_remaining_brl // price_now) if price_now > 0 else 0

    sell_check_brl = (
        float(proposed_sell_brl)
        if proposed_sell_brl is not None
        else current_value_brl
    )
    has_capital_gain = (
        current_avg_price is not None
        and current_avg_price > 0
        and price_now > current_avg_price
    )
    would_exceed_darf = bool((sold_month_brl + sell_check_brl) > darf_limit and sell_check_brl > 0)

    if sold_month_brl >= darf_limit:
        darf_alert = "LIMITE_EXCEDIDO"
    elif would_exceed_darf:
        darf_alert = "FRACIONAR_VENDA_PROX_MES"
    elif sold_month_brl >= (darf_limit * rules.DARF_WARN_RATIO):
        darf_alert = "PROXIMO_DO_LIMITE"
    else:
        darf_alert = "ISENTO_DISPONIVEL"

    return {
        "ticker":                 t_up,
        "tier":                   tier,
        "is_simulated_capital":   is_simulated,
        "portfolio_base_brl":     round(port_brl, 2),
        "target_weight_pct":      round(target_weight * 100.0, 2),
        "target_value_brl":       target_value_brl,
        "current_qty":            qty_held,
        "current_value_brl":      current_value_brl,
        "current_weight_pct":     current_weight_pct,
        "remaining_allocation_brl": remaining_brl,
        "atr_weekly":             round(atr_w, 2) if atr_w else None,
        "tranche_step_brl":       step,
        "quadrant":               quadrant,
        "tranches":               tranches,
        "darf_guard": {
            "monthly_limit_brl":      darf_limit,
            "sold_this_month_brl":    round(sold_month_brl, 2),
            "exempt_remaining_brl":   exempt_remaining_brl,
            "max_exempt_sell_shares": max_exempt_sell_shares,
            "has_unrealized_gain":    bool(has_capital_gain),
            "would_exceed_limit":     would_exceed_darf,
            "alert":                  darf_alert,
        },
    }
