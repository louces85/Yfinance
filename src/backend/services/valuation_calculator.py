"""
Serviço de cálculo de valuation por ticker (Etapa 3).
Combina dados de:
  - all_indicators.json     (indicadores fundamentalistas + taxonomia setorial)
  - stock_history.json      (min/max 6m + dividendos 5a + métricas Buffett)
  - financials_history.json (DRE, Balanço e FCO de 10 anos em BRL saneado)
  - macro_context.json      (Selic, IPCA e NTN-B real via market_service)
  - stock_prices.json       (preço atual)

Implementa:
  1. Partição fechada e exaustiva em 5 Arquétipos Setoriais (`classify_sector_archetype`)
  2. Adaptação setorial de `weighted_score` (21 critérios), `piotroski` (9 sinais)
     e `buffett_moat` (0-10) com travas universais de sinal (`vpa > 0`, `p_l > 0`)
  3. Ponte Algébrica `EV -> Controlador -> Ação/Unit` (`N_eq`, `k_charter`, `phi_ctrl`)
  4. Bazin Sustentável em moeda real + 5 Motores de Preço Justo (`Piso | Base | Teto`)
     100% invariantes a preço + Reverse DCF Monótono + Convergência `0/3..3/3`
  5. Recálculo ao vivo puro (`refresh_live_valuation_metrics`) compartilhado por
     Screening (`decision_service`), Carteira (`portfolio_service`) e Modal (`api_server`)

Compatível estritamente com Python 3.8+.
"""

import copy
import math
import re
import statistics
import sys
import os
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from repositories import stock_repository as repo
from config import rules
from services.buffett_fetcher import _calc_tendencia
from services import valuation_engines


def _is_best_barsi(sector_info: dict) -> bool:
    """Mesma regra canônica de Barsi BEST (`decision_service._is_best`), sem import circular."""
    sub = sector_info.get("subsetor", "")
    seg = sector_info.get("segmento", "")
    if seg == "Bancos":
        return True
    if sub in ("Energia Elétrica", "Água e Saneamento"):
        return True
    if sub == "Previdência e Seguros" or "Segur" in seg or "Ressegur" in seg:
        return True
    return False


def _lookup_sector(ticker: str, sectors: dict) -> dict:
    """Busca a classificação setorial do ticker no mapa de repo.get_all_sectors()."""
    return sectors.get(ticker.upper(), {})


def _safe_float(value, default: Optional[float] = None) -> Optional[float]:
    if value is None:
        return default
    try:
        f = float(value)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except (TypeError, ValueError):
        return default


def _calc_zone(price_now: float, target_6: float, target_8: float, target_5: float) -> str:
    """
    Determina a zona de preço do ativo:
      COMPRA_FORTE : preço <= target_8pct (yield real sustentável >= 8%)
      COMPRA       : preço <= target_6pct (yield real sustentável >= 6%)
      MONITORAR    : preço <= target_5pct (yield real sustentável >= 5%)
      CARO         : preço > target_5pct
    """
    if target_8 and price_now <= target_8:
        return "COMPRA_FORTE"
    if target_6 and price_now <= target_6:
        return "COMPRA"
    if target_5 and price_now <= target_5:
        return "MONITORAR"
    return "CARO"


def classify_sector_archetype(
    sector_info: Optional[dict],
    indicators: Optional[dict],
    financials_hist: Optional[dict] = None,
) -> str:
    """Partição determinística fechada nos 5 Arquétipos Setoriais (Seção 3.2).

    Substitui integralmente o antigo proxy `pl_ativo <= 0.20` (que classificava
    empresas industriais insolventes com PL < 0 como bancos e deixava seguradoras
    capitalizadas de fora).
    """
    sec = sector_info or {}
    ind = indicators or {}

    setor = (sec.get("setor") or "").strip()
    sub = (sec.get("subsetor") or "").strip()
    seg = (sec.get("segmento") or "").strip()

    if not setor and ind.get("sectorname"):
        setor = repo._fix_sector_name(ind.get("sectorname"))
    if not sub and ind.get("subsectorname"):
        sub = repo._fix_sector_name(ind.get("subsectorname"))
    if not seg and ind.get("segmentname"):
        seg = repo._fix_sector_name(ind.get("segmentname"))

    pl_ativo = _safe_float(ind.get("pl_ativo"))
    roe = _safe_float(ind.get("roe"))
    p_sr = _safe_float(ind.get("p_sr"))
    m_ebit = _safe_float(ind.get("margemebit"))

    # Verificação de holding pura de equivalência patrimonial (ex.: BRAP3/BRAP4)
    is_pure_mep_holding = False
    if pl_ativo is not None and pl_ativo >= 0.75:
        dre = (financials_hist or {}).get("dre") or {}
        rec_map = dre.get("receita_liquida") or {}
        rec_vals = [_safe_float(v) for v in rec_map.values()]
        rec_non_null = [v for v in rec_vals if v is not None]
        if rec_non_null and max(abs(v) for v in rec_non_null) == 0.0:
            is_pure_mep_holding = True
        elif not rec_non_null and (p_sr is None or p_sr == 0.0) and (m_ebit is None or m_ebit == 0.0) and (roe or 0.0) > 0:
            is_pure_mep_holding = True

    # 1. FIN_FEE_HOLDING
    if seg in ("Corretoras de Seguros", "Gestão de Recursos e Investimentos", "Serviços Financeiros Diversos"):
        return "FIN_FEE_HOLDING"
    if seg == "Bancos" and pl_ativo is not None and pl_ativo >= rules.BANK_PL_ATIVO_HOLDING_MIN:
        return "FIN_FEE_HOLDING"
    if (
        seg in ("Seguradoras", "Resseguradoras")
        and pl_ativo is not None and pl_ativo >= rules.INSURER_ASSET_LIGHT_PL
        and (roe or 0.0) >= rules.INSURER_ASSET_LIGHT_ROE
    ):
        return "FIN_FEE_HOLDING"
    if is_pure_mep_holding:
        return "FIN_FEE_HOLDING"

    # 2. FIN_BANCOS_SEG
    if sub in ("Intermediários Financeiros", "Previdência e Seguros") or seg in (
        "Bancos", "Soc. Crédito e Financiamento", "Seguradoras", "Resseguradoras"
    ):
        return "FIN_BANCOS_SEG"

    # 3. UTILITIES_CONCESSOES
    if (
        setor in ("Utilidade Pública", "Telecomunicações")
        and "Mídia" not in seg
        and "Publicidade" not in seg
    ) or seg in (
        "Energia Elétrica",
        "Água e Saneamento",
        "Gás",
        "Exploração de Rodovias",
        "Transporte Ferroviário",
        "Telecomunicações",
    ):
        return "UTILITIES_CONCESSOES"

    # 4. CICLICAS_COMMODITIES
    if (
        setor in ("Materiais Básicos", "Petróleo, Gás e Biocombustíveis")
        or sub == "Agropecuária"
        or seg in (
            "Incorporações",
            "Açucar e Alcool",
            "Carnes e Derivados",
            "Construção Pesada",
            "Material Rodoviário",
            "Transporte Aéreo",
            "Transporte Hidroviário",
        )
    ):
        return "CICLICAS_COMMODITIES"

    # 5. COMPOUNDERS_GERAL (fallback universal — nunca confunde PL < 0 industrial com banco)
    return "COMPOUNDERS_GERAL"


def _calc_weighted_score(flags: dict) -> dict:
    """Score ponderado (0-100) baseado nos 21 critérios com pesos diferenciados."""
    earned = sum(
        rules.WEIGHTED_SCORE_WEIGHTS.get(flag, 0.0)
        for flag, val in flags.items()
        if val
    )
    score = round((earned / rules.WEIGHTED_SCORE_MAX) * 100, 1)
    return {
        "score":          score,
        "score_max":      100,
        "earned_points":  round(earned, 1),
        "max_points":     rules.WEIGHTED_SCORE_MAX,
    }


def _extract_dre_hist(
    dre: dict,
    metric: str,
    n: int = 10,
    include_ttm: bool = True,
) -> Tuple[List[str], List[Optional[float]]]:
    """Extrai série histórica de DRE (mais recente primeiro).
    Quando `include_ttm=True` e `'ttm'` difere do último exercício fechado,
    expõe `'TTM'` na posição 0 sem duplicar janela sobreposta em `_calc_tendencia`."""
    raw = dre.get(metric, {})
    if not isinstance(raw, dict):
        return [], []
    pairs = []
    for k, v in raw.items():
        try:
            pairs.append((int(k), float(v) if v is not None else None))
        except (ValueError, TypeError):
            continue
    pairs.sort(key=lambda x: x[0], reverse=True)
    pairs = pairs[:n]
    anos = [str(p[0]) for p in pairs]
    vals = [p[1] for p in pairs]

    if include_ttm and raw.get("ttm") is not None:
        v_ttm = _safe_float(raw.get("ttm"))
        if v_ttm is not None:
            is_distinct = True
            if pairs:
                y0_str = str(pairs[0][0])
                v_y0 = pairs[0][1]
                rec_map = dre.get("receita_liquida") if isinstance(dre.get("receita_liquida"), dict) else {}
                ll_map = dre.get("lucro_liquido") if isinstance(dre.get("lucro_liquido"), dict) else {}
                same_val = (v_y0 is not None and abs(v_ttm - v_y0) <= 1e-6)
                rec_ttm = _safe_float(rec_map.get("ttm"))
                rec_y0 = _safe_float(rec_map.get(y0_str))
                ll_ttm = _safe_float(ll_map.get("ttm"))
                ll_y0 = _safe_float(ll_map.get(y0_str))
                same_rec = (rec_ttm is None or rec_y0 is None or abs(rec_ttm - rec_y0) <= 1.0)
                same_ll = (ll_ttm is None or ll_y0 is None or abs(ll_ttm - ll_y0) <= 1.0)
                if same_val and same_rec and same_ll:
                    is_distinct = False
            if is_distinct:
                anos = ["TTM"] + anos
                vals = [v_ttm] + vals

    return anos, vals


def _align_hist_to_anos(dre: dict, metric: str, anos: list) -> List[Optional[float]]:
    """Alinha valores de uma métrica DRE à lista de anos dada (suporta 'TTM' -> 'ttm')."""
    raw = dre.get(metric, {})
    if not isinstance(raw, dict):
        return [None for _ in anos]
    result = []
    for year in anos:
        if str(year).upper() == "TTM":
            v = raw.get("ttm") if "ttm" in raw else raw.get("TTM")
        else:
            v = raw.get(year)
        try:
            result.append(float(v) if v is not None else None)
        except (TypeError, ValueError):
            result.append(None)
    return result


def _series_for_trend(anos: List[str], vals: List[Optional[float]]) -> List[Optional[float]]:
    """Se `'TTM'` estiver na posição 0, substitui `y0` (posição 1) na regressão linear
    para impedir dupla contagem de janelas móveis sobrepostas de 12 meses."""
    if anos and str(anos[0]).upper() == "TTM" and len(vals) >= 2:
        return [vals[0]] + list(vals[2:])
    return list(vals)


def _detect_resultado_nao_recorrente(dre: dict, archetype: str = "COMPOUNDERS_GERAL") -> bool:
    """Regra tripla de detecção de spike não recorrente (Seção 3.3.2), compatível com TTM."""
    if not isinstance(dre, dict):
        return False
    yr_list, ml_yr = _extract_dre_hist(dre, "margem_liquida", n=10, include_ttm=False)
    if len(yr_list) < 4:
        return False

    clean_4y = [v for v in ml_yr[1:5] if v is not None and v > 0]
    if len(clean_4y) < 3:
        return False

    med_4a = float(statistics.median(clean_4y))
    if med_4a <= 0:
        return False

    ml_raw = dre.get("margem_liquida") if isinstance(dre.get("margem_liquida"), dict) else {}
    ll_raw = dre.get("lucro_liquido") if isinstance(dre.get("lucro_liquido"), dict) else {}
    eb_raw = dre.get("ebit") if isinstance(dre.get("ebit"), dict) else {}

    y0 = yr_list[0]
    ml_ttm = _safe_float(ml_raw.get("ttm"))
    ml_y0 = ml_yr[0]
    ll_ttm = _safe_float(ll_raw.get("ttm"))
    ll_y0 = _safe_float(ll_raw.get(y0))
    ebit_ttm = _safe_float(eb_raw.get("ttm"))

    # (a) Spike ativo diretamente na janela TTM
    if ml_ttm is not None and (ml_ttm / med_4a) >= rules.RNR_SPIKE_TTM_MULT:
        return True

    # (b) Spike no último ano fechado ainda carregado no TTM (preserva VULC3!)
    if ml_y0 is not None and (ml_y0 / med_4a) >= rules.RNR_SPIKE_Y0_MULT:
        if ll_ttm is None or ll_y0 is None or ll_y0 <= 0 or ll_ttm >= 0.80 * ll_y0:
            return True

    # (c) Lucro Líquido maior que o próprio EBIT em não-financeira c/ margem inflada
    if archetype not in ("FIN_BANCOS_SEG", "FIN_FEE_HOLDING"):
        if (
            ebit_ttm is not None and ebit_ttm > 0
            and ll_ttm is not None and ll_ttm > 1.15 * ebit_ttm
            and ml_ttm is not None and (ml_ttm / med_4a) >= 1.50
        ):
            return True

    return False


def _parse_q_label(lbl: str) -> Optional[Tuple[int, int]]:
    m = re.match(r"^([1-4])T(\d{4})$", str(lbl or "").strip().upper())
    if not m:
        return None
    return int(m.group(2)), int(m.group(1))


def calc_current_year_pulse(
    financials_hist: Optional[dict],
    history: Optional[dict] = None,
    archetype: str = "COMPOUNDERS_GERAL",
) -> dict:
    """Máquina de Estados Sign-Safe do Ano Corrente (`YTD YoY` trimestral ou fallback `TTM vs y0`).
    Jamais inverte sinal quando denominadores são negativos ou próximos de zero (Seção 3.5.1)."""
    empty = {
        "status":               "SEM_DADOS",
        "state":                "SEM_DADOS",
        "period_label":         None,
        "lucro_ytd_yoy_pct":    None,
        "ebitda_ytd_yoy_pct":   None,
        "last_quarter_label":   None,
        "last_quarter_yoy_pct": None,
    }
    if not isinstance(financials_hist, dict):
        return empty

    dre = financials_hist.get("dre") or {}
    bal = financials_hist.get("balanco") or {}
    tri = financials_hist.get("trimestral") or {}

    pl_atual = _latest_dict_val(bal.get("patrimonio_liquido"), prefer_ttm=False)
    if pl_atual is None and isinstance(tri.get("balanco"), dict):
        pl_atual = _latest_dict_val((tri.get("balanco") or {}).get("patrimonio_liquido"), prefer_ttm=False)

    ll_curr = None
    ll_ant = None
    rec_ant = None
    eb_curr = None
    eb_ant = None
    period_label = None
    last_q_label = None
    last_q_yoy_pct = None
    ll_last_q = None

    # --- Caminho A: Comparação YTD YoY por Trimestres Civis Equivalentes ---
    tri_dre = (tri.get("dre") or {}) if isinstance(tri, dict) else {}
    tri_ll = tri_dre.get("lucro_liquido") if isinstance(tri_dre.get("lucro_liquido"), dict) else {}
    tri_rec = tri_dre.get("receita_liquida") if isinstance(tri_dre.get("receita_liquida"), dict) else {}
    tri_eb = tri_dre.get("ebitda") if isinstance(tri_dre.get("ebitda"), dict) else {}

    parsed_qs: Dict[int, Dict[int, float]] = {}
    for qk, qv in tri_ll.items():
        pq = _parse_q_label(qk)
        fv = _safe_float(qv)
        if pq is not None and fv is not None:
            parsed_qs.setdefault(pq[0], {})[pq[1]] = fv

    for cand_yr in sorted(parsed_qs.keys(), reverse=True):
        prev_yr = cand_yr - 1
        if prev_yr not in parsed_qs:
            continue
        common_qs = sorted(set(parsed_qs[cand_yr].keys()) & set(parsed_qs[prev_yr].keys()))
        if not common_qs:
            continue

        ll_curr = sum(parsed_qs[cand_yr][q] for q in common_qs)
        ll_ant = sum(parsed_qs[prev_yr][q] for q in common_qs)

        rec_ant_vals = [
            _safe_float(tri_rec.get("%dT%04d" % (q, prev_yr)))
            for q in common_qs
        ]
        rec_ant_clean = [v for v in rec_ant_vals if v is not None]
        rec_ant = sum(rec_ant_clean) if rec_ant_clean else None

        eb_c_vals = [_safe_float(tri_eb.get("%dT%04d" % (q, cand_yr))) for q in common_qs]
        eb_a_vals = [_safe_float(tri_eb.get("%dT%04d" % (q, prev_yr))) for q in common_qs]
        if all(v is not None for v in eb_c_vals) and all(v is not None for v in eb_a_vals):
            eb_curr = sum(eb_c_vals)
            eb_ant = sum(eb_a_vals)

        months_n = len(common_qs) * 3
        yr_short = str(cand_yr)[-2:]
        if len(common_qs) == 1:
            period_label = "%dT%s" % (common_qs[0], yr_short)
        else:
            period_label = "%dM%s" % (months_n, yr_short)

        max_q = max(common_qs)
        last_q_label = "%dT%s" % (max_q, yr_short)
        ll_last_q = parsed_qs[cand_yr][max_q]
        ll_prev_q = parsed_qs[prev_yr][max_q]
        q_floor = max(abs(ll_prev_q), (0.25 * (rec_ant or 0.0) * 0.01), 500_000.0)
        if ll_prev_q >= q_floor and ll_last_q >= 0:
            last_q_yoy_pct = round(((ll_last_q / ll_prev_q) - 1.0) * 100.0, 1)
        else:
            last_q_yoy_pct = round(((ll_last_q - ll_prev_q) / q_floor) * 100.0, 1)
        break

    # --- Caminho B: Fallback Zero-Rede imediato (`TTM` vs último ano fechado `y0`) ---
    if ll_curr is None or ll_ant is None:
        ll_map = dre.get("lucro_liquido") if isinstance(dre.get("lucro_liquido"), dict) else {}
        rec_map = dre.get("receita_liquida") if isinstance(dre.get("receita_liquida"), dict) else {}
        eb_map = (dre.get("ebitda_saneado") or dre.get("ebitda")) if isinstance(dre.get("ebitda_saneado") or dre.get("ebitda"), dict) else {}
        yr_keys = sorted([k for k in ll_map.keys() if str(k).isdigit()], reverse=True)
        v_ttm = _safe_float(ll_map.get("ttm"))
        if v_ttm is not None and yr_keys:
            y0 = yr_keys[0]
            v_y0 = _safe_float(ll_map.get(y0))
            r_ttm = _safe_float(rec_map.get("ttm"))
            r_y0 = _safe_float(rec_map.get(y0))
            distinct_ttm = (
                (v_y0 is not None and abs(v_ttm - v_y0) > 1.0)
                or (r_ttm is not None and r_y0 is not None and abs(r_ttm - r_y0) > 1.0)
            )
            if v_y0 is not None and distinct_ttm:
                ll_curr = v_ttm
                ll_ant = v_y0
                rec_ant = r_y0
                eb_curr = _safe_float(eb_map.get("ttm"))
                eb_ant = _safe_float(eb_map.get(y0))
                period_label = "TTM vs %s" % y0
            elif len(yr_keys) >= 2 and v_y0 is not None:
                y1 = yr_keys[1]
                v_y1 = _safe_float(ll_map.get(y1))
                if v_y1 is not None:
                    ll_curr = v_y0
                    ll_ant = v_y1
                    rec_ant = _safe_float(rec_map.get(y1))
                    eb_curr = _safe_float(eb_map.get(y0))
                    eb_ant = _safe_float(eb_map.get(y1))
                    period_label = "%s vs %s" % (y0, y1)

    if ll_curr is None or ll_ant is None:
        return empty

    # Piso de materialidade M_floor (protege contra ZeroDivisionError e base microscópica)
    m_floor = max(
        abs(ll_ant),
        0.01 * max(0.0, rec_ant or 0.0),
        0.005 * max(0.0, pl_atual or 0.0),
        1_000_000.0,
    )

    ebitda_yoy_pct = None
    if eb_curr is not None and eb_ant is not None:
        eb_floor = max(abs(eb_ant), 0.01 * max(0.0, rec_ant or 0.0), 1_000_000.0)
        if eb_ant >= eb_floor and eb_curr >= 0:
            ebitda_yoy_pct = round(((eb_curr / eb_ant) - 1.0) * 100.0, 1)
        else:
            ebitda_yoy_pct = round(((eb_curr - eb_ant) / eb_floor) * 100.0, 1)

    # Checagem auxiliar de salto de alavancagem DL/EBITDA
    dl_eb_map = dre.get("dl_ebitda") if isinstance(dre.get("dl_ebitda"), dict) else {}
    dl_eb_ttm = _safe_float(dl_eb_map.get("ttm"))
    yr_dleb = sorted([k for k in dl_eb_map.keys() if str(k).isdigit()], reverse=True)
    dl_eb_y0 = _safe_float(dl_eb_map.get(yr_dleb[0])) if yr_dleb else None
    lev_spike = bool(
        archetype not in ("FIN_BANCOS_SEG", "FIN_FEE_HOLDING")
        and dl_eb_ttm is not None and dl_eb_y0 is not None
        and dl_eb_ttm > 3.0 and (dl_eb_ttm - dl_eb_y0) > 1.0
    )

    # 1. Turnaround real (prejuízo/zero -> lucro relevante)
    if ll_ant <= 0 and ll_curr > (0.25 * m_floor):
        state = "TURNAROUND"
        status = "FORTE"
        yoy_pct = round(((ll_curr - ll_ant) / m_floor) * 100.0, 1)
    # 2. Virou de lucro relevante para prejuízo
    elif ll_ant > (0.25 * m_floor) and ll_curr < 0:
        state = "VIRA_PREJUIZO"
        status = "DETERIORANDO"
        yoy_pct = round(((ll_curr - ll_ant) / m_floor) * 100.0, 1)
    # 3. Ambos <= 0 (prejuízo -> prejuízo)
    elif ll_ant <= 0 and ll_curr <= 0:
        yoy_pct = round(((ll_curr - ll_ant) / m_floor) * 100.0, 1)
        if (ll_curr - ll_ant) >= (0.20 * m_floor):
            state = "REDUZ_PREJUIZO"
            status = "ATENCAO"
        else:
            state = "APROFUNDA_PREJUIZO"
            status = "DETERIORANDO"
    # 4. Ambos > 0 (ou ll_curr == 0 c/ ll_ant > 0), mas base anterior muito baixa (< M_floor)
    elif ll_ant < m_floor:
        scaled = (ll_curr - ll_ant) / m_floor
        yoy_pct = round(scaled * 100.0, 1)
        state = "BASE_BAIXA"
        if scaled < rules.PULSE_YOY_SEVERE_DROP or lev_spike:
            status = "DETERIORANDO"
        elif scaled < rules.PULSE_YOY_WARN_DROP:
            status = "ATENCAO"
        else:
            status = "FORTE"
    # 5. Ambos positivos sobre base material (ll_ant >= M_floor)
    else:
        delta = (ll_curr / ll_ant) - 1.0
        yoy_pct = round(delta * 100.0, 1)
        last_q_loss = (ll_last_q is not None and ll_last_q < (-0.10 * (m_floor / 3.0)))
        if delta < rules.PULSE_YOY_SEVERE_DROP or last_q_loss or lev_spike:
            state = "CONTRAINDO"
            status = "DETERIORANDO"
        elif delta < rules.PULSE_YOY_WARN_DROP or (last_q_yoy_pct is not None and last_q_yoy_pct < -20.0):
            state = "DESACELERANDO"
            status = "ATENCAO"
        else:
            state = "EXPANDINDO"
            status = "FORTE"

    return {
        "status":               status,
        "state":                state,
        "period_label":         period_label,
        "lucro_ytd_yoy_pct":    yoy_pct,
        "ebitda_ytd_yoy_pct":   ebitda_yoy_pct,
        "last_quarter_label":   last_q_label,
        "last_quarter_yoy_pct": last_q_yoy_pct,
    }


def _latest_dict_val(pmap: Optional[dict], prefer_ttm: bool = True) -> Optional[float]:
    if not isinstance(pmap, dict):
        return None
    if prefer_ttm and pmap.get("ttm") is not None:
        vt = _safe_float(pmap.get("ttm"))
        if vt is not None:
            return vt
    for yk in sorted([k for k in pmap.keys() if str(k).isdigit()], reverse=True):
        vy = _safe_float(pmap.get(yk))
        if vy is not None:
            return vy
    return None


def _compute_dl_ebitda_real(
    indicators: dict,
    financials_hist: Optional[dict],
) -> Tuple[Optional[float], str]:
    """Calcula DL/EBITDA econômico real sobre `ebitda_saneado` (Seção 3.3.1)."""
    dre = (financials_hist or {}).get("dre") or {}
    dl_ttm = _latest_dict_val(dre.get("divida_liquida"), prefer_ttm=True)
    eb_san = _latest_dict_val(dre.get("ebitda_saneado"), prefer_ttm=True)
    if eb_san is None:
        eb_san = _latest_dict_val(dre.get("ebitda"), prefer_ttm=True)

    if dl_ttm is not None and eb_san is not None:
        if eb_san > 0:
            return round(dl_ttm / eb_san, 2), "ebitda_saneado"
        if dl_ttm > 0:
            return 99.0, "ebitda_non_positive"
        return 0.0, "net_cash"

    dl_ebitda_si = _latest_dict_val(dre.get("dl_ebitda"), prefer_ttm=True)
    if dl_ebitda_si is not None and eb_san is not None and eb_san > 0:
        return round(dl_ebitda_si, 2), "si_dl_ebitda"

    dl_ebit_ind = _safe_float(indicators.get("dividaliquidaebit"))
    if dl_ebit_ind is not None:
        return round(dl_ebit_ind, 2), "dl_ebit_fallback"
    return None, "missing"


def _compute_effective_payout(history: dict, lpa_econ: Optional[float]) -> Optional[float]:
    """Substitui valores corrompidos de `/payoutresult` por cálculo auditável via LPA (Seção 3.4.1)."""
    payout_si = _safe_float((history or {}).get("payout"))
    div_12m = _safe_float((history or {}).get("dividends_sum_12m"), 0.0) or 0.0
    divs_py = (history or {}).get("dividends_per_year") or {}
    yr_keys = sorted([k for k in divs_py.keys() if str(k).isdigit()], reverse=True)
    latest_yr_div = _safe_float(divs_py.get(yr_keys[0]), 0.0) if yr_keys else 0.0
    div_ref = div_12m if div_12m > 0 else latest_yr_div

    payout_calc = None
    if lpa_econ is not None and lpa_econ > 0 and div_ref and div_ref > 0:
        payout_calc = round((div_ref / lpa_econ) * 100.0, 2)

    if payout_si is not None and rules.PAYOUT_SI_VALID_MIN <= payout_si <= rules.PAYOUT_SI_VALID_MAX:
        if payout_calc is None or abs(payout_si - payout_calc) <= rules.PAYOUT_SI_MAX_DIFF:
            return round(payout_si, 2)
    if payout_calc is not None:
        return payout_calc
    if payout_si is not None and 0.0 <= payout_si <= 200.0:
        return round(payout_si, 2)
    return payout_si


def _evaluate_criteria_flags(
    archetype: str,
    price_now: Optional[float],
    target_6: Optional[float],
    target_8: Optional[float],
    dy_real: Optional[float],
    lpa_econ: Optional[float],
    vpa_econ: Optional[float],
    p_l_fallback: Optional[float],
    p_vp_fallback: Optional[float],
    dl_pl: Optional[float],
    dl_ebitda_real: Optional[float],
    passivo_ativo: Optional[float],
    liq_corrente: Optional[float],
    pl_ativo: Optional[float],
    m_ebit: Optional[float],
    m_liq: Optional[float],
    roe: Optional[float],
    roic: Optional[float],
    roa: Optional[float],
    cagr_r: Optional[float],
    cagr_l: Optional[float],
    payout_eff: Optional[float],
    div_growing: bool,
    liq_diaria: Optional[float],
    accumulation_score: Optional[float],
) -> dict:
    """Avalia os 21 critérios binários com réguas justas por arquétipo e travas de sinal."""
    has_price = price_now is not None and price_now > 0

    if has_price and lpa_econ is not None and lpa_econ != 0:
        p_l_eff = price_now / lpa_econ
    else:
        p_l_eff = p_l_fallback

    if has_price and vpa_econ is not None and vpa_econ != 0:
        p_vp_eff = price_now / vpa_econ
    else:
        p_vp_eff = p_vp_fallback

    vpa_pos = vpa_econ is not None and vpa_econ > 0
    p_l_pos = p_l_eff is not None and p_l_eff > 0
    p_vp_pos = vpa_pos and p_vp_eff is not None and p_vp_eff > 0

    if archetype == "FIN_BANCOS_SEG":
        roe_ok = roe is not None and roe >= rules.ROE_MIN
        roic_ok = (roa is not None and roa >= rules.BANK_ROA_MIN) or (roe is not None and roe >= 15.0)
        m_ebit_ok = (m_liq is not None and m_liq >= 12.0) or (roe is not None and roe >= 15.0)
        m_liq_ok = (m_liq is not None and m_liq >= rules.MARGEM_LIQ_MIN) or (roa is not None and roa >= rules.BANK_ROA_MIN)
        dl_pl_ok = vpa_pos and pl_ativo is not None and (rules.BANK_PL_ATIVO_MIN <= pl_ativo <= 0.55)
        dl_ebitda_ok = vpa_pos and pl_ativo is not None and pl_ativo >= rules.BANK_PL_ATIVO_MIN and roe_ok
        passivo_ok = pl_ativo is not None and pl_ativo >= rules.BANK_PL_ATIVO_MIN
        liq_corr_ok = (roe is not None and roe > 0) and (lpa_econ is not None and lpa_econ > 0)
        cagr_r_ok = (cagr_r is not None and cagr_r >= rules.CAGR_RECEITA_MIN) or (cagr_l is not None and cagr_l >= rules.CAGR_LUCRO_MIN)
        cagr_l_ok = cagr_l is not None and cagr_l >= rules.CAGR_LUCRO_MIN
        payout_ok = payout_eff is not None and 25.0 <= payout_eff <= 85.0
    elif archetype == "FIN_FEE_HOLDING":
        roe_ok = roe is not None and roe >= rules.ROE_MIN
        roic_ok = (roic is not None and roic >= rules.ROIC_MIN) or (roe is not None and roe >= 15.0)
        m_ebit_ok = (
            (m_ebit >= rules.MARGEM_EBIT_MIN)
            if (m_ebit is not None and m_ebit != 0.0)
            else (roe is not None and roe >= 15.0)
        )
        m_liq_ok = (
            (m_liq >= rules.MARGEM_LIQ_MIN)
            if (m_liq is not None and m_liq != 0.0)
            else (roe is not None and roe >= 12.0)
        )
        dl_pl_ok = vpa_pos and (
            (dl_pl is not None and dl_pl <= rules.DL_PL_MAX)
            or (dl_pl is None and pl_ativo is not None and pl_ativo >= 0.40)
        )
        dl_ebitda_ok = (
            (dl_ebitda_real is not None and dl_ebitda_real <= rules.DL_EBITDA_MAX)
            or (dl_ebitda_real is None and vpa_pos and pl_ativo is not None and pl_ativo >= 0.40)
        )
        passivo_ok = (passivo_ativo is not None and passivo_ativo <= 0.70) or (pl_ativo is not None and pl_ativo >= 0.30)
        liq_corr_ok = (liq_corrente is not None and liq_corrente >= 1.2) or (pl_ativo is not None and pl_ativo >= 0.45)
        cagr_r_ok = (
            (cagr_r >= rules.CAGR_RECEITA_MIN)
            if (cagr_r is not None and cagr_r != 0.0)
            else ((cagr_l is not None and cagr_l >= rules.CAGR_LUCRO_MIN) or bool(div_growing))
        )
        cagr_l_ok = (cagr_l is not None and cagr_l >= rules.CAGR_LUCRO_MIN) or (
            cagr_l is None and bool(div_growing) and (roe or 0.0) >= 15.0
        )
        payout_ok = payout_eff is not None and rules.PAYOUT_MIN <= payout_eff <= rules.CASH_COW_PAYOUT_MAX
    elif archetype == "UTILITIES_CONCESSOES":
        roe_ok = roe is not None and roe >= rules.ROE_MIN
        roic_ok = (roic is not None and roic >= 8.0) or (roe is not None and roe >= 14.0)
        m_ebit_ok = m_ebit is not None and m_ebit >= rules.MARGEM_EBIT_MIN
        m_liq_ok = m_liq is not None and m_liq >= rules.MARGEM_LIQ_MIN
        dl_pl_ok = vpa_pos and dl_pl is not None and dl_pl <= rules.UTILITIES_DL_PL_MAX
        dl_ebitda_ok = dl_ebitda_real is not None and dl_ebitda_real <= rules.UTILITIES_DL_EBITDA_MAX
        passivo_ok = passivo_ativo is not None and passivo_ativo <= rules.UTILITIES_PASSIVO_MAX
        liq_corr_ok = liq_corrente is not None and liq_corrente >= rules.UTILITIES_LIQ_CORR_MIN
        cagr_r_ok = cagr_r is not None and cagr_r >= rules.CAGR_RECEITA_MIN
        cagr_l_ok = cagr_l is not None and cagr_l >= rules.CAGR_LUCRO_MIN
        payout_ok = payout_eff is not None and rules.PAYOUT_MIN <= payout_eff <= rules.CASH_COW_PAYOUT_MAX
    else:
        roe_ok = roe is not None and roe >= rules.ROE_MIN
        roic_ok = roic is not None and roic >= rules.ROIC_MIN
        m_ebit_ok = m_ebit is not None and m_ebit >= rules.MARGEM_EBIT_MIN
        m_liq_ok = m_liq is not None and m_liq >= rules.MARGEM_LIQ_MIN
        dl_pl_ok = vpa_pos and dl_pl is not None and dl_pl <= rules.DL_PL_MAX
        dl_ebitda_ok = dl_ebitda_real is not None and dl_ebitda_real <= rules.DL_EBITDA_MAX
        passivo_ok = passivo_ativo is not None and passivo_ativo <= rules.PASSIVO_ATIVO_MAX
        liq_corr_ok = liq_corrente is not None and liq_corrente >= rules.LIQUIDEZ_CORRENTE_MIN
        cagr_r_ok = cagr_r is not None and cagr_r >= rules.CAGR_RECEITA_MIN
        cagr_l_ok = cagr_l is not None and cagr_l >= rules.CAGR_LUCRO_MIN
        payout_ok = payout_eff is not None and rules.PAYOUT_MIN <= payout_eff <= rules.PAYOUT_MAX

    return {
        "dl_pl_ok":               bool(dl_pl_ok),
        "dl_ebitda_ok":           bool(dl_ebitda_ok),
        "passivo_ativo_ok":       bool(passivo_ok),
        "liquidez_corrente_ok":   bool(liq_corr_ok),
        "margem_ebit_ok":         bool(m_ebit_ok),
        "margem_liq_ok":          bool(m_liq_ok),
        "roe_ok":                 bool(roe_ok),
        "roic_ok":                bool(roic_ok),
        "cagr_receita_ok":        bool(cagr_r_ok),
        "cagr_lucro_ok":          bool(cagr_l_ok),
        "payout_ok":              bool(payout_ok),
        "dividendo_crescente_ok": bool(div_growing),
        "liquidez_diaria_ok":     bool(liq_diaria is not None and liq_diaria >= rules.LIQUIDEZ_DIARIA_MIN),
        "p_l_ok":                 bool(p_l_pos and p_l_eff <= rules.P_L_MAX),
        "p_vp_ok":                bool(p_vp_pos and p_vp_eff <= rules.P_VP_MAX),
        "graham_combo_ok":        bool(p_l_pos and p_vp_pos and (p_l_eff * p_vp_eff) <= rules.GRAHAM_COMBO),
        "dy_ok":                  bool(dy_real is not None and dy_real >= rules.DIVIDEND_YIELD_MIN),
        "abaixo_vpa":             bool(has_price and vpa_pos and price_now <= vpa_econ),
        "abaixo_target_6pct":     bool(has_price and target_6 is not None and price_now <= target_6),
        "abaixo_target_8pct":     bool(has_price and target_8 is not None and price_now <= target_8),
        "accumulation_ok":        bool(accumulation_score is not None and accumulation_score >= rules.ACCUMULATION_SCORE_MIN),
    }


def _calc_buffett_moat_score(
    indicators_raw: dict,
    history: dict,
    financials_hist: Optional[dict] = None,
    archetype: str = "COMPOUNDERS_GERAL",
) -> dict:
    """Buffett Moat Score (0-10) adaptado por arquétipo setorial (Seção 3.2)."""
    score = 0.0
    flags = {}

    mb = indicators_raw.get("margem_bruta")
    ml = indicators_raw.get("margem_liq")
    roe = indicators_raw.get("roe")
    roic = indicators_raw.get("roic")
    roa = indicators_raw.get("roa")
    dl_pl = indicators_raw.get("dl_pl")
    dl_ebitda_real = indicators_raw.get("dl_ebitda_real")
    pl_ativo = indicators_raw.get("pl_ativo")
    vpa_pos = (indicators_raw.get("vpa") or 0.0) > 0
    cagr_l = indicators_raw.get("cagr_lucro")
    cagr_r = indicators_raw.get("cagr_receita")
    div_grow = bool(history.get("dividend_growing", False))

    # Margem EBITDA saneada para concessões/transmissoras (ex.: TAEE11 / ISAE4)
    m_ebitda_san = None
    if financials_hist:
        dre_tmp = financials_hist.get("dre") or {}
        rec_t = _latest_dict_val(dre_tmp.get("receita_liquida"), prefer_ttm=True)
        eb_t = _latest_dict_val(dre_tmp.get("ebitda_saneado"), prefer_ttm=True)
        if eb_t is not None and rec_t is not None and rec_t > 0:
            m_ebitda_san = (eb_t / rec_t) * 100.0

    # 1. Pricing Power / Spread Setorial (peso 2)
    if archetype == "FIN_BANCOS_SEG":
        flags["moat_margem_bruta"] = bool(
            (roa is not None and roa >= rules.BANK_MOAT_ROA_MIN)
            or (roe is not None and roe >= 18.0 and (pl_ativo or 0.0) >= 0.07)
        )
    elif archetype == "FIN_FEE_HOLDING":
        flags["moat_margem_bruta"] = bool(
            (mb is not None and mb >= 40.0)
            or (roe is not None and roe >= 25.0 and (pl_ativo or 0.0) >= 0.45)
        )
    elif archetype == "UTILITIES_CONCESSOES":
        flags["moat_margem_bruta"] = bool(
            (mb is not None and mb >= 35.0)
            or (m_ebitda_san is not None and m_ebitda_san >= 45.0)
        )
    else:
        flags["moat_margem_bruta"] = bool(mb is not None and mb >= 40.0)
    if flags["moat_margem_bruta"]:
        score += 2.0

    # 2. Margem Líquida (peso 1)
    if archetype == "FIN_BANCOS_SEG":
        flags["moat_margem_liquida"] = bool(
            (ml is not None and ml >= 15.0) or (roa is not None and roa >= 1.4)
        )
    elif archetype == "FIN_FEE_HOLDING":
        flags["moat_margem_liquida"] = bool(
            (ml is not None and ml >= 20.0) or ((ml is None or ml == 0.0) and roe is not None and roe >= 20.0)
        )
    else:
        flags["moat_margem_liquida"] = bool(ml is not None and ml >= 20.0)
    if flags["moat_margem_liquida"]:
        score += 1.0

    # 3. ROE >= 20% (peso 2 — em bancos e concessões reguladas, ROE >= 18% já reflete retorno de monopólio/escala)
    if archetype in ("FIN_BANCOS_SEG", "UTILITIES_CONCESSOES"):
        flags["moat_roe"] = bool(roe is not None and roe >= 18.0)
    else:
        flags["moat_roe"] = bool(roe is not None and roe >= 20.0)
    if flags["moat_roe"]:
        score += 2.0

    # 4. ROIC / Eficiência de Ativos (peso 1)
    if archetype == "FIN_BANCOS_SEG":
        flags["moat_roic"] = bool((roa is not None and roa >= 1.5) or (roe is not None and roe >= 20.0))
    elif archetype == "FIN_FEE_HOLDING":
        flags["moat_roic"] = bool((roic is not None and roic >= 15.0) or (roe is not None and roe >= 22.0))
    elif archetype == "UTILITIES_CONCESSOES":
        flags["moat_roic"] = bool((roic is not None and roic >= 11.0) or (roe is not None and roe >= 18.0))
    else:
        flags["moat_roic"] = bool(roic is not None and roic >= 15.0)
    if flags["moat_roic"]:
        score += 1.0

    # 5. Baixa Dívida / Solvência Conservadora (peso 1)
    if archetype == "FIN_BANCOS_SEG":
        flags["moat_baixa_divida"] = bool(vpa_pos and pl_ativo is not None and pl_ativo >= 0.08)
    elif archetype == "FIN_FEE_HOLDING":
        flags["moat_baixa_divida"] = bool(
            vpa_pos and ((dl_pl is not None and dl_pl <= 0.5) or (dl_pl is None and (pl_ativo or 0.0) >= 0.50))
        )
    elif archetype == "UTILITIES_CONCESSOES":
        flags["moat_baixa_divida"] = bool(
            vpa_pos and (
                (dl_pl is not None and dl_pl <= 1.0)
                or (dl_ebitda_real is not None and dl_ebitda_real <= 3.0)
            )
        )
    else:
        flags["moat_baixa_divida"] = bool(vpa_pos and dl_pl is not None and dl_pl <= 0.5)
    if flags["moat_baixa_divida"]:
        score += 1.0

    # 6. CAGR Lucro 5a >= 10% (peso 1)
    flags["moat_lucro_crescendo"] = bool(cagr_l is not None and cagr_l >= 10.0)
    if flags["moat_lucro_crescendo"]:
        score += 1.0

    # 7. CAGR Receita 5a >= 5% (peso 1)
    if archetype in ("FIN_BANCOS_SEG", "FIN_FEE_HOLDING") and (cagr_r is None or cagr_r == 0.0):
        flags["moat_receita_crescendo"] = bool((cagr_l is not None and cagr_l >= 8.0) or div_grow)
    else:
        flags["moat_receita_crescendo"] = bool(cagr_r is not None and cagr_r >= 5.0)
    if flags["moat_receita_crescendo"]:
        score += 1.0

    # 8. Dividendo crescente (peso 1)
    flags["moat_div_crescente"] = div_grow
    if flags["moat_div_crescente"]:
        score += 1.0

    # --- Modificadores de tendência (Fase 3) ---
    _tr = history.get("buffett_trends") or {}
    _mb_trend = _tr.get("margem_bruta_trend")
    _roe_trend = _tr.get("roe_trend")

    _ext_anos: List[str] = []
    _ext_mb_hist: List[Optional[float]] = []
    _ext_ml_hist: List[Optional[float]] = []
    _ext_roe_hist: List[Optional[float]] = []
    _anos_disponiveis = 0
    _trend_source = "yfinance_4a"
    _resultado_nao_recorrente = False

    if financials_hist:
        _dre = financials_hist.get("dre", {})
        _ext_anos, _ext_mb_hist = _extract_dre_hist(_dre, "margem_bruta", include_ttm=True)
        if not _ext_anos:
            _ext_anos, _ = _extract_dre_hist(_dre, "roe", include_ttm=True)
            _ext_mb_hist = _align_hist_to_anos(_dre, "margem_bruta", _ext_anos)
        _ext_ml_hist = _align_hist_to_anos(_dre, "margem_liquida", _ext_anos)
        _ext_roe_hist = _align_hist_to_anos(_dre, "roe", _ext_anos)
        _anos_disponiveis = sum(1 for a in _ext_anos if str(a).isdigit())
        _mb_for_trend = _series_for_trend(_ext_anos, _ext_mb_hist)
        _ml_for_trend = _series_for_trend(_ext_anos, _ext_ml_hist)
        _roe_for_trend = _series_for_trend(_ext_anos, _ext_roe_hist)
        if len(_roe_for_trend) >= 2:
            _trend_source = "hist_%da%s" % (
                _anos_disponiveis,
                "+ttm" if (_ext_anos and _ext_anos[0] == "TTM") else "",
            )
            if any(v is not None for v in _mb_for_trend):
                _mb_trend = _calc_tendencia(_mb_for_trend)
            if any(v is not None for v in _roe_for_trend):
                _roe_trend = _calc_tendencia(_roe_for_trend)

        _resultado_nao_recorrente = _detect_resultado_nao_recorrente(_dre, archetype=archetype)

    if archetype not in ("FIN_BANCOS_SEG", "FIN_FEE_HOLDING"):
        if _mb_trend == "CAINDO":
            score += rules.MOAT_TREND_PENALTY
        elif _mb_trend == "CRESCENDO" and not flags["moat_margem_bruta"]:
            score += rules.MOAT_TREND_BONUS

    if _roe_trend == "CAINDO":
        score += rules.MOAT_TREND_PENALTY
    elif _roe_trend == "CRESCENDO" and not flags["moat_roe"]:
        score += rules.MOAT_TREND_BONUS

    _fcf_trend = _tr.get("fcf_trend")
    _fcf_cf = history.get("buffett_cashflow") or {}
    _fcf_pos = _fcf_cf.get("fcf_positivo")
    if archetype != "FIN_BANCOS_SEG":
        if _fcf_trend == "CAINDO":
            score += rules.MOAT_TREND_PENALTY
        elif _fcf_trend == "CRESCENDO" and _fcf_pos is False:
            score += rules.MOAT_TREND_BONUS

    score = round(max(0.0, min(10.0, score)), 1)

    cf = history.get("buffett_cashflow") or {}
    flags["cashflow_available"]     = cf.get("cashflow_available", False)
    flags["moat_fcf_positivo"]      = bool(cf.get("fcf_positivo")) if cf.get("fcf_positivo") is not None else False
    flags["moat_fcf_quality"]       = cf.get("fcf_quality_ok", False)
    flags["moat_capex_moat"]        = cf.get("capex_moat_ok", False)
    flags["moat_owner_earnings_ok"] = bool(cf.get("owner_earnings_positivo")) if cf.get("owner_earnings_positivo") is not None else False

    tr = history.get("buffett_trends") or {}
    flags["trends_available"]   = tr.get("trends_available", False) or (_anos_disponiveis >= 2)
    flags["moat_mb_trend"]      = _mb_trend
    flags["moat_ml_trend"]      = tr.get("margem_liquida_trend")
    flags["moat_roe_trend"]     = _roe_trend
    flags["moat_fcf_trend"]     = tr.get("fcf_trend")
    flags["moat_divida_trend"]  = tr.get("divida_trend")
    flags["moat_capex_rec_trend"] = tr.get("capex_receita_trend")
    flags["moat_sga_trend"]     = tr.get("sga_receita_trend")

    if score >= 7:
        label = "FORTE"
    elif score >= 4:
        label = "MODERADO"
    else:
        label = "FRACO"

    _data_confidence_low = (label == "FORTE" and 0 < _anos_disponiveis < 6)

    moat_indicators = {
        "margem_bruta": indicators_raw.get("margem_bruta"),
        "margem_liq":   indicators_raw.get("margem_liq"),
        "roe":          indicators_raw.get("roe"),
        "roic":         indicators_raw.get("roic"),
        "roa":          indicators_raw.get("roa"),
        "dl_pl":        indicators_raw.get("dl_pl"),
        "cagr_lucro":   indicators_raw.get("cagr_lucro"),
        "cagr_receita": indicators_raw.get("cagr_receita"),
    }

    cashflow_values = {
        "fcf":               cf.get("fcf"),
        "owner_earnings":    cf.get("owner_earnings"),
        "net_income_cf":     cf.get("net_income_cf"),
        "fcf_lucro_ratio":   cf.get("fcf_lucro_ratio"),
        "capex_lucro_ratio": cf.get("capex_lucro_ratio"),
        "capex":             cf.get("capex"),
        "da":                cf.get("da"),
    }

    trends_values = {
        "trends_available":        bool(flags["trends_available"]),
        "anos":                    tr.get("anos"),
        "margem_bruta_hist":       tr.get("margem_bruta_hist"),
        "margem_bruta_trend":      tr.get("margem_bruta_trend"),
        "margem_liquida_hist":     tr.get("margem_liquida_hist"),
        "margem_liquida_trend":    tr.get("margem_liquida_trend"),
        "roe_hist":                tr.get("roe_hist"),
        "roe_trend":               tr.get("roe_trend"),
        "fcf_hist":                tr.get("fcf_hist"),
        "fcf_trend":               tr.get("fcf_trend"),
        "divida_liq_hist":         tr.get("divida_liq_hist"),
        "divida_trend":            tr.get("divida_trend"),
        "capex_receita_hist":      tr.get("capex_receita_hist"),
        "capex_receita_trend":     tr.get("capex_receita_trend"),
        "sga_receita_hist":        tr.get("sga_receita_hist"),
        "sga_receita_trend":       tr.get("sga_receita_trend"),
        "ext_anos":                _ext_anos,
        "ext_margem_bruta_hist":   _ext_mb_hist,
        "ext_margem_bruta_trend":  _calc_tendencia(_series_for_trend(_ext_anos, _ext_mb_hist)) if len(_series_for_trend(_ext_anos, _ext_mb_hist)) >= 2 else None,
        "ext_margem_liquida_hist": _ext_ml_hist,
        "ext_margem_liquida_trend": _calc_tendencia(_series_for_trend(_ext_anos, _ext_ml_hist)) if len(_series_for_trend(_ext_anos, _ext_ml_hist)) >= 2 else None,
        "ext_roe_hist":            _ext_roe_hist,
        "ext_roe_trend":           _calc_tendencia(_series_for_trend(_ext_anos, _ext_roe_hist)) if len(_series_for_trend(_ext_anos, _ext_roe_hist)) >= 2 else None,
        "resultado_nao_recorrente": _resultado_nao_recorrente,
    }

    return {
        "score":                 score,
        "score_max":             10,
        "label":                 label,
        "anos_hist_disponiveis": _anos_disponiveis,
        "data_confidence_low":   _data_confidence_low,
        "trend_source":          _trend_source,
        "flags":                 flags,
        "cashflow_values":       cashflow_values,
        "trends_values":         trends_values,
        "moat_indicators":       moat_indicators,
    }


def _calc_piotroski(
    indicators: dict,
    history: dict,
    archetype: str = "COMPOUNDERS_GERAL",
    financials_hist: Optional[dict] = None,
    current_year: Optional[dict] = None,
) -> dict:
    """Piotroski F-Score adaptado (9 pontos) por arquétipo setorial e sensível a TTM/YTD."""
    net_income_per_year = history.get("net_income_per_year", {})
    years_sorted = sorted(net_income_per_year.keys())

    latest_income = net_income_per_year.get(years_sorted[-1]) if len(years_sorted) >= 1 else None
    prior_income = net_income_per_year.get(years_sorted[-2]) if len(years_sorted) >= 2 else None

    dl_pl = indicators.get("dl_pl")
    dl_ebitda_real = indicators.get("dl_ebitda_real")
    passivo_ativo = indicators.get("passivo_ativo")
    liq_corrente = indicators.get("liquidez_corrente")
    pl_ativo = indicators.get("pl_ativo")
    vpa_pos = (indicators.get("vpa") or 0.0) > 0
    m_ebit = indicators.get("margem_ebit")
    roe = indicators.get("roe")
    roa = indicators.get("roa")
    cagr_r = indicators.get("cagr_receita")
    cagr_l = indicators.get("cagr_lucro")

    dre = (financials_hist or {}).get("dre") or {}
    ll_ttm = _safe_float((dre.get("lucro_liquido") or {}).get("ttm")) if isinstance(dre.get("lucro_liquido"), dict) else None
    cy_status = (current_year or {}).get("status")
    cy_yoy = _safe_float((current_year or {}).get("lucro_ytd_yoy_pct"))

    # --- Profitabilidade (P1, P2, P3) usando TTM/YTD quando disponível ---
    if ll_ttm is not None:
        p1 = bool(ll_ttm > 0)
    else:
        p1 = bool(latest_income is not None and latest_income > 0)

    if archetype in ("FIN_BANCOS_SEG", "FIN_FEE_HOLDING"):
        p2 = bool(roe is not None and roe > 0)
    else:
        p2 = bool(m_ebit is not None and m_ebit > 0)

    if cy_status in ("FORTE", "DETERIORANDO", "ATENCAO") and cy_yoy is not None:
        p3 = bool(cy_yoy > 0.0 and cy_status != "DETERIORANDO")
    else:
        p3 = bool(latest_income is not None and prior_income is not None and latest_income > prior_income)

    # --- Alavancagem / Liquidez (P4, P5, P6) ---
    if archetype == "FIN_BANCOS_SEG":
        p4 = bool(vpa_pos and pl_ativo is not None and pl_ativo >= 0.07)
        p5 = bool((roa is not None and roa >= rules.BANK_ROA_MIN) or (roe is not None and roe >= 15.0))
        p6 = bool(vpa_pos and roe is not None and roe >= 12.0)
    elif archetype == "FIN_FEE_HOLDING":
        p4 = bool(vpa_pos and ((dl_pl is not None and dl_pl <= 0.5) or (dl_pl is None and (pl_ativo or 0.0) >= 0.45)))
        p5 = bool((liq_corrente is not None and liq_corrente >= 1.2) or ((pl_ativo or 0.0) >= 0.45))
        p6 = bool((passivo_ativo is not None and passivo_ativo <= 0.60) or ((pl_ativo or 0.0) >= 0.40))
    elif archetype == "UTILITIES_CONCESSOES":
        p4 = bool(
            vpa_pos and (
                (dl_ebitda_real is not None and dl_ebitda_real <= 3.5)
                or (dl_pl is not None and dl_pl <= 1.5)
            )
        )
        p5 = bool(liq_corrente is not None and liq_corrente >= 1.0)
        p6 = bool(passivo_ativo is not None and passivo_ativo <= 0.75)
    else:
        p4 = bool(vpa_pos and dl_pl is not None and dl_pl <= rules.PIOTROSKI_DL_PL_CONSERVADOR)
        p5 = bool(liq_corrente is not None and liq_corrente >= rules.PIOTROSKI_LIQ_CORRENTE_MIN)
        p6 = bool(passivo_ativo is not None and passivo_ativo <= rules.PIOTROSKI_PASSIVO_ATIVO_MAX)

    # --- Eficiência / Qualidade (P7, P8, P9) ---
    if archetype in ("FIN_BANCOS_SEG", "FIN_FEE_HOLDING"):
        roe_map = dre.get("roe") or {}
        yr_roe = sorted([k for k in roe_map.keys() if str(k).isdigit()], reverse=True)
        roe_curr = _safe_float(roe_map.get("ttm")) or roe
        prior_roes = [_safe_float(roe_map.get(y)) for y in yr_roe[1:5]]
        clean_roes = [r for r in prior_roes if r is not None and r > 0]
        roe_med = float(statistics.median(clean_roes)) if clean_roes else None
        p7 = bool(
            (roe_curr is not None and roe_med is not None and roe_curr >= 0.90 * roe_med)
            or (cagr_l is not None and cagr_r is not None and cagr_l > cagr_r)
            or (cagr_l is not None and cagr_l >= 10.0)
        )
        p8 = bool((cagr_r is not None and cagr_r > 0) or (cagr_l is not None and cagr_l > 0))
    else:
        p7 = bool(cagr_l is not None and cagr_r is not None and cagr_l > cagr_r)
        p8 = bool(cagr_r is not None and cagr_r > 0)

    p9 = bool(roe is not None and roe >= rules.PIOTROSKI_ROE_FORTE)

    score = sum([p1, p2, p3, p4, p5, p6, p7, p8, p9])
    if score >= rules.PIOTROSKI_STRONG_MIN:
        label = "FORTE"
    elif score >= rules.PIOTROSKI_MODERATE_MIN:
        label = "MODERADO"
    else:
        label = "FRACO"

    return {
        "score":     score,
        "score_max": 9,
        "label":     label,
        "flags": {
            "p1_lucro_positivo":     p1,
            "p2_ebit_positivo":      p2,
            "p3_lucro_crescendo":    p3,
            "p4_baixa_alavancagem":  p4,
            "p5_liq_corrente":       p5,
            "p6_passivo_ativo":      p6,
            "p7_margens_expandindo": p7,
            "p8_receita_crescendo":  p8,
            "p9_roe_forte":          p9,
        },
    }


def _calc_dcf(price_now, p_l, cagr_lucro, fcf_lucro_ratio, moat_label):
    """Compatibilidade legada p/ registros sem fair_value_band."""
    if not price_now or not p_l or p_l <= 0:
        return None
    lpa = price_now / p_l
    if lpa <= 0:
        return None
    if fcf_lucro_ratio is None:
        fcf_penalty = 0.75
    elif fcf_lucro_ratio < 0:
        fcf_penalty = 0.50
    elif fcf_lucro_ratio >= 0.8:
        fcf_penalty = 1.00
    else:
        fcf_penalty = 0.50 + 0.50 * (fcf_lucro_ratio / 0.8)

    moat_cap = {
        "FORTE":    rules.DCF_MOAT_CAP_FORTE,
        "MODERADO": rules.DCF_MOAT_CAP_MODERADO,
        "FRACO":    rules.DCF_MOAT_CAP_FRACO,
    }
    cagr_raw = (cagr_lucro / 100.0) if cagr_lucro is not None else 0.03
    g1_base = min(max(cagr_raw, 0.0), moat_cap.get(moat_label, rules.DCF_MOAT_CAP_FRACO))
    g1 = g1_base * fcf_penalty
    g2 = g1 * 0.5
    r = rules.DCF_DISCOUNT_RATE
    gT = rules.DCF_TERMINAL_GROWTH
    n = rules.DCF_PROJECTION_YEARS

    iv = 0.0
    cf = lpa
    for t in range(1, n + 1):
        g = g1 if t <= n // 2 else g2
        cf = cf * (1.0 + g)
        iv += cf / (1.0 + r) ** t
    tv = cf * (1.0 + gT) / (r - gT)
    iv += tv / (1.0 + r) ** n
    mos = (iv - price_now) / iv * 100.0 if iv > 0 else None
    return {
        "intrinsic_value":  round(iv, 2),
        "margin_of_safety": round(mos, 1) if mos is not None else None,
        "lpa":              round(lpa, 4),
        "g1_pct":           round(g1 * 100, 2),
        "g2_pct":           round(g2 * 100, 2),
        "fcf_penalty":      round(fcf_penalty, 2),
    }


def _get_financials_with_sibling(ticker: str, all_fin_cache: Optional[dict] = None) -> Optional[dict]:
    """Busca demonstrativos consolidados do ticker ou da classe irmã do mesmo emissor (`ticker[:4]`)."""
    direct = all_fin_cache.get(ticker.upper()) if all_fin_cache is not None else repo.get_financials(ticker)
    if direct is not None:
        return direct
    prefix = ticker.upper()[:4]
    fin_map = all_fin_cache if all_fin_cache is not None else repo.get_all_financials()
    for k, v in fin_map.items():
        if k[:4] == prefix and v is not None:
            return v
    return None


def _get_macro_context() -> dict:
    mkt = repo.get_market_data() or {}
    macro = mkt.get("macro")
    if isinstance(macro, dict) and macro.get("rf_ntnb_real"):
        return macro
    saved = repo.get_macro_context()
    if isinstance(saved, dict) and saved.get("rf_ntnb_real"):
        return saved
    return valuation_engines.default_macro_context()


def refresh_live_valuation_metrics(
    val: dict,
    price_now: Optional[float],
    archetype_medians: Optional[Dict[str, float]] = None,
) -> dict:
    """Recalcula em memória (< 0,2 ms, sem I/O e sem mutar `val`) todas as métricas
    derivadas de preço: `dy_real`, `dy_12m`, `zone`, `p_now_p_min`, `gain_pct_to_target`,
    os 7 flags de preço/valuation do `weighted_score`, `dcf.margin_of_safety`,
    `reverse_dcf` e `convergence`.
    """
    out = copy.deepcopy(val)
    if not price_now or price_now <= 0:
        return out

    p_live = round(float(price_now), 2)
    out["price_now"] = p_live

    target_6 = _safe_float(out.get("price_target_6pct"))
    target_8 = _safe_float(out.get("price_target_8pct"))
    target_5 = _safe_float(out.get("price_target_5pct"))
    price_min = _safe_float(out.get("price_min_6m"))

    div_sust = _safe_float(out.get("dividend_sustainable"))
    avg_div = _safe_float(out.get("avg_dividends_5y"), 0.0) or 0.0
    div_ref = div_sust if div_sust is not None else avg_div
    div_12m = _safe_float(out.get("dividends_sum_12m"))

    dy_real = round((div_ref / p_live) * 100.0, 2) if (div_ref and div_ref > 0) else None
    dy_12m = round((div_12m / p_live) * 100.0, 2) if (div_12m and div_12m > 0) else out.get("dy_12m")
    p_now_p_min = round(p_live / price_min, 4) if (price_min and price_min > 0) else None
    gain_pct = round(((target_6 - p_live) / p_live) * 100.0, 2) if target_6 else None
    zone = _calc_zone(p_live, target_6 or 0.0, target_8 or 0.0, target_5 or 0.0)
    cy_status = ((out.get("current_year") or {}).get("status"))
    veto_ano = False
    if cy_status == "DETERIORANDO" and zone == "COMPRA_FORTE":
        zone = "MONITORAR"
        veto_ano = True

    out["dy_real"] = dy_real
    if dy_12m is not None:
        out["dy_12m"] = dy_12m
    out["p_now_p_min"] = p_now_p_min
    out["gain_pct_to_target"] = gain_pct
    out["zone"] = zone
    out["veto_ano_corrente"] = veto_ano

    archetype = out.get("archetype") or "COMPOUNDERS_GERAL"
    inds = out.get("indicators") or {}
    fvb = out.get("fair_value_band") or {}
    dcf = out.get("dcf")

    lpa_econ = _safe_float(inds.get("lpa_econ"))
    if lpa_econ is None and dcf:
        lpa_econ = _safe_float(dcf.get("lpa"))
    vpa_econ = _safe_float(inds.get("vpa_econ"))
    if vpa_econ is None:
        vpa_econ = _safe_float(inds.get("vpa"))
    lpa_rec = _safe_float((dcf or {}).get("lpa_recorrente"), lpa_econ)

    # Atualiza flags e weighted_score se a estrutura de 21 flags estiver presente
    if isinstance(out.get("flags"), dict) and out.get("flags"):
        old_flags = out["flags"]
        new_flags = _evaluate_criteria_flags(
            archetype=archetype,
            price_now=p_live,
            target_6=target_6,
            target_8=target_8,
            dy_real=dy_real,
            lpa_econ=lpa_econ,
            vpa_econ=vpa_econ,
            p_l_fallback=_safe_float(inds.get("p_l")),
            p_vp_fallback=_safe_float(inds.get("p_vp")),
            dl_pl=_safe_float(inds.get("dl_pl")),
            dl_ebitda_real=_safe_float(inds.get("dl_ebitda_real"), _safe_float(inds.get("dl_ebitda"))),
            passivo_ativo=_safe_float(inds.get("passivo_ativo")),
            liq_corrente=_safe_float(inds.get("liquidez_corrente")),
            pl_ativo=_safe_float(inds.get("pl_ativo")),
            m_ebit=_safe_float(inds.get("margem_ebit")),
            m_liq=_safe_float(inds.get("margem_liq")),
            roe=_safe_float(inds.get("roe")),
            roic=_safe_float(inds.get("roic")),
            roa=_safe_float(inds.get("roa")),
            cagr_r=_safe_float(inds.get("cagr_receita")),
            cagr_l=_safe_float(inds.get("cagr_lucro")),
            payout_eff=_safe_float(out.get("payout_efetivo"), _safe_float(out.get("payout"))),
            div_growing=bool(old_flags.get("dividendo_crescente_ok")),
            liq_diaria=(_safe_float(inds.get("liquidez_diaria_milhoes")) or 0.0) * 1_000_000.0
            if inds.get("liquidez_diaria_milhoes") is not None
            else (rules.LIQUIDEZ_DIARIA_MIN if old_flags.get("liquidez_diaria_ok") else 0.0),
            accumulation_score=_safe_float(out.get("accumulation_score")),
        )
        out["flags"] = new_flags
        out["rank"] = sum(1 for v in new_flags.values() if v)
        out["rank_max"] = len(new_flags)
        out["weighted_score"] = _calc_weighted_score(new_flags)

        if lpa_econ and lpa_econ != 0:
            inds["p_l_live"] = round(p_live / lpa_econ, 2)
        if vpa_econ and vpa_econ != 0:
            inds["p_vp_live"] = round(p_live / vpa_econ, 2)

    # Atualiza Margin of Safety ao vivo sobre `intrinsic_value` (invariante a preço!)
    iv_base = _safe_float(fvb.get("base"))
    if iv_base is None and isinstance(dcf, dict):
        iv_base = _safe_float(dcf.get("intrinsic_value"))

    mos = round(((iv_base - p_live) / iv_base) * 100.0, 1) if (iv_base and iv_base > 0) else None
    if isinstance(dcf, dict):
        dcf["margin_of_safety"] = mos

    # Atualiza Reverse DCF e Índice de Convergência ao vivo se houver metadados da ponte
    bridge_meta = fvb.get("bridge")
    if isinstance(bridge_meta, dict):
        ke_real = (_safe_float(fvb.get("ke_real_pct"), 10.5) or 10.5) / 100.0
        wacc_real = (_safe_float(fvb.get("wacc_real_pct")) or (ke_real * 100.0)) / 100.0
        ipca_12m = _safe_float(fvb.get("ipca_12m"), rules.MACRO_IPCA_EXP_DEFAULT) or 0.0425
        roe_nom = _safe_float(inds.get("roe"))
        roic_nom = _safe_float(inds.get("roic"))
        roe_real = valuation_engines.fisher_real(roe_nom / 100.0, ipca_12m) if roe_nom is not None else None
        roic_real = valuation_engines.fisher_real(roic_nom / 100.0, ipca_12m) if roic_nom is not None else None
        r_reinv = roic_real if (roic_real is not None and roic_real > 0) else (roe_real if roe_real is not None else 0.10)

        moat_lbl = ((out.get("buffett_moat") or {}).get("label")) or "FRACO"
        moat_cap = rules.DCF_REAL_MOAT_CAP.get(moat_lbl, 0.030)
        cagr_bench_real = _safe_float(fvb.get("cagr_bench_real"))
        e_cycle_real = _safe_float(fvb.get("e_cycle_real"))

        rdcf = valuation_engines.calc_reverse_dcf(
            price_now=p_live,
            lpa_rec=lpa_rec,
            ke_real=ke_real,
            wacc_real=wacc_real,
            r_reinv_real=r_reinv,
            bridge=bridge_meta,
            cagr_bench_real=cagr_bench_real,
            moat_cap_real=moat_cap,
            archetype=archetype,
            e_cycle_real=e_cycle_real,
        )
        out["reverse_dcf"] = rdcf

        med_mult = (archetype_medians or {}).get(archetype)
        out["convergence"] = valuation_engines.calc_convergence_index(
            archetype=archetype,
            price_now=p_live,
            price_target_6pct=target_6,
            margin_of_safety=mos,
            reverse_dcf=rdcf,
            ke_real=ke_real,
            wacc_real=wacc_real,
            roic_real=roic_real,
            roe_real=roe_real,
            lpa_rec=lpa_rec,
            vpa_econ=vpa_econ,
            bridge=bridge_meta,
            archetype_median_mult=med_mult,
        )

    return out


def calculate(
    ticker: str,
    force: bool = False,
    sectors_cache: Optional[dict] = None,
    all_inds_cache: Optional[List[dict]] = None,
    all_fin_cache: Optional[dict] = None,
    macro_ctx: Optional[dict] = None,
) -> Optional[dict]:
    """
    Calcula o valuation completo de um ticker em moeda real constante.
    Retorna o dict de valuation ou None se dados insuficientes.
    """
    ticker = ticker.upper()

    indicators = repo.get_indicators_by_ticker(ticker) if all_inds_cache is None else next(
        (i for i in all_inds_cache if (i.get("ticker") or "").upper() == ticker), None
    )
    history = repo.get_history(ticker)
    price_now = repo.get_price(ticker)
    financials_hist = _get_financials_with_sibling(ticker, all_fin_cache=all_fin_cache)

    if indicators is None or history is None:
        return None

    # --- Pré-qualificação ---
    pre_qual_failed = []
    if not history.get("paid_dividends_5_years", False):
        pre_qual_failed.append("dividendos_5_anos")
        if not force:
            return None
    if not history.get("positive_income_5_years", False):
        pre_qual_failed.append("lucro_5_anos")
        if not force:
            return None
    liq_diaria_raw = _safe_float(indicators.get("liquidezmediadiaria"), 0.0) or 0.0
    if liq_diaria_raw < rules.LIQUIDEZ_DIARIA_MIN:
        pre_qual_failed.append("liquidez_diaria")
        if not force:
            return None
    p_l_raw = _safe_float(indicators.get("p_l"))
    lpa_ind_raw = _safe_float(indicators.get("lpa"))
    if (p_l_raw is None or p_l_raw <= 0) and (lpa_ind_raw is None or lpa_ind_raw <= 0):
        pre_qual_failed.append("p_l_positivo")
        if not force:
            return None

    sectors_map = sectors_cache if sectors_cache is not None else repo.get_all_sectors()
    sec_info = _lookup_sector(ticker, sectors_map)
    sector = sec_info.get("setor", "-")
    segment = sec_info.get("segmento", "-")
    is_best = _is_best_barsi(sec_info)

    archetype = classify_sector_archetype(sec_info, indicators, financials_hist)
    macro = macro_ctx if macro_ctx is not None else _get_macro_context()

    # Quantidade de classes listadas do mesmo emissor (`ticker[:4]`) para k_charter
    inds_list = all_inds_cache if all_inds_cache is not None else repo.get_all_indicators()
    prefix = ticker[:4]
    issuer_class_count = sum(1 for item in inds_list if (item.get("ticker") or "").upper()[:4] == prefix)
    issuer_class_count = max(1, issuer_class_count)

    # --- Ponte EV -> Equity Controlador -> Ação/Unit ---
    bridge = valuation_engines.compute_equity_bridge(
        ticker=ticker,
        indicators=indicators,
        financials_hist=financials_hist,
        issuer_class_count=issuer_class_count,
    )
    lpa_econ = bridge["lpa_econ"]
    vpa_econ = bridge["vpa_econ"]

    # --- Indicadores fundamentalistas ---
    dy = _safe_float(indicators.get("dy"))
    p_l = _safe_float(indicators.get("p_l"))
    p_vp = _safe_float(indicators.get("p_vp"))
    vpa = _safe_float(indicators.get("vpa"))
    dl_pl = _safe_float(indicators.get("dividaliquidapatrimonioliquido"))
    dl_ebitda_ind = _safe_float(indicators.get("dividaliquidaebit"))
    dl_ebitda_real, dl_metric_source = _compute_dl_ebitda_real(indicators, financials_hist)
    passivo_ativo = _safe_float(indicators.get("passivo_ativo"))
    liq_corrente = _safe_float(indicators.get("liquidezcorrente"))
    pl_ativo = _safe_float(indicators.get("pl_ativo"))
    m_bruta = _safe_float(indicators.get("margembruta"))
    m_ebit = _safe_float(indicators.get("margemebit"))
    m_liq = _safe_float(indicators.get("margemliquida"))
    roe = _safe_float(indicators.get("roe"))
    roic = _safe_float(indicators.get("roic"))
    roa = _safe_float(indicators.get("roa"))
    cagr_r = _safe_float(indicators.get("receitas_cagr5"))
    cagr_l = _safe_float(indicators.get("lucros_cagr5"))
    liq_diaria = _safe_float(indicators.get("liquidezmediadiaria"), 0.0) or 0.0
    liq_diaria_m = round(liq_diaria / 1_000_000.0, 2) if liq_diaria else None

    price_min_6m = _safe_float(history.get("price_min_6m"))
    price_max_6m = _safe_float(history.get("price_max_6m"))
    avg_div_4y = _safe_float(history.get("avg_dividends_5y"), 0.0) or 0.0
    div_sum_12m = _safe_float(history.get("dividends_sum_12m"), 0.0) or 0.0
    div_growing = bool(history.get("dividend_growing", False))
    accumulation_score = _safe_float(history.get("accumulation_score"))

    # --- Pulso do Ano Corrente (TTM / Trimestral Sign-Safe) ---
    current_year = calc_current_year_pulse(financials_hist, history=history, archetype=archetype)
    cy_status = current_year.get("status")

    # --- Piotroski & Buffett Moat adaptados por arquétipo ---
    _indicators_raw = {
        "dl_pl":             dl_pl,
        "dl_ebitda_real":    dl_ebitda_real,
        "passivo_ativo":     passivo_ativo,
        "liquidez_corrente": liq_corrente,
        "pl_ativo":          pl_ativo,
        "vpa":               vpa_econ if vpa_econ is not None else vpa,
        "margem_bruta":      m_bruta,
        "margem_ebit":       m_ebit,
        "margem_liq":        m_liq,
        "roe":               roe,
        "roic":              roic,
        "roa":               roa,
        "cagr_receita":      cagr_r,
        "cagr_lucro":        cagr_l,
    }
    piotroski = _calc_piotroski(
        _indicators_raw,
        history,
        archetype=archetype,
        financials_hist=financials_hist,
        current_year=current_year,
    )
    buffett_moat = _calc_buffett_moat_score(_indicators_raw, history, financials_hist=financials_hist, archetype=archetype)

    rnr_flag = bool(((buffett_moat.get("trends_values") or {}).get("resultado_nao_recorrente")))
    dre = (financials_hist or {}).get("dre") or {}
    lpa_rec = valuation_engines.compute_recurring_lpa(lpa_econ, rnr_flag, dre)

    # --- Payout efetivo e Payout sobre FCF ---
    payout_eff = _compute_effective_payout(history, lpa_econ)
    _buffett_cf = history.get("buffett_cashflow") or {}
    _fcf_lucro = _safe_float(_buffett_cf.get("fcf_lucro_ratio"))
    payout_fcf = None
    payout_divergencia = None
    if payout_eff is not None and _fcf_lucro is not None and _fcf_lucro > 0:
        payout_fcf = round(payout_eff / _fcf_lucro, 1)
        payout_divergencia = round(abs(payout_eff - payout_fcf), 1)

    # --- Bazin Sustentável em moeda real ---
    bazin = valuation_engines.calc_bazin_sustainable(
        archetype=archetype,
        history=history,
        financials_hist=financials_hist,
        lpa_rec=lpa_rec,
        vpa_econ=vpa_econ,
        roe_pct=roe,
        fcf_lucro_ratio=_fcf_lucro,
        dl_ebitda_real=dl_ebitda_real,
        resultado_nao_recorrente=rnr_flag,
        current_year_status=cy_status,
        n_eq=bridge["n_eq"],
        phi_ctrl=bridge["phi_ctrl"],
        macro_ctx=macro,
    )
    dividend_sustainable = bazin["dividend_sustainable"]
    if dividend_sustainable is not None:
        price_target_6 = bazin["price_target_6pct"]
        price_target_8 = bazin["price_target_8pct"]
        price_target_5 = bazin["price_target_5pct"]
    else:
        price_target_6 = round(avg_div_4y / rules.BASIN_BASE, 2) if avg_div_4y > 0 else None
        price_target_8 = round(avg_div_4y / rules.BASIN_MAX, 2) if avg_div_4y > 0 else None
        price_target_5 = round(avg_div_4y / rules.BASIN_MIN, 2) if avg_div_4y > 0 else None

    # --- Banda de Preço Justo (5 Motores Reais — 100% invariantes a price_now!) ---
    moat_label = buffett_moat.get("label") or "FRACO"
    fair_band = valuation_engines.calc_fair_value_band(
        archetype=archetype,
        indicators=indicators,
        history=history,
        financials_hist=financials_hist,
        macro_ctx=macro,
        bridge=bridge,
        lpa_rec=lpa_rec,
        dividend_sustainable=dividend_sustainable,
        moat_label=moat_label,
        dl_ebitda_real=dl_ebitda_real,
    )

    ipca_12m = _safe_float(macro.get("ipca_12m"), rules.MACRO_IPCA_EXP_DEFAULT) or 0.0425
    ipca_5y = _safe_float(macro.get("ipca_5y_cagr"), rules.MACRO_IPCA_EXP_DEFAULT) or 0.0425
    cagr_l_real = valuation_engines.fisher_real(cagr_l / 100.0, ipca_5y) if cagr_l is not None else None
    cagr_r_real = valuation_engines.fisher_real(cagr_r / 100.0, ipca_5y) if cagr_r is not None else None
    cagr_bench_real = cagr_l_real if cagr_l_real is not None else cagr_r_real
    e_cycle_real = valuation_engines.estimate_cycle_lpa_real(lpa_rec, dre, bridge["n_eq"], bridge["phi_ctrl"], macro)

    fair_band["ipca_12m"] = round(ipca_12m, 4)
    fair_band["cagr_bench_real"] = round(cagr_bench_real, 4) if cagr_bench_real is not None else None
    fair_band["e_cycle_real"] = e_cycle_real
    fair_band["bridge"] = {
        "n_eq":     bridge["n_eq"],
        "phi_ctrl": bridge["phi_ctrl"],
        "dl_ttm":   bridge["dl_ttm"],
        "ebit_ttm": bridge["ebit_ttm"],
    }

    has_price = price_now is not None and price_now > 0
    div_ref_dy = dividend_sustainable if dividend_sustainable is not None else avg_div_4y
    dy_real = round((div_ref_dy / price_now) * 100.0, 2) if (has_price and div_ref_dy and div_ref_dy > 0) else None
    dy_12m = round((div_sum_12m / price_now) * 100.0, 2) if (has_price and div_sum_12m > 0) else None
    p_now_p_min = round(price_now / price_min_6m, 4) if (has_price and price_min_6m and price_min_6m > 0) else None
    gain_pct = round(((price_target_6 - price_now) / price_now) * 100.0, 2) if (has_price and price_target_6) else None
    p_l_x_p_vp = round(p_l * p_vp, 2) if (p_l and p_l > 0 and p_vp and p_vp > 0) else None

    flags = _evaluate_criteria_flags(
        archetype=archetype,
        price_now=price_now,
        target_6=price_target_6,
        target_8=price_target_8,
        dy_real=dy_real,
        lpa_econ=lpa_econ,
        vpa_econ=vpa_econ,
        p_l_fallback=p_l,
        p_vp_fallback=p_vp,
        dl_pl=dl_pl,
        dl_ebitda_real=dl_ebitda_real,
        passivo_ativo=passivo_ativo,
        liq_corrente=liq_corrente,
        pl_ativo=pl_ativo,
        m_ebit=m_ebit,
        m_liq=m_liq,
        roe=roe,
        roic=roic,
        roa=roa,
        cagr_r=cagr_r,
        cagr_l=cagr_l,
        payout_eff=payout_eff,
        div_growing=div_growing,
        liq_diaria=liq_diaria,
        accumulation_score=accumulation_score,
    )

    rank = sum(1 for v in flags.values() if v)
    rank_max = len(flags)
    weighted_score = _calc_weighted_score(flags)

    iv_base = fair_band.get("base")
    mos = round(((iv_base - price_now) / iv_base) * 100.0, 1) if (has_price and iv_base and iv_base > 0) else None
    dcf = {
        "intrinsic_value":  iv_base,
        "margin_of_safety": mos,
        "model":            fair_band.get("model"),
        "lpa":              lpa_econ,
        "lpa_recorrente":   lpa_rec,
        "g1_pct":           fair_band.get("g1_real_pct", 0.0),
        "g2_pct":           fair_band.get("g2_real_pct", 0.0),
        "ke_real_pct":      fair_band.get("ke_real_pct"),
        "fcf_penalty":      1.0,
    } if iv_base is not None else None

    ke_real = (fair_band.get("ke_real_pct") or 10.5) / 100.0
    wacc_real = (fair_band.get("wacc_real_pct") or (ke_real * 100.0)) / 100.0
    roe_real = valuation_engines.fisher_real(roe / 100.0, ipca_12m) if roe is not None else None
    roic_real = valuation_engines.fisher_real(roic / 100.0, ipca_12m) if roic is not None else None
    r_reinv = roic_real if (roic_real is not None and roic_real > 0) else (roe_real if roe_real is not None else 0.10)
    moat_cap = rules.DCF_REAL_MOAT_CAP.get(moat_label, 0.030)

    reverse_dcf = valuation_engines.calc_reverse_dcf(
        price_now=price_now,
        lpa_rec=lpa_rec,
        ke_real=ke_real,
        wacc_real=wacc_real,
        r_reinv_real=r_reinv,
        bridge=fair_band["bridge"],
        cagr_bench_real=cagr_bench_real,
        moat_cap_real=moat_cap,
        archetype=archetype,
        e_cycle_real=e_cycle_real,
    ) if has_price else None

    convergence = valuation_engines.calc_convergence_index(
        archetype=archetype,
        price_now=price_now,
        price_target_6pct=price_target_6,
        margin_of_safety=mos,
        reverse_dcf=reverse_dcf,
        ke_real=ke_real,
        wacc_real=wacc_real,
        roic_real=roic_real,
        roe_real=roe_real,
        lpa_rec=lpa_rec,
        vpa_econ=vpa_econ,
        bridge=fair_band["bridge"],
        archetype_median_mult=None,
    )

    zone = _calc_zone(
        price_now or 0.0,
        price_target_6 or 0.0,
        price_target_8 or 0.0,
        price_target_5 or 0.0,
    ) if has_price else "SEM_PRECO"
    veto_ano_corrente = False
    if cy_status == "DETERIORANDO" and zone == "COMPRA_FORTE":
        zone = "MONITORAR"
        veto_ano_corrente = True

    result = {
        "archetype":            archetype,
        "is_best":              is_best,
        "price_now":            round(price_now, 2) if price_now else None,
        "price_min_6m":         price_min_6m,
        "price_max_6m":         price_max_6m,
        "avg_dividends_5y":     avg_div_4y,
        "dividends_sum_12m":    div_sum_12m,
        "dividend_sustainable": dividend_sustainable,
        "bazin_deteriorating":  bazin.get("deterioration_guard", False),
        "price_target_6pct":    price_target_6,
        "price_target_8pct":    price_target_8,
        "price_target_5pct":    price_target_5,
        "dy_real":              dy_real,
        "dy_12m":               dy_12m,
        "payout":               payout_eff,
        "payout_efetivo":       payout_eff,
        "payout_fcf":           payout_fcf,
        "payout_divergencia":   payout_divergencia,
        "accumulation_score":   accumulation_score,
        "p_now_p_min":          p_now_p_min,
        "gain_pct_to_target":   gain_pct,
        "rank":                 rank,
        "rank_max":             rank_max,
        "zone":                 zone,
        "veto_ano_corrente":    veto_ano_corrente,
        "current_year":         current_year,
        "weighted_score":       weighted_score,
        "piotroski":            piotroski,
        "buffett_moat":         buffett_moat,
        "fair_value_band":      fair_band,
        "dcf":                  dcf,
        "reverse_dcf":          reverse_dcf,
        "convergence":          convergence,
        "flags":                flags,
        "indicators": {
            "margem_bruta":            m_bruta,
            "dy":                      dy,
            "p_l":                     p_l,
            "p_vp":                    p_vp,
            "vpa":                     vpa,
            "lpa_econ":                lpa_econ,
            "vpa_econ":                vpa_econ,
            "p_l_x_p_vp":              p_l_x_p_vp,
            "dl_pl":                   dl_pl,
            "dl_ebitda":               dl_ebitda_real if dl_ebitda_real is not None else dl_ebitda_ind,
            "dl_ebitda_real":          dl_ebitda_real,
            "dl_metric_source":        dl_metric_source,
            "passivo_ativo":           passivo_ativo,
            "liquidez_corrente":       liq_corrente,
            "pl_ativo":                pl_ativo,
            "margem_ebit":             m_ebit,
            "margem_liq":              m_liq,
            "roe":                     roe,
            "roic":                    roic,
            "roa":                     roa,
            "cagr_receita":            cagr_r,
            "cagr_lucro":              cagr_l,
            "liquidez_diaria_milhoes": liq_diaria_m,
            "sector":                  sector,
            "segmento":                segment,
            "segment":                 segment,
        },
    }
    if pre_qual_failed:
        result["fora_criterios_pre"] = True
        result["pre_qual_reprovado"] = pre_qual_failed
    return result


def update_ticker(ticker: str) -> Optional[dict]:
    """Calcula e persiste o valuation de um ticker. Retorna o dict ou None."""
    if not repo.is_ticker_valid(ticker):
        return None
    result = calculate(ticker)
    if result is not None:
        repo.save_valuation(ticker, result)
    return result


def update_all(tickers: Optional[list] = None) -> dict:
    """
    Calcula valuation de todos os tickers (ou lista fornecida) e persiste em lote.
    """
    is_full_run = tickers is None
    if tickers is None:
        tickers = repo.get_valid_tickers()
        if not tickers:
            tickers = repo.get_tickers_list()

    sectors_cache = repo.get_all_sectors()
    all_inds_cache = repo.get_all_indicators()
    all_fin_cache = repo.get_all_financials()
    macro_ctx = _get_macro_context()

    results = {}
    batch_to_save = {}
    monitoring = []
    total = len(tickers)

    for i, ticker in enumerate(tickers, 1):
        if not repo.is_ticker_valid(ticker):
            results[ticker] = None
            continue
        entry = calculate(
            ticker,
            sectors_cache=sectors_cache,
            all_inds_cache=all_inds_cache,
            all_fin_cache=all_fin_cache,
            macro_ctx=macro_ctx,
        )
        results[ticker] = entry
        if entry:
            batch_to_save[ticker.upper()] = entry
            monitoring.append({
                "ticker":                  ticker,
                "archetype":               entry["archetype"],
                "is_best":                 entry["is_best"],
                "rank":                    entry["rank"],
                "rank_max":                entry["rank_max"],
                "weighted_score":          entry["weighted_score"]["score"],
                "piotroski_score":         entry["piotroski"]["score"],
                "piotroski_label":         entry["piotroski"]["label"],
                "buffett_moat_score":      entry["buffett_moat"]["score"],
                "buffett_moat_label":      entry["buffett_moat"]["label"],
                "fcf_lucro_ratio":         ((entry.get("buffett_moat") or {}).get("cashflow_values") or {}).get("fcf_lucro_ratio"),
                "owner_earnings_positivo": ((repo.get_history(ticker) or {}).get("buffett_cashflow") or {}).get("owner_earnings_positivo"),
                "roe":                     entry["indicators"].get("roe"),
                "dl_ebitda_real":          entry["indicators"].get("dl_ebitda_real"),
                "zone":                    entry["zone"],
                "price_now":               entry["price_now"],
                "price_target_6pct":       entry["price_target_6pct"],
                "price_target_8pct":       entry["price_target_8pct"],
                "dy_real":                 entry["dy_real"],
                "dy_12m":                  entry["dy_12m"],
                "avg_dividends_5y":        entry["avg_dividends_5y"],
                "dividend_sustainable":    entry["dividend_sustainable"],
                "intrinsic_value":         (entry.get("dcf") or {}).get("intrinsic_value"),
                "current_year_status":     (entry.get("current_year") or {}).get("status"),
                "current_year_label":      (entry.get("current_year") or {}).get("period_label"),
                "current_year_yoy_pct":    (entry.get("current_year") or {}).get("lucro_ytd_yoy_pct"),
                "veto_ano_corrente":       entry.get("veto_ano_corrente", False),
                "payout":                  entry["payout"],
                "sector":                  entry["indicators"]["sector"],
                "segmento":                entry["indicators"]["segmento"],
            })
            print(
                "[%4d/%d] %-12s arq=%-20s rank=%2d/%d  wscore=%5.1f  piotr=%d/%d  moat=%4.1f  VI=%-7s  zone=%-14s  dy=%s%%"
                % (
                    i,
                    total,
                    ticker,
                    entry["archetype"],
                    entry["rank"],
                    entry["rank_max"],
                    entry["weighted_score"]["score"],
                    entry["piotroski"]["score"],
                    entry["piotroski"]["score_max"],
                    entry["buffett_moat"]["score"],
                    (entry.get("dcf") or {}).get("intrinsic_value") or "-",
                    entry["zone"],
                    entry["dy_real"] if entry["dy_real"] is not None else "-",
                )
            )

    if batch_to_save:
        repo.save_valuations_batch(batch_to_save, replace_all=is_full_run, allow_shrink=False)

    if is_full_run:
        monitoring.sort(key=lambda x: x["weighted_score"], reverse=True)
        repo.save_monitoring_stocks(monitoring)
    elif monitoring:
        existing_mon = {m["ticker"]: m for m in repo.get_monitoring_stocks() if m.get("ticker")}
        for m in monitoring:
            existing_mon[m["ticker"]] = m
        merged_mon = list(existing_mon.values())
        merged_mon.sort(key=lambda x: x.get("weighted_score") or 0.0, reverse=True)
        repo.save_monitoring_stocks(merged_mon)

    success = len(monitoring)
    print("\nConcluído: %d/%d tickers qualificados → monitoring_stocks.json atualizado." % (success, total))
    return results


if __name__ == "__main__":
    args = sys.argv[1:]
    if args:
        tickers_arg = [t.upper() for t in args]
        update_all(tickers=tickers_arg)
    else:
        update_all()
