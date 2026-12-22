"""
API server para o frontend YFINANCE.

Serve os dados JSON do backend e dados de gráfico via yfinance.

Endpoints:
    GET /                     → frontend/index.html
    GET /api/decision         → decision_stocks.json
    GET /api/valuation/<t>    → valuations.json[ticker]
    GET /api/history/<t>      → stock_history.json[ticker]
    GET /api/chart/<t>        → OHLCV 6 meses via yfinance

Uso:
    cd YFINANCE_REFACTOR/backend
    python api_server.py
    Acesse: http://localhost:5000
"""

import copy
import json
import math
import os
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

import yfinance
from flask import Flask, jsonify, request, send_file, send_from_directory

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import rules
from repositories import custody_repository
from repositories import stock_repository as repo
from services import decision_service
from services import market_service
from services import swing_service
from services import swing_journal_service
from services import portfolio_service
from services import portfolio_operations_service
from services import position_sizing_service
from services import darf_service
from services import dividend_service
from services import history_dashboard_service
from services import history_fetcher
from services import financials_fetcher
from services import stock_validator
from services import valuation_calculator
from services.price_service import PriceService as _PriceService

_price_svc = _PriceService()

BASE_DIR     = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.join(os.path.dirname(BASE_DIR), "frontend")
DATA_DIR     = os.path.join(BASE_DIR, "data")

app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path="/static")


# ---------------------------------------------------------------------------
# Static files
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return send_from_directory(FRONTEND_DIR, "index.html")


# ---------------------------------------------------------------------------
# API — decision_stocks.json
# ---------------------------------------------------------------------------

@app.route("/api/sectors")
def sectors():
    return jsonify(repo.get_all_sectors())


@app.route("/api/decision")
def decision():
    data = copy.deepcopy(repo.get_decision_stocks_payload())

    # Inclui tickers do monitoring_stocks que falharam no fetch de preço
    # (sem preço ao vivo, decision_service os pula — cards ficam em branco nos favoritos)
    try:
        mon_stocks = repo.get_monitoring_stocks()
        in_decision = {s["ticker"] for s in data.get("stocks", [])}
        for m in mon_stocks:
            if m["ticker"] not in in_decision:
                fallback_entry = {
                    "ticker":               m["ticker"],
                    "price_now":            m.get("price_now"),
                    "zone":                 m.get("zone"),
                    "rank":                 m.get("rank"),
                    "weighted_score":       m.get("weighted_score"),
                    "dy_real":              m.get("dy_real"),
                    "avg_dividends_5y":     m.get("avg_dividends_5y"),
                    "payout":               m.get("payout"),
                    "piotroski_score":      m.get("piotroski_score"),
                    "piotroski_label":      m.get("piotroski_label"),
                    "buffett_moat_score":   m.get("buffett_moat_score"),
                    "buffett_moat_label":   m.get("buffett_moat_label"),
                    "fcf_lucro_ratio":      m.get("fcf_lucro_ratio"),
                    "sector":               m.get("sector"),
                    "segmento":             m.get("sector"),
                    "price_target_6pct":    m.get("price_target_6pct"),
                    "price_target_8pct":    m.get("price_target_8pct"),
                    # campos ausentes no monitoring — ficam null (card mostra —)
                    "gain_pct":             None,
                    "p_now_p_min":          None,
                    "accumulation_score":   None,
                    "is_gold":              False,
                    "is_bronze":            False,
                    "is_buffett_seal":      False,
                    "is_below_vpa_target":  False,
                    "owner_earnings_positivo": m.get("owner_earnings_positivo"),
                }
                fallback_entry["unified_rank"] = decision_service._calc_unified_rank(fallback_entry)
                data["stocks"].append(fallback_entry)
    except Exception:
        pass  # monitoring indisponível: retorna só decision normalmente

    # Google Finance e yfinance falharam na última tentativa → provável ticker desabilitado na B3
    prices = repo.get_all_prices()
    for s in data.get("stocks", []):
        s["price_unavailable"] = bool((prices.get(s["ticker"]) or {}).get("fetch_failed"))

    return jsonify(data)


@app.route("/api/market")
def market():
    data = market_service.load()
    if data is None:
        data = market_service.fetch()
    return jsonify(data)


# ---------------------------------------------------------------------------
# API — valuation detalhado
# ---------------------------------------------------------------------------

@app.route("/api/valuation/<ticker>")
def valuation(ticker):
    t = ticker.upper()
    entry = repo.get_valuation(t)
    if entry is None:
        # Fallback: calcula sem restrições (para ativos da carteira fora do screening)
        entry = valuation_calculator.calculate(t, force=True)
        if entry is None:
            return jsonify({"error": "not found"}), 404
    live_price = repo.get_price(t) or entry.get("price_now")
    all_vals = repo.get_all_valuations()
    arq_medians = decision_service.compute_archetype_medians(all_vals)
    entry = valuation_calculator.refresh_live_valuation_metrics(
        entry, live_price, archetype_medians=arq_medians
    )
    ind = repo.get_indicators_by_ticker(t) or {}
    entry["companyname"] = ind.get("companyname", "")
    hist_entry = repo.get_history(t) or {}
    rank_in = decision_service.build_unified_rank_input(entry, history=hist_entry)
    entry["unified_rank"] = decision_service._calc_unified_rank(rank_in)
    if entry.get("dcf") is None:
        _moat = entry.get("buffett_moat") or {}
        _cf = _moat.get("cashflow_values") or {}
        _inds = entry.get("indicators") or {}
        entry["dcf"] = valuation_calculator._calc_dcf(
            entry.get("price_now"),
            _inds.get("p_l"),
            _inds.get("cagr_lucro"),
            _cf.get("fcf_lucro_ratio"),
            _moat.get("label"),
        )

    # Timing EOD + Quadrante ao vivo + Plano de 3 Tranches & Guarda DARF (Etapa 5)
    sw_list = repo.load_swing_data() or []
    sw_entry = next((s for s in sw_list if str(s.get("ticker") or "").upper() == t), None)
    entry["swing"] = sw_entry
    entry["ias_score"] = (sw_entry or {}).get("ias_score")
    entry["ias_components"] = (sw_entry or {}).get("ias_components")
    quad_in = {
        "current_year_status": (entry.get("current_year") or {}).get("status"),
        "zone":                entry.get("zone"),
        "margin_of_safety":    (entry.get("dcf") or {}).get("margin_of_safety"),
        "convergence_score":   (entry.get("convergence") or {}).get("score"),
        "price_now":           entry.get("price_now"),
    }
    quadrant, priority = decision_service.classify_entry_quadrant(quad_in, swing_entry=sw_entry)
    entry["quadrant"] = quadrant
    entry["entry_priority"] = priority

    try:
        cons = portfolio_service._consolidated()
        all_p = repo.get_all_prices()
        total_port = 0.0
        for tk_c, d_c in cons.items():
            pr_c = (all_p.get(tk_c) or {}).get("price_now")
            if pr_c and pr_c > 0:
                total_port += pr_c * d_c["qtd"]
            else:
                total_port += (d_c["total_inv"] + d_c["retorno"])
        pos_c = cons.get(t) or {}
        darf_sum = darf_service.current_month()
    except Exception:
        total_port = 0.0
        pos_c = {}
        darf_sum = {}

    entry["position_plan"] = position_sizing_service.build_position_plan(
        ticker=t,
        val=entry,
        dec_entry={"quadrant": quadrant, "unified_rank": entry.get("unified_rank"), "is_best": entry.get("is_best")},
        swing_entry=sw_entry,
        total_portfolio_brl=total_port,
        current_qty=int(pos_c.get("qtd") or 0),
        current_avg_price=pos_c.get("preco_medio"),
        darf_summary=darf_sum,
    )
    return jsonify(entry)


# ---------------------------------------------------------------------------
# API — demonstrativos anuais + trimestrais (`1T..4T`) e fila trimestral
# ---------------------------------------------------------------------------

_quarters_lock = threading.Lock()
_quarters_running = False
_quarters_last_run = None


@app.route("/api/financials/<ticker>")
def get_financials_detail(ticker):
    t = ticker.upper()
    fin = valuation_calculator._get_financials_with_sibling(t)
    if fin is None:
        return jsonify({"error": "not found"}), 404
    val = repo.get_valuation(t)
    arq = (val or {}).get("archetype") or "COMPOUNDERS_GERAL"
    pulse = valuation_calculator.calc_current_year_pulse(fin, archetype=arq)
    return jsonify({
        "ticker":       t,
        "dre":          fin.get("dre") or {},
        "balanco":      fin.get("balanco") or {},
        "fluxo_caixa":  fin.get("fluxo_caixa") or {},
        "trimestral":   fin.get("trimestral") or {},
        "current_year": pulse,
    })


@app.route("/api/financials/refresh_quarters", methods=["POST"])
def refresh_quarters_api():
    global _quarters_running, _quarters_last_run
    body = request.get_json(silent=True) or {}
    tickers = body.get("tickers")
    limit = int(body.get("limit") or 12)
    force = bool(body.get("force", False))

    with _quarters_lock:
        if _quarters_running:
            return jsonify({"status": "running", "last_run": _quarters_last_run})
        _quarters_running = True

    def _worker():
        global _quarters_running, _quarters_last_run
        try:
            updated = financials_fetcher.update_quarters(tickers=tickers, force=force, limit=limit)
            if updated:
                valuation_calculator.update_all(tickers=list(updated.keys()))
            _quarters_last_run = datetime.now().isoformat()
        finally:
            with _quarters_lock:
                _quarters_running = False

    threading.Thread(target=_worker, daemon=True).start()
    return jsonify({"status": "started"})


@app.route("/api/financials/refresh_quarters/status")
def refresh_quarters_status():
    return jsonify({"running": _quarters_running, "last_run": _quarters_last_run})


# ---------------------------------------------------------------------------
# API — histórico (dividendos por ano, lucro)
# ---------------------------------------------------------------------------

@app.route("/api/history/<ticker>")
def history(ticker):
    entry = repo.get_history(ticker.upper())
    if entry is None:
        return jsonify({"error": "not found"}), 404
    return jsonify(entry)


# ---------------------------------------------------------------------------
# API — dividendos pagos no ano corrente (YTD)
# ---------------------------------------------------------------------------

@app.route("/api/dividends_ytd/<ticker>")
def dividends_ytd(ticker):
    """Gráfico "Dividendos por ano" do modal. Lê o mesmo cache da mini-coluna da
    Carteira (dividend_service); falha do yfinance → 0.0, como sempre foi."""
    paid = dividend_service.ytd_paid(ticker.upper())
    return jsonify({"year": datetime.now().year, "paid": paid if paid is not None else 0.0})


# ---------------------------------------------------------------------------
# API — carteira B3
# ---------------------------------------------------------------------------

@app.route("/api/portfolio")
def portfolio():
    data = portfolio_service.load()
    try:
        data["last_operation"] = portfolio_operations_service.last_operation()
    except Exception:
        data["last_operation"] = None   # diário ilegível não pode derrubar a carteira
    return jsonify(data)


def _portfolio_op_response(fn, *args):
    """Mapeia os erros das operações ± para HTTP: validação 400, conflito 409, gravação 500."""
    try:
        return jsonify(fn(*args))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except custody_repository.CustodyConflict as e:
        return jsonify({"error": str(e)}), 409
    except custody_repository.CustodyWriteError as e:
        return jsonify({"error": "%s — a planilha não foi alterada." % e}), 500
    except Exception as e:
        return jsonify({"error": "Erro inesperado: %s" % e}), 500


@app.route("/api/portfolio/operations/preview", methods=["POST"])
def portfolio_operation_preview():
    """Botão ± da Carteira: valida e calcula antes → depois, sem gravar."""
    return _portfolio_op_response(portfolio_operations_service.preview,
                                  request.get_json(force=True) or {})


@app.route("/api/portfolio/operations", methods=["POST"])
def portfolio_operation_apply():
    """Botão ± da Carteira: grava a compra/venda como linha nova na planilha de custódia."""
    return _portfolio_op_response(portfolio_operations_service.apply,
                                  request.get_json(force=True) or {})


@app.route("/api/portfolio/operations/undo", methods=["POST"])
def portfolio_operation_undo():
    """Desfaz a última operação ± (restaura o backup, se a planilha não mudou depois)."""
    return _portfolio_op_response(lambda: {"undone": portfolio_operations_service.undo_last()})


@app.route("/api/portfolio/tickers")
def portfolio_tickers():
    """Tickers em custódia (só lê o XLS da B3) — destaque das linhas no Screening —
    e o preço médio de cada um, para a linha de PM no gráfico do modal de detalhe."""
    return jsonify({
        "tickers":    portfolio_service.load_tickers(),
        "avg_prices": portfolio_service.load_avg_prices(),
    })


@app.route("/api/portfolio/history")
def portfolio_history():
    """Dashboard de histórico de proventos (aba Carteira → Histórico):
    série acumulada + patrimônio, agregação por ano/trimestre, marcos de 10K
    e previsão do próximo marco. Lê data/History/B3.xlsx."""
    return jsonify(history_dashboard_service.load())


# ---------------------------------------------------------------------------
# API — favoritos, radar e backup do cofre
# ---------------------------------------------------------------------------

def _load_favoritos():
    return repo.get_favoritos()


def _save_favoritos(data):
    repo.save_favoritos(data)


def _load_radar():
    return repo.get_radar()


def _save_radar(data):
    repo.save_radar(data)


@app.route("/api/backup/export")
def export_vault_backup():
    """Exporta e baixa o Cofre Histórico Frio portável (`b3_vault_YYYY-MM-DD.sqlite`)."""
    try:
        sqlite_path = repo.export_cold_vault_sqlite()
        return send_file(
            sqlite_path,
            mimetype="application/vnd.sqlite3",
            as_attachment=True,
            download_name=os.path.basename(sqlite_path),
        )
    except Exception as e:
        return jsonify({"error": "Falha ao exportar cofre SQLite: %s" % e}), 500


@app.route("/api/favoritos")
def get_favoritos():
    return jsonify(_load_favoritos())


@app.route("/api/favoritos", methods=["POST"])
def save_favoritos():
    body = request.get_json(force=True)
    tickers = body.get("tickers", [])
    data = {"tickers": [t.upper() for t in tickers], "last_updated": datetime.now().isoformat()}
    _save_favoritos(data)
    return jsonify(data)


# ---------------------------------------------------------------------------
# API — radar
# ---------------------------------------------------------------------------

@app.route("/api/radar")
def get_radar():
    return jsonify(_load_radar())


@app.route("/api/radar", methods=["POST"])
def save_radar():
    body = request.get_json(force=True)
    data = _load_radar()
    data["items"] = body.get("items", [])
    data["last_updated"] = datetime.now().isoformat()
    _save_radar(data)
    return jsonify(data)


@app.route("/api/radar/alerts")
def get_radar_alerts():
    data = _load_radar()
    now = datetime.now()
    dismissed = {(d["ticker"], d["type"]): d["until"] for d in data.get("dismissed", [])}
    alerts = []
    prices = {}
    for item in data.get("items", []):
        ticker = item["ticker"]
        price  = repo.get_price(ticker)
        if price is None:
            price = _price_svc.fetch_from_google(ticker)
            if price is None or price <= 0:
                price = _price_svc.fetch_from_yfinance(ticker)
            if price is not None and price > 0:
                repo.save_price(ticker, price)
        if price is not None:
            prices[ticker] = round(price, 2)
        else:
            continue
        for atype, threshold, triggered in [
            ("buy",  item.get("price_buy"),  item.get("price_buy")  is not None and price <= item.get("price_buy")),
            ("sell", item.get("price_sell"), item.get("price_sell") is not None and price >= item.get("price_sell")),
        ]:
            if not triggered:
                continue
            until_str = dismissed.get((ticker, atype))
            if until_str:
                try:
                    if datetime.fromisoformat(until_str) > now:
                        continue
                except ValueError:
                    pass
            alerts.append({"ticker": ticker, "type": atype, "price": round(price, 2), "threshold": round(threshold, 2), "source": "radar"})

    # --- alertas de stop/alvo das operações de swing abertas (sempre exibidos
    #     enquanto a operação seguir aberta — sem "dispensar") ---
    try:
        open_pos = [p for p in repo.load_swing_positions() if p.get("status") != "closed"]
        for p in open_pos:
            t = p.get("ticker")
            if t in prices:
                continue
            pr = repo.get_price(t)
            if pr is None:
                pr = _price_svc.fetch_from_google(t)
                if pr is None or pr <= 0:
                    pr = _price_svc.fetch_from_yfinance(t)
                if pr is not None and pr > 0:
                    repo.save_price(t, pr)
            if pr is not None and pr > 0:
                prices[t] = round(pr, 2)
        for a in swing_journal_service.position_alerts(open_pos, prices):
            a["source"] = "swing"
            alerts.append(a)
    except Exception:
        pass

    return jsonify({"alerts": alerts, "prices": prices})


@app.route("/api/radar/dismiss", methods=["POST"])
def dismiss_radar_alert():
    from datetime import timedelta
    body   = request.get_json(force=True)
    ticker = body.get("ticker", "").upper()
    atype  = body.get("type", "")
    data   = _load_radar()
    until_dt = datetime.now() + timedelta(hours=24)
    data["dismissed"] = [d for d in data.get("dismissed", []) if not (d["ticker"] == ticker and d["type"] == atype)]
    data["dismissed"].append({"ticker": ticker, "type": atype, "until": until_dt.isoformat(timespec="seconds")})
    data["last_updated"] = datetime.now().isoformat()
    _save_radar(data)
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# API — gráfico OHLCV 6 meses
# ---------------------------------------------------------------------------

@app.route("/api/chart/<ticker>")
def chart(ticker):
    yf_ticker_str = f"{ticker.upper()}.SA"
    try:
        yf = yfinance.Ticker(yf_ticker_str)
        hist = yf.history(period="6mo")

        if hist.empty:
            return jsonify({"error": "no data"}), 404

        def safe_float(v):
            try:
                f = float(v)
                return None if math.isnan(f) else round(f, 2)
            except Exception:
                return None

        def safe_int(v):
            try:
                f = float(v)
                return 0 if math.isnan(f) else int(f)
            except Exception:
                return 0

        dates   = [d.strftime("%Y-%m-%d") for d in hist.index]
        closes  = [safe_float(v) for v in hist["Close"]]
        highs   = [safe_float(v) for v in hist["High"]]
        lows    = [safe_float(v) for v in hist["Low"]]
        volumes = [safe_int(v) for v in hist["Volume"]]

        return jsonify({
            "dates":   dates,
            "closes":  closes,
            "highs":   highs,
            "lows":    lows,
            "volumes": volumes,
        })

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/swing")
def get_swing():
    data = repo.load_swing_data()
    return jsonify(data)


@app.route("/api/swing/chart/<ticker>")
def get_swing_chart(ticker):
    t = ticker.upper()
    try:
        yf_obj = yfinance.Ticker(t + ".SA")
        hist   = yf_obj.history(period="6mo")
        if hist.empty:
            return jsonify({"error": "no data"}), 404

        closes = []
        dates  = []
        for idx, row in hist.iterrows():
            try:
                v = float(row["Close"])
                if not math.isnan(v):
                    closes.append(round(v, 2))
                    dates.append(idx.strftime("%Y-%m-%d"))
            except (TypeError, ValueError):
                pass

        if not closes:
            return jsonify({"error": "no valid closes"}), 404

        bb   = swing_service.calc_bb_series(closes)
        ma   = swing_service.calc_ma_series(closes)
        rsi  = swing_service.calc_rsi_series(closes)
        macd = swing_service.calc_macd_series(closes)

        return jsonify({
            "ticker":      t,
            "dates":       dates,
            "closes":      closes,
            "bb_upper":    bb["upper"],
            "bb_middle":   bb["middle"],
            "bb_lower":    bb["lower"],
            "ma20":        ma["ma20"],
            "ma50":        ma["ma50"],
            "rsi":         rsi,
            "macd_line":   macd["macd_line"],
            "macd_signal": macd["signal_line"],
            "macd_hist":   macd["histogram"],
        })

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/swing/refresh", methods=["POST"])
def refresh_swing():
    """Força a re-coleta dos ativos e o recálculo dos sinais agora, sem esperar
    o scheduler de 23h. Roda swing_service em background (a coleta dos ~127
    tickers leva 1-3 min) e retorna imediatamente. O frontend acompanha o
    progresso via GET /api/swing/refresh/status."""
    with _swing_lock:
        if _swing_running:
            return jsonify({"status": "running"})
    threading.Thread(target=_do_swing_run, daemon=True,
                     name="swing-manual-refresh").start()
    return jsonify({"status": "started"})


@app.route("/api/swing/refresh/status")
def refresh_swing_status():
    with _swing_lock:
        running = _swing_running
    data = repo.load_swing_data()
    updated = data[0]["updated_at"] if data else None
    return jsonify({"running": running, "updated_at": updated})


# ---------------------------------------------------------------------------
# API — diário de operações de swing (compras/vendas; vendas do mês em /api/darf)
# ---------------------------------------------------------------------------

@app.route("/api/swing/positions")
def get_swing_positions():
    return jsonify(swing_journal_service.list_positions())


@app.route("/api/swing/positions", methods=["POST"])
def add_swing_position():
    body = request.get_json(force=True)
    try:
        pos = swing_journal_service.add_position(body)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(pos)


@app.route("/api/swing/positions/<pos_id>/close", methods=["POST"])
def close_swing_position(pos_id):
    body = request.get_json(force=True)
    try:
        pos = swing_journal_service.close_position(
            pos_id, body.get("exit_price"), body.get("exit_date"))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except KeyError:
        return jsonify({"error": "operacao nao encontrada"}), 404
    return jsonify(pos)


@app.route("/api/swing/positions/<pos_id>", methods=["PUT"])
def update_swing_position(pos_id):
    body = request.get_json(force=True)
    try:
        pos = swing_journal_service.update_position(pos_id, body)
    except KeyError:
        return jsonify({"error": "operacao nao encontrada"}), 404
    return jsonify(pos)


@app.route("/api/swing/positions/<pos_id>", methods=["DELETE"])
def delete_swing_position(pos_id):
    ok = swing_journal_service.delete_position(pos_id)
    if not ok:
        return jsonify({"error": "operacao nao encontrada"}), 404
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# API — vendido no mês (vendas de ações: Carteira ± + Swing) vs. limite de isenção
# ---------------------------------------------------------------------------

@app.route("/api/darf")
def get_darf():
    """Card "Vendido no mês" — o mesmo dado para a Carteira → Ações e o Swing."""
    try:
        return jsonify(darf_service.current_month())
    except Exception as e:
        return jsonify({"error": "Não foi possível somar as vendas do mês: %s" % e}), 500


# ---------------------------------------------------------------------------
# Schedulers Coordenados (Etapa 5)
#   1. Loop 30m : decision_service + market_service
#   2. Loop EOD : swing_service às 18:30 BRT (dias úteis) ou se idade >= 23h
#   3. Loop 19h : manutenção diária leve (fila trimestral 12/dia + recálculo)
# ---------------------------------------------------------------------------

REFRESH_INTERVAL_HOURS = 0.5
_BRT = timezone(timedelta(hours=-3))

_pipeline_lock = threading.Lock()
_swing_lock = threading.Lock()
_swing_running = False


def _run_decision():
    """Executa decision_service e market_service sob coordenação de `_pipeline_lock`."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print("[scheduler] %s — iniciando decision_service..." % now)
    with _pipeline_lock:
        try:
            decision_service.run()
            print("[scheduler] %s — decision_service concluído." % now)
        except Exception as e:
            print("[scheduler] ERRO em decision_service: %s" % e)
        try:
            market_service.fetch()
            print("[scheduler] %s — market_service concluído." % now)
        except Exception as e:
            print("[scheduler] ERRO em market_service: %s" % e)


def _scheduler_loop():
    """Loop de background: executa imediatamente e depois a cada 30 min."""
    _run_decision()
    while True:
        time.sleep(REFRESH_INTERVAL_HOURS * 3600)
        _run_decision()


def _do_swing_run():
    """Executa swing_service.run() garantindo execução única e atualizando decision_stocks ao final."""
    global _swing_running
    with _swing_lock:
        if _swing_running:
            return False
        _swing_running = True
    try:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print("[swing] %s — iniciando swing_service..." % now)
        swing_service.run()
        with _pipeline_lock:
            decision_service.run()
        print("[swing] %s — concluído (+ decision_stocks sincronizado)." % now)
    except Exception as e:
        print("[swing] ERRO: %s" % e)
    finally:
        with _swing_lock:
            _swing_running = False
    return True


def _swing_update_loop():
    """Dispara swing_service após o fechamento da B3 (`18:30 BRT` em dias úteis)
    ou no boot caso `swing_data.json` esteja ausente ou com idade >= 23h."""
    last_eod_date = None
    while True:
        now_brt = datetime.now(_BRT)
        data = repo.load_swing_data()
        needs_boot_or_stale = True
        if data:
            try:
                last = datetime.strptime(data[0]["updated_at"], "%Y-%m-%dT%H:%M:%S")
                age_hours = (datetime.now() - last).total_seconds() / 3600.0
                needs_boot_or_stale = age_hours >= 23.0
            except Exception:
                needs_boot_or_stale = True

        is_weekday_eod = (
            now_brt.weekday() < 5
            and (now_brt.hour, now_brt.minute) >= (rules.SWING_RUN_HOUR_BRT, rules.SWING_RUN_MINUTE_BRT)
            and last_eod_date != now_brt.date()
        )

        if needs_boot_or_stale or is_weekday_eod:
            if _do_swing_run():
                last_eod_date = now_brt.date()

        time.sleep(600)


def _daily_maintenance_loop():
    """Manutenção leve diária às 19:00 BRT em dias úteis:
    processa até 12 ativos da fila trimestral CVM e recalcula os valuations afetados."""
    last_maint_date = None
    while True:
        time.sleep(900)
        now_brt = datetime.now(_BRT)
        if now_brt.weekday() >= 5 or now_brt.hour < 19 or last_maint_date == now_brt.date():
            continue
        last_maint_date = now_brt.date()
        try:
            q_updated = financials_fetcher.update_quarters(limit=rules.QUARTERLY_QUEUE_BATCH_DAY)
            if q_updated:
                with _pipeline_lock:
                    valuation_calculator.update_all(tickers=list(q_updated.keys()))
                    decision_service.run()
        except Exception as e:
            print("[maintenance] ERRO na fila diária: %s" % e)


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))

    t = threading.Thread(target=_scheduler_loop, daemon=True, name="decision-scheduler")
    t.start()

    t2 = threading.Thread(target=_swing_update_loop, daemon=True, name="swing-scheduler")
    t2.start()

    t3 = threading.Thread(target=_daily_maintenance_loop, daemon=True, name="daily-maintenance")
    t3.start()

    print(f"\n  YFINANCE API  →  http://localhost:{port}")
    print(f"  Frontend      →  {FRONTEND_DIR}")
    print(f"  Scheduler     →  decision_service a cada {REFRESH_INTERVAL_HOURS}h\n")
    app.run(host="0.0.0.0", port=port, debug=False)
