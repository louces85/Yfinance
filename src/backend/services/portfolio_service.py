"""
Portfolio service — lê o arquivo de custódia B3 (XLS) e cruza com
valuations.json para gerar recomendações por ativo.

Apenas ativos presentes em valuations.json são incluídos.
FIIs e outros ativos sem cobertura são ignorados silenciosamente.
"""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Optional

import yfinance as yf

from repositories import custody_repository
from repositories import stock_repository as repo
from services.price_service import PriceService
from services import valuation_calculator
from services import dividend_service
from services.decision_service import (
    _calc_unified_rank,
    _calc_zone,
    _safe_float,
    build_unified_rank_input,
    classify_entry_quadrant,
    compute_archetype_medians,
)


def _refresh_price_derived(val: dict, price_now: Optional[float]) -> dict:
    """
    Recalcula com o preço corrente os campos que o valuations.json congela.

    Usa `dividend_sustainable` quando disponível e faz fallback automático para
    `avg_dividends_5y` em snapshots legados (preservando 100% dos testes existentes).
    """
    if not price_now or price_now <= 0:
        return {
            "zone":        val.get("zone"),
            "dy_real":     val.get("dy_real"),
            "p_now_p_min": val.get("p_now_p_min"),
            "gain_pct":    val.get("gain_pct_to_target"),
        }

    target_6  = _safe_float(val.get("price_target_6pct"))
    target_8  = _safe_float(val.get("price_target_8pct"))
    target_5  = _safe_float(val.get("price_target_5pct"))
    price_min = _safe_float(val.get("price_min_6m"))
    div_ref   = (
        _safe_float(val.get("dividend_sustainable"))
        if val.get("dividend_sustainable") is not None
        else _safe_float(val.get("avg_dividends_5y"), 0)
    )

    zone = _calc_zone(price_now, target_6 or 0, target_8 or 0, target_5 or 0)
    if ((val.get("current_year") or {}).get("status")) == "DETERIORANDO" and zone == "COMPRA_FORTE":
        zone = "MONITORAR"

    return {
        "zone":        zone,
        "dy_real":     round((div_ref / price_now) * 100, 2) if div_ref and div_ref > 0 else None,
        "p_now_p_min": round(price_now / price_min, 4) if price_min and price_min > 0 else None,
        "gain_pct":    round(((target_6 - price_now) / price_now) * 100, 2) if target_6 else None,
    }


def _recommend(val: dict) -> str:
    zone        = val.get("zone", "")
    rank        = val.get("rank") or 0
    p_now_p_min = val.get("p_now_p_min") or 9999

    if zone == "COMPRA_FORTE" and rank >= 12 and p_now_p_min <= 1.15:
        return "AUMENTAR"
    if zone in ("COMPRA", "COMPRA_FORTE") and rank >= 9:
        return "COMPRAR_MAIS"
    if zone == "MONITORAR" or 6 <= rank <= 8:
        return "AGUARDAR"
    return "AVALIAR_VENDA"


def consolidate(rows: list) -> dict:
    """
    Consolida as linhas da custódia por ticker — fonte única do preço médio,
    usada por load(), load_tickers(), load_avg_prices() e pelas operações ±.

    Cada linha é um lançamento: compra (Qtd > 0) ou venda (Qtd < 0, com
    Total = −qtd × PM do momento). Por ticker:
        qtd       = Σ Qtd          total_inv = Σ Total        retorno = Σ Retorno
        preco_medio = total_inv ÷ qtd   (consolidado entre corretoras, por CPF)
        brokers   = {corretora: Σ Qtd} — só as com saldo > 0
    Linha válida: ticker, Qtd ≠ 0 e Total legível; Retorno ilegível conta 0.
    Ticker com qtd ≤ 0 (vendido por inteiro) fica de fora.
    """
    acc: dict = {}
    for r in rows:
        ticker = r.get("ticker")
        qtd    = r.get("qty")
        total  = r.get("total")
        if not ticker or not qtd or total is None:
            continue
        d = acc.setdefault(ticker, {"qtd": 0, "total_inv": 0.0, "retorno": 0.0, "brokers": {}})
        d["qtd"]       += qtd
        d["total_inv"] += total
        d["retorno"]   += r.get("retorno") or 0.0
        broker = r.get("broker") or ""
        d["brokers"][broker] = d["brokers"].get(broker, 0) + qtd

    out = {}
    for ticker, d in acc.items():
        if d["qtd"] <= 0:
            continue
        d["preco_medio"] = d["total_inv"] / d["qtd"]
        d["brokers"] = {b: q for b, q in d["brokers"].items() if q > 0}
        out[ticker] = d
    return out


def _consolidated() -> dict:
    """Posições consolidadas da custódia; sem arquivo ou com erro de leitura, {}."""
    path = custody_repository.find_file()
    if not path:
        return {}
    try:
        return consolidate(custody_repository.read_rows(path))
    except Exception:
        return {}


def load_tickers() -> list:
    """
    Lista leve dos tickers em custódia (quantidade > 0), sem buscar preços nem
    cruzar valuations. Usada pelo Screening para destacar as linhas da carteira.
    """
    return sorted(_consolidated())


def load_avg_prices() -> dict:
    """
    Preço médio por ticker em custódia { ticker: pm }, sem buscar preços.
    Usado pelo modal de detalhe para plotar a linha de PM no gráfico de preço.
    Mesma consolidação de load(); posição com PM zerado é ignorada.
    """
    return {
        ticker: round(d["preco_medio"], 2)
        for ticker, d in _consolidated().items()
        if d["preco_medio"] > 0
    }


def load() -> dict:
    """
    Lê o arquivo de custódia B3, cruza com valuations e retorna
    { summary, positions, fiis, fiis_summary }.

    - Ativo em valuations.json       → dados completos + recomendação
    - Ativo em stocks_list mas não em valuations → incluído como "FORA_CRITERIOS"
    - FIIs e outros ativos fora do screening → retornados separadamente em "fiis"
    - Cada posição traz `brokers` {corretora: qtd}; o topo traz `known_brokers`
    """
    b3_file = custody_repository.find_file()
    if not b3_file:
        return {"summary": {}, "positions": [], "error": "Arquivo B3 não encontrado"}

    try:
        custody_rows = custody_repository.read_rows(b3_file)
    except Exception as e:
        return {"summary": {}, "positions": [], "error": str(e)}

    known_tickers = set(repo.get_tickers_list())
    price_svc     = PriceService()

    # ── Pré-carregar dados do disco uma única vez ──────────────────
    all_valuations = repo.get_all_valuations()   # evita 25+ leituras de valuations.json
    all_prices     = repo.get_all_prices()        # evita N leituras de stock_prices.json
    swing_map      = {
        str(s.get("ticker") or "").upper(): s
        for s in (repo.load_swing_data() or [])
        if isinstance(s, dict) and s.get("ticker")
    }

    # Lookup de unified_rank pré-calculado (paridade exata com a tabela de screening)
    try:
        decision_rank_map = {
            s["ticker"]: s.get("unified_rank")
            for s in repo.get_decision_stocks()
            if s.get("ticker")
        }
    except Exception:
        decision_rank_map = {}

    # ── Consolidar a custódia (compras + vendas, todas as corretoras) ──
    consolidated  = consolidate(custody_rows)
    known_brokers = sorted({r["broker"] for r in custody_rows if r["broker"]})

    # ── Separar Ações × FIIs ───────────────────────────────────────
    rows     = []
    fii_list = []
    for ticker, d in consolidated.items():
        val = all_valuations.get(ticker)
        if val is None and ticker not in known_tickers:
            fii_list.append((ticker, d["qtd"], d["preco_medio"], d["total_inv"], d["retorno"]))
        else:
            rows.append((ticker, d["qtd"], d["preco_medio"], d["total_inv"], d["retorno"], val))

    # ── Verificar staleness em memória (sem leitura de disco) ─────
    fii_tickers    = [f[0] for f in fii_list]
    tickers_needed = [r[0] for r in rows] + fii_tickers
    stale_tickers  = [t for t in tickers_needed if price_svc.needs_update(t)]

    if stale_tickers:
        # Busca HTTP em paralelo — sem salvar dentro da thread (evita race condition no JSON)
        def _fetch(ticker):
            price = price_svc.fetch_from_google(ticker)
            if price is None or price <= 0:
                price = price_svc.fetch_from_yfinance(ticker)
            return ticker, price

        with ThreadPoolExecutor(max_workers=10) as pool:
            fetched = dict(pool.map(_fetch, stale_tickers))

        # Um único write em disco com todos os preços novos
        repo.save_prices_batch(fetched)

        # Google e yfinance falharam — provável ticker desabilitado na B3
        failed = [t for t, p in fetched.items() if not (p and p > 0)]
        repo.mark_prices_failed(failed)

        # Atualiza cache local para não reler o arquivo
        for t, p in fetched.items():
            if p and p > 0:
                all_prices[t] = {"price_now": p}
            else:
                all_prices[t] = dict(all_prices.get(t) or {}, fetch_failed=True)

    # ── Preços finais — do cache em memória (zero I/O adicional) ──
    prices_cache = {t: (all_prices.get(t) or {}).get("price_now") for t in tickers_needed}
    price_unavailable = {t for t in tickers_needed if (all_prices.get(t) or {}).get("fetch_failed")}
    arq_medians = compute_archetype_medians(
        all_valuations,
        prices_map={t: p for t, p in prices_cache.items() if p and p > 0},
    )

    # ── Proventos do ano por ação (mini-coluna da Carteira → Ações) ──
    # Mesmo cache do gráfico do modal; None quando o yfinance falha para o ticker
    div_ytd = dividend_service.ytd_paid_many([r[0] for r in rows])

    positions       = []
    total_investido = 0.0
    total_atual     = 0.0

    for (ticker, qtd, preco_medio, total_inv, retorno, val) in rows:
        preco_atual = prices_cache.get(ticker)
        if preco_atual and preco_atual > 0:
            valor_atual = preco_atual * qtd
        else:
            # Fallback para o cálculo do XLS se ainda não há preço disponível
            valor_atual = total_inv + retorno
            preco_atual = (valor_atual / qtd) if qtd else None

        retorno_rs  = valor_atual - total_inv
        retorno_pct = ((retorno_rs / total_inv) * 100) if total_inv else None

        sw_entry = swing_map.get(ticker.upper())

        if val is not None:
            avg_div    = val.get("avg_dividends_5y")
            div_sust   = val.get("dividend_sustainable")
            div_ref_pm = div_sust if div_sust is not None else avg_div
            dy_on_cost = ((div_ref_pm / preco_medio) * 100) if (div_ref_pm and preco_medio) else None
            live_val   = valuation_calculator.refresh_live_valuation_metrics(
                val, preco_atual, archetype_medians=arq_medians
            )
            live       = _refresh_price_derived(val, preco_atual)
            curr_yr    = live_val.get("current_year") or {}
            quad_in    = {
                "current_year_status": curr_yr.get("status"),
                "zone":                live["zone"],
                "margin_of_safety":    (live_val.get("dcf") or {}).get("margin_of_safety"),
                "convergence_score":   (live_val.get("convergence") or {}).get("score"),
                "price_now":           preco_atual,
            }
            quadrant, entry_priority = classify_entry_quadrant(quad_in, swing_entry=sw_entry)
            position = {
                "ticker":               ticker,
                "archetype":            live_val.get("archetype"),
                "qtd":                  qtd,
                "preco_medio":          round(preco_medio, 2),
                "preco_atual":          round(preco_atual, 2)   if preco_atual  is not None else None,
                "total_investido":      round(total_inv, 2),
                "valor_atual":          round(valor_atual, 2),
                "retorno":              round(retorno_rs, 2),
                "retorno_pct":          round(retorno_pct, 2)   if retorno_pct  is not None else None,
                "dy_on_cost":           round(dy_on_cost, 2)    if dy_on_cost   is not None else None,
                "zone":                 live["zone"],
                "quadrant":             quadrant,
                "entry_priority":       entry_priority,
                "ias_score":            (sw_entry or {}).get("ias_score"),
                "swing_trend":          (sw_entry or {}).get("trend"),
                "swing_setup":          (sw_entry or {}).get("setup_type") if (sw_entry or {}).get("is_setup") else None,
                "swing_grade":          (sw_entry or {}).get("grade") if (sw_entry or {}).get("is_setup") else None,
                "veto_ano_corrente":    bool(live_val.get("veto_ano_corrente")),
                "current_year_status":  curr_yr.get("status"),
                "current_year_state":   curr_yr.get("state"),
                "current_year_label":   curr_yr.get("period_label"),
                "current_year_yoy_pct": curr_yr.get("lucro_ytd_yoy_pct"),
                "rank":                 live_val.get("rank"),
                "rank_max":             live_val.get("rank_max"),
                "weighted_score":       (live_val.get("weighted_score") or {}).get("score"),
                "piotroski_score":      (live_val.get("piotroski") or {}).get("score"),
                "piotroski_label":      (live_val.get("piotroski") or {}).get("label"),
                "buffett_moat_score":   (live_val.get("buffett_moat") or {}).get("score"),
                "buffett_moat_label":   (live_val.get("buffett_moat") or {}).get("label"),
                "fcf_lucro_ratio":      ((live_val.get("buffett_moat") or {}).get("cashflow_values") or {}).get("fcf_lucro_ratio"),
                "dy_real":              live["dy_real"],
                "p_now_p_min":          live["p_now_p_min"],
                "gain_pct":             live["gain_pct"],
                "price_target_6pct":    live_val.get("price_target_6pct"),
                "intrinsic_value":      (live_val.get("dcf") or {}).get("intrinsic_value"),
                "margin_of_safety":     (live_val.get("dcf") or {}).get("margin_of_safety"),
                "avg_dividends_5y":     round(avg_div, 4) if avg_div else None,
                "dividend_sustainable": round(div_sust, 4) if div_sust is not None else None,
                "recommendation":       _recommend(dict(live_val, **live)),
                "unified_rank":         decision_rank_map.get(ticker),
            }
        else:
            # Ação conhecida que falhou nos filtros obrigatórios
            forced_raw = valuation_calculator.calculate(ticker, force=True)
            forced_val = (
                valuation_calculator.refresh_live_valuation_metrics(
                    forced_raw, preco_atual, archetype_medians=arq_medians
                )
                if forced_raw is not None
                else None
            )
            avg_div_f = forced_val.get("avg_dividends_5y") if forced_val else None
            div_sust_f = forced_val.get("dividend_sustainable") if forced_val else None
            div_ref_f = div_sust_f if div_sust_f is not None else (avg_div_f or 0)
            if forced_val and preco_atual and preco_atual > 0 and div_ref_f and preco_medio:
                dy_on_cost_f = round((div_ref_f / preco_medio) * 100, 2)
            else:
                dy_on_cost_f = None
            live_f = _refresh_price_derived(forced_val or {}, preco_atual)
            forced_unified_rank = None
            forced_quadrant = None
            forced_priority = None
            curr_yr_f = (forced_val.get("current_year") or {}) if forced_val else {}
            if forced_val:
                hist_entry = repo.get_history(ticker) or {}
                rank_input = build_unified_rank_input(forced_val, history=hist_entry)
                rank_input["dy_real"] = live_f["dy_real"]
                forced_unified_rank = _calc_unified_rank(rank_input)
                quad_in_f = {
                    "current_year_status": curr_yr_f.get("status"),
                    "zone":                live_f["zone"],
                    "margin_of_safety":    (forced_val.get("dcf") or {}).get("margin_of_safety"),
                    "convergence_score":   (forced_val.get("convergence") or {}).get("score"),
                    "price_now":           preco_atual,
                }
                forced_quadrant, forced_priority = classify_entry_quadrant(quad_in_f, swing_entry=sw_entry)
            position = {
                "ticker":               ticker,
                "archetype":            forced_val.get("archetype")                                if forced_val else None,
                "qtd":                  qtd,
                "preco_medio":          round(preco_medio, 2),
                "preco_atual":          round(preco_atual, 2)   if preco_atual  is not None else None,
                "total_investido":      round(total_inv, 2),
                "valor_atual":          round(valor_atual, 2),
                "retorno":              round(retorno_rs, 2),
                "retorno_pct":          round(retorno_pct, 2)   if retorno_pct  is not None else None,
                "dy_on_cost":           dy_on_cost_f,
                "zone":                 live_f["zone"]                                             if forced_val else None,
                "quadrant":             forced_quadrant,
                "entry_priority":       forced_priority,
                "ias_score":            (sw_entry or {}).get("ias_score"),
                "swing_trend":          (sw_entry or {}).get("trend"),
                "swing_setup":          (sw_entry or {}).get("setup_type") if (sw_entry or {}).get("is_setup") else None,
                "swing_grade":          (sw_entry or {}).get("grade") if (sw_entry or {}).get("is_setup") else None,
                "veto_ano_corrente":    bool(forced_val.get("veto_ano_corrente"))                  if forced_val else False,
                "current_year_status":  curr_yr_f.get("status"),
                "current_year_state":   curr_yr_f.get("state"),
                "current_year_label":   curr_yr_f.get("period_label"),
                "current_year_yoy_pct": curr_yr_f.get("lucro_ytd_yoy_pct"),
                "rank":                 forced_val.get("rank")                                     if forced_val else None,
                "rank_max":             forced_val.get("rank_max")                                 if forced_val else None,
                "weighted_score":       (forced_val.get("weighted_score") or {}).get("score")      if forced_val else None,
                "piotroski_score":      (forced_val.get("piotroski") or {}).get("score")           if forced_val else None,
                "piotroski_label":      (forced_val.get("piotroski") or {}).get("label")           if forced_val else None,
                "buffett_moat_score":   (forced_val.get("buffett_moat") or {}).get("score")        if forced_val else None,
                "buffett_moat_label":   (forced_val.get("buffett_moat") or {}).get("label")        if forced_val else None,
                "fcf_lucro_ratio":      ((forced_val.get("buffett_moat") or {}).get("cashflow_values") or {}).get("fcf_lucro_ratio") if forced_val else None,
                "dy_real":              live_f["dy_real"]                                          if forced_val else None,
                "p_now_p_min":          live_f["p_now_p_min"]                                      if forced_val else None,
                "gain_pct":             live_f["gain_pct"]                                         if forced_val else None,
                "price_target_6pct":    forced_val.get("price_target_6pct")                        if forced_val else None,
                "intrinsic_value":      (forced_val.get("dcf") or {}).get("intrinsic_value")       if forced_val else None,
                "margin_of_safety":     (forced_val.get("dcf") or {}).get("margin_of_safety")      if forced_val else None,
                "avg_dividends_5y":     round(avg_div_f, 4) if (forced_val and avg_div_f) else None,
                "dividend_sustainable": round(div_sust_f, 4) if (forced_val and div_sust_f is not None) else None,
                "recommendation":       "FORA_CRITERIOS",
                "unified_rank":         forced_unified_rank,
            }

        position["price_unavailable"] = ticker in price_unavailable
        position["brokers"] = consolidated[ticker]["brokers"]
        position["div_ytd"] = div_ytd.get(ticker)
        positions.append(position)
        total_investido += total_inv
        total_atual     += valor_atual  # já recalculado com preço do cache

    # ── FIIs — buscar dividendos últimos 12 meses com cache de 6h ────
    fii_div_sums = dividend_service.rolling_12m_paid_many([f[0] for f in fii_list])

    # ── FIIs — posições simplificadas ────────────────────────────────
    fii_positions       = []
    fii_total_investido = 0.0
    fii_total_atual     = 0.0

    for (ticker, qtd, preco_medio, total_inv, retorno) in fii_list:
        preco_atual = prices_cache.get(ticker)
        if preco_atual and preco_atual > 0:
            valor_atual = preco_atual * qtd
        else:
            valor_atual = total_inv + retorno
            preco_atual = (valor_atual / qtd) if qtd else None

        retorno_rs  = valor_atual - total_inv
        retorno_pct = ((retorno_rs / total_inv) * 100) if total_inv else None

        div_sum12 = fii_div_sums.get(ticker)
        dy_real   = round((div_sum12 / preco_atual) * 100, 2) if (div_sum12 and preco_atual) else None
        dy_on_cost = round((div_sum12 / preco_medio) * 100, 2) if (div_sum12 and preco_medio) else None

        fii_positions.append({
            "ticker":          ticker,
            "qtd":             qtd,
            "preco_medio":     round(preco_medio, 2),
            "preco_atual":     round(preco_atual, 2) if preco_atual is not None else None,
            "total_investido": round(total_inv, 2),
            "valor_atual":     round(valor_atual, 2),
            "retorno":         round(retorno_rs, 2),
            "retorno_pct":     round(retorno_pct, 2) if retorno_pct is not None else None,
            "dy_real":         dy_real,
            "dy_on_cost":      dy_on_cost,
            "dividends_sum_12m": round(div_sum12, 4) if div_sum12 else None,
            "price_unavailable": ticker in price_unavailable,
            "brokers":         consolidated[ticker]["brokers"],
        })
        fii_total_investido += total_inv
        fii_total_atual     += valor_atual

    # ── Summary combinado (ações + FIIs) ─────────────────────────
    grand_investido   = total_investido + fii_total_investido
    grand_atual       = total_atual + fii_total_atual
    grand_retorno     = grand_atual - grand_investido
    grand_retorno_pct = ((grand_retorno / grand_investido) * 100) if grand_investido else 0.0

    summary = {
        "total_investido":   round(grand_investido, 2),
        "total_atual":       round(grand_atual, 2),
        "retorno_total":     round(grand_retorno, 2),
        "retorno_total_pct": round(grand_retorno_pct, 2),
        "count":             len(positions) + len(fii_positions),
    }

    acoes_retorno     = total_atual - total_investido
    acoes_retorno_pct = ((acoes_retorno / total_investido) * 100) if total_investido else 0.0
    acoes_summary = {
        "total_investido":   round(total_investido, 2),
        "total_atual":       round(total_atual, 2),
        "retorno_total":     round(acoes_retorno, 2),
        "retorno_total_pct": round(acoes_retorno_pct, 2),
        "count":             len(positions),
    }

    fii_retorno     = fii_total_atual - fii_total_investido
    fii_retorno_pct = ((fii_retorno / fii_total_investido) * 100) if fii_total_investido else 0.0
    fiis_summary = {
        "total_investido":   round(fii_total_investido, 2),
        "total_atual":       round(fii_total_atual, 2),
        "retorno_total":     round(fii_retorno, 2),
        "retorno_total_pct": round(fii_retorno_pct, 2),
        "count":             len(fii_positions),
    }

    return {
        "summary":       summary,
        "acoes_summary": acoes_summary,
        "positions":     positions,
        "fiis":          fii_positions,
        "fiis_summary":  fiis_summary,
        "known_brokers": known_brokers,
    }
