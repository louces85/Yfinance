"""
swing_service.py — Indicadores técnicos para swing trade.

Funções puras de cálculo (calc_*) + run() que busca yfinance e salva JSON.
Atualização: uma vez por dia (daemon thread em api_server.py).
"""

import math
import os
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import yfinance

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import repositories.stock_repository as repo
from config import rules

_BRT = timezone(timedelta(hours=-3))


# ---------------------------------------------------------------------------
# Funções puras de cálculo
# ---------------------------------------------------------------------------

def calc_rsi(closes, period=14):
    """Retorna RSI (0-100) ou None se dados insuficientes."""
    if len(closes) < period + 1:
        return None

    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains  = [max(d, 0.0) for d in deltas]
    losses = [max(-d, 0.0) for d in deltas]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0.0:
        return 100.0

    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def _ema_series(values, period):
    """Retorna série completa de EMA para um período dado."""
    if len(values) < period:
        return []
    k = 2.0 / (period + 1)
    ema = sum(values[:period]) / period
    result = [ema]
    for v in values[period:]:
        ema = v * k + ema * (1.0 - k)
        result.append(ema)
    return result


def calc_macd(closes, fast=12, slow=26, signal_period=9):
    """Retorna (macd_value, signal_line, is_bullish).
    is_bullish = True quando macd_value > signal_line no último fechamento.
    Retorna (None, None, False) se dados insuficientes."""
    if len(closes) < slow + signal_period:
        return None, None, False

    ema_fast = _ema_series(closes, fast)
    ema_slow = _ema_series(closes, slow)

    if not ema_fast or not ema_slow:
        return None, None, False

    n = len(ema_slow)
    ema_fast_aligned = ema_fast[-n:]
    macd_line = [ema_fast_aligned[i] - ema_slow[i] for i in range(n)]

    sig_series = _ema_series(macd_line, signal_period)
    if not sig_series:
        return None, None, False

    macd_val = macd_line[-1]
    sig_val  = sig_series[-1]
    return round(macd_val, 4), round(sig_val, 4), macd_val > sig_val


def calc_bb(closes, period=20, num_std=2):
    """Retorna (upper, middle, lower, signal).
    signal = True quando preço atual <= banda inferior.
    Retorna (None, None, None, False) se dados insuficientes."""
    if len(closes) < period:
        return None, None, None, False

    window   = closes[-period:]
    mean     = sum(window) / period
    variance = sum((x - mean) ** 2 for x in window) / period
    std      = math.sqrt(variance)

    upper  = round(mean + num_std * std, 2)
    middle = round(mean, 2)
    lower  = round(mean - num_std * std, 2)
    signal = closes[-1] <= lower

    return upper, middle, lower, signal


def calc_ma_cross(closes, fast=20, slow=50):
    """Retorna (ma_fast, ma_slow, is_golden_cross).
    is_golden_cross = True quando MA20 > MA50.
    Retorna (None, None, False) se dados insuficientes."""
    if len(closes) < slow:
        return None, None, False

    ma_fast = round(sum(closes[-fast:]) / fast, 2)
    ma_slow = round(sum(closes[-slow:]) / slow, 2)
    return ma_fast, ma_slow, ma_fast > ma_slow


def calc_sma(values, period):
    """SMA escalar dos últimos 'period' valores. None se insuficiente."""
    if len(values) < period:
        return None
    return round(sum(values[-period:]) / period, 4)


def _sma_at(values, period, offset=0):
    """SMA de 'period' valores terminando 'offset' posições antes do fim."""
    end = len(values) - offset
    start = end - period
    if start < 0:
        return None
    return sum(values[start:end]) / period


def classify_trend(closes):
    """Retorna 'ALTA' | 'BAIXA' | 'LATERAL' com base em MA50, MA200 e inclinação da MA50."""
    ma50 = calc_sma(closes, 50)
    ma200 = calc_sma(closes, 200)
    if ma50 is None or ma200 is None:
        return "LATERAL"

    price = closes[-1]
    ma50_prev = _sma_at(closes, 50, rules.MA50_SLOPE_LOOKBACK)
    ma50_rising = ma50_prev is not None and ma50 > ma50_prev
    ma50_falling = ma50_prev is not None and ma50 < ma50_prev

    if price > ma50 > ma200 and ma50_rising:
        return "ALTA"
    if price < ma200 and ma50_falling:
        return "BAIXA"
    return "LATERAL"


def calc_avg_volume(volumes, period=20):
    """Média de volume dos últimos 'period' pregões. None se insuficiente."""
    if len(volumes) < period:
        return None
    return round(sum(volumes[-period:]) / period, 2)


def vol_confirm(volumes, mult):
    """True quando o volume de hoje supera mult × média(20)."""
    avg = calc_avg_volume(volumes)
    if avg is None or avg == 0:
        return False
    return volumes[-1] > mult * avg


def _below_avg_count(closes):
    """Quantas médias de preço (1m/3m/6m) disponíveis o último fechamento está abaixo."""
    price = closes[-1]
    count = 0
    periods = (rules.PRICE_AVG_SHORT_DAYS, rules.PRICE_AVG_MID_DAYS,
               rules.PRICE_AVG_LONG_DAYS)
    for period in periods:
        avg = calc_sma(closes, period)
        if avg is not None and price < avg:
            count += 1
    return count


def _vol_rising(volumes):
    """True se a média de volume 1m supera a média 3m (acumulação)."""
    short = calc_avg_volume(volumes, rules.PRICE_AVG_SHORT_DAYS)
    mid = calc_avg_volume(volumes, rules.PRICE_AVG_MID_DAYS)
    if short is None or mid is None:
        return False
    return short > mid


def _recent_low(lows, lookback):
    """Menor mínima dos últimos 'lookback' pregões."""
    window = lows[-lookback:]
    return min(window) if window else None


def _recent_high(highs, lookback):
    """Maior máxima dos últimos 'lookback' pregões."""
    window = highs[-lookback:]
    return max(window) if window else None


def build_context(closes, highs, lows, volumes):
    """Pré-calcula todos os indicadores num dict, para os detectores consumirem."""
    bb = calc_bb_series(closes)
    return {
        "closes":      closes,
        "highs":       highs,
        "lows":        lows,
        "volumes":     volumes,
        "rsi":         calc_rsi_series(closes),
        "macd_hist":   calc_macd_series(closes)["histogram"],
        "bb_lower":    bb["lower"],
        "bb_middle":   bb["middle"],
        "ma20":        calc_ma_series(closes)["ma20"],
        "ma50":        calc_sma(closes, 50),
        "ma200":       calc_sma(closes, 200),
        "trend":       classify_trend(closes),
        "atr":         calc_atr(highs, lows, closes),
        "vol_confirm": vol_confirm(volumes, rules.VOL_SURGE_MULT),
        "below_avgs":  _below_avg_count(closes),
        "vol_rising":  _vol_rising(volumes),
    }


def _turning_reasons(ctx):
    """Lista de motivos de virada para cima (RSI, MACD, repique de preço)."""
    rsi = ctx["rsi"]
    hist = ctx["macd_hist"]
    closes = ctx["closes"]
    reasons = []
    if len(rsi) >= 2 and rsi[-1] is not None and rsi[-2] is not None and rsi[-1] > rsi[-2]:
        reasons.append("RSI virando")
    if len(hist) >= 2 and hist[-1] is not None and hist[-2] is not None and hist[-1] > hist[-2]:
        reasons.append("MACD subindo")
    if len(closes) >= 2 and closes[-1] > closes[-2]:
        reasons.append("repique")
    return reasons


def _touched_support(ctx, look):
    """True se alguma mínima recente tocou a MA20 ou a banda-média."""
    lows = ctx["lows"]
    n = len(lows)
    ma20 = ctx["ma20"][-1] if ctx["ma20"] else None
    bbm = ctx["bb_middle"][-1] if ctx["bb_middle"] else None
    for i in range(max(0, n - look), n):
        if ma20 is not None and lows[i] <= ma20:
            return True
        if bbm is not None and lows[i] <= bbm:
            return True
    return False


def detect_pullback(ctx):
    """Setup pullback: recuo numa tendência de alta + gatilho de virada."""
    if ctx["trend"] != "ALTA":
        return None

    look = rules.PULLBACK_RECENT_LOOKBACK
    recent = [r for r in ctx["rsi"][-look:] if r is not None]
    rsi_pull = any(rules.PULLBACK_RSI_LO <= r <= rules.PULLBACK_RSI_HI for r in recent)
    if not (rsi_pull or _touched_support(ctx, look)):
        return None

    reasons = _turning_reasons(ctx)
    if not reasons:
        return None

    return {
        "setup_type": "PULLBACK",
        "trigger": " + ".join(reasons),
        "strength": len(reasons),
        "vol_confirm": ctx["vol_confirm"],
    }


def detect_reversal(ctx):
    """Setup reversão: sobrevenda virando + reconquista da banda inferior. Fora de downtrend."""
    if ctx["trend"] == "BAIXA":
        return None

    rsi = ctx["rsi"]
    look = rules.REVERSAL_RECENT_LOOKBACK
    recent = [r for r in rsi[-look:] if r is not None]
    was_oversold = any(r < rules.RSI_OVERSOLD for r in recent)
    turning = (len(rsi) >= 2 and rsi[-1] is not None
               and rsi[-2] is not None and rsi[-1] > rsi[-2])
    if not (was_oversold and turning):
        return None

    lower = ctx["bb_lower"]
    closes = ctx["closes"]
    n = len(closes)
    reclaimed = lower[-1] is not None and closes[-1] > lower[-1]
    touched = any(lower[i] is not None and closes[i] <= lower[i]
                  for i in range(max(0, n - look - 1), n - 1))
    if not (reclaimed and touched):
        return None

    return {
        "setup_type": "REVERSAL",
        "trigger": "RSI saindo de sobrevenda + reconquista banda inf",
        "strength": 2,
        "vol_confirm": ctx["vol_confirm"],
    }


def detect_breakout(ctx):
    """Setup rompimento: fecha acima da máxima de N pregões, acima da MA50, com volume."""
    closes = ctx["closes"]
    highs = ctx["highs"]
    ma50 = ctx["ma50"]
    if ma50 is None or closes[-1] <= ma50:
        return None

    look = rules.BREAKOUT_LOOKBACK
    if len(highs) < look + 1:
        return None

    prior_high = max(highs[-(look + 1):-1])  # resistência, excluindo o pregão atual
    if closes[-1] <= prior_high:
        return None
    if not ctx["vol_confirm"]:
        return None

    return {
        "setup_type": "BREAKOUT",
        "trigger": "Rompeu máxima " + str(look) + "p + volume",
        "strength": 2,
        "vol_confirm": ctx["vol_confirm"],
    }


def _target_for(setup_type, ctx, entry):
    """Alvo bruto por tipo de setup (antes do teto de ATR)."""
    if setup_type == "PULLBACK":
        return _recent_high(ctx["highs"], rules.PULLBACK_TARGET_LOOKBACK)
    if setup_type == "REVERSAL":
        bbm = ctx["bb_middle"][-1] if ctx["bb_middle"] else None
        cands = [c for c in (bbm, ctx["ma50"]) if c is not None and c > entry]
        return min(cands) if cands else None
    # BREAKOUT — measured move (resistência exclui o candle de rompimento de hoje,
    # consistente com detect_breakout)
    look = rules.BREAKOUT_LOOKBACK
    prior_window = ctx["highs"][-(look + 1):-1]
    prior_high = max(prior_window) if prior_window else None
    cons_low = _recent_low(ctx["lows"], look)
    if prior_high is not None and cons_low is not None:
        return entry + (prior_high - cons_low)
    return None


def calc_levels(setup_type, ctx):
    """Entrada/stop/alvo/R:R. Stop estrutural com clamp de ATR; alvo capado por ATR."""
    closes = ctx["closes"]
    atr = ctx["atr"]
    entry = closes[-1]
    if atr is None or atr <= 0:
        return None

    swing_low = _recent_low(ctx["lows"], rules.SWING_LOW_LOOKBACK)
    raw_stop = swing_low if swing_low is not None else entry - rules.ATR_STOP_MIN * atr
    dist = entry - raw_stop
    min_d = rules.ATR_STOP_MIN * atr
    max_d = rules.ATR_STOP_MAX * atr
    if dist < min_d:
        dist = min_d
    elif dist > max_d:
        dist = max_d
    stop = round(entry - dist, 2)

    target = _target_for(setup_type, ctx, entry)
    max_target = entry + rules.ATR_TARGET_MAX * atr
    if target is None or target <= entry:
        target = max_target
    if target > max_target:
        target = max_target
    target = round(target, 2)

    risk = entry - stop
    rr = round((target - entry) / risk, 2) if risk > 0 else None
    return {"entry": round(entry, 2), "stop": stop, "target": target, "rr": rr}


def _grade_from_score(score):
    """Mapeia score → nota A/B/C pelos cortes de rules.py."""
    if score >= rules.GRADE_A:
        return "A"
    if score >= rules.GRADE_B:
        return "B"
    return "C"


def grade_setup(setup, levels, ctx):
    """Score composto 0–100 e nota A/B/C."""
    score = 0
    trend = ctx["trend"]
    if trend == "ALTA":
        score += rules.W_TREND_ALTA
    elif trend == "LATERAL":
        score += rules.W_TREND_LATERAL

    score += min(setup["strength"], 3) * rules.W_TRIGGER_PER

    if setup["vol_confirm"]:
        score += rules.W_VOLUME

    rr = levels["rr"] or 0
    if rr >= rules.RR_STRONG:
        score += rules.W_RR_HIGH
    elif rr >= rules.RR_MIN:
        score += rules.W_RR_OK

    # Fatores de assertividade: desconto vs. médias 1m/3m/6m e volume crescente.
    # Desconto só pontua em tendência de ALTA (recuo saudável = "comprar o dip").
    # Em LATERAL, estar abaixo das médias é fraqueza (faca caindo), não desconto,
    # então não soma. Rompimento nunca pontua (está acima das médias por natureza).
    if setup["setup_type"] != "BREAKOUT" and trend == "ALTA":
        score += ctx["below_avgs"] * rules.W_BELOW_AVG_PER
    if ctx["vol_rising"]:
        score += rules.W_VOL_RISING

    score = min(int(round(score)), 100)
    return score, _grade_from_score(score)


def _vol_sufficient(atr, entry):
    """True se a volatilidade (ATR/preço) atinge o piso mínimo p/ o setup ser tradável."""
    if atr is None or entry is None or entry <= 0:
        return False
    return (atr / entry) >= rules.ATR_PCT_MIN


def _setup_reject_reason(levels, ctx):
    """None se o candidato qualifica como setup; senão, texto do(s) motivo(s).

    Permite surfacing dos 'quase-setups' na aba (com o porquê da reprovação),
    em vez de descartá-los em silêncio quando o mercado não oferece risco/retorno
    tradável. As duas barreiras são o R:R mínimo e o piso de volatilidade."""
    reasons = []
    rr = levels.get("rr")
    if rr is None or rr < rules.RR_MIN:
        reasons.append("R:R {:.2f} < {:.1f}".format(rr if rr is not None else 0.0,
                                                     rules.RR_MIN))
    if not _vol_sufficient(ctx.get("atr"), levels.get("entry")):
        entry = levels.get("entry") or 0.0
        atr = ctx.get("atr") or 0.0
        pct = (atr / entry * 100.0) if entry else 0.0
        reasons.append("volatilidade {:.1f}% < piso {:.1f}%".format(
            pct, rules.ATR_PCT_MIN * 100.0))
    return " · ".join(reasons) if reasons else None


def _pick_best_setup(ctx):
    """Roda os 3 detectores, calcula níveis/nota e escolhe o melhor (1 por ticker).

    Candidatos reprovados (R:R baixo ou volatilidade abaixo do piso) NÃO são
    descartados: viram quase-setups com `reject_reason` preenchido, para a aba
    poder exibi-los com o motivo. Só qualifica como setup quem passa nas duas
    barreiras (reject_reason is None)."""
    precedence = {"PULLBACK": 3, "BREAKOUT": 2, "REVERSAL": 1}
    candidates = []
    for det in (detect_pullback, detect_reversal, detect_breakout):
        m = det(ctx)
        if not m:
            continue
        levels = calc_levels(m["setup_type"], ctx)
        if levels is None or levels["rr"] is None:
            continue
        reject_reason = _setup_reject_reason(levels, ctx)
        is_setup = reject_reason is None
        if is_setup:
            score, grade = grade_setup(m, levels, ctx)
        else:
            score, grade = None, None
        cand = {
            "setup_type": m["setup_type"],
            "trigger": m["trigger"],
            "vol_confirm": m["vol_confirm"],
            "is_setup": is_setup,
            "score": score,
            "grade": grade,
            "reject_reason": reject_reason,
        }
        cand.update(levels)
        candidates.append(cand)

    if not candidates:
        return None

    candidates.sort(key=lambda c: (
        1 if c["is_setup"] else 0,
        c["score"] if c["score"] is not None else -1,
        precedence[c["setup_type"]],
    ), reverse=True)
    return candidates[0]


def analyze_ticker(ticker, closes, highs, lows, volumes, last_closed_date=None):
    """Entrada completa do swing_data.json para um ticker (com ou sem setup + IAS 0-100)."""
    ctx = build_context(closes, highs, lows, volumes)
    ias = calc_ias(closes, highs, lows, volumes)
    ma20_series = ctx.get("ma20") or []
    ma20_now = ma20_series[-1] if ma20_series else None
    ma20_prev5 = ma20_series[-6] if len(ma20_series) >= 6 else None
    ma20_rising = bool(ma20_now is not None and ma20_prev5 is not None and ma20_now > ma20_prev5)
    macd_hist_series = ctx.get("macd_hist") or []
    macd_hist_now = macd_hist_series[-1] if macd_hist_series else None
    atr14 = ctx.get("atr")
    atr_weekly = round(atr14 * math.sqrt(5.0), 4) if (atr14 is not None and atr14 > 0) else None
    rsi_bull_div = _detect_rsi_bull_divergence(closes, ctx.get("rsi") or [])

    entry = {
        "ticker":           ticker,
        "price":            round(closes[-1], 2),
        "last_closed_date": last_closed_date,
        "trend":            ctx["trend"],
        "rsi":              calc_rsi(closes),
        "ma20":             ma20_now,
        "ma50":             ctx["ma50"],
        "ma200":            ctx["ma200"],
        "ma20_rising":      ma20_rising,
        "macd_hist":        macd_hist_now,
        "atr14":            atr14,
        "atr_weekly":       atr_weekly,
        "ias_score":        ias["ias_score"],
        "ias_components":   ias["ias_components"],
        "obv_slope_pos":    ias["obv_slope_pos"],
        "rsi_bull_div":     rsi_bull_div,
        "setup_type":       None,
        "grade":            None,
        "score":            None,
        "trigger":          None,
        "entry":            None,
        "stop":             None,
        "target":           None,
        "rr":               None,
        "vol_confirm":      False,
        "below_avgs":       ctx["below_avgs"],
        "vol_rising":       ctx["vol_rising"],
        "is_setup":         False,
        "reject_reason":    None,
        "regime_weak":      False,
        "updated_at":       datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
    }
    best = _pick_best_setup(ctx)
    if best is not None:
        entry.update(best)
    return entry


def _apply_regime_penalty(entry, baixa_ratio):
    """Rebaixa a nota de setups de contra-tendência em mercado de amplitude fraca.

    Só atinge REVERSAL qualificado num papel fora de ALTA (faca caindo), quando a
    fração do universo em BAIXA atinge o piso. PULLBACK/BREAKOUT são a-favor-da-
    tendência e ficam de fora; REVERSAL em ALTA é repique de ação forte. O sinal NÃO
    é suprimido (is_setup intacto) — apenas perde pontos e é marcado `regime_weak`."""
    if not entry.get("is_setup"):
        return entry
    if entry.get("setup_type") != "REVERSAL" or entry.get("trend") == "ALTA":
        return entry
    if baixa_ratio < rules.REGIME_WEAK_BAIXA_RATIO:
        return entry
    new_score = max(0, (entry.get("score") or 0) - rules.W_REGIME_PENALTY)
    entry["score"] = new_score
    entry["grade"] = _grade_from_score(new_score)
    entry["regime_weak"] = True
    return entry


def calc_atr(highs, lows, closes, period=14):
    """ATR (Average True Range) de Wilder. Retorna escalar ou None se insuficiente."""
    n = len(closes)
    if n < period + 1 or len(highs) != n or len(lows) != n:
        return None

    trs = []
    for i in range(1, n):
        tr = max(highs[i] - lows[i],
                 abs(highs[i] - closes[i - 1]),
                 abs(lows[i] - closes[i - 1]))
        trs.append(tr)

    atr = sum(trs[:period]) / period
    for i in range(period, len(trs)):
        atr = (atr * (period - 1) + trs[i]) / period
    return round(atr, 4)


# ---------------------------------------------------------------------------
# Funções de série (retornam array completo — um valor por fechamento)
# ---------------------------------------------------------------------------

def calc_rsi_series(closes, period=14):
    """RSI para cada fechamento. None para os primeiros 'period' elementos."""
    n = len(closes)
    if n <= period:
        return [None] * n

    deltas = [closes[i] - closes[i - 1] for i in range(1, n)]
    gains  = [max(d, 0.0) for d in deltas]
    losses = [max(-d, 0.0) for d in deltas]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    def _rsi(g, l):
        if l == 0.0:
            return 100.0
        return round(100.0 - 100.0 / (1.0 + g / l), 2)

    result = [None] * period + [_rsi(avg_gain, avg_loss)]
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        result.append(_rsi(avg_gain, avg_loss))

    return result  # len == n


def calc_bb_series(closes, period=20, num_std=2):
    """Bollinger Bands para cada fechamento. None enquanto janela incompleta."""
    n = len(closes)
    upper  = [None] * n
    middle = [None] * n
    lower  = [None] * n

    for i in range(period - 1, n):
        window   = closes[i - period + 1: i + 1]
        mean     = sum(window) / period
        variance = sum((x - mean) ** 2 for x in window) / period
        std      = math.sqrt(variance)
        upper[i]  = round(mean + num_std * std, 2)
        middle[i] = round(mean, 2)
        lower[i]  = round(mean - num_std * std, 2)

    return {"upper": upper, "middle": middle, "lower": lower}


def calc_ma_series(closes, fast=20, slow=50):
    """SMA rápida e lenta para cada fechamento. None enquanto janela incompleta."""
    n       = len(closes)
    ma_fast = [None] * n
    ma_slow = [None] * n

    for i in range(fast - 1, n):
        ma_fast[i] = round(sum(closes[i - fast + 1: i + 1]) / fast, 2)

    for i in range(slow - 1, n):
        ma_slow[i] = round(sum(closes[i - slow + 1: i + 1]) / slow, 2)

    return {"ma20": ma_fast, "ma50": ma_slow}


def calc_macd_series(closes, fast=12, slow=26, signal_period=9):
    """MACD line, signal line e histograma para cada fechamento. None onde insuficiente."""
    n     = len(closes)
    empty = {"macd_line": [None] * n, "signal_line": [None] * n, "histogram": [None] * n}

    ema_fast = _ema_series(closes, fast)
    ema_slow = _ema_series(closes, slow)

    if not ema_fast or not ema_slow:
        return empty

    n_slow           = len(ema_slow)
    ema_fast_aligned = ema_fast[-n_slow:]
    macd_vals        = [ema_fast_aligned[i] - ema_slow[i] for i in range(n_slow)]

    # macd_line começa em closes[slow-1]
    macd_line = [None] * (slow - 1) + [round(v, 4) for v in macd_vals]

    sig_series = _ema_series(macd_vals, signal_period)
    if not sig_series:
        return {"macd_line": macd_line, "signal_line": [None] * n, "histogram": [None] * n}

    # signal_line começa em closes[slow-1 + signal_period-1]
    offset      = slow - 1 + signal_period - 1
    signal_line = [None] * offset + [round(v, 4) for v in sig_series]

    histogram = [None] * n
    for i in range(offset, n):
        m = macd_line[i]
        s = signal_line[i]
        if m is not None and s is not None:
            histogram[i] = round(m - s, 4)

    return {"macd_line": macd_line, "signal_line": signal_line, "histogram": histogram}


# ---------------------------------------------------------------------------
# Etapa 5 — Separação EOD (`_split_closed_bars`), `IAS (0-100)` e Universo Ativo
# ---------------------------------------------------------------------------

def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _split_closed_bars(hist, now_brt: Optional[datetime] = None):
    """Separa barras diárias fechadas de um eventual candle intraday em aberto na B3.
    Se o último índice de `hist` for igual à data corrente em `America/Sao_Paulo` e o
    horário local for `< 18:15`, separa a última linha como `intraday_bar`."""
    if hist is None or getattr(hist, "empty", True):
        return hist, None

    if now_brt is None:
        ref = datetime.now(_BRT)
    elif now_brt.tzinfo is not None:
        ref = now_brt.astimezone(_BRT)
    else:
        ref = now_brt

    if len(hist) < 2:
        return hist, None

    last_idx = hist.index[-1]
    last_date = last_idx.date() if hasattr(last_idx, "date") else None
    cutoff = (rules.SWING_CLOSE_CUTOFF_HOUR, rules.SWING_CLOSE_CUTOFF_MINUTE)
    if last_date == ref.date() and (ref.hour, ref.minute) < cutoff:
        return hist.iloc[:-1], hist.iloc[-1]
    return hist, None


def _linreg_slope(vals: List[float]) -> Tuple[float, float]:
    """Retorna `(slope, std_y)` por mínimos quadrados simples em Python puro."""
    n = len(vals)
    if n < 2:
        return 0.0, 0.0
    mean_x = (n - 1) / 2.0
    mean_y = sum(vals) / float(n)
    num = sum((i - mean_x) * (vals[i] - mean_y) for i in range(n))
    den = sum((i - mean_x) ** 2 for i in range(n))
    slope = (num / den) if den > 0 else 0.0
    var_y = sum((v - mean_y) ** 2 for v in vals) / float(n)
    return slope, math.sqrt(var_y)


def calc_ias(closes: List[float], highs: List[float], lows: List[float], volumes: List[float]) -> dict:
    """Institutional Accumulation Score (`IAS 0–100`, Seção 3.5.3):
      - Volumes winsorizados em `3.0 * mediana(V_63d)` (imune a leilões de índice)
      - Bloco 1: `UDVR_21` (`0–30 pts`, razão volume comprador / vendedor em 21 pregões)
      - Bloco 2: `OBV_21` vs Preço (`0–30 pts`, absorção com OBV subindo perto da média/fundo)
      - Bloco 3: `CMF_20` (`0–20 pts`, Chaikin Money Flow c/ proteção `H <= L`)
      - Bloco 4: Contração `ATR_14 / SMA(ATR_14, 60)` (`0–20 pts`, secagem de oferta fora de queda livre)
    """
    n = len(closes)
    if n < 22 or len(highs) != n or len(lows) != n or len(volumes) != n:
        return {
            "ias_score":      0.0,
            "ias_components": {"udvr": 0.0, "obv": 0.0, "cmf": 0.0, "atr_contraction": 0.0},
            "obv_slope_pos":  False,
        }

    # Winsorização de volume sobre janela de 63 pregões
    pos_v63 = [float(v) for v in volumes[-63:] if v is not None and v > 0]
    med_v63 = float(statistics.median(pos_v63)) if pos_v63 else 0.0
    cap_v = (rules.IAS_VOL_WINSOR_MULT * med_v63) if med_v63 > 0 else None
    v_star = [
        min(max(0.0, float(v or 0.0)), cap_v) if cap_v is not None else max(0.0, float(v or 0.0))
        for v in volumes
    ]

    # Bloco 1 — UDVR_21 (0–30 pts)
    w21_start = max(1, n - 21)
    up_vol = 0.0
    dn_vol = 0.0
    for i in range(w21_start, n):
        dc = closes[i] - closes[i - 1]
        if dc > 0:
            up_vol += v_star[i]
        elif dc < 0:
            dn_vol += v_star[i]
    if dn_vol <= 0.0:
        udvr = 1.50 if up_vol > 0.0 else 1.00
    else:
        udvr = up_vol / dn_vol
    pts_udvr = round(_clamp((udvr - 0.85) / (1.30 - 0.85), 0.0, 1.0) * 30.0, 2)

    # Bloco 2 — OBV_21 vs Preço (0–30 pts)
    obv_seq = [0.0]
    for i in range(w21_start, n):
        if closes[i] > closes[i - 1]:
            obv_seq.append(obv_seq[-1] + v_star[i])
        elif closes[i] < closes[i - 1]:
            obv_seq.append(obv_seq[-1] - v_star[i])
        else:
            obv_seq.append(obv_seq[-1])
    slope_obv, std_obv = _linreg_slope(obv_seq)
    sma_ref = calc_sma(closes, 126) or calc_sma(closes, min(60, n))
    if slope_obv > 0.0:
        if sma_ref is not None and closes[-1] <= 1.05 * sma_ref:
            pts_obv = 30.0
        else:
            pts_obv = 20.0
    elif std_obv > 0 and slope_obv >= (-0.02 * std_obv):
        pts_obv = 10.0
    else:
        pts_obv = 0.0

    # Bloco 3 — CMF_20 (0–20 pts) com proteção estrita para candle sem amplitude (H <= L)
    w20_start = max(0, n - 20)
    mfv_sum = 0.0
    vol20_sum = 0.0
    for i in range(w20_start, n):
        hi = highs[i]
        lo = lows[i]
        cl = closes[i]
        vt = v_star[i]
        if hi <= lo:
            mfm = 0.0
        else:
            mfm = ((cl - lo) - (hi - cl)) / (hi - lo)
        mfv_sum += mfm * vt
        vol20_sum += vt
    cmf_20 = (mfv_sum / vol20_sum) if vol20_sum > 0.0 else 0.0
    pts_cmf = round(_clamp((cmf_20 - (-0.10)) / 0.25, 0.0, 1.0) * 20.0, 2)

    # Bloco 4 — Contração de Volatilidade ATR_14 / SMA(ATR_14, 60) (0–20 pts)
    pts_atr = 0.0
    if n >= 30:
        trs = [
            max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
            for i in range(1, n)
        ]
        if len(trs) >= 14:
            atr_cur = sum(trs[:14]) / 14.0
            atr_hist = [atr_cur]
            for tr_v in trs[14:]:
                atr_cur = (atr_cur * 13.0 + tr_v) / 14.0
                atr_hist.append(atr_cur)
            atr_win = atr_hist[-min(60, len(atr_hist)):]
            atr_sma60 = sum(atr_win) / float(len(atr_win)) if atr_win else 0.0
            low_20d = min(lows[-20:])
            if atr_sma60 > 0.0 and closes[-1] >= (low_20d * 1.01):
                ratio_atr = atr_hist[-1] / atr_sma60
                pts_atr = round(_clamp((1.05 - ratio_atr) / 0.30, 0.0, 1.0) * 20.0, 2)

    total_ias = round(_clamp(pts_udvr + pts_obv + pts_cmf + pts_atr, 0.0, 100.0), 1)
    return {
        "ias_score": total_ias,
        "ias_components": {
            "udvr":            pts_udvr,
            "obv":             pts_obv,
            "cmf":             pts_cmf,
            "atr_contraction": pts_atr,
        },
        "obv_slope_pos": bool(slope_obv > 0.0),
    }


def _detect_rsi_bull_divergence(closes: List[float], rsi_series: List[Optional[float]]) -> bool:
    """Detecta divergência altista clássica de RSI em janela de 30 pregões."""
    n = len(closes)
    if n < 30 or len(rsi_series) != n:
        return False
    old_c = closes[-30:-10]
    rec_c = closes[-10:]
    old_r = [r for r in rsi_series[-30:-10] if r is not None]
    rec_r = [r for r in rsi_series[-10:] if r is not None]
    if not old_r or not rec_r or rsi_series[-1] is None or rsi_series[-2] is None:
        return False
    min_old_c = min(old_c)
    min_rec_c = min(rec_c)
    min_old_r = min(old_r)
    min_rec_r = min(rec_r)
    return bool(
        min_old_r < 40.0
        and min_rec_c <= (min_old_c * 1.01)
        and min_rec_r >= (min_old_r + 3.0)
        and rsi_series[-1] > rsi_series[-2]
    )


def get_active_swing_universe() -> List[str]:
    """Retorna a união deduplicada de Screening + Carteira + Favoritos + Radar."""
    seen = set()
    universe: List[str] = []

    def _add(items):
        for t in items:
            tu = str(t or "").strip().upper()
            if tu and tu not in seen:
                seen.add(tu)
                universe.append(tu)

    _add([s.get("ticker") for s in repo.get_monitoring_stocks()])
    try:
        from services import portfolio_service
        _add(portfolio_service.load_tickers())
    except Exception:
        pass
    _add((repo.get_favoritos() or {}).get("tickers") or [])
    _add([r.get("ticker") for r in ((repo.get_radar() or {}).get("items") or []) if isinstance(r, dict)])
    return universe


# ---------------------------------------------------------------------------
# Execução principal
# ---------------------------------------------------------------------------

def _extract_ohlcv(hist):
    """Extrai listas alinhadas de close/high/low/volume, descartando linhas inválidas."""
    closes, highs, lows, volumes = [], [], [], []
    for c, h, l, v in zip(hist["Close"], hist["High"], hist["Low"], hist["Volume"]):
        try:
            cf = float(c); hf = float(h); lf = float(l); vf = float(v)
        except (TypeError, ValueError):
            continue
        if math.isnan(cf) or math.isnan(hf) or math.isnan(lf):
            continue
        closes.append(cf)
        highs.append(hf)
        lows.append(lf)
        volumes.append(0.0 if math.isnan(vf) else vf)
    return closes, highs, lows, volumes


def _fetch_and_analyze_one(ticker: str) -> Optional[dict]:
    try:
        yf_obj = yfinance.Ticker(ticker + ".SA")
        hist = yf_obj.history(period="1y")
        if hist is None or hist.empty:
            return None

        closed_hist, _ = _split_closed_bars(hist)
        if closed_hist is None or closed_hist.empty or len(closed_hist) < 60:
            return None

        closes, highs, lows, volumes = _extract_ohlcv(closed_hist)
        if len(closes) < 60:
            return None

        last_idx = closed_hist.index[-1]
        last_dt_str = last_idx.strftime("%Y-%m-%d") if hasattr(last_idx, "strftime") else None
        return analyze_ticker(ticker, closes, highs, lows, volumes, last_closed_date=last_dt_str)
    except Exception as e:
        print("[swing_service] ERRO em {}: {}".format(ticker, e))
        return None


def _compute_dedup_baixa_ratio(results: List[dict]) -> float:
    """Calcula a fração do mercado em tendência de BAIXA deduplicando classes (`ticker[:4]`)
    pela maior liquidez diária para não super-representar bancos/holdings multi-classe."""
    if not results:
        return 0.0
    liq_by_ticker: Dict[str, float] = {}
    try:
        for ind in repo.get_all_indicators():
            tk = str(ind.get("ticker") or "").upper()
            if tk:
                liq_by_ticker[tk] = float(ind.get("liquidezmediadiaria") or 0.0)
    except Exception:
        pass

    canonical_by_prefix: Dict[str, Tuple[float, dict]] = {}
    for r in results:
        tk = str(r.get("ticker") or "").upper()
        prefix = tk[:4]
        liq = liq_by_ticker.get(tk, 0.0)
        prev = canonical_by_prefix.get(prefix)
        if prev is None or liq > prev[0]:
            canonical_by_prefix[prefix] = (liq, r)

    canon_list = [pair[1] for pair in canonical_by_prefix.values()]
    if not canon_list:
        return 0.0
    return sum(1 for r in canon_list if r.get("trend") == "BAIXA") / float(len(canon_list))


def run(tickers: Optional[List[str]] = None):
    """Busca OHLCV EOD (1 ano, barras fechadas) em paralelo (`SWING_MAX_WORKERS = 6`)
    sobre todo o universo ativo, calcula `IAS 0-100`, detecta setups e persiste."""
    target_tickers = [t.upper() for t in tickers] if tickers else get_active_swing_universe()
    if not target_tickers:
        return []

    max_w = max(1, int(getattr(rules, "SWING_MAX_WORKERS", 6)))
    with ThreadPoolExecutor(max_workers=max_w) as pool:
        fetched = list(pool.map(_fetch_and_analyze_one, target_tickers))

    results = [r for r in fetched if r is not None]
    if not results:
        print("[swing_service] Sem resposta da rede — preservando swing_data.json anterior.")
        return repo.load_swing_data() or []

    baixa_ratio = _compute_dedup_baixa_ratio(results)
    for r in results:
        _apply_regime_penalty(r, baixa_ratio)

    results.sort(key=lambda x: (
        1 if x["is_setup"] else 0,
        x["score"] if x["score"] is not None else -1,
        x["rr"] or 0,
    ), reverse=True)

    repo.save_swing_data(results)
    n_setups = sum(1 for r in results if r["is_setup"])
    print("[swing_service] {} analisados, {} setups.".format(len(results), n_setups))
    return results


if __name__ == "__main__":
    import sys
    args = [a.upper() for a in sys.argv[1:] if not a.startswith("--")]
    run(tickers=args if args else None)
