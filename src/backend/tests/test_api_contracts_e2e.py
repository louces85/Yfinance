"""
Testes E2E de contratos HTTP Flask, exportação fria SQLite e invariantes estáticas da UI Vanilla (Etapa 6).
Compatível com Python 3.8+ e 100% isolado em tmp_path (zero acesso à rede ou aos JSONs reais).
"""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from typing import Dict

import pytest

import api_server
from repositories import stock_repository as repo


FRONTEND_HTML = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "frontend",
    "index.html",
)


def _isolate_repo_paths(monkeypatch, tmp_path) -> Dict[str, str]:
    new_paths: Dict[str, str] = {}
    for key, orig_path in repo.PATHS.items():
        rel_name = os.path.basename(orig_path)
        if key == "stocks_seed":
            seed_dir = tmp_path / "seed_stocks"
            seed_dir.mkdir(parents=True, exist_ok=True)
            p = seed_dir / rel_name
            p.write_text("PETR4\nBBAS3\n", encoding="utf-8")
            new_paths[key] = str(p)
        else:
            new_paths[key] = str(tmp_path / rel_name)
    monkeypatch.setattr(repo, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(repo, "PATHS", new_paths)
    return new_paths


def test_frontend_html_column_budget_strictly_17_and_18():
    """Garante orçamento estrito de 17 colunas no Screening e 18 na Carteira, além de sintaxe JS válida."""
    with open(FRONTEND_HTML, "r", encoding="utf-8") as fh:
        html = fh.read()

    m_main = re.search(
        r'<table[^>]*id="mainTable"[^>]*>.*?<thead>(.*?)</thead>',
        html,
        flags=re.S,
    )
    assert m_main is not None, "#mainTable thead não encontrado em index.html"
    main_ths = re.findall(r"<th\b[^>]*>", m_main.group(1))
    assert len(main_ths) == 17, "Screening (#mainTable) deve ter estritamente 17 colunas"

    main_thead_raw = m_main.group(1)
    assert 'data-col="ias_score"' in main_thead_raw
    assert 'data-col="current_year_yoy_pct"' in main_thead_raw
    assert 'data-col="zone"' in main_thead_raw

    m_port = re.search(
        r'<table[^>]*id="portfolioTable"[^>]*>.*?<thead>(.*?)</thead>',
        html,
        flags=re.S,
    )
    assert m_port is not None, "#portfolioTable thead não encontrado em index.html"
    port_ths = re.findall(r"<th\b[^>]*>", m_port.group(1))
    assert len(port_ths) == 18, "Carteira (#portfolioTable) deve ter estritamente 18 colunas"

    # Funções estruturais obrigatórias da Etapa 6
    for required_symbol in (
        "id=\"vaultExportBtn\"",
        "function _renderBazinTargetCell",
        "function _renderIasCell",
        "function _renderPulseCell",
        "function getFlagLabels",
        "function getPiotroskiLabels",
        "function getMoatLabels",
        "function renderPositionPlan",
        "function switchModalFinTab",
    ):
        assert required_symbol in html, "Símbolo obrigatório ausente em index.html: %s" % required_symbol

    # Se Node.js estiver disponível no ambiente, valida a sintaxe de todo o JS inline
    node_bin = shutil.which("node")
    if node_bin:
        scripts = re.findall(r"<script(?![^>]*src=)[^>]*>(.*?)</script>", html, flags=re.S)
        assert scripts, "Nenhum bloco <script> inline encontrado"
        fd, js_tmp = tempfile.mkstemp(suffix=".js")
        os.close(fd)
        try:
            with open(js_tmp, "w", encoding="utf-8") as jf:
                jf.write("\n".join(scripts))
            proc = subprocess.run([node_bin, "--check", js_tmp], capture_output=True, text=True)
            assert proc.returncode == 0, "Erro de sintaxe JS em index.html: %s" % proc.stderr
        finally:
            if os.path.exists(js_tmp):
                os.remove(js_tmp)


def test_api_decision_and_valuation_and_financials_and_portfolio_contracts(monkeypatch, tmp_path):
    """Valida os contratos HTTP Flask de /api/decision, /api/valuation/<t>, /api/financials/<t>, /api/portfolio e /api/market."""
    new_paths = _isolate_repo_paths(monkeypatch, tmp_path)

    # Seed indicadores
    with open(new_paths["indicators"], "w", encoding="utf-8") as f:
        json.dump(
            [
                {
                    "ticker": "PETR4",
                    "companyname": "PETROBRAS",
                    "sector": "Petróleo, Gás e Biocombustíveis",
                    "subsetor": "Petróleo, Gás e Biocombustíveis",
                    "segmento": "Exploração, Refino e Distribuição",
                    "p_l": 5.2,
                    "p_vp": 1.1,
                    "vpa": 36.0,
                    "lpa": 7.8,
                    "roe": 22.0,
                    "roic": 16.0,
                    "liquidezmediadiaria": 950000000.0,
                }
            ],
            f,
        )

    # Seed preços ao vivo (testa paridade live sobre valuation persistido com preço antigo)
    repo.save_prices_batch({"PETR4": 41.50})

    # Seed histórico e demonstrativos anuais + trimestrais
    repo.save_history(
        "PETR4",
        {
            "price_min_6m": 34.00,
            "price_max_6m": 44.00,
            "avg_dividends_5y": 4.50,
            "dividends_sum_12m": 4.20,
            "dividends_per_year": {"2022": 6.0, "2023": 4.5, "2024": 4.1, "2025": 4.2},
            "net_income_per_year": {"2023": 1.2e11, "2024": 0.9e11, "2025": 1.05e11},
            "dividend_growing": True,
            "buffett_cashflow": {
                "cashflow_available": True,
                "fcf": 1.1e11,
                "owner_earnings": 1.0e11,
                "fcf_positivo": True,
                "owner_earnings_positivo": True,
                "fcf_quality_ok": True,
                "fcf_lucro_ratio": 1.05,
            },
        },
    )
    repo.save_financials(
        "PETR4",
        {
            "dre": {
                "receita_liquida": {"2024": 4.9e11, "2025": 5.1e11, "ttm": 5.2e11},
                "ebit": {"2024": 1.6e11, "2025": 1.8e11, "ttm": 1.9e11},
                "ebitda": {"2024": 2.2e11, "2025": 2.4e11, "ttm": 2.5e11},
                "ebitda_saneado": {"2024": 2.2e11, "2025": 2.4e11, "ttm": 2.5e11},
                "lucro_liquido": {"2024": 0.90e11, "2025": 1.05e11, "ttm": 1.15e11},
                "roe": {"2024": 20.0, "2025": 22.0, "ttm": 23.0},
            },
            "balanco": {"patrimonio_liquido": {"2024": 3.8e11, "2025": 4.0e11}},
            "fluxo_caixa": {"fco": {"2024": 1.8e11, "2025": 2.0e11}},
            "trimestral": {
                "quarters": ["2T2026", "1T2026", "2T2025", "1T2025"],
                "dre": {
                    "lucro_liquido": {
                        "1T2025": 2.4e10,
                        "2T2025": 2.5e10,
                        "1T2026": 2.9e10,
                        "2T2026": 3.1e10,
                    }
                },
            },
        },
    )

    # Seed valuation completo + swing EOD + decision_stocks + market + macro
    repo.save_valuation(
        "PETR4",
        {
            "ticker": "PETR4",
            "archetype": "CICLICAS_COMMODITIES",
            "is_best": False,
            "price_now": 38.00,
            "price_min_6m": 34.00,
            "price_max_6m": 44.00,
            "avg_dividends_5y": 4.50,
            "dividend_sustainable": 4.20,
            "dy_12m": 11.05,
            "dy_real": 11.05,
            "price_target_6pct": 70.00,
            "price_target_8pct": 52.50,
            "price_target_5pct": 84.00,
            "zone": "COMPRA_FORTE",
            "payout": 45.0,
            "rank": 16,
            "rank_max": 21,
            "weighted_score": {"score": 78.5},
            "piotroski": {"score": 8, "score_max": 9, "label": "FORTE", "flags": {"p1_lucro_positivo": True}},
            "buffett_moat": {
                "score": 7.5,
                "score_max": 10,
                "label": "FORTE",
                "flags": {"moat_roe": True},
                "cashflow_values": {"fcf_lucro_ratio": 1.05},
            },
            "indicators": {
                "p_l": 5.2,
                "p_vp": 1.1,
                "vpa": 36.0,
                "lpa": 7.8,
                "lpa_econ": 7.8,
                "vpa_econ": 36.0,
                "sector": "Petróleo, Gás e Biocombustíveis",
                "segmento": "Exploração, Refino e Distribuição",
            },
            "flags": {"roe_ok": True, "dy_ok": True},
            "fair_value_band": {
                "floor": 58.00,
                "base": 72.00,
                "ceiling": 86.00,
                "model": "MID_CYCLE_NOPAT_7Y_REAL",
                "ke_real_pct": 11.4,
            },
            "dcf": {
                "intrinsic_value": 72.00,
                "margin_of_safety": 47.2,
                "model": "MID_CYCLE_NOPAT_7Y_REAL",
            },
            "reverse_dcf": {
                "g_implied_real_pct": -6.2,
                "g_benchmark_real_pct": 2.0,
                "mode": "NOPAT",
            },
            "convergence": {
                "score": 3,
                "max_score": 3,
                "pillars": {
                    "renda_sustentavel": True,
                    "intrinseco_mos_e_g": True,
                    "relativo_pos_ir": True,
                },
            },
            "current_year": {
                "status": "FORTE",
                "state": "EXPANDINDO",
                "period_label": "6M26",
                "lucro_ytd_yoy_pct": 22.4,
            },
        },
    )
    repo.save_swing_data(
        [
            {
                "ticker": "PETR4",
                "price": 41.50,
                "trend": "ALTA",
                "is_setup": True,
                "setup_type": "PULLBACK",
                "grade": "A",
                "ma20": 40.20,
                "ma50": 39.10,
                "ma20_rising": True,
                "macd_hist": 0.15,
                "atr_weekly": 1.80,
                "ias_score": 68.0,
                "ias_components": {"udvr": 22.0, "obv": 24.0, "cmf": 12.0, "atr_contraction": 10.0},
            }
        ]
    )
    repo.save_decision_stocks(
        [
            {
                "ticker": "PETR4",
                "archetype": "CICLICAS_COMMODITIES",
                "price_now": 41.50,
                "dy_real": 10.12,
                "price_target_6pct": 70.00,
                "intrinsic_value": 72.00,
                "fair_floor": 58.00,
                "fair_ceiling": 86.00,
                "convergence_score": 3,
                "ias_score": 68.0,
                "quadrant": "Q3_GATILHO_IDEAL",
                "entry_priority": 1,
                "current_year_status": "FORTE",
                "current_year_label": "6M26",
                "current_year_yoy_pct": 22.4,
                "is_canonical_class": True,
                "sibling_classes": [{"ticker": "PETR3", "price_now": 44.10, "dy_real": 9.52}],
                "zone": "COMPRA_FORTE",
                "unified_rank": 82.0,
            }
        ]
    )
    repo.save_market_data({"last_updated": "2026-12-22T12:00:00", "data": {"IBOV": {"price": 140000.0, "change_pct": 0.9}}})
    repo.save_macro_context({"selic": 0.1425, "ipca_12m": 0.044, "rf_ntnb_real": 0.068, "rf_source": "tesouro_ntnb"})

    monkeypatch.setattr(api_server.portfolio_service, "_consolidated", lambda: {"PETR4": {"qtd": 100, "preco_medio": 35.0, "total_inv": 3500.0, "retorno": 650.0}})
    monkeypatch.setattr(
        api_server.portfolio_service,
        "load",
        lambda: {
            "positions": [{"ticker": "PETR4", "qtd": 100, "quadrant": "Q3_GATILHO_IDEAL", "dividend_sustainable": 4.20}],
            "fiis": [],
            "summary": {"count": 1, "total_investido": 3500.0, "total_atual": 4150.0, "retorno_total": 650.0, "retorno_total_pct": 18.57},
            "acoes_summary": {"count": 1, "total_investido": 3500.0, "total_atual": 4150.0, "retorno_total": 650.0, "retorno_total_pct": 18.57},
            "fiis_summary": {"count": 0, "total_investido": 0.0, "total_atual": 0.0, "retorno_total": 0.0, "retorno_total_pct": 0.0},
            "known_brokers": ["CLEAR"],
        },
    )
    monkeypatch.setattr(api_server.darf_service, "current_month", lambda: {"total_sales": 2500.0, "limit": 20000.0})

    client = api_server.app.test_client()

    # 1. /api/decision
    r_dec = client.get("/api/decision")
    assert r_dec.status_code == 200
    dec_json = r_dec.get_json()
    assert len(dec_json["stocks"]) == 1
    st0 = dec_json["stocks"][0]
    assert st0["quadrant"] == "Q3_GATILHO_IDEAL"
    assert st0["ias_score"] == 68.0
    assert st0["is_canonical_class"] is True
    assert st0["price_unavailable"] is False

    # 2. /api/valuation/PETR4 (verifica recálculo ao vivo com price_now = 41.50 + position_plan)
    r_val = client.get("/api/valuation/PETR4")
    assert r_val.status_code == 200
    val_json = r_val.get_json()
    assert val_json["price_now"] == pytest.approx(41.50)
    assert val_json["fair_value_band"]["base"] == pytest.approx(72.00)
    assert val_json["quadrant"] == "Q3_GATILHO_IDEAL"
    assert val_json["ias_score"] == pytest.approx(68.0)
    assert "position_plan" in val_json
    assert len(val_json["position_plan"]["tranches"]) == 3
    assert val_json["position_plan"]["darf_guard"]["exempt_remaining_brl"] == pytest.approx(17500.0)

    # 3. /api/financials/PETR4
    r_fin = client.get("/api/financials/PETR4")
    assert r_fin.status_code == 200
    fin_json = r_fin.get_json()
    assert fin_json["ticker"] == "PETR4"
    assert "1T2026" in fin_json["trimestral"]["quarters"]
    assert fin_json["current_year"]["status"] == "FORTE"
    assert fin_json["current_year"]["period_label"] == "6M26"

    # 4. /api/portfolio
    r_port = client.get("/api/portfolio")
    assert r_port.status_code == 200
    port_json = r_port.get_json()
    assert port_json["positions"][0]["quadrant"] == "Q3_GATILHO_IDEAL"
    assert port_json["positions"][0]["dividend_sustainable"] == pytest.approx(4.20)

    # 5. /api/market
    r_mkt = client.get("/api/market")
    assert r_mkt.status_code == 200
    mkt_json = r_mkt.get_json()
    assert "IBOV" in mkt_json["data"]
    assert mkt_json["macro"]["rf_ntnb_real"] == pytest.approx(0.068)


def test_backup_export_endpoint_returns_valid_sqlite_header(monkeypatch, tmp_path):
    """Chama GET /api/backup/export e valida cabeçalho SQLite 3 + tabelas populadas."""
    _isolate_repo_paths(monkeypatch, tmp_path)
    repo.save_history(
        "BBAS3",
        {
            "dividends_per_year": {"2024": 2.40, "2025": 2.10},
            "net_income_per_year": {"2024": 3.5e10, "2025": 3.1e10},
        },
    )
    repo.save_financials(
        "BBAS3",
        {
            "dre": {"lucro_liquido": {"2024": 3.5e10, "2025": 3.1e10, "ttm": 2.8e10}},
            "trimestral": {
                "quarters": ["1T2026"],
                "dre": {"lucro_liquido": {"1T2026": 6.8e9}},
            },
        },
    )

    client = api_server.app.test_client()
    resp = client.get("/api/backup/export")
    assert resp.status_code == 200
    raw = resp.data
    assert raw[:16] == b"SQLite format 3\x00"

    db_check = tmp_path / "downloaded_vault.sqlite"
    db_check.write_bytes(raw)
    conn = sqlite3.connect(str(db_check))
    try:
        cur = conn.cursor()
        tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert {"vault_meta", "json_blobs", "financial_facts", "dividend_facts"}.issubset(tables)
        n_div = cur.execute("SELECT COUNT(*) FROM dividend_facts WHERE ticker='BBAS3'").fetchone()[0]
        n_fin = cur.execute("SELECT COUNT(*) FROM financial_facts WHERE ticker='BBAS3'").fetchone()[0]
        assert n_div == 2
        assert n_fin >= 4
    finally:
        conn.close()
