"""
Busca e persiste demonstrativos financeiros históricos (até 10 anos):
  - DRE via StatusInvest getdre
  - Balanço Patrimonial via StatusInvest getativos
  - Fluxo de Caixa via yfinance (até 4 anos — StatusInvest não tem endpoint de DFC)

Processa apenas tickers válidos conforme stock_validity.json.
Respeita intervalo de FINANCIALS_UPDATE_INTERVAL_DAYS (30 dias) — rode quando quiser.

Uso:
    python financials_fetcher.py                  # todos os válidos
    python financials_fetcher.py BBAS3 PETR4      # tickers específicos
    python financials_fetcher.py --force          # força reprocessamento de todos os válidos
    python financials_fetcher.py BBAS3 --force    # força ticker específico
    python financials_fetcher.py --update         # atualiza apenas tickers defasados (>= 2 anos), respeitando intervalo de 30 dias
    python financials_fetcher.py --update --force # força reprocessamento de todos os defasados, ignorando intervalo
"""

import math
import re
import sys
import os
import time
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

import httpx
import yfinance

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from repositories import stock_repository as repo
from config import rules
from config.rules import FINANCIALS_UPDATE_INTERVAL_DAYS, FINANCIALS_YEARS
from services import fx_sanitizer

_SI_QUARTERLY_CB_UNTIL = 0.0  # circuit breaker (timestamp epoch) p/ grade trimestral SI

_SI_HEADERS = {
    "accept": "*/*",
    "user-agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
    ),
}
_SI_DELAY = 1.5  # segundos entre chamadas ao StatusInvest

# Mapeamento: nome exato retornado pelo StatusInvest -> chave interna snake_case
_DRE_FIELD_MAP = {
    "Receita Líquida - (R$)":              "receita_liquida",
    "Custos - (R$)":                       "custos",
    "Lucro Bruto - (R$)":                  "lucro_bruto",
    "Despesas/Receitas Operacionais - (R$)": "despesas_operacionais",
    "EBITDA - (R$)":                       "ebitda",
    "Amortização/Depreciação":             "depreciacao",
    "EBIT - (R$)":                         "ebit",
    "Resultado não operacional - (R$)":    "resultado_nao_operacional",
    "Resultado Financeiro - (R$)":         "resultado_financeiro",
    "Impostos - (R$)":                     "impostos",
    "Lucro Líquido - (R$)":               "lucro_liquido",
    # capex removido: StatusInvest sempre retorna 0,00 neste endpoint (não confiável)
    # Use fluxo_caixa.capex (yfinance) para dados de CAPEX
    "Dívida Bruta - (R$)":                "divida_bruta",
    "Dívida Líquida - (R$)":              "divida_liquida",
    "ROE - (%)":                           "roe",
    "ROIC - (%)":                          "roic",
    "Margem Bruta - (%)":                  "margem_bruta",
    "Margem Ebitda - (%)":                 "margem_ebitda",
    "Margem Líquida - (%)":               "margem_liquida",
    "Dívida Líquida/Ebitda":              "dl_ebitda",
}

_FLUXO_CAIXA_FIELD_MAP = {
    "Caixa Líquido Atividades Operacionais - (R$)":    "fco",
    "Depreciação e Amortização - (R$)":                "da",
    "Fluxo de Caixa Livre - (R$)":                     "fcf_livre",
    "Caixa Líquido Atividades de Investimento - (R$)": "investing",
    "Caixa Líquido Atividades de Financiamento - (R$)": "financing",
    "Lucro Líquido - (R$)":                            "lucro_liquido_cf",
    "Variações nos Ativos e Passivos - (R$)":          "variacao_capital_giro",
    "Saldo Final de Caixa e Equivalentes - (R$)":      "saldo_final_caixa",
    "Aumento de Caixa e Equivalentes - (R$)":          "variacao_caixa",
}

_BALANCO_FIELD_MAP = {
    "Ativo Total - (R$)":                          "ativo_total",
    "Ativo Circulante - (R$)":                     "ativo_circulante",
    "Aplicações Financeiras - (R$)":               "aplicacoes_financeiras",
    "Caixa e Equivalentes de Caixa - (R$)":        "caixa_equivalentes",
    "Contas a Receber - (R$)":                     "contas_a_receber",
    "Estoque - (R$)":                              "estoque",
    "Ativo Não Circulante - (R$)":                 "ativo_nao_circulante",
    "Ativo Realizável a Longo Prazo - (R$)":       "ativo_realizavel_lp",
    "Investimentos - (R$)":                        "investimentos",
    "Imobilizado - (R$)":                          "imobilizado",
    "Intangível - (R$)":                           "intangivel",
    "Passivo Total - (R$)":                        "passivo_total",
    "Passivo Circulante - (R$)":                   "passivo_circulante",
    "Passivo Não Circulante - (R$)":               "passivo_nao_circulante",
    "Patrimônio Líquido Consolidado - (R$)":       "patrimonio_liquido",
    "Capital Social Realizado - (R$)":             "capital_social",
    "Reserva Capital - (R$)":                      "reserva_capital",
    "Reserva Lucros - (R$)":                       "reserva_lucros",
    "Participação dos Não Controladores":          "participacao_nao_controladores",
}


# ---------------------------------------------------------------------------
# Parser de valores do StatusInvest
# ---------------------------------------------------------------------------

def parse_statusinvest_value(val_str: str) -> Optional[float]:
    """
    Converte string do StatusInvest para float.

    Exemplos:
        "3.938,54 M" -> 3938540000.0
        "-9,80"      -> -9.8
        "-"          -> None
    """
    if not val_str or val_str.strip() in ("-", "", "N/A"):
        return None

    multipliers = {" B": 1_000_000_000, " M": 1_000_000, " K": 1_000}
    s = val_str.strip()

    # Campos percentuais (ROE, ROIC, margens) vêm com "%" no valor: "10,07%" → 10.07
    s = s.rstrip("%")

    multiplier = 1
    for suffix, mult in multipliers.items():
        if s.endswith(suffix):
            multiplier = mult
            s = s[: -len(suffix)]
            break

    s = s.replace(".", "").replace(",", ".")
    try:
        return float(s) * multiplier
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Fetch StatusInvest (DRE e Balanço)
# ---------------------------------------------------------------------------

def _fetch_statusinvest(ticker: str, endpoint: str, year_min: int, year_max: int) -> dict:
    """
    Busca dados históricos do StatusInvest para um endpoint ('getdre' ou 'getativos').

    Retorna dict: { nome_indicador_raw: { "ano_str": valor_float_ou_None, ... } }
    ou {} em caso de qualquer falha.

    Estrutura da resposta: data.grid com linhas isHeader/isData e colunas DATA/AH/AV.
    """
    url = f"https://statusinvest.com.br/acao/{endpoint}"
    params = {
        "code": ticker.lower(),
        "type": 0,
        "futureData": "false",
        "range.min": year_min,
        "range.max": year_max,
    }
    headers = {
        **_SI_HEADERS,
        "referer": f"https://statusinvest.com.br/acoes/{ticker.lower()}",
    }
    try:
        timeout = httpx.Timeout(8.0, read=20.0)
        with httpx.Client(headers=headers, timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url, params=params)

        if resp.status_code != 200:
            return {}

        payload = resp.json()
        if not payload.get("success"):
            return {}

        grid = payload.get("data", {}).get("grid", [])

        # Mapeia coluna -> ano usando a linha de cabeçalho (isHeader=True)
        header = next((r for r in grid if r.get("isHeader")), None)
        if not header:
            return {}

        # Mapeia coluna -> chave temporal.
        # Chaves de ano são dígitos ("2024", "2023", ...).
        # A coluna "Últ. 12M" do getdre (primeiro DATA com valor não-numérico)
        # é mapeada como "ttm" — útil para campos como divida_liquida e dl_ebitda
        # que o StatusInvest só popula no período corrente, não nos anos históricos.
        year_col_map: dict = {}  # "2024" | "ttm" -> col_index
        for idx, col in enumerate(header.get("columns", [])):
            if col.get("name") == "DATA":
                val = col.get("value", "")
                if val.isdigit():
                    year_col_map[val] = idx
                elif val.strip() and "ttm" not in year_col_map:
                    year_col_map["ttm"] = idx  # primeira coluna não-ano = TTM

        if not year_col_map:
            return {}

        result: dict = {}
        for item in grid:
            if item.get("isHeader"):
                continue
            cols = item.get("columns", [])
            if not cols:
                continue
            indicator_name = cols[0].get("value", "").strip()
            if not indicator_name:
                continue

            year_dict: dict = {}
            for year_str, col_idx in year_col_map.items():
                if col_idx < len(cols):
                    raw = cols[col_idx].get("value", "")
                    year_dict[year_str] = parse_statusinvest_value(raw)
            result[indicator_name] = year_dict

        return result

    except Exception:
        return {}


def _map_fields(raw: dict, field_map: dict) -> dict:
    """Aplica field_map ao dict raw, retornando apenas os campos mapeados."""
    return {key: raw[raw_name] for raw_name, key in field_map.items() if raw_name in raw}


def _fetch_dre(ticker: str, year_min: int, year_max: int) -> dict:
    """
    Busca DRE histórica do StatusInvest.
    Retorna dict com campos snake_case + '_source', ou {} em caso de falha.
    """
    raw = _fetch_statusinvest(ticker, "getdre", year_min, year_max)
    if not raw:
        return {}
    mapped = _map_fields(raw, _DRE_FIELD_MAP)
    if mapped:
        mapped["_source"] = "statusinvest"
    return mapped


def _fetch_balanco(ticker: str, year_min: int, year_max: int) -> dict:
    """
    Busca Balanço Patrimonial do StatusInvest.
    Retorna dict com campos snake_case + '_source', ou {} em caso de falha.
    """
    raw = _fetch_statusinvest(ticker, "getativos", year_min, year_max)
    if not raw:
        return {}
    mapped = _map_fields(raw, _BALANCO_FIELD_MAP)
    if mapped:
        mapped["_source"] = "statusinvest"
    return mapped


# ---------------------------------------------------------------------------
# Fetch Fluxo de Caixa
# ---------------------------------------------------------------------------

def _fetch_fluxo_caixa_si(ticker: str, year_min: int, year_max: int) -> dict:
    """
    Busca Fluxo de Caixa do StatusInvest (getfluxocaixa) — até 10+ anos históricos.

    Campos principais:
        fco           — Caixa Líquido Atividades Operacionais
        da            — Depreciação e Amortização
        fcf_livre     — Fluxo de Caixa Livre (FCO - Investimentos, já calculado pelo SI)
        investing     — Caixa Líquido Atividades de Investimento (total, inclui CAPEX + aquisições)
        financing     — Caixa Líquido Atividades de Financiamento
        lucro_liquido_cf      — Lucro Líquido no DFC
        variacao_capital_giro — Variações nos Ativos e Passivos
        saldo_final_caixa     — Saldo Final de Caixa e Equivalentes
        variacao_caixa        — Aumento/Diminuição de Caixa

    Nota: 'fcf_livre' usa total de investimentos (≠ CAPEX puro). Para FCF = FCO - CAPEX,
    use 'fcf' (calculado com 'capex' do yfinance).
    """
    raw = _fetch_statusinvest(ticker, "getfluxocaixa", year_min, year_max)
    if not raw:
        return {}
    mapped = _map_fields(raw, _FLUXO_CAIXA_FIELD_MAP)
    if mapped:
        mapped["_source"] = "statusinvest+yfinance"
    return mapped


def _fetch_capex_yf(ticker: str) -> dict:
    """
    Busca apenas CAPEX via yfinance (4-5 anos).
    O StatusInvest não tem linha dedicada de CAPEX no getfluxocaixa.

    Retorna dict { "ano_str": valor_negativo } ou {} em caso de falha.
    CAPEX é negativo no yfinance (saída de caixa).
    """
    try:
        yft = yfinance.Ticker(f"{ticker.upper()}.SA")
        cf = yft.cashflow
        if cf is None or cf.empty or "Capital Expenditure" not in cf.index:
            return {}
        result: dict = {}
        for i, col in enumerate(cf.columns):
            try:
                ano = str(col.year)
                val = float(cf.loc["Capital Expenditure"].iloc[i])
                result[ano] = None if math.isnan(val) else val
            except (AttributeError, TypeError, ValueError, IndexError):
                pass
        return result
    except Exception:
        return {}


def _fetch_cashflow_yf_fallback(ticker: str) -> dict:
    """
    Fallback completo para yfinance quando StatusInvest falhar.
    Retorna fco, capex, da, fcf (4-5 anos).
    """
    try:
        yft = yfinance.Ticker(f"{ticker.upper()}.SA")
        cf = yft.cashflow
        if cf is None or cf.empty:
            return {}

        anos = [str(col.year) for col in cf.columns]
        result: dict = {"_source": "yfinance"}

        for yf_field, key in [
            ("Operating Cash Flow",           "fco"),
            ("Capital Expenditure",            "capex"),
            ("Depreciation And Amortization",  "da"),
        ]:
            if yf_field not in cf.index:
                continue
            year_dict: dict = {}
            for i, ano in enumerate(anos):
                try:
                    val = float(cf.loc[yf_field].iloc[i])
                    year_dict[ano] = None if math.isnan(val) else val
                except (TypeError, ValueError, IndexError):
                    year_dict[ano] = None
            result[key] = year_dict

        if "fco" in result and "capex" in result:
            result["fcf"] = {
                ano: round(result["fco"][ano] + result["capex"][ano])
                if result["fco"].get(ano) is not None and result["capex"].get(ano) is not None
                else None
                for ano in anos
            }

        return result
    except Exception:
        return {}


def _fetch_fluxo_caixa(ticker: str, year_min: int, year_max: int, dre_si: Optional[dict] = None) -> Tuple[dict, Dict[str, float]]:
    """
    Fluxo de Caixa combinado (convertendo valores do yfinance p/ BRL quando necessário):
      - Fonte primária: StatusInvest getfluxocaixa (10+ anos em BRL)
      - Complemento: yfinance para 'capex' (convertido p/ BRL via fx_sanitizer)
        + 'fcf' calculado como FCO_BRL - |capex_BRL|
    """
    si_data = _fetch_fluxo_caixa_si(ticker, year_min, year_max)

    if _has_data(si_data):
        capex_yf = _fetch_capex_yf(ticker)
        fx_map: Dict[str, float] = {}
        if capex_yf:
            try:
                yft = yfinance.Ticker("%s.SA" % ticker.upper())
                inc = yft.income_stmt
                cf = yft.cashflow
                yf_inc_map = {}
                if inc is not None and not inc.empty and "Total Revenue" in inc.index:
                    yf_inc_map["revenue"] = {
                        str(col.year): float(inc.loc["Total Revenue"].iloc[i])
                        for i, col in enumerate(inc.columns)
                        if not math.isnan(float(inc.loc["Total Revenue"].iloc[i]))
                    }
                yf_cf_map = {"capex": capex_yf}
                if cf is not None and not cf.empty and "Operating Cash Flow" in cf.index:
                    yf_cf_map["fco"] = {
                        str(col.year): float(cf.loc["Operating Cash Flow"].iloc[i])
                        for i, col in enumerate(cf.columns)
                        if not math.isnan(float(cf.loc["Operating Cash Flow"].iloc[i]))
                    }
                fx_map = fx_sanitizer.infer_fx_rates_by_year(
                    ticker=ticker,
                    si_dre=dre_si,
                    si_cf=si_data,
                    yf_inc_map=yf_inc_map,
                    yf_cf_map=yf_cf_map,
                )
            except Exception:
                fx_map = {}

            if fx_map:
                capex_yf = fx_sanitizer.convert_series_to_brl(capex_yf, fx_map)

            si_data["capex"] = capex_yf
            fco = si_data.get("fco", {})
            fcf_calc = {
                ano: round(float(fco[ano]) - abs(float(capex_v)), 2)
                for ano, capex_v in capex_yf.items()
                if fco.get(ano) is not None and capex_v is not None
            }
            if fcf_calc:
                si_data["fcf"] = fcf_calc
        return si_data, fx_map

    # Fallback completo para yfinance
    yf_only = _fetch_cashflow_yf_fallback(ticker)
    return yf_only, {}


# ---------------------------------------------------------------------------
# Orquestração principal
# ---------------------------------------------------------------------------

def _has_data(d: dict) -> bool:
    """True se o dict tem pelo menos uma chave sem prefixo '_'."""
    return any(k for k in d if not k.startswith("_"))


def _needs_update(ticker: str) -> bool:
    entry = repo.get_financials(ticker)
    if entry is None:
        return True
    last_updated_str = entry.get("last_updated")
    if not last_updated_str:
        return True
    last_updated = datetime.fromisoformat(last_updated_str)
    return datetime.now() - last_updated > timedelta(days=FINANCIALS_UPDATE_INTERVAL_DAYS)


def _latest_dre_year(entry: dict) -> Optional[int]:
    """Retorna o ano mais recente disponível na DRE do ticker (excluindo TTM)."""
    dre = entry.get("dre", {})
    dre_key = next((k for k in dre if not k.startswith("_")), None)
    if not dre_key:
        return None
    anos = []
    for k in dre.get(dre_key, {}):
        try:
            anos.append(int(k))
        except (ValueError, TypeError):
            pass
    return max(anos) if anos else None


def get_stale_tickers(min_gap: int = 2) -> List[tuple]:
    """
    Detecta tickers com dados defasados no financials_history.json.

    Um ticker é considerado defasado quando:
        ano_atual - ultimo_ano_dre >= min_gap

    Exemplo em 2026: dados até 2024 → gap=2 → defasado.
                     dados até 2025 → gap=1 → OK.

    Retorna lista de (ticker, ultimo_ano) ordenada por gap descendente.
    """
    current_year = datetime.now().year
    all_financials = repo.get_all_financials()
    stale = []
    for ticker, entry in all_financials.items():
        latest = _latest_dre_year(entry)
        if latest is None:
            continue
        gap = current_year - latest
        if gap >= min_gap:
            stale.append((ticker, latest))
    stale.sort(key=lambda x: x[1])  # mais antigo primeiro
    return stale


def fetch_financials(ticker: str) -> Optional[dict]:
    """
    Orquestra os três fetches para um ticker com rate limiting entre chamadas SI.

    Fluxo:
        _fetch_dre()          → sleep(1.5s)
        _fetch_balanco()      → sleep(1.5s)
        _fetch_fluxo_caixa()  → sleep(1.5s)  ← StatusInvest (10+ anos) + yfinance CAPEX

    Política de falha parcial: salva qualquer seção que tiver dados.
    Retorna None apenas se todas as três seções falharem.
    """
    current_year = datetime.now().year
    year_min = current_year - FINANCIALS_YEARS
    year_max = current_year

    dre = _fetch_dre(ticker, year_min, year_max)
    time.sleep(_SI_DELAY)
    balanco = _fetch_balanco(ticker, year_min, year_max)
    time.sleep(_SI_DELAY)
    cashflow, fx_map = _fetch_fluxo_caixa(ticker, year_min, year_max, dre_si=dre)
    time.sleep(_SI_DELAY)

    if not _has_data(dre) and not _has_data(balanco) and not _has_data(cashflow):
        return None

    if _has_data(dre):
        sec_info = repo.get_sector(ticker)
        is_rap = sec_info.get("segmento") == "Energia Elétrica"
        eb_clean, da_clean = fx_sanitizer.sanitize_ebitda_and_da(
            dre, cashflow, balanco, is_transmission_rap=is_rap
        )
        if eb_clean:
            dre["ebitda_saneado"] = eb_clean
            dre["depreciacao_saneada"] = da_clean

    out_entry = {
        "dre":           dre,
        "balanco":       balanco,
        "fluxo_caixa":   cashflow,
        "_fx_converted": bool(fx_map),
    }
    if fx_map:
        out_entry["fx_rates_used"] = {k: v for k, v in fx_map.items() if k != "_default"}
    return out_entry


def update_ticker(ticker: str, force: bool = False) -> Optional[dict]:
    """
    Busca e persiste demonstrativos de um ticker.
    Retorna o dict de dados, ou None se o ticker for inválido ou os fetches falharem.
    """
    if not repo.is_ticker_valid(ticker):
        return None
    if not force and not _needs_update(ticker):
        return repo.get_financials(ticker)

    data = fetch_financials(ticker)
    if data is not None:
        repo.save_financials(ticker, data)
    return data


def update_all(tickers: Optional[List[str]] = None, force: bool = False) -> dict:
    """
    Atualiza demonstrativos de todos os tickers válidos (ou lista fornecida).

    Progresso impresso por ticker:
        [   1/234] BBAS3        DRE=10anos  CF=4anos  OK
        [   2/234] ABCD3        SKIP (recente)
        [   3/234] XYZW3        FALHA

    Retorna dict {ticker: entry_or_None}.
    """
    if tickers is None:
        tickers = repo.get_valid_tickers()
        if not tickers:
            tickers = repo.get_tickers_list()

    results: dict = {}
    batch_to_save: dict = {}
    total = len(tickers)

    for i, ticker in enumerate(tickers, 1):
        # Checagem de skip antecipada para evitar chamadas HTTP desnecessárias
        if not force and not _needs_update(ticker):
            results[ticker] = repo.get_financials(ticker)
            print(f"[{i:4d}/{total}] {ticker:<12} SKIP (recente)")
            continue

        if not repo.is_ticker_valid(ticker):
            results[ticker] = None
            print(f"[{i:4d}/{total}] {ticker:<12} SKIP (inválido)")
            continue

        entry = fetch_financials(ticker)
        results[ticker] = entry

        if entry:
            batch_to_save[ticker.upper()] = entry
            dre_data  = entry.get("dre", {})
            # Conta anos disponíveis a partir do primeiro campo de dados da DRE
            dre_key   = next((k for k in dre_data if not k.startswith("_")), None)
            dre_years = len(dre_data.get(dre_key, {})) if dre_key else 0
            cf_years  = len(entry.get("fluxo_caixa", {}).get("fco", {}))
            print(f"[{i:4d}/{total}] {ticker:<12} DRE={dre_years}anos  CF={cf_years}anos  OK")
        else:
            print(f"[{i:4d}/{total}] {ticker:<12} FALHA")

    if batch_to_save:
        repo.save_financials_batch(batch_to_save, allow_shrink=False)

    success = sum(1 for v in results.values() if v is not None)
    print(f"\nConcluído: {success}/{total} demonstrativos atualizados.")
    return results


# ---------------------------------------------------------------------------
# Etapa 4 — Coleta Trimestral Híbrida (`1T..4T`) + Fila Suave Sincronizada CVM
# ---------------------------------------------------------------------------

def _normalize_calendar_quarter_label(dt_or_str) -> Optional[str]:
    """Normaliza datas ou cabeçalhos ('3T2026', '3T/2026', '2026-06-30', Timestamp)
    para o rótulo canônico de trimestre civil `'NTYYYY'` (ex.: `'2T2026'`).
    Alinha empresas de safra deslocada (ex.: SMTO3/RAIZ4) pelo trimestre civil real."""
    if dt_or_str is None:
        return None
    if hasattr(dt_or_str, "year") and hasattr(dt_or_str, "month"):
        q = ((int(dt_or_str.month) - 1) // 3) + 1
        return "%dT%04d" % (q, int(dt_or_str.year))

    s = str(dt_or_str).strip().upper()
    if not s:
        return None

    # Ex.: "3T2026", "3T/2026", "3Q2026", "3º TRI 2026", "3TRI26"
    m_qt = re.match(r"^([1-4])\s*(?:º\s*)?(?:T|TRI|Q)\s*[/\-]?\s*(\d{2,4})$", s)
    if m_qt:
        q = int(m_qt.group(1))
        yr = int(m_qt.group(2))
        if yr < 100:
            yr += 2000
        return "%dT%04d" % (q, yr)

    # Ex.: "2026Q3" ou "2026-T3"
    m_yq = re.match(r"^(\d{4})\s*[/\-]?\s*(?:T|Q)\s*([1-4])$", s)
    if m_yq:
        return "%dT%04d" % (int(m_yq.group(2)), int(m_yq.group(1)))

    # Ex.: ISO date "2026-06-30" ou "30/06/2026"
    m_iso = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m_iso:
        yr = int(m_iso.group(1))
        mo = int(m_iso.group(2))
        if 1 <= mo <= 12:
            return "%dT%04d" % (((mo - 1) // 3) + 1, yr)

    m_br = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", s)
    if m_br:
        mo = int(m_br.group(2))
        yr = int(m_br.group(3))
        if 1 <= mo <= 12:
            return "%dT%04d" % (((mo - 1) // 3) + 1, yr)

    return None


def _quarter_sort_key(q_lbl: str) -> Tuple[int, int]:
    m = re.match(r"^([1-4])T(\d{4})$", str(q_lbl or ""))
    if not m:
        return (0, 0)
    return (int(m.group(2)), int(m.group(1)))


def _extract_yf_row_by_quarter(df, candidates: List[str], fx_rate: float = 1.0) -> Dict[str, Optional[float]]:
    if df is None or getattr(df, "empty", True):
        return {}
    row_name = next((c for c in candidates if c in df.index), None)
    if not row_name:
        return {}
    out: Dict[str, Optional[float]] = {}
    for i, col in enumerate(df.columns):
        qlbl = _normalize_calendar_quarter_label(col)
        if not qlbl:
            continue
        try:
            v = float(df.loc[row_name].iloc[i])
            if math.isnan(v) or math.isinf(v):
                continue
            # Se houver duas datas no mesmo trimestre civil, mantém a mais recente (primeira coluna do yfinance)
            if qlbl not in out:
                out[qlbl] = round(v * fx_rate, 2)
        except (TypeError, ValueError, IndexError):
            continue
    return out


def _infer_quarterly_fx_rate(ticker: str, existing_entry: Optional[dict], q_inc) -> float:
    """Determina fator cambial USD->BRL para trimestrais de emissores em moeda estrangeira."""
    if existing_entry and existing_entry.get("_fx_converted"):
        rates = existing_entry.get("fx_rates_used") or {}
        num_rates = [float(v) for k, v in rates.items() if str(k).isdigit() and v]
        if num_rates:
            return float(num_rates[0])
        return rules.FX_DEFAULT_USD_BRL

    # Checagem leve comparando soma de 4 trimestres de receita YF contra receita TTM/anual em BRL
    if existing_entry and q_inc is not None and not getattr(q_inc, "empty", True):
        dre_si = existing_entry.get("dre") or {}
        rec_si_map = dre_si.get("receita_liquida") or {}
        rec_si = rec_si_map.get("ttm")
        if rec_si is None:
            yrs = sorted([k for k in rec_si_map.keys() if str(k).isdigit()], reverse=True)
            rec_si = rec_si_map.get(yrs[0]) if yrs else None
        q_rev = _extract_yf_row_by_quarter(q_inc, ["Total Revenue", "Operating Revenue"], fx_rate=1.0)
        q_vals = [v for v in list(q_rev.values())[:4] if v and v > 0]
        if rec_si and rec_si > 0 and len(q_vals) == 4:
            sum_4q = sum(q_vals)
            if sum_4q > 0:
                ratio = float(rec_si) / float(sum_4q)
                if rules.FX_DETECT_RATIO_MIN <= ratio <= rules.FX_DETECT_RATIO_MAX:
                    return round(ratio, 4)
    return 1.0


def _fetch_quarterly_yf(ticker: str, existing_entry: Optional[dict] = None) -> dict:
    """Coleta rápida dos últimos 4–5 trimestres fechados via yfinance (em BRL)."""
    try:
        yft = yfinance.Ticker("%s.SA" % ticker.upper())
        q_inc = getattr(yft, "quarterly_income_stmt", None)
        q_bal = getattr(yft, "quarterly_balance_sheet", None)
        q_cf = getattr(yft, "quarterly_cashflow", None)
    except Exception:
        return {}

    fx_rate = _infer_quarterly_fx_rate(ticker, existing_entry, q_inc)

    rec = _extract_yf_row_by_quarter(q_inc, ["Total Revenue", "Operating Revenue"], fx_rate)
    ebit = _extract_yf_row_by_quarter(q_inc, ["EBIT", "Operating Income"], fx_rate)
    ebitda = _extract_yf_row_by_quarter(q_inc, ["EBITDA", "Normalized EBITDA"], fx_rate)
    ll = _extract_yf_row_by_quarter(
        q_inc,
        ["Net Income", "Net Income Common Stockholders", "Net Income Including Noncontrolling Interests"],
        fx_rate,
    )

    ml: Dict[str, Optional[float]] = {}
    for qk, ll_v in ll.items():
        rc_v = rec.get(qk)
        if ll_v is not None and rc_v is not None and rc_v > 0:
            ml[qk] = round((ll_v / rc_v) * 100.0, 2)

    pl = _extract_yf_row_by_quarter(
        q_bal,
        ["Stockholders Equity", "Common Stock Equity", "Total Equity Gross Minority Interest"],
        fx_rate,
    )
    net_debt = _extract_yf_row_by_quarter(q_bal, ["Net Debt"], fx_rate)
    tot_debt = _extract_yf_row_by_quarter(q_bal, ["Total Debt"], fx_rate)
    cash_eq = _extract_yf_row_by_quarter(
        q_bal,
        ["Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents"],
        fx_rate,
    )
    for qk, td_v in tot_debt.items():
        if qk not in net_debt and td_v is not None:
            ce_v = cash_eq.get(qk) or 0.0
            net_debt[qk] = round(td_v - ce_v, 2)

    fco = _extract_yf_row_by_quarter(q_cf, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"], fx_rate)
    capex = _extract_yf_row_by_quarter(q_cf, ["Capital Expenditure"], fx_rate)
    fcf: Dict[str, Optional[float]] = {}
    for qk, fco_v in fco.items():
        cap_v = capex.get(qk)
        if fco_v is not None and cap_v is not None:
            fcf[qk] = round(fco_v - abs(cap_v), 2)

    all_qs = set(rec.keys()) | set(ll.keys()) | set(ebit.keys()) | set(pl.keys()) | set(fco.keys())
    if not all_qs:
        return {}

    quarters = sorted(all_qs, key=_quarter_sort_key, reverse=True)
    return {
        "_source":      "yfinance",
        "fx_rate_used": fx_rate if fx_rate != 1.0 else None,
        "last_quarter": quarters[0],
        "quarters":     quarters,
        "dre": {
            "receita_liquida": rec,
            "ebit":            ebit,
            "ebitda":          ebitda,
            "lucro_liquido":   ll,
            "margem_liquida":  ml,
        },
        "balanco": {
            "patrimonio_liquido": pl,
            "divida_liquida":     net_debt,
        },
        "fluxo_caixa": {
            "fco":   fco,
            "capex": capex,
            "fcf":   fcf,
        },
    }


def _fetch_quarterly_si(ticker: str) -> dict:
    """Complemento trimestral histórico via StatusInvest (`getdre?type=2`, até 8-12 trimestres)
    protegido por circuit-breaker de 1h em caso de HTTP 403/429 ou mudança de layout."""
    global _SI_QUARTERLY_CB_UNTIL
    if time.time() < _SI_QUARTERLY_CB_UNTIL:
        return {}

    current_year = datetime.now().year
    url = "https://statusinvest.com.br/acao/getdre"
    params = {
        "code":       ticker.lower(),
        "type":       2,
        "futureData": "false",
        "range.min":  current_year - 3,
        "range.max":  current_year,
    }
    headers = dict(_SI_HEADERS)
    headers["referer"] = "https://statusinvest.com.br/acoes/%s" % ticker.lower()

    try:
        timeout = httpx.Timeout(6.0, read=12.0)
        with httpx.Client(headers=headers, timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url, params=params)
        if resp.status_code in (403, 429, 503):
            _SI_QUARTERLY_CB_UNTIL = time.time() + 3600.0
            return {}
        if resp.status_code != 200:
            return {}
        payload = resp.json()
        if not payload.get("success"):
            return {}
        grid = (payload.get("data") or {}).get("grid") or []
        header = next((r for r in grid if r.get("isHeader")), None)
        if not header:
            return {}

        q_col_map: Dict[str, int] = {}
        for idx, col in enumerate(header.get("columns", [])):
            if col.get("name") == "DATA":
                qlbl = _normalize_calendar_quarter_label(col.get("value", ""))
                if qlbl and qlbl not in q_col_map:
                    q_col_map[qlbl] = idx

        if not q_col_map:
            return {}

        raw_rows: Dict[str, Dict[str, Optional[float]]] = {}
        for item in grid:
            if item.get("isHeader"):
                continue
            cols = item.get("columns", [])
            if not cols:
                continue
            ind_name = (cols[0].get("value") or "").strip()
            if not ind_name:
                continue
            q_dict: Dict[str, Optional[float]] = {}
            for qlbl, cidx in q_col_map.items():
                if cidx < len(cols):
                    q_dict[qlbl] = parse_statusinvest_value(cols[cidx].get("value", ""))
            raw_rows[ind_name] = q_dict

        mapped_dre = _map_fields(raw_rows, _DRE_FIELD_MAP)
        if not mapped_dre:
            return {}
        quarters = sorted(q_col_map.keys(), key=_quarter_sort_key, reverse=True)
        return {
            "_source":      "statusinvest",
            "last_quarter": quarters[0],
            "quarters":     quarters,
            "dre": {
                "receita_liquida": mapped_dre.get("receita_liquida", {}),
                "ebit":            mapped_dre.get("ebit", {}),
                "ebitda":          mapped_dre.get("ebitda", {}),
                "lucro_liquido":   mapped_dre.get("lucro_liquido", {}),
                "margem_liquida":  mapped_dre.get("margem_liquida", {}),
            },
            "balanco": {
                "divida_liquida": mapped_dre.get("divida_liquida", {}),
            },
            "fluxo_caixa": {},
        }
    except Exception:
        return {}


def fetch_quarters(ticker: str, use_si_complement: bool = True) -> Optional[dict]:
    """Combina coleta trimestral primária (`yfinance`) com complemento histórico (`StatusInvest`)."""
    t_up = ticker.upper()
    existing = repo.get_financials(t_up)
    yf_q = _fetch_quarterly_yf(t_up, existing_entry=existing)
    si_q = {}
    if use_si_complement:
        si_q = _fetch_quarterly_si(t_up)
        if si_q:
            time.sleep(_SI_DELAY)

    if not yf_q and not si_q:
        return None

    # Mescla priorizando StatusInvest em DRE BRL auditada quando disponível e yfinance em Balanço/FCO/recentes
    merged_dre: Dict[str, Dict[str, Optional[float]]] = {}
    for m_key in ("receita_liquida", "ebit", "ebitda", "lucro_liquido", "margem_liquida"):
        d_yf = (yf_q.get("dre") or {}).get(m_key) or {}
        d_si = (si_q.get("dre") or {}).get(m_key) or {}
        comb = dict(d_si)
        for qk, qv in d_yf.items():
            if comb.get(qk) is None and qv is not None:
                comb[qk] = qv
        if comb:
            merged_dre[m_key] = comb

    merged_bal: Dict[str, Dict[str, Optional[float]]] = {}
    for m_key in ("patrimonio_liquido", "divida_liquida"):
        b_yf = (yf_q.get("balanco") or {}).get(m_key) or {}
        b_si = (si_q.get("balanco") or {}).get(m_key) or {}
        comb = dict(b_si)
        for qk, qv in b_yf.items():
            if comb.get(qk) is None and qv is not None:
                comb[qk] = qv
        if comb:
            merged_bal[m_key] = comb

    merged_cf = (yf_q.get("fluxo_caixa") or {}).copy()

    all_qs = set(yf_q.get("quarters") or []) | set(si_q.get("quarters") or [])
    quarters = sorted(all_qs, key=_quarter_sort_key, reverse=True)
    if not quarters:
        return None

    src = "yfinance+statusinvest" if (yf_q and si_q) else (yf_q.get("_source") or si_q.get("_source") or "yfinance")
    return {
        "_source":      src,
        "last_updated": datetime.now().isoformat(),
        "last_quarter": quarters[0],
        "quarters":     quarters,
        "dre":          merged_dre,
        "balanco":      merged_bal,
        "fluxo_caixa":  merged_cf,
    }


def _latest_cvm_window_date(today: Optional[date] = None) -> date:
    """Retorna a última data-marco oficial de entrega de DFP/ITR na CVM:
      - 01/abr (DFP 4T ano anterior)
      - 16/mai (ITR 1T)
      - 16/ago (ITR 2T)
      - 16/nov (ITR 3T)
    """
    d = today or datetime.now().date()
    windows = [
        date(d.year - 1, 11, 16),
        date(d.year, 4, 1),
        date(d.year, 5, 16),
        date(d.year, 8, 16),
        date(d.year, 11, 16),
    ]
    passed = [w for w in windows if w <= d]
    return max(passed) if passed else date(d.year - 1, 11, 16)


def get_quarterly_queue(limit: int = rules.QUARTERLY_QUEUE_BATCH_DAY) -> List[str]:
    """Seleciona até `limit` (12) ativos prioritários do universo ativo (Screening +
    Carteira + Favoritos + Radar) para atualização trimestral suave."""
    active = []
    seen = set()

    def _add_many(items):
        for t in items:
            tu = (t or "").strip().upper()
            if tu and tu not in seen and repo.is_ticker_valid(tu):
                seen.add(tu)
                active.append(tu)

    _add_many([m.get("ticker") for m in repo.get_monitoring_stocks()])
    try:
        from services import portfolio_service
        _add_many(portfolio_service.load_tickers())
    except Exception:
        pass
    _add_many((repo.get_favoritos() or {}).get("tickers") or [])
    _add_many([r.get("ticker") for r in ((repo.get_radar() or {}).get("items") or []) if isinstance(r, dict)])

    all_fin = repo.get_all_financials()
    cvm_cutoff = _latest_cvm_window_date()
    missing_tri: List[str] = []
    stale_tri: List[Tuple[str, str]] = []

    for t in active:
        entry = all_fin.get(t) or {}
        tri = entry.get("trimestral")
        if not isinstance(tri, dict) or not tri.get("quarters"):
            missing_tri.append(t)
            continue
        lu_str = tri.get("last_updated") or entry.get("last_updated") or ""
        try:
            lu_dt = datetime.fromisoformat(lu_str)
            if lu_dt.date() < cvm_cutoff or (datetime.now() - lu_dt) > timedelta(days=21):
                stale_tri.append((lu_str, t))
        except ValueError:
            stale_tri.append(("", t))

    stale_tri.sort(key=lambda x: x[0])
    ordered = missing_tri + [t for _, t in stale_tri]
    return ordered[: max(1, int(limit))]


def update_quarters(
    tickers: Optional[List[str]] = None,
    force: bool = False,
    limit: int = rules.QUARTERLY_QUEUE_BATCH_DAY,
) -> dict:
    """Executa coleta trimestral para `tickers` (ou fila automática `get_quarterly_queue`)
    e persiste em lote via `repo.save_financials_batch` (Smart Merge)."""
    targets = [t.upper() for t in tickers] if tickers else get_quarterly_queue(limit=limit)
    if not targets:
        print("Fila trimestral em dia — nenhum ticker pendente.")
        return {}

    results: dict = {}
    batch_to_save: dict = {}
    total = len(targets)

    for i, t_up in enumerate(targets, 1):
        if not force:
            existing = repo.get_financials(t_up) or {}
            tri_old = existing.get("trimestral") or {}
            lu = tri_old.get("last_updated")
            if lu and tri_old.get("quarters"):
                try:
                    if (datetime.now() - datetime.fromisoformat(lu)) < timedelta(days=7):
                        results[t_up] = tri_old
                        print("[%4d/%d] %-10s SKIP trimestral recente (%s)" % (i, total, t_up, tri_old.get("last_quarter")))
                        continue
                except ValueError:
                    pass

        tri = fetch_quarters(t_up)
        results[t_up] = tri
        if tri:
            batch_to_save[t_up] = {"trimestral": tri}
            print(
                "[%4d/%d] %-10s trimestres=%2d  ultimo=%-7s  fonte=%s"
                % (i, total, t_up, len(tri.get("quarters", [])), tri.get("last_quarter"), tri.get("_source"))
            )
        else:
            print("[%4d/%d] %-10s sem dados trimestrais" % (i, total, t_up))

    if batch_to_save:
        repo.save_financials_batch(batch_to_save, allow_shrink=False)

    return results


if __name__ == "__main__":
    flags     = [a for a in sys.argv[1:] if a.startswith("--")]
    args      = [a for a in sys.argv[1:] if not a.startswith("--")]
    force     = "--force" in flags
    do_update = "--update" in flags
    do_quarts = "--quarters" in flags

    if do_quarts:
        tickers_arg = [t.upper() for t in args] if args else None
        update_quarters(tickers=tickers_arg, force=force)
    elif do_update:
        current_year = datetime.now().year
        stale = get_stale_tickers(min_gap=2)
        if not stale:
            print("Nenhum ticker defasado encontrado (todos com dados ate %d ou mais recente)." % (current_year - 1))
        else:
            skip_note = "" if force else "  (use --force para reprocessar os buscados recentemente)"
            print("Tickers defasados detectados (%d):%s" % (len(stale), skip_note))
            for ticker, ultimo_ano in stale:
                faltam = list(range(ultimo_ano + 1, current_year))
                print("  %-12s ultimo=%d  faltam=%s" % (ticker, ultimo_ano, faltam))
            print("")
            tickers_stale = [t for t, _ in stale]
            update_all(tickers=tickers_stale, force=force)
    else:
        tickers_arg = [t.upper() for t in args] if args else None
        update_all(tickers=tickers_arg, force=force)
