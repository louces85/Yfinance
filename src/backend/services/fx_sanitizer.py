"""
Saneamento cambial determinístico (USD/EUR -> BRL) e contábil (EBITDA / D&A / Payout / Dividendos).

Corrige duas classes graves de distorção nos dados brutos:
1. Emissores B3 cuja moeda funcional no yfinance é estrangeira (ex.: PRIO3, VALE3, EMBJ3),
   evitando subtrair CapEx em USD de FCO em BRL ou exibir Dívida/FCF em USD como R$,
   sem jamais confundir participação de não-controladores (GOAU4) ou ano-safra (RAIZ4) com câmbio.
2. Corrupção de EBITDA/D&A no StatusInvest (soma indevida de trimestres YTD na depreciação,
   gerando EBITDA > Receita como PETR4 2022 ou EBITDA < EBIT como ISAE4).
"""

import copy
import math
import os
import statistics
import sys
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import rules
from repositories import stock_repository as repo


def _in_fx_band(r: Optional[float]) -> bool:
    if r is None or math.isnan(r) or math.isinf(r):
        return False
    return rules.FX_DETECT_RATIO_MIN <= r <= rules.FX_DETECT_RATIO_MAX


def _median_clean(vals: List[float]) -> Optional[float]:
    valid = [float(v) for v in vals if v is not None and not math.isnan(float(v))]
    if not valid:
        return None
    return float(statistics.median(valid))


def infer_fx_rates_by_year(
    ticker: str,
    si_dre: Optional[dict] = None,
    si_cf: Optional[dict] = None,
    yf_inc_map: Optional[dict] = None,
    yf_cf_map: Optional[dict] = None,
    yf_ni_by_year: Optional[dict] = None,
    yf_capex_by_year: Optional[dict] = None,
    financial_currency: Optional[str] = None,
    fallback_fx: Optional[float] = None,
) -> Dict[str, float]:
    """Infere o mapa {ano_str: taxa_cambio_BRL} para demonstrativos do yfinance em moeda estrangeira.

    Regras anti-falso-positivo (proteção GOAU4 / RAIZ4 / JALL3):
      - Se `financial_currency` for explicitamente 'BRL', retorna `{}` imediatamente.
      - Quando `Receita` consolidada e `FCO`/`Investing` estão disponíveis, exige confirmação
        na linha consolidada pré-minoritários (Receita ou FCO/Investing) na banda [3.0, 8.5].
      - Quando apenas `Lucro` + `Investing/CapEx` estão disponíveis (migração local), exige que
        AMBAS as medianas (`LL_SI / LL_YF` E `Investing_SI / CapEx_YF`) caiam em [3.0, 8.5] em >= 2 anos.
    """
    if financial_currency and financial_currency.upper() == "BRL":
        return {}

    si_dre = si_dre or {}
    si_cf = si_cf or {}
    yf_inc_map = yf_inc_map or {}
    yf_cf_map = yf_cf_map or {}

    si_rev = si_dre.get("receita_liquida") or {}
    si_ll = si_dre.get("lucro_liquido") or {}
    si_fco = si_cf.get("fco") or {}
    si_inv = si_cf.get("investing") or {}

    yf_rev = yf_inc_map.get("revenue") or {}
    yf_ll = yf_ni_by_year if yf_ni_by_year is not None else (yf_inc_map.get("net_income") or {})
    yf_fco = yf_cf_map.get("fco") or {}
    yf_capex = yf_capex_by_year if yf_capex_by_year is not None else (yf_cf_map.get("capex") or {})

    rev_ratios: Dict[str, float] = {}
    fco_ratios: Dict[str, float] = {}
    inv_ratios: Dict[str, float] = {}
    ll_ratios: Dict[str, float] = {}

    all_years = set()
    for d in (si_rev, si_ll, si_fco, si_inv, yf_rev, yf_ll, yf_fco, yf_capex):
        if isinstance(d, dict):
            for k in d.keys():
                if str(k).isdigit():
                    all_years.add(str(k))

    for y in sorted(all_years):
        r_si, r_yf = si_rev.get(y), yf_rev.get(y)
        if r_si and r_yf and r_si > 1e5 and r_yf > 1e5:
            rev_ratios[y] = float(r_si) / float(r_yf)

        f_si, f_yf = si_fco.get(y), yf_fco.get(y)
        if f_si and f_yf and abs(f_si) > 1e5 and abs(f_yf) > 1e5 and ((f_si > 0) == (f_yf > 0)):
            fco_ratios[y] = float(f_si) / float(f_yf)

        i_si, c_yf = si_inv.get(y), yf_capex.get(y)
        if i_si and c_yf and i_si < -1e5 and c_yf < -1e5:
            inv_ratios[y] = float(i_si) / float(c_yf)

        l_si, l_yf = si_ll.get(y), yf_ll.get(y)
        if l_si and l_yf and abs(l_si) > 1e5 and abs(l_yf) > 1e5 and ((l_si > 0) == (l_yf > 0)):
            ll_ratios[y] = float(l_si) / float(l_yf)

    med_rev = _median_clean(list(rev_ratios.values()))
    med_fco = _median_clean(list(fco_ratios.values()))
    med_inv = _median_clean(list(inv_ratios.values()))
    med_ll = _median_clean(list(ll_ratios.values()))

    explicit_foreign = bool(
        financial_currency and financial_currency.upper() in ("USD", "EUR", "CAD", "GBP")
    )

    is_foreign = False
    if explicit_foreign:
        is_foreign = True
    elif _in_fx_band(med_rev) and (med_fco is None or _in_fx_band(med_fco) or _in_fx_band(med_inv)):
        is_foreign = True
    elif _in_fx_band(med_fco) and (med_rev is None or _in_fx_band(med_rev)):
        is_foreign = True
    elif (
        len(ll_ratios) >= 2
        and len(inv_ratios) >= 2
        and _in_fx_band(med_ll)
        and _in_fx_band(med_inv)
    ):
        is_foreign = True

    if not is_foreign:
        return {}

    anchor_candidates = [m for m in (med_rev, med_fco, med_ll, med_inv) if _in_fx_band(m)]
    default_fx = (
        anchor_candidates[0]
        if anchor_candidates
        else (fallback_fx if _in_fx_band(fallback_fx) else rules.FX_DEFAULT_USD_BRL)
    )

    fx_by_year: Dict[str, float] = {}
    for y in sorted(all_years):
        chosen = None
        for cand in (rev_ratios.get(y), fco_ratios.get(y), ll_ratios.get(y), inv_ratios.get(y)):
            if _in_fx_band(cand):
                chosen = cand
                break
        fx_by_year[y] = round(float(chosen if chosen is not None else default_fx), 4)

    fx_by_year["_default"] = round(float(default_fx), 4)
    return fx_by_year


def convert_series_to_brl(series_dict: Dict[str, Optional[float]], fx_map: Dict[str, float]) -> Dict[str, Optional[float]]:
    """Multiplica cada valor monetário anual/trimestral pela taxa cambial do período correspondente."""
    if not fx_map or not isinstance(series_dict, dict):
        return copy.deepcopy(series_dict) if isinstance(series_dict, dict) else {}

    default_fx = fx_map.get("_default", rules.FX_DEFAULT_USD_BRL)
    out: Dict[str, Optional[float]] = {}
    for period_k, val in series_dict.items():
        if val is None:
            out[period_k] = None
            continue
        year_part = str(period_k)[-4:] if len(str(period_k)) >= 4 and str(period_k)[-4:].isdigit() else str(period_k)
        fx = fx_map.get(str(period_k)) or fx_map.get(year_part) or default_fx
        out[period_k] = round(float(val) * float(fx), 2)
    return out


def sanitize_ebitda_and_da(
    dre: Optional[dict],
    cf: Optional[dict] = None,
    balanco: Optional[dict] = None,
    yf_da_brl: Optional[Dict[str, float]] = None,
    is_transmission_rap: bool = False,
) -> Tuple[Dict[str, Optional[float]], Dict[str, Optional[float]]]:
    """Saneia EBITDA e D&A por período (anos + ttm), eliminando soma duplicada de trimestres YTD.

    Invariantes garantidas para todo período com Receita > 0 e EBIT válido:
      1) `ebitda_saneado >= ebit`
      2) `ebitda_saneado <= rev_cap * receita_liquida` (quando `ebit <= rev_cap * receita_liquida`)
      3) `(ebitda_saneado - ebit) <= 0.35 * (imobilizado + intangivel)` (quando imob+intang > 0 e sem YF D&A limpa)
    """
    dre = dre or {}
    cf = cf or {}
    balanco = balanco or {}
    yf_da_brl = yf_da_brl or {}

    ebit_map = dre.get("ebit") or {}
    ebitda_map = dre.get("ebitda") or {}
    rec_map = dre.get("receita_liquida") or {}
    dep_dre_map = dre.get("depreciacao") or {}
    da_cf_map = cf.get("da") or {}
    imob_map = balanco.get("imobilizado") or {}
    intang_map = balanco.get("intangivel") or {}

    rev_cap_ratio = (
        rules.EBITDA_MAX_REV_RATIO_RAP if is_transmission_rap else rules.EBITDA_MAX_REV_RATIO
    )

    periods = set(ebit_map.keys()) | set(ebitda_map.keys())

    # Último imobilizado+intangível anual disponível p/ fallback do período 'ttm'
    annual_keys = sorted([k for k in (set(imob_map.keys()) | set(intang_map.keys())) if str(k).isdigit()], reverse=True)
    latest_imob_intang = 0.0
    if annual_keys:
        ak = annual_keys[0]
        latest_imob_intang = max(0.0, float(imob_map.get(ak) or 0.0)) + max(0.0, float(intang_map.get(ak) or 0.0))

    def _imob_for(p_key: str) -> float:
        val = max(0.0, float(imob_map.get(p_key) or 0.0)) + max(0.0, float(intang_map.get(p_key) or 0.0))
        if val <= 0.0 and p_key == "ttm":
            return latest_imob_intang
        return val

    def _is_corrupted(p_key: str, eb: Optional[float], ebitda_v: Optional[float], rec_v: Optional[float], imob_v: float) -> bool:
        if ebitda_v is None:
            return eb is not None
        if eb is not None:
            if eb > 0 and ebitda_v < eb * rules.EBITDA_MIN_EBIT_RATIO:
                return True
            if eb <= 0 and ebitda_v < eb:
                return True
            if imob_v > 0 and (ebitda_v - eb) > rules.DA_MAX_IMOB_RATIO * imob_v:
                return True
        if rec_v is not None and rec_v > 0 and ebitda_v > rec_v * rev_cap_ratio:
            return True
        return False

    # Primeira passada: coleta razão histórica limpa (D&A / Receita) da própria empresa
    clean_da_rev_ratios: List[float] = []
    for p in periods:
        eb = ebit_map.get(p)
        ebda = ebitda_map.get(p)
        rec = rec_map.get(p)
        imob_v = _imob_for(p)
        if eb is not None and ebda is not None and rec and rec > 0:
            if not _is_corrupted(p, eb, ebda, rec, imob_v):
                da_implied = max(0.0, float(ebda) - float(eb))
                ratio_dr = da_implied / float(rec)
                if 0.0 <= ratio_dr <= rules.DA_FALLBACK_REV_CAP * 2.0:
                    clean_da_rev_ratios.append(ratio_dr)

    hist_da_rev_med = _median_clean(clean_da_rev_ratios)

    ebitda_saneado: Dict[str, Optional[float]] = {}
    da_saneada: Dict[str, Optional[float]] = {}

    for p in periods:
        eb = ebit_map.get(p)
        ebda = ebitda_map.get(p)
        rec = rec_map.get(p)
        imob_v = _imob_for(p)
        raw_da_si = abs(float(dep_dre_map.get(p) or da_cf_map.get(p) or 0.0))

        if not _is_corrupted(p, eb, ebda, rec, imob_v):
            ebitda_saneado[p] = round(float(ebda), 2) if ebda is not None else None
            if eb is not None and ebda is not None:
                da_saneada[p] = round(max(0.0, float(ebda) - float(eb)), 2)
            else:
                da_saneada[p] = round(raw_da_si, 2)
            continue

        if eb is None:
            ebitda_saneado[p] = None
            da_saneada[p] = None
            continue

        # Reconstrução conservadora da D&A para período corrompido
        yf_da = yf_da_brl.get(p)
        if yf_da is not None and yf_da >= 0:
            da_est = float(yf_da)
        elif hist_da_rev_med is not None and rec and rec > 0:
            da_est = float(hist_da_rev_med) * float(rec)
        else:
            caps: List[float] = []
            if raw_da_si > 0:
                caps.append(raw_da_si)
            if rec and rec > 0:
                caps.append(rules.DA_FALLBACK_REV_CAP * float(rec))
            if imob_v > 0:
                caps.append(rules.DA_FALLBACK_IMOB_CAP * imob_v)
            da_est = min(caps) if caps else 0.0

        da_est = max(0.0, da_est)
        ebda_rebuilt = float(eb) + da_est

        if rec is not None and rec > 0 and float(eb) <= float(rec) * rev_cap_ratio:
            ebda_rebuilt = min(ebda_rebuilt, float(rec) * rev_cap_ratio)
        ebda_rebuilt = max(float(eb), ebda_rebuilt)

        ebitda_saneado[p] = round(ebda_rebuilt, 2)
        da_saneada[p] = round(max(0.0, ebda_rebuilt - float(eb)), 2)

    return ebitda_saneado, da_saneada


def compute_dividend_growing_capped(dividends_per_year: Dict[str, float]) -> bool:
    """Avalia `dividend_growing` neutralizando picos extraordinários (> 1.40 * mediana_5a).
    Quando um ano anterior teve distribuição extraordinária de reservas (> 1.40x mediana),
    compara o ano mais recente contra o pico orgânico dos anos normais (com tolerância de 10%),
    mantendo comportamento 100% idêntico à regra Barsi original quando não há outlier."""
    if not dividends_per_year:
        return False
    years_sorted = sorted(dividends_per_year.keys())
    if not years_sorted:
        return False
    newest_raw = float(dividends_per_year.get(years_sorted[-1]) or 0.0)
    if newest_raw <= 0:
        return False
    if len(years_sorted) == 1:
        return True

    pos_vals = [float(v) for v in dividends_per_year.values() if v is not None and float(v) > 0]
    med = _median_clean(pos_vals) or 0.0
    spike_threshold = med * rules.BAZIN_SPIKE_TRUNC_MULT if med > 0 else None

    prior_vals = [float(dividends_per_year.get(y) or 0.0) for y in years_sorted[:-1]]
    if spike_threshold is not None:
        organic_priors = [v for v in prior_vals if v <= spike_threshold]
        prior_organic_max = max(organic_priors) if organic_priors else med
    else:
        prior_organic_max = max(prior_vals, default=0.0)

    return newest_raw >= prior_organic_max * 0.90


def compute_effective_payout(
    payout_si: Optional[float],
    div_ref_annual: Optional[float],
    lpa: Optional[float],
) -> Tuple[Optional[float], Optional[str]]:
    """Retorna `(payout_efetivo, payout_source)`.
    Substitui o `/acao/payoutresult` quando ausente (None em ~60% da base) ou distorcido."""
    payout_calc = None
    if div_ref_annual is not None and div_ref_annual > 0 and lpa is not None and lpa > 0:
        payout_calc = round((float(div_ref_annual) / float(lpa)) * 100.0, 2)

    if payout_si is not None and rules.PAYOUT_SI_VALID_MIN <= float(payout_si) <= rules.PAYOUT_SI_VALID_MAX:
        if payout_calc is None or abs(float(payout_si) - payout_calc) <= rules.PAYOUT_SI_MAX_DIFF:
            return round(float(payout_si), 2), "statusinvest"

    if payout_calc is not None:
        return payout_calc, "calculated_lpa"

    if payout_si is not None and float(payout_si) > 0:
        return round(float(payout_si), 2), "statusinvest"

    return None, None


def migrate_local_jsons() -> dict:
    """Repara localmente `financials_history.json`, `stock_history.json` e `valuations.json`
    sem precisar refazer centenas de chamadas externas (cria snapshots prévios no Cofre!)."""
    repo.snapshot_all(tag="pre_etapa2_migration")

    all_fin = copy.deepcopy(repo.get_all_financials())
    all_hist = copy.deepcopy(repo.get_all_history())
    all_vals = copy.deepcopy(repo.get_all_valuations())
    indicators_map = {
        (item.get("ticker") or "").upper(): item
        for item in repo.get_all_indicators()
        if item.get("ticker")
    }
    sectors_map = repo.get_all_sectors()

    fx_repaired_tickers: List[str] = []
    ebitda_repaired_count = 0
    payout_repaired_count = 0
    div_growing_flipped: List[str] = []

    for ticker, fin_entry in all_fin.items():
        if not isinstance(fin_entry, dict):
            continue
        dre = fin_entry.get("dre") or {}
        cf = fin_entry.get("fluxo_caixa") or {}
        bal = fin_entry.get("balanco") or {}
        hist_entry = all_hist.get(ticker) or {}

        # 1. Conversão cambial idempotente (apenas se ainda não convertido)
        fx_map: Dict[str, float] = {}
        if not fin_entry.get("_fx_converted"):
            fx_map = infer_fx_rates_by_year(
                ticker=ticker,
                si_dre=dre,
                si_cf=cf,
                yf_ni_by_year=hist_entry.get("net_income_per_year"),
                yf_capex_by_year=cf.get("capex"),
            )
            if fx_map:
                fx_repaired_tickers.append(ticker)
                if isinstance(cf.get("capex"), dict):
                    cf["capex"] = convert_series_to_brl(cf["capex"], fx_map)
                if cf.get("_source") == "yfinance":
                    for k_cf in ("fco", "da"):
                        if isinstance(cf.get(k_cf), dict):
                            cf[k_cf] = convert_series_to_brl(cf[k_cf], fx_map)
                # Recalcula FCF = FCO_BRL - |CapEx_BRL|
                fco_map = cf.get("fco") or {}
                capex_map = cf.get("capex") or {}
                if fco_map and capex_map:
                    cf["fcf"] = {
                        ano: round(float(fco_map[ano]) - abs(float(cap_v)), 2)
                        for ano, cap_v in capex_map.items()
                        if fco_map.get(ano) is not None and cap_v is not None
                    }
                fin_entry["_fx_converted"] = True
                fin_entry["fx_rates_used"] = {k: v for k, v in fx_map.items() if k != "_default"}

        # 2. Saneamento universal de EBITDA e D&A (410 empresas)
        sec_info = sectors_map.get(ticker, {})
        is_rap = sec_info.get("segmento") == "Energia Elétrica"
        eb_clean, da_clean = sanitize_ebitda_and_da(dre, cf, bal, is_transmission_rap=is_rap)
        if eb_clean:
            orig_eb = dre.get("ebitda") or {}
            if any(
                eb_clean.get(p) is not None
                and orig_eb.get(p) is not None
                and abs(float(eb_clean[p]) - float(orig_eb[p])) > 1.0
                for p in eb_clean
            ):
                ebitda_repaired_count += 1
            dre["ebitda_saneado"] = eb_clean
            dre["depreciacao_saneada"] = da_clean

        # 3. Se houve conversão cambial, sincroniza também stock_history e valuations do ticker
        if fx_map and ticker in all_hist:
            he = all_hist[ticker]
            if not he.get("fx_converted"):
                if isinstance(he.get("net_income_per_year"), dict):
                    he["net_income_per_year"] = convert_series_to_brl(he["net_income_per_year"], fx_map)
                def_fx = fx_map.get("_default", rules.FX_DEFAULT_USD_BRL)
                bcf = he.get("buffett_cashflow")
                if isinstance(bcf, dict) and bcf.get("cashflow_available"):
                    for fk in ("capex", "da", "fco", "net_income_cf", "fcf", "owner_earnings"):
                        if bcf.get(fk) is not None:
                            bcf[fk] = round(float(bcf[fk]) * def_fx, 2)
                btr = he.get("buffett_trends")
                if isinstance(btr, dict) and btr.get("trends_available"):
                    anos_tr = btr.get("anos") or []
                    for lk in ("fcf_hist", "divida_liq_hist"):
                        lst = btr.get(lk)
                        if isinstance(lst, list):
                            new_lst = []
                            for idx_y, item_v in enumerate(lst):
                                if item_v is None:
                                    new_lst.append(None)
                                else:
                                    yk = anos_tr[idx_y] if idx_y < len(anos_tr) else "_default"
                                    fx_y = fx_map.get(str(yk), def_fx)
                                    new_lst.append(round(float(item_v) * fx_y))
                            btr[lk] = new_lst
                he["fx_converted"] = True

        if fx_map and ticker in all_vals:
            ve = all_vals[ticker]
            bm = ve.get("buffett_moat")
            if isinstance(bm, dict) and not bm.get("fx_converted"):
                def_fx = fx_map.get("_default", rules.FX_DEFAULT_USD_BRL)
                cfv = bm.get("cashflow_values")
                if isinstance(cfv, dict):
                    for fk in ("fcf", "owner_earnings", "net_income_cf", "capex", "da"):
                        if cfv.get(fk) is not None:
                            cfv[fk] = round(float(cfv[fk]) * def_fx, 2)
                trv = bm.get("trends_values")
                if isinstance(trv, dict):
                    anos_tr = trv.get("anos") or []
                    for lk in ("fcf_hist", "divida_liq_hist"):
                        lst = trv.get(lk)
                        if isinstance(lst, list):
                            new_lst = []
                            for idx_y, item_v in enumerate(lst):
                                if item_v is None:
                                    new_lst.append(None)
                                else:
                                    yk = anos_tr[idx_y] if idx_y < len(anos_tr) else "_default"
                                    fx_y = fx_map.get(str(yk), def_fx)
                                    new_lst.append(round(float(item_v) * fx_y))
                            trv[lk] = new_lst
                bm["fx_converted"] = True

    # 4. Atualiza dividend_growing truncado, tri-state OE/FCF e payout_efetivo em stock_history + valuations
    for ticker, he in all_hist.items():
        if not isinstance(he, dict):
            continue
        divs_py = he.get("dividends_per_year") or {}
        old_dg = bool(he.get("dividend_growing", False))
        new_dg = compute_dividend_growing_capped(divs_py)
        if old_dg != new_dg:
            div_growing_flipped.append("%s (%s->%s)" % (ticker, old_dg, new_dg))
        he["dividend_growing"] = new_dg
        he.setdefault("dividends_source", "yfinance")

        ind = indicators_map.get(ticker, {})
        lpa_val = ind.get("lpa")
        try:
            lpa_f = float(lpa_val) if lpa_val is not None else None
        except (TypeError, ValueError):
            lpa_f = None

        div_ref = he.get("dividends_sum_12m") or he.get("avg_dividends_5y")
        eff_p, p_src = compute_effective_payout(he.get("payout"), div_ref, lpa_f)
        if eff_p != he.get("payout"):
            payout_repaired_count += 1
        he["payout_raw_si"] = he.get("payout")
        he["payout"] = eff_p
        he["payout_source"] = p_src

        bcf = he.get("buffett_cashflow")
        if isinstance(bcf, dict) and not bcf.get("cashflow_available"):
            bcf["fcf_positivo"] = None
            bcf["owner_earnings_positivo"] = None

        if ticker in all_vals and isinstance(all_vals[ticker], dict):
            all_vals[ticker]["payout"] = eff_p
            all_vals[ticker]["payout_efetivo"] = eff_p

    repo.save_financials_batch(all_fin, allow_shrink=False)
    repo.save_history_batch(all_hist, allow_shrink=False)
    if all_vals:
        repo.save_valuations_batch(all_vals, replace_all=False, allow_shrink=False)

    return {
        "fx_repaired_tickers": sorted(fx_repaired_tickers),
        "ebitda_repaired_tickers_count": ebitda_repaired_count,
        "payout_repaired_tickers_count": payout_repaired_count,
        "dividend_growing_updated": div_growing_flipped,
    }


if __name__ == "__main__":
    if "--migrate-local" in sys.argv:
        summary = migrate_local_jsons()
        print("=== Migração Local Etapa 2 Concluída ===")
        print("Tickers convertidos USD->BRL :", summary["fx_repaired_tickers"])
        print("Tickers c/ EBITDA saneado    :", summary["ebitda_repaired_tickers_count"])
        print("Tickers c/ Payout reparado   :", summary["payout_repaired_tickers_count"])
        print("Mudanças em dividend_growing :", len(summary["dividend_growing_updated"]), summary["dividend_growing_updated"][:15])
    else:
        print("Uso: python3 fx_sanitizer.py --migrate-local")
