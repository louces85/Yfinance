"""
Suíte de testes da Etapa 1: Cofre Histórico Permanente (.json.gz + SHA-256),
RLock concorrente, Smart Merge, Split Guard, Sanity Gate, b3_vault.sqlite,
validador com 3 falhas consecutivas, janela exata de 365 dias e BRank tri-state.
"""

import hashlib
import os
import threading
from datetime import datetime, timedelta
from unittest.mock import patch

import pandas as pd
import pytest

from repositories import stock_repository as repo
from services import decision_service
from services import stock_validator


@pytest.fixture
def isolated_repo(tmp_path, monkeypatch):
    seed_dir = tmp_path / "seed_stocks"
    seed_dir.mkdir()
    (seed_dir / "stocks_file_2026").write_text("BBAS3\nPETR4\nVALE3\n", encoding="utf-8")

    patched = {}
    for k in repo.PATHS:
        if k == "stocks_seed":
            patched[k] = str(seed_dir / "stocks_file_2026")
        else:
            patched[k] = str(tmp_path / os.path.basename(repo.PATHS[k]))
    monkeypatch.setattr(repo, "PATHS", patched)
    return patched


def test_smart_merge_preserves_old_years_on_partial_statusinvest_failure(isolated_repo):
    initial = {
        "dre": {
            "_source": "statusinvest",
            "receita_liquida": {"2025": 1000.0, "2024": 900.0, "2016": 450.0},
            "lucro_liquido":   {"2025": 200.0,  "2024": 180.0, "2016": 80.0},
        },
        "balanco": {
            "_source": "statusinvest",
            "patrimonio_liquido": {"2025": 1500.0, "2016": 700.0},
        },
        "fluxo_caixa": {
            "_source": "statusinvest+yfinance",
            "fco": {"2025": 250.0, "2024": 210.0},
        },
    }
    repo.save_financials("BBAS3", initial)

    # Simula falha parcial: StatusInvest bloqueou DRE e Balanço ({}), mas fluxo_caixa veio
    partial_update = {
        "dre": {},
        "balanco": {},
        "fluxo_caixa": {
            "_source": "yfinance",
            "fco": {"2025": 260.0},
            "capex": {"2025": -40.0},
        },
    }
    repo.save_financials("BBAS3", partial_update)

    saved = repo.get_financials("BBAS3")
    assert saved["dre"]["receita_liquida"]["2016"] == 450.0
    assert saved["dre"]["lucro_liquido"]["2025"] == 200.0
    assert saved["balanco"]["patrimonio_liquido"]["2016"] == 700.0
    assert saved["fluxo_caixa"]["fco"]["2025"] == 260.0
    assert saved["fluxo_caixa"]["fco"]["2024"] == 210.0
    assert saved["fluxo_caixa"]["capex"]["2025"] == -40.0


def test_split_guard_replaces_series_when_uniform_ratio_detected(isolated_repo):
    old_hist = {
        "price_min_6m": 40.0,
        "price_max_6m": 56.0,
        "dividends_per_year": {"2021": 2.0, "2022": 2.4, "2023": 3.0, "2024": 3.2, "2025": 4.0},
        "net_income_per_year": {"2022": 100.0, "2023": 120.0},
    }
    repo.save_history("BBAS3", old_hist)

    # Desdobramento 1:2 -> todos os anos ajustados exatamente por 0.5
    split_hist = {
        "price_min_6m": 20.0,
        "price_max_6m": 28.0,
        "dividends_per_year": {"2022": 1.2, "2023": 1.5, "2024": 1.6, "2025": 2.0, "2026": 2.2},
        "net_income_per_year": {"2023": 120.0, "2024": 130.0},
    }
    repo.save_history("BBAS3", split_hist)

    saved = repo.get_history("BBAS3")
    assert saved["last_split_ratio"] == pytest.approx(0.5, abs=1e-4)
    # 2021 antigo não ajustado não pode permanecer misturado com a série pós-split!
    assert "2021" not in saved["dividends_per_year"]
    assert saved["dividends_per_year"]["2025"] == 2.0

    # Verifica que o snapshot pré-split foi criado
    vault_dir = repo._vault_dir_for("history")
    files = os.listdir(vault_dir)
    assert any("presplit_BBAS3" in fn for fn in files)


def test_sanity_gate_aborts_mass_wipe(isolated_repo):
    batch_ok = {
        "T%02d" % i: {"rank": 10, "price_now": 15.0 + i}
        for i in range(20)
    }
    repo.save_valuations_batch(batch_ok, replace_all=True, allow_shrink=True)
    assert len(repo.get_all_valuations()) == 20

    # Tentativa acidental de substituir 20 valuations por apenas 5 (-75% > 5%)
    shrunk = {"T00": {"rank": 10}, "T01": {"rank": 11}}
    with pytest.raises(RuntimeError, match="Sanity Gate"):
        repo.save_valuations_batch(shrunk, replace_all=True, allow_shrink=False)

    # Original intacto
    assert len(repo.get_all_valuations()) == 20


def test_corrupt_json_auto_restores_from_vault_when_snapshot_exists(isolated_repo):
    repo.save_financials("WEGE3", {
        "dre": {"receita_liquida": {"2025": 35000.0}},
        "balanco": {},
        "fluxo_caixa": {},
    })
    snap = repo.create_vault_snapshot("financials_history", tag="unit")
    assert snap and os.path.exists(snap)

    # Corrompe o arquivo principal
    fin_path = isolated_repo["financials_history"]
    with open(fin_path, "w", encoding="utf-8") as f:
        f.write("{ json quebrado sem fechamento")

    # Leitura restaura automaticamente do snapshot e move o corrompido
    recovered = repo.get_financials("WEGE3")
    assert recovered is not None
    assert recovered["dre"]["receita_liquida"]["2025"] == 35000.0
    parent_files = os.listdir(os.path.dirname(fin_path))
    assert any(".corrupt." in fn for fn in parent_files)


def test_parallel_threads_rlock_no_lost_updates(isolated_repo):
    errors = []

    def worker(idx):
        try:
            repo.save_valuation("TK%02d" % idx, {"rank": idx, "price_now": float(idx + 10)})
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    vals = repo.get_all_valuations()
    assert len(vals) == 16
    for i in range(16):
        assert vals["TK%02d" % i]["rank"] == i


def test_cold_sqlite_export_and_roundtrip_restore(isolated_repo, tmp_path):
    repo.save_financials("PETR4", {
        "dre": {"lucro_liquido": {"2025": 90000.0, "ttm": 85000.0}},
        "balanco": {"patrimonio_liquido": {"2025": 380000.0}},
        "fluxo_caixa": {"fco": {"2025": 180000.0}},
    })
    repo.save_history("PETR4", {
        "price_min_6m": 32.0,
        "price_max_6m": 41.0,
        "dividends_per_year": {"2024": 4.5, "2025": 5.2},
        "net_income_per_year": {"2025": 90000.0},
    })

    with open(isolated_repo["financials_history"], "rb") as f:
        orig_sha = hashlib.sha256(f.read()).hexdigest()

    sqlite_out = str(tmp_path / "export_test.sqlite")
    exported = repo.export_cold_vault_sqlite(sqlite_out)
    assert os.path.exists(exported)

    with open(exported, "rb") as f:
        assert f.read(16) == b"SQLite format 3\x00"

    # Remove arquivos originais e restaura do SQLite frio
    os.unlink(isolated_repo["financials_history"])
    os.unlink(isolated_repo["history"])

    restored_keys = repo.restore_cold_vault_sqlite(exported)
    assert "financials_history" in restored_keys
    assert "history" in restored_keys

    with open(isolated_repo["financials_history"], "rb") as f:
        restored_sha = hashlib.sha256(f.read()).hexdigest()
    assert restored_sha == orig_sha


def test_stock_validator_requires_3_consecutive_failures_except_delisted(isolated_repo):
    with patch.object(stock_validator, "_check_ticker_yfinance", return_value=(False, "yfinance_error")):
        r1 = stock_validator.validate_ticker("ITUB4", force=True)
        assert r1["consecutive_failures"] == 1
        assert r1["is_valid"] is True

        r2 = stock_validator.validate_ticker("ITUB4", force=True)
        assert r2["consecutive_failures"] == 2
        assert r2["is_valid"] is True

        r3 = stock_validator.validate_ticker("ITUB4", force=True)
        assert r3["consecutive_failures"] == 3
        assert r3["is_valid"] is False

    # Delisted invalida na primeira ocorrência
    with patch.object(stock_validator, "_check_ticker_yfinance", return_value=(False, "delisted")):
        rd = stock_validator.validate_ticker("OIBR3", force=True)
        assert rd["consecutive_failures"] == 1
        assert rd["is_valid"] is False


def test_dividends_sum_12m_exact_365_days_excludes_13th_month():
    now = datetime.now()
    dates = pd.DatetimeIndex([
        now - timedelta(days=380),  # 12.5 meses atrás (mesmo mês do ano anterior em alguns dias!) -> FORA
        now - timedelta(days=200),  # DENTRO
        now - timedelta(days=30),   # DENTRO
    ])
    divs = pd.Series([1.50, 0.80, 1.20], index=dates)
    cutoff = now - timedelta(days=365)
    recent = divs[divs.index >= cutoff]
    assert round(float(recent.sum()), 4) == 2.00


def test_tri_state_owner_earnings_none_does_not_penalize_brank():
    base_entry = {
        "weighted_score": 80.0,
        "buffett_moat_score": 8.0,
        "piotroski_score": 8,
        "fcf_lucro_ratio": 1.0,
        "dy_real": 8.0,
        "payout": 60.0,
    }
    rank_none = decision_service._calc_unified_rank(dict(base_entry, owner_earnings_positivo=None))
    rank_true = decision_service._calc_unified_rank(dict(base_entry, owner_earnings_positivo=True))
    rank_false = decision_service._calc_unified_rank(dict(base_entry, owner_earnings_positivo=False))

    assert rank_none == rank_true
    assert rank_false == round(rank_true * 0.85, 1)
