"""
Suíte dedicada à Etapa 3:
  1. Partição exaustiva dos 5 Arquétipos Setoriais (zero industrial com PL < 0 virando banco)
  2. Invariância estrita de preço (`dVI/dPrice == 0.0`) nos 5 motores setoriais
  3. Ponte Algébrica `EV -> Controlador -> Ação/Unit` (`KLBN11 == 5*KLBN4`, `SHUL4` imune a `SHUL3`,
     resgate estatutário `TFCO4` via `k_charter`, não-zeramento de `GOAU4` via `phi_ctrl`)
  4. Bazin Sustentável (`VULC3`/`UNIP6`/`GRND3` truncados e guarda `BBAS3` de deterioração presente)
  5. Identidade Clean-Surplus (`PV == OE_maint / Ke` quando `ROIC_real == Ke_real`) e `ROIC_real <= Ke_real`
  6. Monotonicidade estrita do Reverse DCF em `[-0.30, +0.40]` sem falsa saturação abaixo de P/L 8x
  7. Equidade setorial `BEST` nos Scores/BRank e paridade ao vivo entre `/api/decision`, `/api/portfolio` e `/api/valuation/<t>`
"""

import pytest

import api_server
from repositories import stock_repository as repo
from services import decision_service
from services import portfolio_service
from services import valuation_calculator
from services import valuation_engines


# ---------------------------------------------------------------------------
# 1. Partição exaustiva dos 5 arquétipos setoriais
# ---------------------------------------------------------------------------

def test_archetype_partition_exhaustive_no_financial_falls_into_compounders():
    sectors = repo.get_all_sectors()
    inds = {i["ticker"]: i for i in repo.get_all_indicators()}
    fins = repo.get_all_financials()

    expected = {
        "ITUB4":  "FIN_BANCOS_SEG",
        "BBAS3":  "FIN_BANCOS_SEG",
        "CSAB4":  "FIN_BANCOS_SEG",
        "BRGE11": "FIN_BANCOS_SEG",
        "PSSA3":  "FIN_BANCOS_SEG",
        "BBSE3":  "FIN_FEE_HOLDING",
        "CXSE3":  "FIN_FEE_HOLDING",
        "ITSA4":  "FIN_FEE_HOLDING",
        "B3SA3":  "FIN_FEE_HOLDING",
        "BRAP4":  "FIN_FEE_HOLDING",
        "TAEE11": "UTILITIES_CONCESSOES",
        "SBSP3":  "UTILITIES_CONCESSOES",
        "TIMS3":  "UTILITIES_CONCESSOES",
        "VIVT3":  "UTILITIES_CONCESSOES",
        "VALE3":  "CICLICAS_COMMODITIES",
        "PETR4":  "CICLICAS_COMMODITIES",
        "GOAU4":  "CICLICAS_COMMODITIES",
        "CURY3":  "CICLICAS_COMMODITIES",
        "WEGE3":  "COMPOUNDERS_GERAL",
        "ALOS3":  "COMPOUNDERS_GERAL",
        "VULC3":  "COMPOUNDERS_GERAL",
    }

    for ticker, exp_arq in expected.items():
        got = valuation_calculator.classify_sector_archetype(
            sectors.get(ticker, {}),
            inds.get(ticker, {}),
            fins.get(ticker),
        )
        assert got == exp_arq, "%s classificou como %s (esperado %s)" % (ticker, got, exp_arq)

    # Empresa industrial insolvente com PL negativo (pl_ativo = -0.30) JAMAIS pode virar banco!
    insolvent_ind = {
        "ticker": "FAKE3",
        "sectorname": "Bens Industriais",
        "subsectorname": "Máquinas e Equipamentos",
        "segmentname": "Máq. e Equip. Industriais",
        "pl_ativo": -0.30,
        "vpa": -4.50,
    }
    assert valuation_calculator.classify_sector_archetype({}, insolvent_ind, None) == "COMPOUNDERS_GERAL"

    # Garante cobertura fechada nos 617 ativos reais de all_indicators.json
    valid_set = {
        "FIN_BANCOS_SEG",
        "FIN_FEE_HOLDING",
        "UTILITIES_CONCESSOES",
        "CICLICAS_COMMODITIES",
        "COMPOUNDERS_GERAL",
    }
    for t, ind in inds.items():
        arq = valuation_calculator.classify_sector_archetype(sectors.get(t, {}), ind, fins.get(t))
        assert arq in valid_set


# ---------------------------------------------------------------------------
# 2. Invariância estrita a price_now nos 5 motores
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("ticker", ["ITUB4", "BBSE3", "TAEE11", "VALE3", "WEGE3"])
def test_intrinsic_value_strictly_price_invariant_all_5_motors(monkeypatch, ticker):
    base_price = repo.get_price(ticker) or 30.0

    monkeypatch.setattr(repo, "get_price", lambda t: base_price * 0.50)
    val_low = valuation_calculator.calculate(ticker, force=True)

    monkeypatch.setattr(repo, "get_price", lambda t: base_price * 2.00)
    val_high = valuation_calculator.calculate(ticker, force=True)

    assert val_low is not None and val_high is not None
    vi_low = val_low["dcf"]["intrinsic_value"]
    vi_high = val_high["dcf"]["intrinsic_value"]
    assert vi_low is not None and vi_low > 0
    assert abs(vi_low - vi_high) == 0.0
    assert val_low["fair_value_band"]["floor"] == val_high["fair_value_band"]["floor"]
    assert val_low["fair_value_band"]["ceiling"] == val_high["fair_value_band"]["ceiling"]
    # Enquanto VI é invariante, Margin of Safety reage monotonicamente ao preço!
    assert val_low["dcf"]["margin_of_safety"] > val_high["dcf"]["margin_of_safety"]


# ---------------------------------------------------------------------------
# 3. Ponte EV -> Controlador -> Ação/Unit (`KLBN11`, `SHUL4`, `TFCO4`, `GOAU4`)
# ---------------------------------------------------------------------------

def test_equity_bridge_immune_to_on_pn_spread_and_units_and_tfco4_and_goau4():
    inds = {i["ticker"]: i for i in repo.get_all_indicators()}
    fins = repo.get_all_financials()

    # Paridade automática de Unit KLBN11 == 5 * KLBN4 (~1% tolerância de arredondamento de 2 casas no SI)
    val_k11 = valuation_calculator.calculate("KLBN11", force=True)
    val_k4 = valuation_calculator.calculate("KLBN4", force=True)
    ratio_vi = val_k11["dcf"]["intrinsic_value"] / val_k4["dcf"]["intrinsic_value"]
    assert 4.85 <= ratio_vi <= 5.15

    # SHUL4: N_eq deve permanecer idêntico mesmo se a ordinária ilíquida SHUL3 triplicar valormercado
    shul4_ind = dict(inds["SHUL4"])
    shul4_fin = fins.get("SHUL4")
    b1 = valuation_engines.compute_equity_bridge("SHUL4", shul4_ind, shul4_fin, issuer_class_count=2)
    shul4_distorted = dict(shul4_ind, valormercado=(shul4_ind["valormercado"] or 1e9) * 3.5)
    b2 = valuation_engines.compute_equity_bridge("SHUL4", shul4_distorted, shul4_fin, issuer_class_count=2)
    assert abs(b1["n_eq"] - b2["n_eq"]) < 1e-6

    # TFCO4: classe única listada c/ supervoto econômico não listado -> k_charter > 1.25
    tfco_b = valuation_engines.compute_equity_bridge("TFCO4", inds["TFCO4"], fins.get("TFCO4"), issuer_class_count=1)
    assert tfco_b["k_charter"] > 1.25
    assert tfco_b["lpa_econ"] > (inds["TFCO4"]["lpa"] * 4.0)

    # GOAU4: PNC de ~64,5% não pode zerar o patrimônio nem o valor intrínseco da holding
    val_goau = valuation_calculator.calculate("GOAU4", force=True)
    assert 0.25 <= val_goau["fair_value_band"]["ctrl_share"] <= 0.50
    assert val_goau["dcf"]["intrinsic_value"] > 8.0


# ---------------------------------------------------------------------------
# 4. Bazin Sustentável (corte de reservas + guarda BBAS3)
# ---------------------------------------------------------------------------

def test_bazin_sustainable_cuts_vulc3_unip6_and_applies_bbas3_deterioration_guard():
    for t, old_inflated in [("VULC3", 46.83), ("UNIP6", 140.40), ("GRND3", 17.55)]:
        v = valuation_calculator.calculate(t, force=True)
        assert v is not None
        assert v["price_target_6pct"] < old_inflated * 0.65, "%s continuou inflado: %s" % (t, v["price_target_6pct"])

    # Guarda de deterioração presente em BBAS3 (ROE ttm ~8% < 0.80 * mediana histórica ~17%)
    v_bbas = valuation_calculator.calculate("BBAS3", force=True)
    assert v_bbas["bazin_deteriorating"] is True
    assert v_bbas["price_target_6pct"] < 20.0  # antes era R$ 28,50 com dividendo passado


# ---------------------------------------------------------------------------
# 5. Identidade Clean-Surplus e ROIC_real <= Ke_real
# ---------------------------------------------------------------------------

def test_compounders_clean_surplus_identity_and_low_roic_positive_vi():
    ke = 0.11
    oe = 2.50
    # Quando R_reinv == Ke, o modelo Clean-Surplus deve satisfazer PV == E1 / Ke exato!
    pv_eq = valuation_engines._clean_surplus_2stage_pv(
        e1=oe, ke_real=ke, r_reinv_real=ke, g1=0.06, moat_label="FORTE"
    )
    assert abs(pv_eq - (oe / ke)) < 1e-9

    # Quando ROIC_real <= Ke_real (ex.: ALOS3), VI permanece positivo (E1 / Ke > 0) com g=0
    val_alos = valuation_calculator.calculate("ALOS3", force=True)
    assert val_alos is not None
    assert val_alos["dcf"]["intrinsic_value"] > 0
    assert val_alos["dcf"]["g1_pct"] == 0.0


# ---------------------------------------------------------------------------
# 6. Reverse DCF estritamente monótono em [-0.30, +0.40] e BBAS3 sem saturação falsa
# ---------------------------------------------------------------------------

def test_reverse_dcf_strictly_monotonic_no_false_saturation_below_pl_8():
    gs = [-0.30 + i * 0.005 for i in range(141)]
    pvs = [valuation_engines._pv_reverse_curve(g, 2.74, 0.1124, 0.14) for g in gs]
    for i in range(len(pvs) - 1):
        assert pvs[i + 1] > pvs[i], "Quebra de monotonicidade em g=%.3f" % gs[i]

    val_bbas = valuation_calculator.calculate("BBAS3", force=True)
    live_bbas = valuation_calculator.refresh_live_valuation_metrics(val_bbas, 14.96)
    rdcf = live_bbas["reverse_dcf"]
    assert rdcf is not None
    assert rdcf["clamped"] is None
    assert -12.5 <= rdcf["g_implied_real_pct"] <= -7.0


# ---------------------------------------------------------------------------
# 7. Equidade setorial BEST e paridade ao vivo nos 3 endpoints
# ---------------------------------------------------------------------------

def test_best_sector_equity_in_scores_and_brank_and_live_parity(monkeypatch):
    for t in ["ITUB4", "BBSE3", "TAEE11"]:
        v = valuation_calculator.calculate(t, force=True)
        assert v is not None
        assert v["piotroski"]["score"] >= 6, "%s piotroski=%s" % (t, v["piotroski"])
        assert v["buffett_moat"]["score"] >= 6.0, "%s moat=%s" % (t, v["buffett_moat"])

    # Paridade exata de métricas ao vivo entre decision_service, portfolio_service e GET /api/valuation/<t>
    val_itub = valuation_calculator.calculate("ITUB4", force=True)
    hist_itub = repo.get_history("ITUB4")
    sectors = repo.get_all_sectors()
    test_price = 37.45

    dec_entry = decision_service._build_entry("ITUB4", test_price, val_itub, hist_itub, sectors)
    port_live = portfolio_service._refresh_price_derived(val_itub, test_price)

    monkeypatch.setattr(repo, "get_valuation", lambda t: val_itub)
    monkeypatch.setattr(repo, "get_price", lambda t: test_price)
    monkeypatch.setattr(repo, "get_all_valuations", lambda: {"ITUB4": val_itub})

    client = api_server.app.test_client()
    resp = client.get("/api/valuation/ITUB4")
    assert resp.status_code == 200
    api_val = resp.get_json()

    assert dec_entry["dy_real"] == port_live["dy_real"] == api_val["dy_real"]
    assert dec_entry["zone"] == port_live["zone"] == api_val["zone"]
    assert dec_entry["margin_of_safety"] == api_val["dcf"]["margin_of_safety"]
    assert dec_entry["unified_rank"] == api_val["unified_rank"]
