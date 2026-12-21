"""
Repositório central de acesso aos dados JSON e Cofre Histórico Permanente.
Todos os serviços leem e escrevem exclusivamente por aqui.
"""

import copy
import gzip
import hashlib
import json
import math
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
from datetime import datetime
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import rules

BASE_DIR  = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR  = os.path.join(BASE_DIR, "data")

PATHS = {
    "indicators":           os.path.join(DATA_DIR, "all_indicators.json"),
    "stocks_list":          os.path.join(DATA_DIR, "stocks_list.json"),
    "history":              os.path.join(DATA_DIR, "stock_history.json"),
    "prices":               os.path.join(DATA_DIR, "stock_prices.json"),
    "valuations":           os.path.join(DATA_DIR, "valuations.json"),
    "validity":             os.path.join(DATA_DIR, "stock_validity.json"),
    "monitoring_stocks":    os.path.join(DATA_DIR, "monitoring_stocks.json"),
    "decision_stocks":      os.path.join(DATA_DIR, "decision_stocks.json"),
    "financials_history":   os.path.join(DATA_DIR, "financials_history.json"),
    "market_data":          os.path.join(DATA_DIR, "market_data.json"),
    "macro_context":        os.path.join(DATA_DIR, "macro_context.json"),
    "favoritos":            os.path.join(DATA_DIR, "favoritos.json"),
    "radar":                os.path.join(DATA_DIR, "radar.json"),
    "swing":                os.path.join(DATA_DIR, "swing_data.json"),
    "swing_positions":      os.path.join(DATA_DIR, "swing_positions.json"),
    "portfolio_operations": os.path.join(DATA_DIR, "portfolio_operations.json"),
    "stocks_seed":          os.path.join(DATA_DIR, "seed_stocks", "stocks_file_2026"),
}

# Metadados gravados ao recriar stocks_list.json a partir da semente
SEED_DESCRIPTION = "Lista de tickers B3 para análise (2026)"
SEED_SOURCE      = "data/seed_stocks/stocks_file_2026"

# Locks reentrantes por caminho absoluto resolvido (segurança multi-thread Flask + Schedulers)
_LOCKS_GUARD = threading.Lock()
_FILE_LOCKS: Dict[str, threading.RLock] = {}

# Estrutura mínima dos JSONs indexados por ticker. Quando um desses arquivos
# some ou é corrompido (sem snapshot no cofre), ele é recriado vazio a partir daqui.
SKELETONS = {
    "validity": {
        "_description": (
            "Status de validade de cada ticker. Um ticker é inválido quando o yfinance ou "
            "Google Finance não conseguem mais dados consistentes (delisting, troca de ticker, "
            "suspensão). Atualizado via stock_validator.py."
        ),
        "_schema": {
            "last_updated": "ISO8601 datetime da última validação geral",
            "stocks": {
                "<TICKER>": {
                    "ticker":               "string",
                    "is_valid":             "bool - true se o ticker está ativo e com dados disponíveis",
                    "last_check":           "ISO8601 datetime da última verificação",
                    "last_valid":           "ISO8601 datetime da última vez que foi válido",
                    "check_count":          "int - total de verificações realizadas",
                    "consecutive_failures": "int - falhas consecutivas atuais (>= 3 = inválido)",
                    "validation_source":    "string - fonte usada para validar (yfinance | google_finance)",
                    "reason_invalid":       ("string | null - motivo da invalidação se is_valid=false "
                                             "(ex: 'no_data', 'delisted', 'no_price_6_months')"),
                }
            },
        },
    },
    "history": {
        "_description": (
            "Histórico de preços (mín/máx 6 meses) e dividendos (4 anos) por ticker. "
            "Atualizado semanalmente via history_fetcher.py."
        ),
        "_schema": {
            "last_updated": "ISO8601 datetime da última atualização geral",
            "stocks": {},
        },
    },
    "prices": {
        "_description": (
            "Último preço válido de cada ticker lido do Google Finance. "
            "Atualizado diariamente via price_service.py."
        ),
        "_schema": {
            "last_updated": "ISO8601 datetime da última atualização geral",
            "stocks": {
                "<TICKER>": {
                    "ticker":       "string - código do ticker (ex: BBAS3)",
                    "price_now":    "float - último preço válido lido",
                    "last_updated": "ISO8601 datetime da última leitura bem-sucedida",
                    "source":       "string - fonte do preço (google_finance)",
                    "fetch_failed": ("bool (opcional) - Google Finance e yfinance falharam na última "
                                     "tentativa; ticker provavelmente desabilitado na B3"),
                    "fetch_failed_at": "ISO8601 datetime (opcional) - quando a falha foi registrada",
                }
            },
        },
    },
    "financials_history": {
        "_description": (
            "Demonstrativos financeiros históricos por ticker: "
            "DRE + Balanço (StatusInvest, até 10 anos), "
            "Fluxo de Caixa (yfinance, até 4 anos). "
            "Atualizado via financials_fetcher.py."
        ),
    },
    "valuations": {
        "_description": (
            "Valuation calculado por ticker: preço-alvo, ranking, zonas Barsi, "
            "flags de critérios. Atualizado via valuation_calculator.py."
        ),
        "_schema": {
            "last_updated": "ISO8601 datetime da última atualização geral",
            "stocks": {},
        },
    },
}


def _lock_for(path: str) -> threading.RLock:
    """Retorna um RLock específico por caminho absoluto de arquivo."""
    abs_path = os.path.abspath(path)
    with _LOCKS_GUARD:
        lock = _FILE_LOCKS.get(abs_path)
        if lock is None:
            lock = threading.RLock()
            _FILE_LOCKS[abs_path] = lock
        return lock


def _load(path: str):
    with _lock_for(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)


def _save(path: str, data) -> None:
    """Escrita atômica sob RLock: grava em arquivo temporário e substitui com os.replace."""
    with _lock_for(path):
        _ensure_dir(path)
        dir_name = os.path.dirname(path)
        fd, tmp_path = tempfile.mkstemp(dir=dir_name, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, path)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise


def _now() -> str:
    return datetime.now().isoformat()


def _load_or_none(path: str) -> Optional[dict]:
    """Carrega um JSON e devolve o dict, ou None se o arquivo estiver ausente,
    ilegível, vazio ou com conteúdo inválido."""
    try:
        data = _load(path)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _ensure_dir(path: str) -> None:
    """Garante que o diretório do arquivo existe (necessário para o write atômico)."""
    dir_name = os.path.dirname(path)
    if dir_name and not os.path.isdir(dir_name):
        os.makedirs(dir_name, exist_ok=True)


# ---------------------------------------------------------------------------
# Cofre Histórico Permanente (Snapshots GFS .json.gz + SHA-256 + Smart Merge)
# ---------------------------------------------------------------------------

def _vault_dir_for(key: str) -> str:
    """Diretório do cofre calculado dinamicamente a partir de PATHS[key] (compatível com pytest tmp_path)."""
    base_dir = os.path.dirname(os.path.abspath(PATHS[key]))
    return os.path.join(base_dir, "backups", "vault")


def _manifest_path(vault_dir: str) -> str:
    return os.path.join(vault_dir, "manifest.json")


def _load_manifest(vault_dir: str) -> dict:
    mpath = _manifest_path(vault_dir)
    data = _load_or_none(mpath)
    if not data or not isinstance(data.get("snapshots"), list):
        return {"updated_at": _now(), "snapshots": []}
    return data


def _save_manifest(vault_dir: str, manifest: dict) -> None:
    manifest["updated_at"] = _now()
    _save(_manifest_path(vault_dir), manifest)


def _count_coverage(key: str, stocks: dict) -> int:
    """Conta células preenchidas (ticker × período) para o Sanity Gate anti-regressão."""
    if not isinstance(stocks, dict):
        return 0
    if key == "financials_history":
        total = 0
        for entry in stocks.values():
            if not isinstance(entry, dict):
                continue
            for sec in ("dre", "balanco", "fluxo_caixa"):
                sec_d = entry.get(sec)
                if not isinstance(sec_d, dict):
                    continue
                for metric, periods in sec_d.items():
                    if metric.startswith("_") or not isinstance(periods, dict):
                        continue
                    total += sum(1 for v in periods.values() if v is not None)
        return total
    if key == "history":
        total = 0
        for entry in stocks.values():
            if not isinstance(entry, dict):
                continue
            if entry.get("price_min_6m") is not None:
                total += 1
            divs = entry.get("dividends_per_year")
            if isinstance(divs, dict):
                total += sum(1 for v in divs.values() if v is not None)
            nis = entry.get("net_income_per_year")
            if isinstance(nis, dict):
                total += sum(1 for v in nis.values() if v is not None)
        return total
    return len(stocks)


def _prune_vault_gfs(key: str, vault_dir: str, manifest: dict) -> None:
    """Aplica política Grandfather-Father-Son:
      - Filho: últimos VAULT_GFS_RECENT_KEEP snapshots;
      - Pai: 1 snapshot por semana ISO nas últimas VAULT_GFS_WEEKLY_KEEP semanas;
      - Avô (IMUTÁVEL): 1 snapshot por trimestre civil (YYYY_QN) + tags explícitas permanentes.
    """
    snaps = [s for s in manifest.get("snapshots", []) if s.get("key") == key]
    others = [s for s in manifest.get("snapshots", []) if s.get("key") != key]
    if len(snaps) <= rules.VAULT_GFS_RECENT_KEEP:
        return

    snaps.sort(key=lambda s: s.get("created_at", ""), reverse=True)
    keep_files = set()

    # 1. Recentes (Filhos)
    for s in snaps[:rules.VAULT_GFS_RECENT_KEEP]:
        keep_files.add(s["filename"])

    # 2. Semanais (Pais) e Trimestrais Imutáveis (Avós)
    seen_weeks = set()
    seen_quarters = set()
    for s in snaps:
        tag = s.get("tag") or ""
        if tag in ("baseline", "immutable"):
            keep_files.add(s["filename"])
        created_str = s.get("created_at", "")
        try:
            dt = datetime.fromisoformat(created_str)
        except ValueError:
            keep_files.add(s["filename"])
            continue
        iso_year, iso_week, _ = dt.isocalendar()
        wk_key = "%04d-W%02d" % (iso_year, iso_week)
        if len(seen_weeks) < rules.VAULT_GFS_WEEKLY_KEEP and wk_key not in seen_weeks:
            seen_weeks.add(wk_key)
            keep_files.add(s["filename"])
        q_num = ((dt.month - 1) // 3) + 1
        q_key = "%04d-Q%d" % (dt.year, q_num)
        if q_key not in seen_quarters:
            seen_quarters.add(q_key)
            keep_files.add(s["filename"])

    kept_snaps = []
    for s in snaps:
        fname = s.get("filename", "")
        fpath = os.path.join(vault_dir, fname)
        if fname in keep_files:
            kept_snaps.append(s)
        else:
            try:
                if os.path.exists(fpath):
                    os.unlink(fpath)
            except OSError:
                kept_snaps.append(s)

    manifest["snapshots"] = others + kept_snaps


def create_vault_snapshot(key: str, tag: Optional[str] = None) -> Optional[str]:
    """Cria um snapshot .json.gz com verificação SHA-256 para `PATHS[key]`.
    Retorna o caminho absoluto do snapshot ou None se o arquivo não tiver dados válidos."""
    if key not in PATHS:
        return None
    src_path = PATHS[key]
    with _lock_for(src_path):
        if not os.path.exists(src_path):
            return None
        parsed = _load_or_none(src_path)
        if parsed is None:
            return None
        if key in SKELETONS:
            stocks = parsed.get("stocks")
            if not isinstance(stocks, dict) or len(stocks) == 0:
                return None

        with open(src_path, "rb") as f:
            raw_bytes = f.read()

        sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
        vault_dir = _vault_dir_for(key)
        os.makedirs(vault_dir, exist_ok=True)

        now_dt = datetime.now()
        ts = now_dt.strftime("%Y%m%d_%H%M%S_%f")
        suffix_tag = ("_" + tag) if tag else ""
        filename = "%s_%s%s.json.gz" % (key, ts, suffix_tag)
        snap_path = os.path.join(vault_dir, filename)

        compressed = gzip.compress(raw_bytes, compresslevel=6)
        fd, tmp_snap = tempfile.mkstemp(dir=vault_dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as out_f:
                out_f.write(compressed)
            os.replace(tmp_snap, snap_path)
        except Exception:
            try:
                os.unlink(tmp_snap)
            except OSError:
                pass
            raise

        manifest = _load_manifest(vault_dir)
        coverage = _count_coverage(key, parsed.get("stocks", {})) if key in SKELETONS else len(parsed)
        manifest["snapshots"].append({
            "key":          key,
            "filename":     filename,
            "sha256":       sha256_hex,
            "coverage":     coverage,
            "size_bytes":   len(compressed),
            "tag":          tag,
            "created_at":   now_dt.isoformat(),
        })
        _prune_vault_gfs(key, vault_dir, manifest)
        _save_manifest(vault_dir, manifest)
        return snap_path


def restore_latest_snapshot(key: str, backup_corrupt: bool = True) -> Optional[dict]:
    """Restaura o snapshot .json.gz íntegro mais recente de `key` validando SHA-256.
    Retorna o dict restaurado ou None se não houver snapshot válido."""
    if key not in PATHS:
        return None
    target_path = PATHS[key]
    vault_dir = _vault_dir_for(key)
    if not os.path.isdir(vault_dir):
        return None

    manifest = _load_manifest(vault_dir)
    candidates = [s for s in manifest.get("snapshots", []) if s.get("key") == key]
    candidates.sort(key=lambda s: s.get("created_at", ""), reverse=True)

    for snap in candidates:
        snap_path = os.path.join(vault_dir, snap.get("filename", ""))
        if not os.path.exists(snap_path):
            continue
        try:
            with open(snap_path, "rb") as gz_f:
                raw_bytes = gzip.decompress(gz_f.read())
            actual_sha = hashlib.sha256(raw_bytes).hexdigest()
            expected_sha = snap.get("sha256")
            if expected_sha and actual_sha != expected_sha:
                continue
            restored = json.loads(raw_bytes.decode("utf-8"))
            if not isinstance(restored, dict):
                continue
            if key in SKELETONS and not isinstance(restored.get("stocks"), dict):
                continue

            with _lock_for(target_path):
                if backup_corrupt and os.path.exists(target_path):
                    corrupt_ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                    corrupt_path = "%s.corrupt.%s" % (target_path, corrupt_ts)
                    try:
                        shutil.move(target_path, corrupt_path)
                    except OSError:
                        pass
                _save(target_path, restored)
            return restored
        except Exception:
            continue
    return None


def rebuild_ticker_file(key: str) -> dict:
    """(Re)cria vazio um dos JSONs indexados por ticker (ver SKELETONS),
    mantendo apenas os metadados de estrutura. Retorna o dict gravado."""
    with _lock_for(PATHS[key]):
        data = copy.deepcopy(SKELETONS[key])
        data["stocks"]       = {}
        data["last_updated"] = _now()

        _ensure_dir(PATHS[key])
        _save(PATHS[key], data)
        return data


def _load_ticker_file(key: str) -> dict:
    """Lê um dos JSONs indexados por ticker.
    Se o arquivo estiver ausente/corrompido, tenta primeiro restaurar o último
    snapshot válido do Cofre (.json.gz com SHA-256 conferido); somente se não
    houver snapshot (ex.: ambiente novo / testes de seed), recria vazio via SKELETONS."""
    with _lock_for(PATHS[key]):
        data = _load_or_none(PATHS[key])
        if data is None or not isinstance(data.get("stocks"), dict):
            restored = restore_latest_snapshot(key, backup_corrupt=True)
            if restored is not None:
                return restored
            data = rebuild_ticker_file(key)
        return data


# ---------------------------------------------------------------------------
# Smart Merge Incremental & Split Guard
# ---------------------------------------------------------------------------

def _has_section_metrics(sec: Optional[dict]) -> bool:
    if not isinstance(sec, dict):
        return False
    return any(not k.startswith("_") for k in sec.keys())


def merge_financials_entry(old_entry: Optional[dict], new_entry: dict) -> dict:
    """Fusão não-destrutiva por seção, métrica e período (ano / ttm / trimestre).
    Preserva anos/trimestres históricos antigos e bloqueia sobrescrita por `{}` em falhas parciais."""
    if not old_entry or not isinstance(old_entry, dict):
        return copy.deepcopy(new_entry)

    merged = copy.deepcopy(old_entry)
    for sec in ("dre", "balanco", "fluxo_caixa"):
        new_sec = new_entry.get(sec)
        if not _has_section_metrics(new_sec):
            continue
        old_sec = merged.get(sec) if isinstance(merged.get(sec), dict) else {}
        out_sec = copy.deepcopy(old_sec)
        for metric, new_periods in new_sec.items():
            if metric.startswith("_"):
                out_sec[metric] = copy.deepcopy(new_periods)
            elif isinstance(new_periods, dict):
                old_periods = out_sec.get(metric) if isinstance(out_sec.get(metric), dict) else {}
                mp = dict(old_periods)
                for period_k, val in new_periods.items():
                    if val is not None or period_k not in mp:
                        mp[period_k] = val
                out_sec[metric] = mp
            elif new_periods is not None:
                out_sec[metric] = copy.deepcopy(new_periods)
        merged[sec] = out_sec

    # Fusão dedicada da grade trimestral (Etapa 4)
    new_tri = new_entry.get("trimestral")
    if isinstance(new_tri, dict) and new_tri:
        old_tri = merged.get("trimestral") if isinstance(merged.get("trimestral"), dict) else {}
        out_tri = copy.deepcopy(old_tri)
        for meta_k, meta_v in new_tri.items():
            if meta_k not in ("quarters", "dre", "balanco", "fluxo_caixa") and meta_v is not None:
                out_tri[meta_k] = copy.deepcopy(meta_v)
        old_q = list(old_tri.get("quarters") or [])
        new_q = list(new_tri.get("quarters") or [])
        seen_q = set()
        merged_q = []
        for q in new_q + old_q:
            if q not in seen_q:
                seen_q.add(q)
                merged_q.append(q)
        if merged_q:
            def _q_sort(lbl):
                s = str(lbl)
                if len(s) >= 6 and s[1] == "T" and s[0].isdigit() and s[2:].isdigit():
                    return (int(s[2:]), int(s[0]))
                return (0, 0)
            merged_q.sort(key=_q_sort, reverse=True)
            out_tri["quarters"] = merged_q
            out_tri["last_quarter"] = merged_q[0]
        for sub_sec in ("dre", "balanco", "fluxo_caixa"):
            ns = new_tri.get(sub_sec)
            if not isinstance(ns, dict):
                continue
            os_sub = out_tri.get(sub_sec) if isinstance(out_tri.get(sub_sec), dict) else {}
            ms_sub = copy.deepcopy(os_sub)
            for m_key, q_map in ns.items():
                if isinstance(q_map, dict):
                    oq_map = ms_sub.get(m_key) if isinstance(ms_sub.get(m_key), dict) else {}
                    mq = dict(oq_map)
                    for qk, qv in q_map.items():
                        if qv is not None or qk not in mq:
                            mq[qk] = qv
                    ms_sub[m_key] = mq
            out_tri[sub_sec] = ms_sub
        merged["trimestral"] = out_tri

    for k, v in new_entry.items():
        if k in ("dre", "balanco", "fluxo_caixa", "trimestral"):
            continue
        if v is not None:
            merged[k] = copy.deepcopy(v)
    return merged


def _detect_uniform_split(old_divs: dict, new_divs: dict) -> Optional[float]:
    """Detecta desdobramento ou grupamento uniforme comparando anos comuns fechados.
    Retorna a razão média (ex.: 0.5 para split 1:2, 2.0 para grupamento 2:1) ou None."""
    if not isinstance(old_divs, dict) or not isinstance(new_divs, dict):
        return None
    common = []
    for y, old_v in old_divs.items():
        new_v = new_divs.get(y)
        if (
            isinstance(old_v, (int, float))
            and isinstance(new_v, (int, float))
            and old_v > 0
            and new_v > 0
        ):
            common.append(float(new_v) / float(old_v))

    if len(common) < rules.SPLIT_GUARD_MIN_YEARS:
        return None

    mean_r = sum(common) / float(len(common))
    if mean_r <= 0:
        return None
    variance = sum((r - mean_r) ** 2 for r in common) / float(len(common))
    cv = math.sqrt(variance) / mean_r

    if cv < rules.SPLIT_GUARD_MAX_CV and (mean_r < 0.97 or mean_r > 1.03):
        return round(mean_r, 6)
    return None


def merge_history_entry(old_entry: Optional[dict], new_entry: dict) -> Tuple[dict, bool]:
    """Funde histórico preservando anos antigos e protegendo contra falhas silenciosas,
    mas substituindo a série inteira com segurança se detectar split/grupamento uniforme."""
    if not old_entry or not isinstance(old_entry, dict):
        return copy.deepcopy(new_entry), False

    old_divs = old_entry.get("dividends_per_year") or {}
    new_divs = new_entry.get("dividends_per_year") or {}
    split_ratio = _detect_uniform_split(old_divs, new_divs)
    if split_ratio is not None:
        replaced = copy.deepcopy(new_entry)
        replaced["last_split_ratio"] = split_ratio
        return replaced, True

    merged = copy.deepcopy(old_entry)
    force_overwrite = bool(new_entry.get("_force_overwrite"))

    for k, v in new_entry.items():
        if k in ("dividends_per_year", "net_income_per_year", "buffett_cashflow", "buffett_trends", "_force_overwrite"):
            continue
        if v is not None:
            merged[k] = copy.deepcopy(v)

    if isinstance(new_divs, dict):
        out_divs = dict(old_divs) if isinstance(old_divs, dict) else {}
        for y, nv in new_divs.items():
            ov = out_divs.get(y)
            if nv is not None and (nv > 0 or force_overwrite or ov in (None, 0, 0.0)):
                out_divs[y] = nv
        merged["dividends_per_year"] = out_divs

    old_ni = old_entry.get("net_income_per_year") or {}
    new_ni = new_entry.get("net_income_per_year")
    if isinstance(new_ni, dict):
        out_ni = dict(old_ni) if isinstance(old_ni, dict) else {}
        for y, nv in new_ni.items():
            if nv is not None or y not in out_ni:
                out_ni[y] = nv
        merged["net_income_per_year"] = out_ni

    new_cf = new_entry.get("buffett_cashflow")
    old_cf = old_entry.get("buffett_cashflow")
    if isinstance(new_cf, dict):
        if new_cf.get("cashflow_available") or not (isinstance(old_cf, dict) and old_cf.get("cashflow_available")):
            merged["buffett_cashflow"] = copy.deepcopy(new_cf)

    new_tr = new_entry.get("buffett_trends")
    old_tr = old_entry.get("buffett_trends")
    if isinstance(new_tr, dict):
        if new_tr.get("trends_available") or not (isinstance(old_tr, dict) and old_tr.get("trends_available")):
            merged["buffett_trends"] = copy.deepcopy(new_tr)

    return merged, False


def _enforce_sanity_gate(key: str, old_stocks: dict, new_stocks: dict, allow_shrink: bool) -> None:
    if allow_shrink:
        return
    old_cov = _count_coverage(key, old_stocks)
    if old_cov <= 0:
        return
    new_cov = _count_coverage(key, new_stocks)
    drop_pct = (old_cov - new_cov) / float(old_cov)
    if drop_pct > rules.VAULT_SANITY_MAX_DROP_PCT:
        raise RuntimeError(
            "Sanity Gate abortou regressão de cobertura em %s: %d -> %d (-%.1f%% > %.1f%%)"
            % (key, old_cov, new_cov, drop_pct * 100.0, rules.VAULT_SANITY_MAX_DROP_PCT * 100.0)
        )


# ---------------------------------------------------------------------------
# Exportação e Restauração do Cofre Frio Portável (b3_vault.sqlite)
# ---------------------------------------------------------------------------

_COLD_VAULT_KEYS = (
    "financials_history",
    "history",
    "indicators",
    "valuations",
    "validity",
    "prices",
    "monitoring_stocks",
    "decision_stocks",
    "market_data",
    "macro_context",
    "favoritos",
    "radar",
    "swing",
    "swing_positions",
    "portfolio_operations",
    "stocks_list",
)


def export_cold_vault_sqlite(output_path: Optional[str] = None) -> str:
    """Exporta todos os JSONs e fatos históricos normalizados em um único arquivo
    portável SQLite (`b3_vault_YYYY-MM-DD.sqlite`). Uso exclusivo frio / sob demanda."""
    if not output_path:
        vault_dir = os.path.join(os.path.dirname(os.path.abspath(PATHS["financials_history"])), "backups", "vault")
        os.makedirs(vault_dir, exist_ok=True)
        date_tag = datetime.now().strftime("%Y-%m-%d")
        output_path = os.path.join(vault_dir, "b3_vault_%s.sqlite" % date_tag)

    _ensure_dir(output_path)
    dir_name = os.path.dirname(os.path.abspath(output_path))
    fd, tmp_db = tempfile.mkstemp(dir=dir_name, suffix=".sqlite.tmp")
    os.close(fd)

    try:
        conn = sqlite3.connect(tmp_db)
        try:
            cur = conn.cursor()
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS vault_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS json_blobs (
                    repo_key TEXT PRIMARY KEY,
                    sha256 TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    payload_gzip BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS financial_facts (
                    ticker TEXT NOT NULL,
                    granularity TEXT NOT NULL,
                    section TEXT NOT NULL,
                    metric TEXT NOT NULL,
                    period TEXT NOT NULL,
                    value REAL,
                    PRIMARY KEY (ticker, granularity, section, metric, period)
                );
                CREATE TABLE IF NOT EXISTS dividend_facts (
                    ticker TEXT NOT NULL,
                    year TEXT NOT NULL,
                    amount_brl REAL NOT NULL,
                    source TEXT NOT NULL,
                    PRIMARY KEY (ticker, year)
                );
                """
            )

            now_iso = _now()
            cur.execute("INSERT OR REPLACE INTO vault_meta VALUES (?, ?)", ("exported_at", now_iso))
            cur.execute("INSERT OR REPLACE INTO vault_meta VALUES (?, ?)", ("format_version", "1.0"))

            for rkey in _COLD_VAULT_KEYS:
                fpath = PATHS.get(rkey)
                if not fpath or not os.path.exists(fpath):
                    continue
                with _lock_for(fpath):
                    with open(fpath, "rb") as rf:
                        raw = rf.read()
                sha = hashlib.sha256(raw).hexdigest()
                gz_blob = gzip.compress(raw, compresslevel=6)
                cur.execute(
                    "INSERT OR REPLACE INTO json_blobs (repo_key, sha256, updated_at, payload_gzip) VALUES (?, ?, ?, ?)",
                    (rkey, sha, now_iso, sqlite3.Binary(gz_blob)),
                )

            # Popula fatos normalizados p/ consulta SQL offline direta
            fin_stocks = get_all_financials()
            fin_rows = []
            for ticker, entry in fin_stocks.items():
                if not isinstance(entry, dict):
                    continue
                for sec in ("dre", "balanco", "fluxo_caixa"):
                    sec_d = entry.get(sec)
                    if not isinstance(sec_d, dict):
                        continue
                    for metric, pmap in sec_d.items():
                        if metric.startswith("_") or not isinstance(pmap, dict):
                            continue
                        for period, val in pmap.items():
                            if isinstance(val, (int, float)):
                                gran = "TTM" if period == "ttm" else "ANNUAL"
                                fin_rows.append((ticker, gran, sec, metric, str(period), float(val)))
                tri_d = entry.get("trimestral")
                if isinstance(tri_d, dict):
                    for sec in ("dre", "balanco", "fluxo_caixa"):
                        sec_q = tri_d.get(sec)
                        if not isinstance(sec_q, dict):
                            continue
                        for metric, qmap in sec_q.items():
                            if not isinstance(qmap, dict):
                                continue
                            for qperiod, val in qmap.items():
                                if isinstance(val, (int, float)):
                                    fin_rows.append((ticker, "QUARTERLY", sec, metric, str(qperiod), float(val)))

            if fin_rows:
                cur.executemany(
                    "INSERT OR REPLACE INTO financial_facts VALUES (?, ?, ?, ?, ?, ?)",
                    fin_rows,
                )

            hist_stocks = get_all_history()
            div_rows = []
            for ticker, hentry in hist_stocks.items():
                if not isinstance(hentry, dict):
                    continue
                src = str(hentry.get("dividends_source") or "yfinance")
                for year, amt in (hentry.get("dividends_per_year") or {}).items():
                    if isinstance(amt, (int, float)):
                        div_rows.append((ticker, str(year), float(amt), src))

            if div_rows:
                cur.executemany(
                    "INSERT OR REPLACE INTO dividend_facts VALUES (?, ?, ?, ?)",
                    div_rows,
                )

            conn.commit()
        finally:
            conn.close()

        os.replace(tmp_db, output_path)
        return output_path
    except Exception:
        try:
            if os.path.exists(tmp_db):
                os.unlink(tmp_db)
        except OSError:
            pass
        raise


def restore_cold_vault_sqlite(sqlite_path: str) -> List[str]:
    """Restaura os JSONs do repositório a partir de um `b3_vault.sqlite` verificando SHA-256."""
    if not os.path.exists(sqlite_path):
        raise FileNotFoundError("Arquivo de cofre SQLite não encontrado: " + sqlite_path)

    conn = sqlite3.connect(sqlite_path)
    restored_keys: List[str] = []
    try:
        cur = conn.cursor()
        cur.execute("SELECT repo_key, sha256, payload_gzip FROM json_blobs")
        rows = cur.fetchall()
    finally:
        conn.close()

    for repo_key, expected_sha, gz_blob in rows:
        if repo_key not in PATHS:
            continue
        raw_bytes = gzip.decompress(bytes(gz_blob))
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        if expected_sha and actual_sha != expected_sha:
            raise ValueError("Falha de integridade SHA-256 ao restaurar %s" % repo_key)
        parsed = json.loads(raw_bytes.decode("utf-8"))
        _save(PATHS[repo_key], parsed)
        restored_keys.append(repo_key)

    return restored_keys


def snapshot_all(tag: Optional[str] = None) -> Dict[str, Optional[str]]:
    """Dispara snapshot .json.gz de todos os arquivos indexados por ticker com dados."""
    out: Dict[str, Optional[str]] = {}
    for k in SKELETONS.keys():
        out[k] = create_vault_snapshot(k, tag=tag)
    return out


# ---------------------------------------------------------------------------
# Stocks list
# ---------------------------------------------------------------------------

def _read_seed_tickers() -> List[str]:
    """Lê os tickers do arquivo semente (um por linha), normaliza para maiúsculas
    e remove duplicatas, linhas vazias e comentários (#)."""
    with open(PATHS["stocks_seed"], encoding="utf-8") as f:
        lines = [line.strip().upper() for line in f]

    seen = set()
    tickers = []
    for ticker in lines:
        if not ticker or ticker.startswith("#") or ticker in seen:
            continue
        seen.add(ticker)
        tickers.append(ticker)
    return sorted(tickers)


def rebuild_stocks_list() -> dict:
    """Recria stocks_list.json a partir da semente, no mesmo formato do template
    (description / source / last_updated / count / tickers). Retorna o dict gravado."""
    with _lock_for(PATHS["stocks_list"]):
        seed_path = PATHS["stocks_seed"]
        if not os.path.exists(seed_path):
            raise FileNotFoundError(
                "stocks_list.json ausente ou vazio e semente não encontrada em " + seed_path
            )

        tickers = _read_seed_tickers()
        data = {
            "description":  SEED_DESCRIPTION,
            "source":       SEED_SOURCE,
            "last_updated": _now(),
            "count":        len(tickers),
            "tickers":      tickers,
        }

        _ensure_dir(PATHS["stocks_list"])
        _save(PATHS["stocks_list"], data)
        return data


def get_tickers_list() -> List[str]:
    """Retorna a lista de todos os tickers cadastrados."""
    with _lock_for(PATHS["stocks_list"]):
        data = _load_or_none(PATHS["stocks_list"])
        tickers = data.get("tickers") if data else None
        if not tickers:
            tickers = rebuild_stocks_list()["tickers"]
        return tickers


# ---------------------------------------------------------------------------
# all_indicators.json (somente leitura — fonte externa do StatusInvest)
# ---------------------------------------------------------------------------

def get_all_indicators() -> List[dict]:
    """Retorna todos os registros de indicadores fundamentalistas."""
    return _load(PATHS["indicators"])


def get_indicators_by_ticker(ticker: str) -> Optional[dict]:
    """Retorna o dicionário de indicadores de um ticker específico."""
    t_up = ticker.upper()
    for item in get_all_indicators():
        if item.get("ticker", "").upper() == t_up:
            return item
    return None


# ---------------------------------------------------------------------------
# Classificação setorial — derivada do all_indicators.json
# ---------------------------------------------------------------------------

def _fix_sector_name(name: Optional[str]) -> str:
    """Normaliza o nome vindo do export do StatusInvest (ver rules.SECTOR_NAME_FIXES)."""
    if not name:
        return ""
    return rules.SECTOR_NAME_FIXES.get(name, name)


def _sector_from_indicator(item: dict) -> dict:
    """Extrai {setor, subsetor, segmento} de um registro do all_indicators.json."""
    return {
        "setor":    _fix_sector_name(item.get("sectorname")),
        "subsetor": _fix_sector_name(item.get("subsectorname")),
        "segmento": _fix_sector_name(item.get("segmentname")),
    }


def get_all_sectors() -> dict:
    """Retorna o mapa ticker -> {setor, subsetor, segmento} de todos os tickers."""
    sectors = {}
    for item in get_all_indicators():
        ticker = (item.get("ticker") or "").upper()
        if ticker:
            sectors[ticker] = _sector_from_indicator(item)
    return sectors


def get_sector(ticker: str) -> dict:
    """Retorna {setor, subsetor, segmento} de um ticker, ou {} se não houver registro."""
    item = get_indicators_by_ticker(ticker)
    return _sector_from_indicator(item) if item else {}


# ---------------------------------------------------------------------------
# stock_prices.json
# ---------------------------------------------------------------------------

def get_price(ticker: str) -> Optional[float]:
    """Retorna o último preço válido do ticker, ou None se não existir."""
    data = _load_ticker_file("prices")
    entry = data.get("stocks", {}).get(ticker.upper())
    if entry:
        return entry.get("price_now")
    return None


def save_price(ticker: str, price: float) -> None:
    """Grava/atualiza o preço atual de um ticker."""
    with _lock_for(PATHS["prices"]):
        data = _load_ticker_file("prices")
        if "stocks" not in data:
            data["stocks"] = {}
        data["stocks"][ticker.upper()] = {
            "ticker":       ticker.upper(),
            "price_now":    price,
            "last_updated": _now(),
            "source":       "google_finance",
        }
        data["last_updated"] = _now()
        _save(PATHS["prices"], data)


def get_all_prices() -> dict:
    """Retorna o mapa completo ticker -> entry de preços."""
    data = _load_ticker_file("prices")
    return data.get("stocks", {})


def save_prices_batch(updates: dict) -> None:
    """Grava múltiplos preços de uma vez — uma única leitura+escrita no JSON."""
    with _lock_for(PATHS["prices"]):
        data = _load_ticker_file("prices")
        stocks = data.setdefault("stocks", {})
        now = _now()
        for ticker, price in updates.items():
            if price is not None and price > 0:
                stocks[ticker.upper()] = {
                    "ticker":       ticker.upper(),
                    "price_now":    price,
                    "last_updated": now,
                    "source":       "google_finance",
                }
        data["last_updated"] = now
        _save(PATHS["prices"], data)


def mark_prices_failed(tickers: List[str]) -> None:
    """Marca tickers cujo preço falhou em Google Finance e yfinance, preservando último preço válido."""
    if not tickers:
        return
    with _lock_for(PATHS["prices"]):
        data = _load_ticker_file("prices")
        stocks = data.setdefault("stocks", {})
        now = _now()
        for ticker in tickers:
            t = ticker.upper()
            entry = stocks.setdefault(t, {"ticker": t, "price_now": None})
            entry["fetch_failed"]    = True
            entry["fetch_failed_at"] = now
        _save(PATHS["prices"], data)


# ---------------------------------------------------------------------------
# stock_history.json
# ---------------------------------------------------------------------------

def get_history(ticker: str) -> Optional[dict]:
    """Retorna a entrada de histórico (min/max 6m + dividendos) de um ticker."""
    data = _load_ticker_file("history")
    return data.get("stocks", {}).get(ticker.upper())


def save_history(ticker: str, entry: dict) -> None:
    """Grava/atualiza a entrada de histórico de um ticker aplicando Smart Merge e Split Guard."""
    with _lock_for(PATHS["history"]):
        data = _load_ticker_file("history")
        stocks = data.setdefault("stocks", {})
        t_up = ticker.upper()
        old_entry = stocks.get(t_up)
        merged, split_detected = merge_history_entry(old_entry, entry)
        if split_detected:
            create_vault_snapshot("history", tag="presplit_%s" % t_up)
        merged["ticker"]       = t_up
        merged["last_updated"] = _now()
        stocks[t_up]           = merged
        data["last_updated"]   = _now()
        _save(PATHS["history"], data)


def save_history_batch(updates: Dict[str, dict], allow_shrink: bool = False) -> None:
    """Grava múltiplos históricos em lote com snapshot prévio, Smart Merge, Split Guard e Sanity Gate."""
    if not updates:
        return
    with _lock_for(PATHS["history"]):
        create_vault_snapshot("history")
        data = _load_ticker_file("history")
        old_stocks = data.get("stocks", {})
        new_stocks = copy.deepcopy(old_stocks)
        now = _now()
        for ticker, entry in updates.items():
            if entry is None:
                continue
            t_up = ticker.upper()
            merged, _ = merge_history_entry(new_stocks.get(t_up), entry)
            merged["ticker"]       = t_up
            merged["last_updated"] = now
            new_stocks[t_up]       = merged
        _enforce_sanity_gate("history", old_stocks, new_stocks, allow_shrink=allow_shrink)
        data["stocks"]       = new_stocks
        data["last_updated"] = now
        _save(PATHS["history"], data)


def get_all_history() -> dict:
    data = _load_ticker_file("history")
    return data.get("stocks", {})


# ---------------------------------------------------------------------------
# valuations.json
# ---------------------------------------------------------------------------

def get_valuation(ticker: str) -> Optional[dict]:
    """Retorna o valuation calculado de um ticker."""
    data = _load_ticker_file("valuations")
    return data.get("stocks", {}).get(ticker.upper())


def save_valuation(ticker: str, entry: dict) -> None:
    """Grava/atualiza o valuation de um ticker sob RLock."""
    with _lock_for(PATHS["valuations"]):
        data = _load_ticker_file("valuations")
        if "stocks" not in data:
            data["stocks"] = {}
        t_up = ticker.upper()
        saved = copy.deepcopy(entry)
        saved["ticker"]       = t_up
        saved["last_updated"] = _now()
        data["stocks"][t_up]  = saved
        data["last_updated"]  = _now()
        _save(PATHS["valuations"], data)


def save_valuations_batch(
    updates: Dict[str, dict],
    replace_all: bool = False,
    allow_shrink: bool = False,
) -> None:
    """Grava múltiplos valuations em uma única transação com snapshot prévio e Sanity Gate."""
    with _lock_for(PATHS["valuations"]):
        create_vault_snapshot("valuations")
        data = _load_ticker_file("valuations")
        old_stocks = data.get("stocks", {})
        new_stocks = {} if replace_all else copy.deepcopy(old_stocks)
        now = _now()
        for ticker, entry in updates.items():
            if entry is None:
                continue
            t_up = ticker.upper()
            saved = copy.deepcopy(entry)
            saved["ticker"]       = t_up
            saved["last_updated"] = now
            new_stocks[t_up]      = saved
        _enforce_sanity_gate("valuations", old_stocks, new_stocks, allow_shrink=allow_shrink)
        data["stocks"]       = new_stocks
        data["last_updated"] = now
        _save(PATHS["valuations"], data)


def get_all_valuations() -> dict:
    data = _load_ticker_file("valuations")
    return data.get("stocks", {})


def get_ranked_valuations(min_rank: int = 0) -> List[dict]:
    """Retorna todos os valuations com rank >= min_rank, ordenados por rank DESC e p_now_p_min ASC."""
    stocks = list(get_all_valuations().values())
    filtered = [s for s in stocks if s.get("rank", 0) >= min_rank]
    filtered.sort(key=lambda s: (-s.get("rank", 0), s.get("p_now_p_min", 9999)))
    return filtered


# ---------------------------------------------------------------------------
# stock_validity.json
# ---------------------------------------------------------------------------

def get_validity(ticker: str) -> Optional[dict]:
    """Retorna o status de validade de um ticker."""
    data = _load_ticker_file("validity")
    return data.get("stocks", {}).get(ticker.upper())


def is_ticker_valid(ticker: str) -> bool:
    """Retorna True se o ticker está marcado como válido em stock_validity.json."""
    entry = get_validity(ticker)
    if entry is None:
        return True
    return bool(entry.get("is_valid", True))


def save_validity(ticker: str, entry: dict) -> None:
    """Grava/atualiza o status de validade de um ticker."""
    with _lock_for(PATHS["validity"]):
        data = _load_ticker_file("validity")
        if "stocks" not in data:
            data["stocks"] = {}
        t_up = ticker.upper()
        saved = copy.deepcopy(entry)
        saved["ticker"]       = t_up
        saved["last_check"]   = _now()
        data["stocks"][t_up]  = saved
        data["last_updated"]  = _now()
        _save(PATHS["validity"], data)


def get_valid_tickers() -> List[str]:
    """Retorna apenas os tickers marcados como válidos."""
    data = _load_ticker_file("validity")
    return [
        ticker
        for ticker, entry in data.get("stocks", {}).items()
        if entry.get("is_valid", True)
    ]


def get_invalid_tickers() -> List[str]:
    """Retorna os tickers marcados como inválidos."""
    data = _load_ticker_file("validity")
    return [
        ticker
        for ticker, entry in data.get("stocks", {}).items()
        if not entry.get("is_valid", True)
    ]


# ---------------------------------------------------------------------------
# Monitoring stocks & Decision stocks
# ---------------------------------------------------------------------------

def save_monitoring_stocks(entries: List[dict]) -> None:
    """Grava/substitui o monitoring_stocks.json atomicamente."""
    data = {
        "last_updated": _now(),
        "total": len(entries),
        "stocks": entries,
    }
    _save(PATHS["monitoring_stocks"], data)


def get_monitoring_stocks() -> List[dict]:
    """Retorna a lista de stocks monitoradas."""
    data = _load_or_none(PATHS["monitoring_stocks"])
    if not data:
        return []
    return data.get("stocks", [])


def save_decision_stocks(entries: List[dict]) -> dict:
    """Grava decision_stocks.json atomicamente sob RLock."""
    data = {
        "last_updated": _now(),
        "total": len(entries),
        "stocks": entries,
    }
    _save(PATHS["decision_stocks"], data)
    return data


def get_decision_stocks_payload() -> dict:
    """Retorna o dicionário completo {last_updated, total, stocks} de decision_stocks.json."""
    data = _load_or_none(PATHS["decision_stocks"])
    if not data or not isinstance(data.get("stocks"), list):
        return {"last_updated": None, "total": 0, "stocks": []}
    return data


def get_decision_stocks() -> List[dict]:
    """Retorna apenas a lista `stocks` de decision_stocks.json."""
    return get_decision_stocks_payload().get("stocks", [])


# ---------------------------------------------------------------------------
# financials_history.json
# ---------------------------------------------------------------------------

def get_financials(ticker: str) -> Optional[dict]:
    """Retorna o bloco de demonstrativos históricos de um ticker, ou None."""
    data = _load_ticker_file("financials_history")
    return data.get("stocks", {}).get(ticker.upper())


def save_financials(ticker: str, entry: dict) -> None:
    """Grava/atualiza demonstrativos históricos aplicando Smart Merge anti-perda."""
    with _lock_for(PATHS["financials_history"]):
        data = _load_ticker_file("financials_history")
        stocks = data.setdefault("stocks", {})
        t_up = ticker.upper()
        merged = merge_financials_entry(stocks.get(t_up), entry)
        merged["ticker"]       = t_up
        merged["last_updated"] = _now()
        stocks[t_up]           = merged
        data["last_updated"]   = _now()
        _save(PATHS["financials_history"], data)


def save_financials_batch(updates: Dict[str, dict], allow_shrink: bool = False) -> None:
    """Grava múltiplos demonstrativos históricos em lote com snapshot prévio, Smart Merge e Sanity Gate."""
    if not updates:
        return
    with _lock_for(PATHS["financials_history"]):
        create_vault_snapshot("financials_history")
        data = _load_ticker_file("financials_history")
        old_stocks = data.get("stocks", {})
        new_stocks = copy.deepcopy(old_stocks)
        now = _now()
        for ticker, entry in updates.items():
            if entry is None:
                continue
            t_up = ticker.upper()
            merged = merge_financials_entry(new_stocks.get(t_up), entry)
            merged["ticker"]       = t_up
            merged["last_updated"] = now
            new_stocks[t_up]       = merged
        _enforce_sanity_gate("financials_history", old_stocks, new_stocks, allow_shrink=allow_shrink)
        data["stocks"]       = new_stocks
        data["last_updated"] = now
        _save(PATHS["financials_history"], data)


def get_all_financials() -> dict:
    """Retorna o mapa completo ticker -> entry de demonstrativos históricos."""
    return _load_ticker_file("financials_history").get("stocks", {})


# ---------------------------------------------------------------------------
# Market data, Macro context, Favoritos & Radar
# ---------------------------------------------------------------------------

def save_market_data(payload: dict) -> None:
    _save(PATHS["market_data"], payload)


def get_market_data() -> Optional[dict]:
    return _load_or_none(PATHS["market_data"])


def save_macro_context(payload: dict) -> None:
    _save(PATHS["macro_context"], payload)


def get_macro_context() -> Optional[dict]:
    return _load_or_none(PATHS["macro_context"])


def get_favoritos() -> dict:
    data = _load_or_none(PATHS["favoritos"])
    if not data or not isinstance(data.get("tickers"), list):
        return {"tickers": []}
    return data


def save_favoritos(data: dict) -> None:
    _save(PATHS["favoritos"], data)


def get_radar() -> dict:
    data = _load_or_none(PATHS["radar"])
    if not data or not isinstance(data.get("items"), list):
        return {"items": [], "dismissed": []}
    if "dismissed" not in data or not isinstance(data.get("dismissed"), list):
        data["dismissed"] = []
    return data


def save_radar(data: dict) -> None:
    _save(PATHS["radar"], data)


# ---------------------------------------------------------------------------
# Swing data & Swing positions & Portfolio operations
# ---------------------------------------------------------------------------

def save_swing_data(entries) -> None:
    """Salva lista de dicts com indicadores técnicos de swing trade."""
    _save(PATHS["swing"], entries)


def load_swing_data():
    """Retorna lista de swing_data ou [] se o arquivo não existir."""
    path = PATHS["swing"]
    if not os.path.exists(path):
        return []
    try:
        data = _load(path)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def save_swing_positions(positions) -> None:
    """Salva a lista de operações de swing (abertas e fechadas) — escrita atômica."""
    _save(PATHS["swing_positions"], positions)


def load_swing_positions():
    """Retorna a lista de operações de swing ou [] se o arquivo não existir."""
    path = PATHS["swing_positions"]
    if not os.path.exists(path):
        return []
    try:
        data = _load(path)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def save_portfolio_operations(operations) -> None:
    """Salva o diário de operações da Carteira — escrita atômica."""
    _save(PATHS["portfolio_operations"], operations)


def load_portfolio_operations():
    """Retorna o diário de operações da Carteira ou [] se o arquivo não existir."""
    path = PATHS["portfolio_operations"]
    if not os.path.exists(path):
        return []
    try:
        data = _load(path)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


if __name__ == "__main__":
    argv = sys.argv[1:]
    if "--snapshot-all" in argv:
        tag_val = None
        for idx, arg in enumerate(argv):
            if arg == "--tag" and idx + 1 < len(argv):
                tag_val = argv[idx + 1]
        snaps = snapshot_all(tag=tag_val)
        for k_name, spath in snaps.items():
            print("Snapshot %-20s -> %s" % (k_name, spath or "vazio/ignorado"))
    elif "--export-vault" in argv:
        idx = argv.index("--export-vault")
        out_arg = argv[idx + 1] if (idx + 1 < len(argv) and not argv[idx + 1].startswith("--")) else None
        exported = export_cold_vault_sqlite(out_arg)
        print("Cofre SQLite exportado com sucesso em:", exported)
    elif "--restore-vault" in argv:
        idx = argv.index("--restore-vault")
        if idx + 1 >= len(argv):
            print("Uso: python3 stock_repository.py --restore-vault <caminho.sqlite>")
            sys.exit(1)
        restored = restore_cold_vault_sqlite(argv[idx + 1])
        print("Arquivos restaurados (%d): %s" % (len(restored), ", ".join(restored)))
    else:
        print(
            "Uso: python3 stock_repository.py "
            "[--snapshot-all [--tag NOME] | --export-vault [ARQUIVO.sqlite] | --restore-vault ARQUIVO.sqlite]"
        )
