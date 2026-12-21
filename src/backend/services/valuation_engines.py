"""
Motores puros e determinísticos de Valuation em Moeda Real Constante (Etapa 3).

Implementa:
  1. Conversão Real de Fisher, Custo de Capital Próprio Real (`Ke_real`) e `WACC_real` fechado
  2. Ponte Algébrica `EV -> Equity Controlador -> Ação/Unit` (`N_eq`, `k_charter`, `phi_ctrl`)
  3. Bazin Sustentável (`calc_bazin_sustainable`) com guarda de deterioração presente (BBAS3)
  4. Os 5 Motores Setoriais Invariantes a Preço (`Piso | Base | Teto`):
     - FIN_BANCOS_SEG       -> Residual Income / Gordon Clean-Surplus 2-Estágios Real
     - FIN_FEE_HOLDING      -> DDM / FCFE Clean-Surplus 2-Estágios Real
     - UTILITIES_CONCESSOES -> Blend 50% DDM Regulatório + 50% EV/EBITDA Econômico Justo
     - CICLICAS_COMMODITIES -> NOPAT de Meio de Ciclo (7a IPCA) c/ Guarda Contra-Cíclica
     - COMPOUNDERS_GERAL    -> DCF Clean-Surplus 2-Estágios c/ separação de CapEx manutenção/expansão
  5. Reverse DCF Monótono Assimétrico (`calc_reverse_dcf` em [-30%, +40%])
  6. Índice de Convergência Pós-IR Homogêneo (`0/3` a `3/3`)

Compatível estritamente com Python 3.8+.
"""

import math
import statistics
from typing import Dict, List, Optional, Tuple

from config import rules


def _safe_float(val, default: Optional[float] = None) -> Optional[float]:
    if val is None:
        return default
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except (TypeError, ValueError):
        return default


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _median_clean(vals: List[float]) -> Optional[float]:
    clean = [float(v) for v in vals if v is not None and not math.isnan(float(v)) and not math.isinf(float(v))]
    if not clean:
        return None
    return float(statistics.median(clean))


def _trimmed_mean(vals: List[float]) -> Optional[float]:
    clean = sorted(
        float(v) for v in vals
        if v is not None and not math.isnan(float(v)) and not math.isinf(float(v))
    )
    if not clean:
        return None
    if len(clean) >= 5:
        core = clean[1:-1]
        return sum(core) / float(len(core))
    if len(clean) >= 3:
        return float(statistics.median(clean))
    return sum(clean) / float(len(clean))


def fisher_real(r_nom: float, ipca: float) -> float:
    """Equação Exata de Fisher: (1 + r_nom) / (1 + ipca) - 1."""
    if (1.0 + ipca) <= 0:
        return r_nom
    return (1.0 + r_nom) / (1.0 + ipca) - 1.0


def default_macro_context() -> dict:
    return {
        "selic_annual":          rules.MACRO_SELIC_DEFAULT,
        "ipca_12m":              rules.MACRO_IPCA_EXP_DEFAULT,
        "ipca_5y_cagr":          rules.MACRO_IPCA_EXP_DEFAULT,
        "rf_ntnb_real":          rules.MACRO_RF_REAL_DEFAULT,
        "erp_br_real":           rules.ERP_BR_REAL,
        "ipca_factors_to_today": {},
    }


def _ipca_factor_for_year(year_str: str, macro_ctx: dict) -> float:
    factors = (macro_ctx or {}).get("ipca_factors_to_today") or {}
    if str(year_str) in factors:
        return max(1.0, float(factors[str(year_str)]))
    if str(year_str) == "ttm" or not str(year_str).isdigit():
        return 1.0
    ipca_5y = float((macro_ctx or {}).get("ipca_5y_cagr") or rules.MACRO_IPCA_EXP_DEFAULT)
    numeric_years = [int(k) for k in factors.keys() if str(k).isdigit()]
    ref_year = max(numeric_years) if numeric_years else 2026
    diff = max(0, ref_year - int(year_str))
    return max(1.0, (1.0 + ipca_5y) ** diff)


def calc_ke_real(archetype: str, liq_diaria: Optional[float], macro_ctx: Optional[dict]) -> float:
    """Calcula Custo de Capital Próprio Real: Rf_NTNB + beta * ERP_real + prêmio_iliquidez."""
    ctx = macro_ctx or default_macro_context()
    rf_real = _safe_float(ctx.get("rf_ntnb_real"), rules.MACRO_RF_REAL_DEFAULT)
    erp_real = _safe_float(ctx.get("erp_br_real"), rules.ERP_BR_REAL)
    beta = rules.ARCHETYPE_BETA.get(archetype, 0.95)
    liq = _safe_float(liq_diaria, 0.0) or 0.0
    illiq_prem = rules.SMALL_CAP_ILLIQ_PREMIUM if liq < rules.SMALL_CAP_LIQ_THRESHOLD else 0.0
    ke = rf_real + beta * erp_real + illiq_prem
    return round(_clamp(ke, rules.KE_REAL_MIN, rules.KE_REAL_MAX), 6)


def calc_wacc_real(
    ke_real: float,
    macro_ctx: Optional[dict],
    dl_ttm: Optional[float],
    market_cap_ref: Optional[float],
    ebit_ttm: Optional[float],
    lpa_econ: Optional[float],
    dl_ebitda_real: Optional[float],
) -> float:
    """Calcula WACC Real Fechado com teto de dívida w_d <= 0.50 e escudo fiscal condicional."""
    ctx = macro_ctx or default_macro_context()
    rf_real = _safe_float(ctx.get("rf_ntnb_real"), rules.MACRO_RF_REAL_DEFAULT)
    dl_pos = max(0.0, _safe_float(dl_ttm, 0.0) or 0.0)
    vm_pos = max(0.0, _safe_float(market_cap_ref, 0.0) or 0.0)

    if dl_pos <= 0.0 or (dl_pos + vm_pos) <= 0.0:
        w_d = 0.0
    else:
        w_d = _clamp(dl_pos / (dl_pos + vm_pos), 0.0, rules.WACC_MAX_DEBT_WEIGHT)
    w_e = 1.0 - w_d

    has_tax_shield = (
        ebit_ttm is not None and ebit_ttm > 0
        and lpa_econ is not None and lpa_econ > 0
    )
    tau = rules.CORP_TAX_RATE_BR if has_tax_shield else 0.0

    spread_cred = rules.WACC_CREDIT_SPREAD_BASE
    if (dl_ebitda_real is not None and dl_ebitda_real > rules.WACC_STRESS_DL_EBITDA) or (
        ebit_ttm is not None and ebit_ttm <= 0
    ):
        spread_cred += rules.WACC_CREDIT_SPREAD_STRESS

    kd_after_tax = max(rf_real * (1.0 - tau), (rf_real + spread_cred) * (1.0 - tau))
    wacc = w_e * ke_real + w_d * kd_after_tax
    floor_wacc = rf_real + rules.WACC_MIN_SPREAD_OVER_RF
    return round(max(floor_wacc, wacc), 6)


def _latest_metric_val(sec_dict: Optional[dict], metric: str, prefer_ttm: bool = True) -> Optional[float]:
    if not isinstance(sec_dict, dict):
        return None
    pmap = sec_dict.get(metric)
    if not isinstance(pmap, dict):
        return None
    if prefer_ttm and pmap.get("ttm") is not None:
        v_ttm = _safe_float(pmap.get("ttm"))
        if v_ttm is not None:
            return v_ttm
    yr_keys = sorted([k for k in pmap.keys() if str(k).isdigit()], reverse=True)
    for yk in yr_keys:
        vy = _safe_float(pmap.get(yk))
        if vy is not None:
            return vy
    return None


def compute_equity_bridge(
    ticker: str,
    indicators: dict,
    financials_hist: Optional[dict],
    issuer_class_count: int = 1,
) -> dict:
    """Constrói a ponte fundamentalista EV -> Equity Controlador -> Ação/Unit.

    Retorna:
      - `k_charter` : fator estatutário (> 1.25 p/ classe única c/ supervoto econômico ex. TFCO4)
      - `lpa_econ`  : LPA econômico ajustado por k_charter
      - `vpa_econ`  : VPA econômico ajustado por k_charter
      - `n_eq`      : quantidade equivalente de ações/Units (100% imune a spread ON/PN!)
      - `phi_ctrl`  : fração patrimonial dos acionistas controladores (proteção GOAU4/KLBN11)
      - `dl_ttm`    : Dívida Líquida consolidada em R$
      - `ebit_ttm`  : EBIT consolidado em R$
    """
    lpa_raw = _safe_float(indicators.get("lpa"))
    vpa_raw = _safe_float(indicators.get("vpa"))
    price_exp = _safe_float(indicators.get("price"))
    p_ebit = _safe_float(indicators.get("p_ebit"))
    p_sr = _safe_float(indicators.get("p_sr"))
    ev_ebit = _safe_float(indicators.get("ev_ebit"))
    dl_ebit_ind = _safe_float(indicators.get("dividaliquidaebit"))
    vm_exp = _safe_float(indicators.get("valormercado"))

    dre = (financials_hist or {}).get("dre") or {}
    bal = (financials_hist or {}).get("balanco") or {}

    rec_ttm = _latest_metric_val(dre, "receita_liquida", prefer_ttm=True)
    ebit_ttm = _latest_metric_val(dre, "ebit", prefer_ttm=True)
    dl_ttm = _latest_metric_val(dre, "divida_liquida", prefer_ttm=True)
    pl_cons = _latest_metric_val(bal, "patrimonio_liquido", prefer_ttm=False)
    pnc_val = _latest_metric_val(bal, "participacao_nao_controladores", prefer_ttm=False)

    # Fallback p/ dl_ttm se ausente na DRE mas derivável de dividaliquidaebit * ebit_ttm
    if dl_ttm is None and dl_ebit_ind is not None and ebit_ttm is not None and ebit_ttm > 0:
        dl_ttm = dl_ebit_ind * ebit_ttm

    # 1. Fator estatutário k_charter (apenas emissor de classe única listada na B3, ex. TFCO4)
    k_charter = 1.0
    if (
        issuer_class_count == 1
        and p_ebit is not None and p_ebit > 0
        and ev_ebit is not None
        and dl_ebit_ind is not None
        and (ev_ebit - dl_ebit_ind) > 0.5
    ):
        ratio_k = p_ebit / (ev_ebit - dl_ebit_ind)
        if rules.CHARTER_K_MIN_THRESHOLD < ratio_k <= 20.0:
            k_charter = round(ratio_k, 4)

    lpa_econ = round(lpa_raw * k_charter, 4) if lpa_raw is not None else None
    vpa_econ = round(vpa_raw * k_charter, 4) if vpa_raw is not None else None

    # 2. Fração patrimonial controladora phi_ctrl (proteção GOAU4 / KLBN11 / SIMH3)
    pnc_pos = max(0.0, pnc_val or 0.0)
    if pl_cons is not None and pl_cons > 0:
        phi_ctrl = round(_clamp(1.0 - (pnc_pos / pl_cons), rules.CTRL_SHARE_FLOOR, 1.0), 4)
        pl_ctrl = pl_cons * phi_ctrl
    else:
        phi_ctrl = 1.0
        pl_ctrl = None

    # 3. Cascata fundamental N_eq (imune a spread ON/PN e paritária em Units *11)
    n_eq = None
    if k_charter > 1.0 and vm_exp and vm_exp > 0 and price_exp and price_exp > 0:
        n_eq = vm_exp / price_exp
    elif rec_ttm and rec_ttm > 0 and p_sr and p_sr > 0 and price_exp and price_exp > 0:
        rev_per_unit = price_exp / p_sr
        if rev_per_unit > 0:
            n_eq = rec_ttm / rev_per_unit
    elif ebit_ttm and ebit_ttm > 0 and p_ebit and p_ebit > 0 and price_exp and price_exp > 0:
        ebit_per_unit = price_exp / p_ebit
        if ebit_per_unit > 0:
            n_eq = ebit_ttm / ebit_per_unit
    elif pl_ctrl and pl_ctrl > 0 and vpa_econ and vpa_econ > 0:
        n_eq = pl_ctrl / vpa_econ
    elif vm_exp and vm_exp > 0 and price_exp and price_exp > 0:
        n_eq = vm_exp / price_exp

    return {
        "k_charter":  k_charter,
        "lpa_econ":   lpa_econ,
        "vpa_econ":   vpa_econ,
        "n_eq":       n_eq,
        "phi_ctrl":   phi_ctrl,
        "dl_ttm":     dl_ttm,
        "ebit_ttm":   ebit_ttm,
        "rec_ttm":    rec_ttm,
        "vm_exp":     vm_exp,
    }


def compute_recurring_lpa(
    lpa_econ: Optional[float],
    resultado_nao_recorrente: bool,
    dre: Optional[dict],
) -> Optional[float]:
    """Desconta spikes fiscais/extraordinários do LPA mantendo imunidade a minoritários."""
    if lpa_econ is None:
        return None
    if not resultado_nao_recorrente or lpa_econ <= 0 or not isinstance(dre, dict):
        return lpa_econ

    ml_map = dre.get("margem_liquida") or {}
    yr_keys = sorted([k for k in ml_map.keys() if str(k).isdigit()], reverse=True)
    ml_curr = _safe_float(ml_map.get("ttm"))
    if ml_curr is None and yr_keys:
        ml_curr = _safe_float(ml_map.get(yr_keys[0]))

    base_years = yr_keys[1:5] if len(yr_keys) >= 2 else []
    clean_vals = [_safe_float(ml_map.get(y)) for y in base_years]
    clean_pos = [v for v in clean_vals if v is not None and v > 0]
    med_clean = _median_clean(clean_pos)

    if med_clean is not None and ml_curr is not None and ml_curr > 0:
        haircut = min(1.0, med_clean / ml_curr)
        return round(lpa_econ * haircut, 4)
    return round(lpa_econ * 0.60, 4)


def estimate_cycle_lpa_real(
    lpa_rec: Optional[float],
    dre: Optional[dict],
    n_eq: Optional[float],
    phi_ctrl: float,
    macro_ctx: Optional[dict],
) -> Optional[float]:
    """Estima o LPA médio real de meio de ciclo (até 7 anos corrigidos por IPCA)."""
    if not isinstance(dre, dict) or not n_eq or n_eq <= 0:
        return lpa_rec
    ll_map = dre.get("lucro_liquido") or {}
    yr_keys = sorted([k for k in ll_map.keys() if str(k).isdigit()], reverse=True)[:7]
    real_eps: List[float] = []
    for y in yr_keys:
        ll_v = _safe_float(ll_map.get(y))
        if ll_v is not None:
            fac = _ipca_factor_for_year(y, macro_ctx or {})
            real_eps.append((ll_v * fac * phi_ctrl) / n_eq)
    if len(real_eps) >= 3:
        tm = _trimmed_mean(real_eps)
        if tm is not None:
            return round(tm, 4)
    return lpa_rec


_estimate_cycle_lpa_real = estimate_cycle_lpa_real


def calc_bazin_sustainable(
    archetype: str,
    history: dict,
    financials_hist: Optional[dict],
    lpa_rec: Optional[float],
    vpa_econ: Optional[float],
    roe_pct: Optional[float],
    fcf_lucro_ratio: Optional[float],
    dl_ebitda_real: Optional[float],
    resultado_nao_recorrente: bool,
    current_year_status: Optional[str],
    n_eq: Optional[float],
    phi_ctrl: float,
    macro_ctx: Optional[dict],
) -> dict:
    """Calcula o Dividendo Sustentável em Moeda Real e os Alvos Bazin 6% / 8% / 5%."""
    ctx = macro_ctx or default_macro_context()
    ipca_12m = _safe_float(ctx.get("ipca_12m"), rules.MACRO_IPCA_EXP_DEFAULT) or 0.0425
    divs_py = (history or {}).get("dividends_per_year") or {}

    if not divs_py:
        return {
            "dividend_sustainable": None,
            "price_target_6pct":    None,
            "price_target_8pct":    None,
            "price_target_5pct":    None,
            "deterioration_guard":  False,
        }

    # 1. Série de 5 anos corrigida pelo IPCA até hoje e truncada contra reservas extraordinárias
    real_divs: Dict[str, float] = {}
    for y_str, d_nom in divs_py.items():
        dv = _safe_float(d_nom, 0.0) or 0.0
        fac = _ipca_factor_for_year(str(y_str), ctx)
        real_divs[str(y_str)] = dv * fac

    pos_real = [v for v in real_divs.values() if v > 0]
    if not pos_real:
        return {
            "dividend_sustainable": 0.0,
            "price_target_6pct":    None,
            "price_target_8pct":    None,
            "price_target_5pct":    None,
            "deterioration_guard":  False,
        }

    med_5y = _median_clean(pos_real) or 0.0
    cap_spike = med_5y * rules.BAZIN_SPIKE_TRUNC_MULT
    trunc_vals = [min(v, cap_spike) if med_5y > 0 else v for v in real_divs.values()]
    med_trunc = _median_clean(trunc_vals) or 0.0
    mean_trunc = sum(trunc_vals) / float(len(trunc_vals))
    d_hist_real = 0.50 * med_trunc + 0.50 * mean_trunc

    # 2. Guarda de deterioração presente (ex.: BBAS3 ROE 19% -> 8% ttm)
    dre = (financials_hist or {}).get("dre") or {}
    roe_map = dre.get("roe") or {}
    yr_roe = sorted([k for k in roe_map.keys() if str(k).isdigit()], reverse=True)
    roe_curr = _safe_float(roe_map.get("ttm"))
    if roe_curr is None:
        roe_curr = roe_pct if roe_pct is not None else (_safe_float(roe_map.get(yr_roe[0])) if yr_roe else None)
    prior_roes = [_safe_float(roe_map.get(y)) for y in yr_roe[1:5]]
    roe_med_4a = _median_clean([r for r in prior_roes if r is not None and r > 0])

    e_cycle = _estimate_cycle_lpa_real(lpa_rec, dre, n_eq, phi_ctrl, ctx)

    deteriorating = False
    if current_year_status == "DETERIORANDO":
        deteriorating = True
    if roe_curr is not None and roe_med_4a is not None and roe_curr < rules.BAZIN_DETERIORATION_RATIO * roe_med_4a:
        deteriorating = True
    if lpa_rec is not None and e_cycle is not None and e_cycle > 0 and lpa_rec < rules.BAZIN_DETERIORATION_RATIO * e_cycle:
        deteriorating = True

    lpa_pos = max(0.0, lpa_rec or 0.0)
    if deteriorating:
        e_base = lpa_pos
    elif archetype == "CICLICAS_COMMODITIES" and e_cycle is not None and e_cycle > 0:
        e_base = min(lpa_pos, e_cycle) if resultado_nao_recorrente else (0.50 * lpa_pos + 0.50 * e_cycle)
    elif e_cycle is not None and e_cycle > 0:
        e_base = min(lpa_pos, max(lpa_pos, e_cycle))
    else:
        e_base = lpa_pos

    # 3. Teto de capacidade sustentável por arquétipo (sem dupla retenção)
    if archetype == "FIN_BANCOS_SEG":
        cap_payout = e_base * 0.65
        if vpa_econ and vpa_econ > 0 and roe_curr is not None:
            roe_real_dec = fisher_real(roe_curr / 100.0, ipca_12m)
            g_sust_real = min(0.02, 0.25 * max(0.0, roe_real_dec))
            cap_basel = vpa_econ * max(0.02, roe_real_dec - g_sust_real)
            d_cap = min(cap_payout, cap_basel) if cap_payout > 0 else cap_basel
        else:
            d_cap = cap_payout
    elif archetype == "FIN_FEE_HOLDING":
        d_cap = e_base * 0.92
    elif archetype == "UTILITIES_CONCESSOES":
        cf_vals = (history.get("buffett_cashflow") or {})
        fcf_total = _safe_float(cf_vals.get("fcf"))
        fcf_ps = (fcf_total / n_eq) if (fcf_total and fcf_total > 0 and n_eq and n_eq > 0) else 0.0
        if (
            fcf_lucro_ratio is not None and fcf_lucro_ratio >= 1.15
            and (dl_ebitda_real is None or dl_ebitda_real <= 2.5)
        ):
            d_cap = max(e_base * 0.90, min(fcf_ps if fcf_ps > 0 else e_base * 1.15, e_base * 1.15))
        else:
            d_cap = e_base * 0.85
    elif archetype == "CICLICAS_COMMODITIES":
        e_cyc_guard = min(e_base, e_cycle) if (e_cycle is not None and e_cycle > 0) else e_base
        d_cap = max(0.0, e_cyc_guard) * 0.55
    else:
        d_cap = e_base * 0.75

    if e_base <= 0:
        d_sust = d_hist_real * 0.50
    elif d_cap > 0:
        d_sust = min(d_hist_real, d_cap)
    else:
        d_sust = d_hist_real * 0.50

    d_sust = round(max(0.0, d_sust), 4)
    if d_sust <= 0:
        return {
            "dividend_sustainable": 0.0,
            "price_target_6pct":    None,
            "price_target_8pct":    None,
            "price_target_5pct":    None,
            "deterioration_guard":  deteriorating,
        }

    return {
        "dividend_sustainable": d_sust,
        "price_target_6pct":    round(d_sust / rules.BASIN_BASE, 2),
        "price_target_8pct":    round(d_sust / rules.BASIN_MAX, 2),
        "price_target_5pct":    round(d_sust / rules.BASIN_MIN, 2),
        "deterioration_guard":  deteriorating,
    }


def _clean_surplus_2stage_pv(
    e1: float,
    ke_real: float,
    r_reinv_real: float,
    g1: float,
    moat_label: str,
    g_term_cap: float = 0.015,
    years: int = 10,
) -> float:
    """Fórmula fechada Clean-Surplus 2-Estágios em moeda real:
    Garante identidade exata PV == E1 / Ke quando R_reinv == Ke, e trava g=0 quando R_reinv <= Ke."""
    if e1 <= 0 or ke_real <= 0:
        return 0.0
    if r_reinv_real <= ke_real or g1 <= 0:
        return e1 / ke_real

    g1_eff = _clamp(g1, 0.0, min(0.80 * r_reinv_real, ke_real + 0.08))
    g2_eff = 0.50 * g1_eff
    g_t = min(g_term_cap, g2_eff, max(0.0, ke_real - 0.025))

    fade_spread = 0.04 if moat_label == "FORTE" else (0.025 if moat_label == "MODERADO" else 0.01)
    r_term = max(ke_real + 0.005, min(r_reinv_real, ke_real + fade_spread))

    b1 = _clamp(g1_eff / r_reinv_real, 0.0, 0.80)
    b2 = _clamp(g2_eff / r_reinv_real, 0.0, 0.80)
    b_t = _clamp(g_t / r_term, 0.0, 0.80) if g_t > 0 else 0.0

    pv = 0.0
    earn = e1
    half = years // 2
    for t in range(1, years + 1):
        b_curr = b1 if t <= half else b2
        g_curr = g1_eff if t <= half else g2_eff
        fcf_t = earn * (1.0 - b_curr)
        pv += fcf_t / ((1.0 + ke_real) ** t)
        earn = earn * (1.0 + g_curr)

    tv_10 = (earn * (1.0 - b_t)) / (ke_real - g_t)
    pv += tv_10 / ((1.0 + ke_real) ** years)
    return pv


def calc_fair_value_band(
    archetype: str,
    indicators: dict,
    history: dict,
    financials_hist: Optional[dict],
    macro_ctx: Optional[dict],
    bridge: dict,
    lpa_rec: Optional[float],
    dividend_sustainable: Optional[float],
    moat_label: str,
    dl_ebitda_real: Optional[float],
) -> dict:
    """Calcula a Banda de Preço Justo (`floor`, `base`, `ceiling`) 100% INVARIANTE A PREÇO
    usando o motor específico de cada um dos 5 arquétipos setoriais."""
    ctx = macro_ctx or default_macro_context()
    ipca_12m = _safe_float(ctx.get("ipca_12m"), rules.MACRO_IPCA_EXP_DEFAULT) or 0.0425
    ipca_5y = _safe_float(ctx.get("ipca_5y_cagr"), rules.MACRO_IPCA_EXP_DEFAULT) or 0.0425

    liq_diaria = _safe_float(indicators.get("liquidezmediadiaria"), 0.0)
    ke_base = calc_ke_real(archetype, liq_diaria, ctx)

    vpa_econ = bridge.get("vpa_econ")
    n_eq = bridge.get("n_eq")
    phi_ctrl = bridge.get("phi_ctrl", 1.0)
    dl_ttm = bridge.get("dl_ttm")
    ebit_ttm = bridge.get("ebit_ttm")
    vm_ref = bridge.get("vm_exp")

    wacc_base = calc_wacc_real(
        ke_real=ke_base,
        macro_ctx=ctx,
        dl_ttm=dl_ttm,
        market_cap_ref=vm_ref,
        ebit_ttm=ebit_ttm,
        lpa_econ=bridge.get("lpa_econ"),
        dl_ebitda_real=dl_ebitda_real,
    )

    roe_nom = _safe_float(indicators.get("roe"))
    roic_nom = _safe_float(indicators.get("roic"))
    cagr_l_nom = _safe_float(indicators.get("lucros_cagr5"))
    cagr_r_nom = _safe_float(indicators.get("receitas_cagr5"))

    cagr_l_real = fisher_real(cagr_l_nom / 100.0, ipca_5y) if cagr_l_nom is not None else None
    cagr_r_real = fisher_real(cagr_r_nom / 100.0, ipca_5y) if cagr_r_nom is not None else None
    cagr_bench = cagr_l_real if cagr_l_real is not None else (cagr_r_real if cagr_r_real is not None else 0.015)

    moat_cap = rules.DCF_REAL_MOAT_CAP.get(moat_label or "FRACO", 0.030)
    dre = (financials_hist or {}).get("dre") or {}
    bal = (financials_hist or {}).get("balanco") or {}
    cf_si = (financials_hist or {}).get("fluxo_caixa") or {}
    d_sust = _safe_float(dividend_sustainable, 0.0) or 0.0

    model_name = "DCF_CLEAN_SURPLUS_2S_REAL"

    def _eval_motor(ke_adj: float, wacc_adj: float, g_mult: float) -> Tuple[Optional[float], float, float]:
        ke_u = _clamp(ke_adj, 0.060, 0.200)
        wacc_u = max(0.055, wacc_adj)

        # ── MOTOR 1: FIN_BANCOS_SEG (Residual Income / Gordon Clean-Surplus 2S) ──
        if archetype == "FIN_BANCOS_SEG":
            if vpa_econ is None or vpa_econ <= 0:
                return None, 0.0, 0.0
            roe_map = dre.get("roe") or {}
            yr_roe = sorted([k for k in roe_map.keys() if str(k).isdigit()], reverse=True)[:7]
            hist_roes = [_safe_float(roe_map.get(y)) for y in yr_roe]
            hist_roes_clean = [r for r in hist_roes if r is not None and r > -50.0]
            roe_ttm = _safe_float(roe_map.get("ttm"))
            if roe_ttm is None:
                roe_ttm = roe_nom

            roe_series: List[float] = list(hist_roes_clean)
            if roe_ttm is not None and roe_ttm > -50.0:
                med_hist = _median_clean([r for r in hist_roes_clean if r > 0])
                roe_series.append(roe_ttm)
                if med_hist is not None and roe_ttm < med_hist:
                    roe_series.append(roe_ttm)  # peso duplo no presente em deterioração

            roe_eff_nom = _trimmed_mean(roe_series) if len(roe_series) >= 3 else roe_ttm
            if roe_eff_nom is None and lpa_rec is not None:
                roe_eff_nom = (lpa_rec / vpa_econ) * 100.0
            if roe_eff_nom is None:
                return None, 0.0, 0.0
            roe_real = fisher_real(roe_eff_nom / 100.0, ipca_12m)
            if roe_real <= 0:
                return round(vpa_econ * 0.25, 2), 0.0, 0.0
            if roe_real <= ke_u:
                pvp_justo = _clamp(roe_real / ke_u, 0.25, 1.0)
                return round(vpa_econ * pvp_justo, 2), 0.0, 0.0

            b1 = _clamp(0.35 * g_mult, 0.15, 0.50)
            g1_b = min(0.06, b1 * roe_real)
            fade_sp = 0.05 if moat_label == "FORTE" else (0.035 if moat_label == "MODERADO" else 0.02)
            roe_target = min(roe_real, ke_u + fade_sp)
            b_prev = vpa_econ
            pv_ri = 0.0
            ri_last = 0.0
            for t in range(1, 11):
                if t <= 5:
                    roe_t = roe_real
                else:
                    frac = (t - 5) / 5.0
                    roe_t = roe_real + frac * (roe_target - roe_real)
                ri_t = (roe_t - ke_u) * b_prev
                pv_ri += ri_t / ((1.0 + ke_u) ** t)
                ri_last = ri_t
                g_b = min(g1_b, 0.25 * roe_t)
                b_prev = b_prev * (1.0 + g_b)
            g_t = min(0.015, max(0.0, ke_u - 0.03))
            tv_ri = (ri_last * (1.0 + g_t)) / (ke_u - g_t) if ri_last > 0 else 0.0
            vi = vpa_econ + pv_ri + tv_ri / ((1.0 + ke_u) ** 10)
            return round(max(vpa_econ * 0.25, vi), 2), g1_b, g1_b * 0.5

        # ── MOTOR 2: FIN_FEE_HOLDING (DDM / FCFE Clean-Surplus 2S) ──────────────
        if archetype == "FIN_FEE_HOLDING":
            e0 = max(lpa_rec or 0.0, d_sust)
            if e0 <= 0:
                if vpa_econ and vpa_econ > 0:
                    return round(0.85 * vpa_econ, 2), 0.0, 0.0
                return None, 0.0, 0.0
            roe_real = fisher_real((roe_nom or 15.0) / 100.0, ipca_12m)
            r_real = max(roe_real, ke_u + 0.01)
            g1 = _clamp(cagr_bench * g_mult, 0.0, min(moat_cap, 0.60 * r_real))
            vi = _clean_surplus_2stage_pv(e0, ke_u, r_real, g1, moat_label)
            return round(vi, 2), g1, 0.5 * g1

        # ── MOTOR 3: UTILITIES_CONCESSOES (50% DDM Reg + 50% EV/EBITDA Justo) ──
        if archetype == "UTILITIES_CONCESSOES":
            d0 = max(d_sust, 0.75 * max(0.0, lpa_rec or 0.0))
            g1_u = _clamp((cagr_bench if cagr_bench > 0 else 0.015) * g_mult, 0.0, 0.04)
            g_tu = min(0.015, max(0.0, ke_u - 0.025))
            vi_ddm = 0.0
            if d0 > 0:
                cf_d = d0
                for t in range(1, 6):
                    cf_d = cf_d * (1.0 + g1_u)
                    vi_ddm += cf_d / ((1.0 + ke_u) ** t)
                tv_d = (cf_d * (1.0 + g_tu)) / (ke_u - g_tu)
                vi_ddm += tv_d / ((1.0 + ke_u) ** 5)

            ebitda_san_map = dre.get("ebitda_saneado") or dre.get("ebitda") or {}
            da_san_map = dre.get("depreciacao_saneada") or dre.get("depreciacao") or {}
            ebda_ttm = _latest_metric_val({"m": ebitda_san_map}, "m", prefer_ttm=True)
            da_ttm = abs(_latest_metric_val({"m": da_san_map}, "m", prefer_ttm=True) or 0.0)
            capex_map = cf_si.get("capex") or {}
            cap_3a = [abs(float(v)) for k, v in sorted(capex_map.items(), reverse=True)[:3] if v is not None]
            capex_med_3a = _median_clean(cap_3a)

            vi_ev = 0.0
            if ebda_ttm and ebda_ttm > 0 and n_eq and n_eq > 0 and wacc_u > 0.02:
                capex_maint = min(da_ttm, capex_med_3a) if (da_ttm > 0 and capex_med_3a) else da_ttm
                nopat_econ = max(0.0, ebda_ttm - capex_maint) * (1.0 - rules.CORP_TAX_RATE_BR)
                g_ev = min(0.015, wacc_u - 0.02)
                ev_fair = nopat_econ / (wacc_u - g_ev)
                eq_ctrl = max(0.0, (ev_fair - (dl_ttm or 0.0)) * phi_ctrl)
                vi_ev = eq_ctrl / n_eq

            if vi_ddm > 0 and vi_ev > 0:
                vi_blend = 0.50 * vi_ddm + 0.50 * vi_ev
            elif vi_ev > 0:
                vi_blend = vi_ev
            elif vi_ddm > 0:
                vi_blend = vi_ddm
            else:
                return None, 0.0, 0.0
            return round(vi_blend, 2), g1_u, g_tu

        # ── MOTOR 4: CICLICAS_COMMODITIES (NOPAT Meio de Ciclo 7a IPCA + Anti-Peak) ──
        if archetype == "CICLICAS_COMMODITIES":
            rec_map = dre.get("receita_liquida") or {}
            eb_map = dre.get("ebit") or {}
            yr_keys = sorted([k for k in eb_map.keys() if str(k).isdigit()], reverse=True)[:7]
            eb_reals: List[float] = []
            rec_reals: List[float] = []
            margins: List[float] = []
            for y in yr_keys:
                eb_y = _safe_float(eb_map.get(y))
                rc_y = _safe_float(rec_map.get(y))
                fac = _ipca_factor_for_year(y, ctx)
                if eb_y is not None:
                    eb_reals.append(eb_y * fac)
                if rc_y is not None and rc_y > 0:
                    rec_reals.append(rc_y * fac)
                    if eb_y is not None:
                        margins.append(eb_y / rc_y)

            if ebit_ttm is not None:
                eb_reals.append(ebit_ttm)
            rec_ttm_v = bridge.get("rec_ttm")
            if rec_ttm_v is not None and rec_ttm_v > 0:
                rec_reals.append(rec_ttm_v)

            ebit_abs_cyc = _trimmed_mean(eb_reals)
            m_ebit_cyc = _trimmed_mean(margins)
            med_rec_real = _median_clean(rec_reals)

            if ebit_abs_cyc is not None and ebit_abs_cyc > 0 and n_eq and n_eq > 0:
                if rec_ttm_v and rec_ttm_v > 0 and m_ebit_cyc is not None and med_rec_real and med_rec_real > 0:
                    m_ttm = (ebit_ttm / rec_ttm_v) if ebit_ttm is not None else m_ebit_cyc
                    # Verifica expansão física real do imobilizado+intangível em 3 anos
                    imob_map = bal.get("imobilizado") or {}
                    intang_map = bal.get("intangivel") or {}
                    b_yrs = sorted([k for k in (set(imob_map.keys()) | set(intang_map.keys())) if str(k).isdigit()], reverse=True)
                    cap_expanded = False
                    if len(b_yrs) >= 4:
                        a_now = (imob_map.get(b_yrs[0]) or 0.0) + (intang_map.get(b_yrs[0]) or 0.0)
                        a_old = ((imob_map.get(b_yrs[3]) or 0.0) + (intang_map.get(b_yrs[3]) or 0.0)) * _ipca_factor_for_year(b_yrs[3], ctx)
                        if a_old > 0 and (a_now / a_old) > 1.30:
                            cap_expanded = True
                    if rec_ttm_v > 1.15 * med_rec_real and m_ttm > m_ebit_cyc and not cap_expanded:
                        rec_norm = 0.50 * rec_ttm_v + 0.50 * med_rec_real
                    else:
                        rec_norm = rec_ttm_v
                    ebit_norm = 0.50 * ebit_abs_cyc + 0.50 * (m_ebit_cyc * rec_norm)
                else:
                    ebit_norm = ebit_abs_cyc

                nopat_cyc = max(0.0, ebit_norm) * (1.0 - rules.CORP_TAX_RATE_BR)
                g_cyc = min(rules.DCF_CYCLE_TERMINAL_GROWTH * g_mult, max(0.0, wacc_u - 0.025))
                ev_fair = nopat_cyc / (wacc_u - g_cyc)
                eq_ctrl = max(0.0, (ev_fair - (dl_ttm or 0.0)) * phi_ctrl)
                vi_cyc = eq_ctrl / n_eq
                if vi_cyc > 0:
                    return round(vi_cyc, 2), g_cyc, g_cyc

            # Fallback p/ cíclicas sem DRE completa mas com LPA > 0
            if lpa_rec and lpa_rec > 0:
                return round((lpa_rec * 0.75) / ke_u, 2), 0.0, 0.0
            return None, 0.0, 0.0

        # ── MOTOR 5: COMPOUNDERS_GERAL (DCF Clean-Surplus 2S c/ CapEx Maint/Exp) ──
        r_nom = roic_nom if (roic_nom is not None and roic_nom > 0) else roe_nom
        r_reinv_real = fisher_real((r_nom or 10.0) / 100.0, ipca_12m)

        if lpa_rec is not None and lpa_rec > 0:
            cf_b = (history.get("buffett_cashflow") or {})
            capex_abs = abs(_safe_float(cf_b.get("capex"), 0.0) or 0.0)
            da_val = abs(_safe_float(cf_b.get("da"), 0.0) or 0.0)
            if da_val == 0.0:
                da_san_m = dre.get("depreciacao_saneada") or dre.get("depreciacao") or {}
                da_val = abs(_latest_metric_val({"m": da_san_m}, "m", prefer_ttm=True) or 0.0)

            if capex_abs > 0 and da_val > 0 and n_eq and n_eq > 0:
                if capex_abs > da_val:
                    if (cagr_r_real is not None and cagr_r_real > 0) and r_reinv_real > ke_u:
                        # Excesso é CapEx de expansão (já precificado via b_t!)
                        oe_maint_ps = lpa_rec
                    else:
                        excess_ps = (capex_abs - da_val) / n_eq
                        oe_maint_ps = max(0.20 * lpa_rec, lpa_rec - excess_ps)
                else:
                    capex_maint = max(capex_abs, 0.80 * da_val)
                    oe_maint_ps = lpa_rec + ((da_val - capex_maint) / n_eq)
            else:
                oe_maint_ps = lpa_rec

            if r_reinv_real <= ke_u:
                return round(oe_maint_ps / ke_u, 2), 0.0, 0.0

            g1_c = _clamp(max(0.0, cagr_bench) * g_mult, 0.0, min(moat_cap, 0.80 * r_reinv_real))
            vi_comp = _clean_surplus_2stage_pv(
                e1=oe_maint_ps,
                ke_real=ke_u,
                r_reinv_real=r_reinv_real,
                g1=g1_c,
                moat_label=moat_label,
                g_term_cap=rules.DCF_REAL_TERMINAL_GROWTH,
            )
            return round(vi_comp, 2), g1_c, 0.50 * g1_c

        # Fallback FCFF_EV quando LPA_rec <= 0 mas EBIT_ttm > 0
        if ebit_ttm and ebit_ttm > 0 and n_eq and n_eq > 0:
            nopat = ebit_ttm * (1.0 - rules.CORP_TAX_RATE_BR)
            ev_f = nopat / wacc_u
            eq_c = max(0.0, (ev_f - (dl_ttm or 0.0)) * phi_ctrl)
            if eq_c > 0:
                return round(eq_c / n_eq, 2), 0.0, 0.0

        return None, 0.0, 0.0

    if archetype == "FIN_BANCOS_SEG":
        model_name = "RESIDUAL_INCOME_2S_REAL"
    elif archetype == "FIN_FEE_HOLDING":
        model_name = "DDM_FCFE_2S_REAL"
    elif archetype == "UTILITIES_CONCESSOES":
        model_name = "REGULATORY_DDM_EV_EBITDA_BLEND"
    elif archetype == "CICLICAS_COMMODITIES":
        model_name = "MID_CYCLE_NOPAT_7Y_REAL"

    vi_base, g1_used, g2_used = _eval_motor(ke_base, wacc_base, 1.0)
    if vi_base is None or vi_base <= 0:
        return {
            "model":        model_name,
            "floor":        None,
            "base":         None,
            "ceiling":      None,
            "ke_real_pct":  round(ke_base * 100.0, 2),
            "wacc_real_pct": round(wacc_base * 100.0, 2) if archetype not in ("FIN_BANCOS_SEG", "FIN_FEE_HOLDING") else None,
            "g1_real_pct":  0.0,
            "g2_real_pct":  0.0,
            "k_charter":    bridge.get("k_charter", 1.0),
            "ctrl_share":   phi_ctrl,
        }

    vi_floor, _, _ = _eval_motor(
        ke_base + rules.FAIR_BAND_KE_STRESS_DELTA,
        wacc_base + rules.FAIR_BAND_KE_STRESS_DELTA,
        0.75,
    )
    vi_ceil, _, _ = _eval_motor(
        ke_base + rules.FAIR_BAND_KE_BULL_DELTA,
        wacc_base + rules.FAIR_BAND_KE_BULL_DELTA,
        1.15,
    )

    floor_final = round(min(vi_base * 0.92, vi_floor if (vi_floor and vi_floor > 0) else vi_base * 0.85), 2)
    ceil_final = round(max(vi_base * 1.08, vi_ceil if (vi_ceil and vi_ceil > 0) else vi_base * 1.15), 2)

    return {
        "model":         model_name,
        "floor":         floor_final,
        "base":          vi_base,
        "ceiling":       ceil_final,
        "ke_real_pct":   round(ke_base * 100.0, 2),
        "wacc_real_pct": round(wacc_base * 100.0, 2) if archetype not in ("FIN_BANCOS_SEG", "FIN_FEE_HOLDING") else None,
        "g1_real_pct":   round(g1_used * 100.0, 2),
        "g2_real_pct":   round(g2_used * 100.0, 2),
        "k_charter":     bridge.get("k_charter", 1.0),
        "ctrl_share":    phi_ctrl,
    }


def _pv_reverse_curve(
    g: float,
    fc1: float,
    disc_rate: float,
    r_reinv: float,
    g_term_max: float = 0.015,
    years: int = 10,
) -> float:
    """Curva estritamente monótona dPV/dg > 0 em [-0.30, +0.40]:
    b(g) = 0 p/ g <= 0 (sem liquidação fictícia de ativos!) e b(g) = clamp(g / r_reinv, 0, 0.85) p/ g > 0."""
    b = _clamp(g / r_reinv, 0.0, 0.85) if g > 0 else 0.0
    pv = 0.0
    earn = fc1
    for t in range(1, years + 1):
        fcf_t = earn * (1.0 - b)
        pv += fcf_t / ((1.0 + disc_rate) ** t)
        earn = earn * (1.0 + g)

    g_t = min(g_term_max, 0.5 * g, disc_rate - 0.02) if g > 0 else 0.0
    b_t = _clamp(g_t / r_reinv, 0.0, 0.80) if g_t > 0 else 0.0
    tv = (earn * (1.0 - b_t)) / (disc_rate - g_t)
    pv += tv / ((1.0 + disc_rate) ** years)
    return pv


def calc_reverse_dcf(
    price_now: Optional[float],
    lpa_rec: Optional[float],
    ke_real: float,
    wacc_real: float,
    r_reinv_real: float,
    bridge: dict,
    cagr_bench_real: Optional[float],
    moat_cap_real: float,
    archetype: str = "COMPOUNDERS_GERAL",
    e_cycle_real: Optional[float] = None,
) -> Optional[dict]:
    """Resolve a expectativa implícita real de crescimento embutida na cotação atual."""
    if not price_now or price_now <= 0:
        return None

    n_eq = bridge.get("n_eq")
    dl_ttm = _safe_float(bridge.get("dl_ttm"), 0.0) or 0.0
    ebit_ttm = _safe_float(bridge.get("ebit_ttm"))
    phi_ctrl = bridge.get("phi_ctrl", 1.0)

    vm_live = (price_now * n_eq) / max(0.15, phi_ctrl) if (n_eq and n_eq > 0) else None
    dl_vm_ratio = (dl_ttm / vm_live) if (vm_live and vm_live > 0 and dl_ttm > 0) else 0.0

    r_eff = max(r_reinv_real, ke_real + 0.025)

    eff_lpa = lpa_rec
    if archetype == "CICLICAS_COMMODITIES" and e_cycle_real is not None and e_cycle_real > 0:
        if eff_lpa is not None and eff_lpa > 0:
            eff_lpa = 0.50 * eff_lpa + 0.50 * e_cycle_real
        else:
            eff_lpa = e_cycle_real

    use_fcff = (eff_lpa is None or eff_lpa <= 0) or (dl_vm_ratio >= rules.REVERSE_DCF_LEVERAGE_FLIP)

    if not use_fcff and eff_lpa and eff_lpa > 0:
        mode = "FCFE"
        target_pv = price_now
        fc1 = eff_lpa
        disc = ke_real
    elif ebit_ttm and ebit_ttm > 0 and vm_live and vm_live > 0:
        mode = "FCFF_EV"
        ev_live = vm_live + dl_ttm
        if ev_live <= 0:
            return None
        target_pv = ev_live
        fc1 = ebit_ttm * (1.0 - rules.CORP_TAX_RATE_BR)
        disc = wacc_real
        r_eff = max(r_reinv_real, wacc_real + 0.025)
    else:
        return None

    lo = rules.REVERSE_DCF_LO
    hi = rules.REVERSE_DCF_HI
    pv_lo = _pv_reverse_curve(lo, fc1, disc, r_eff)
    pv_hi = _pv_reverse_curve(hi, fc1, disc, r_eff)

    g_bench = None
    if cagr_bench_real is not None:
        g_bench = round(min(cagr_bench_real, moat_cap_real) * 100.0, 2)

    if target_pv <= pv_lo:
        return {
            "g_implied_real_pct": round(lo * 100.0, 2),
            "g_benchmark_real_pct": g_bench,
            "mode": mode,
            "clamped": "BELOW_MIN",
        }
    if target_pv >= pv_hi:
        return {
            "g_implied_real_pct": round(hi * 100.0, 2),
            "g_benchmark_real_pct": g_bench,
            "mode": mode,
            "clamped": "ABOVE_MAX",
        }

    for _ in range(32):
        mid = 0.5 * (lo + hi)
        pv_mid = _pv_reverse_curve(mid, fc1, disc, r_eff)
        if pv_mid < target_pv:
            lo = mid
        else:
            hi = mid

    return {
        "g_implied_real_pct": round(0.5 * (lo + hi) * 100.0, 2),
        "g_benchmark_real_pct": g_bench,
        "mode": mode,
        "clamped": None,
    }


def calc_convergence_index(
    archetype: str,
    price_now: Optional[float],
    price_target_6pct: Optional[float],
    margin_of_safety: Optional[float],
    reverse_dcf: Optional[dict],
    ke_real: float,
    wacc_real: float,
    roic_real: Optional[float],
    roe_real: Optional[float],
    lpa_rec: Optional[float],
    vpa_econ: Optional[float],
    bridge: dict,
    archetype_median_mult: Optional[float] = None,
) -> dict:
    """Calcula o Índice de Convergência de Preço Justo (0/3 a 3/3) com pilares pós-IR homogêneos."""
    if not price_now or price_now <= 0:
        return {
            "score": 0,
            "max_score": 3,
            "pillars": {
                "renda_sustentavel": False,
                "intrinseco_mos_e_g": False,
                "relativo_pos_ir": False,
            },
        }

    # Pilar 1: Renda Sustentável (ou Compounder de alto retorno com Earnings Yield >= Ke_real e MoS >= 25%)
    p1 = False
    if price_target_6pct is not None and price_now <= price_target_6pct:
        p1 = True
    elif (
        roic_real is not None and roic_real >= (ke_real + 0.05)
        and lpa_rec is not None and lpa_rec > 0
        and (lpa_rec / price_now) >= ke_real
        and margin_of_safety is not None and margin_of_safety >= 25.0
    ):
        p1 = True

    # Pilar 2: Margem de Segurança >= 20% + Expectativa Implícita Conservadora
    p2 = False
    if margin_of_safety is not None and margin_of_safety >= 20.0 and reverse_dcf:
        g_imp = reverse_dcf.get("g_implied_real_pct")
        g_bench = reverse_dcf.get("g_benchmark_real_pct")
        if g_imp is not None:
            if g_imp <= 0.0:
                p2 = True
            elif g_bench is not None and g_bench > 0 and g_imp <= 0.75 * g_bench:
                p2 = True

    # Pilar 3: Relativo Cross-Sectional Pós-IR Ao Vivo
    p3 = False
    if archetype in ("FIN_BANCOS_SEG", "FIN_FEE_HOLDING"):
        p_vp_live = (price_now / vpa_econ) if (vpa_econ and vpa_econ > 0) else None
        ey_live = (lpa_rec / price_now) if (lpa_rec and lpa_rec > 0) else 0.0
        roe_yield = (roe_real / p_vp_live) if (roe_real and roe_real > 0 and p_vp_live and p_vp_live > 0) else ey_live
        if roe_yield >= ke_real:
            if archetype_median_mult is None or (p_vp_live is not None and p_vp_live <= archetype_median_mult * 1.05):
                p3 = True
    else:
        n_eq = bridge.get("n_eq")
        phi_ctrl = bridge.get("phi_ctrl", 1.0)
        dl_ttm = _safe_float(bridge.get("dl_ttm"), 0.0) or 0.0
        ebit_ttm = _safe_float(bridge.get("ebit_ttm"))
        if ebit_ttm and ebit_ttm > 0 and n_eq and n_eq > 0:
            vm_live = (price_now * n_eq) / max(0.15, phi_ctrl)
            ev_live = vm_live + dl_ttm
            if ev_live > 0:
                nopat_yield = (ebit_ttm * (1.0 - rules.CORP_TAX_RATE_BR)) / ev_live
                ev_ebit_live = ev_live / ebit_ttm
                if nopat_yield >= wacc_real:
                    if archetype_median_mult is None or ev_ebit_live <= archetype_median_mult:
                        p3 = True

    score = int(p1) + int(p2) + int(p3)
    return {
        "score":     score,
        "max_score": 3,
        "pillars": {
            "renda_sustentavel":  p1,
            "intrinseco_mos_e_g": p2,
            "relativo_pos_ir":    p3,
        },
    }
