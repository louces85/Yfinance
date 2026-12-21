import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src', 'backend'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src', 'backend', 'services'))

from swing_service import calc_rsi, calc_macd, calc_bb, calc_ma_cross, calc_atr
from swing_service import calc_rsi_series, calc_bb_series, calc_ma_series, calc_macd_series
from swing_service import calc_sma, classify_trend
from swing_service import calc_avg_volume, vol_confirm, _recent_low, _recent_high
from swing_service import build_context
from swing_service import detect_pullback
from swing_service import detect_reversal
from swing_service import detect_breakout
from swing_service import calc_levels
from swing_service import grade_setup, analyze_ticker
from swing_service import _vol_sufficient, _pick_best_setup


def test_rsi_all_gains_returns_100():
    closes = [float(i) for i in range(1, 20)]  # 19 preços sempre subindo
    rsi = calc_rsi(closes, period=14)
    assert rsi == 100.0


def test_rsi_alternating_returns_near_50():
    closes = [10.0, 11.0, 10.0, 11.0, 10.0, 11.0, 10.0, 11.0,
              10.0, 11.0, 10.0, 11.0, 10.0, 11.0, 10.0, 11.0]
    rsi = calc_rsi(closes, period=14)
    assert rsi is not None
    assert 45.0 <= rsi <= 55.0


def test_rsi_returns_none_when_insufficient_data():
    closes = [10.0, 11.0, 12.0]  # menos de period+1 pontos
    assert calc_rsi(closes, period=14) is None


def test_rsi_signal_below_30():
    # 14 quedas seguidas → RSI próximo de 0
    closes = [20.0 - i for i in range(16)]
    rsi = calc_rsi(closes, period=14)
    assert rsi is not None
    assert rsi < 30.0


def test_bb_signal_when_price_at_lower_band():
    # 20 preços iguais: std=0, banda inferior = média = preço → sinal ativo
    closes = [10.0] * 20
    upper, middle, lower, signal = calc_bb(closes)
    assert signal is True
    assert upper == middle == lower == 10.0


def test_bb_no_signal_when_price_above_lower():
    base = [10.0] * 19
    closes = base + [15.0]  # último preço bem acima da banda
    _, _, lower, signal = calc_bb(closes)
    assert signal is False
    assert closes[-1] > lower


def test_bb_returns_none_when_insufficient_data():
    closes = [10.0] * 5
    upper, middle, lower, signal = calc_bb(closes, period=20)
    assert upper is None and middle is None and lower is None and signal is False


def test_ma_cross_golden_cross():
    # Primeiros 30 valores baixos, últimos 20 altos → MA20 > MA50
    closes = [10.0] * 30 + [20.0] * 20
    ma20, ma50, signal = calc_ma_cross(closes)
    assert signal is True


def test_ma_cross_death_cross():
    # Primeiros 30 altos, últimos 20 baixos → MA20 < MA50
    closes = [20.0] * 30 + [5.0] * 20
    ma20, ma50, signal = calc_ma_cross(closes)
    assert signal is False


def test_ma_cross_returns_none_when_insufficient():
    closes = [10.0] * 30  # menos de 50 pontos
    ma20, ma50, signal = calc_ma_cross(closes)
    assert ma20 is None and ma50 is None and signal is False


def test_macd_returns_none_when_insufficient():
    closes = [10.0] * 20  # menos de 26+9=35 pontos
    macd_val, sig_val, bullish = calc_macd(closes)
    assert macd_val is None and sig_val is None and bullish is False


def test_macd_bullish_after_recovery():
    # 40 preços estáveis, depois alta forte → EMA12 sobe antes de EMA26 → MACD > signal
    closes = [10.0] * 40 + [10.0 + float(i) * 2 for i in range(1, 21)]
    _, _, bullish = calc_macd(closes)
    assert bullish is True


def test_macd_bearish_after_drop():
    # 40 preços estáveis, depois queda forte → EMA12 cai antes de EMA26 → MACD < signal
    closes = [50.0] * 40 + [50.0 - float(i) * 2 for i in range(1, 21)]
    _, _, bullish = calc_macd(closes)
    assert bullish is False


# ─── RSI série ────────────────────────────────────────────────────

def test_rsi_series_length_matches_closes():
    closes = [float(i) for i in range(1, 21)]  # 20 preços
    assert len(calc_rsi_series(closes, period=14)) == 20


def test_rsi_series_first_period_are_none():
    closes = [float(i) for i in range(1, 21)]
    series = calc_rsi_series(closes, period=14)
    assert all(v is None for v in series[:14])
    assert series[14] is not None


def test_rsi_series_last_matches_scalar():
    closes = [float(i) for i in range(1, 30)]
    assert calc_rsi_series(closes, period=14)[-1] == calc_rsi(closes, period=14)


# ─── Bollinger série ───────────────────────────────────────────────

def test_bb_series_length_matches_closes():
    closes = [10.0] * 30
    r = calc_bb_series(closes, period=20)
    assert len(r["upper"]) == len(r["middle"]) == len(r["lower"]) == 30


def test_bb_series_first_period_minus1_are_none():
    closes = [10.0] * 30
    r = calc_bb_series(closes, period=20)
    assert all(v is None for v in r["upper"][:19])
    assert r["upper"][19] is not None


def test_bb_series_last_matches_scalar():
    closes = [10.0 + float(i) * 0.1 for i in range(30)]
    series = calc_bb_series(closes, period=20)
    _, _, lower_scalar, _ = calc_bb(closes, period=20)
    assert series["lower"][-1] == lower_scalar


# ─── MA série ──────────────────────────────────────────────────────

def test_ma_series_length_matches_closes():
    closes = [float(i) for i in range(1, 60)]
    r = calc_ma_series(closes, fast=20, slow=50)
    assert len(r["ma20"]) == len(r["ma50"]) == 59


def test_ma_series_none_for_insufficient_slow():
    closes = [float(i) for i in range(1, 60)]
    r = calc_ma_series(closes, fast=20, slow=50)
    assert all(v is None for v in r["ma50"][:49])
    assert r["ma50"][49] is not None


def test_ma_series_last_matches_scalar():
    closes = [float(i) for i in range(1, 60)]
    r = calc_ma_series(closes, fast=20, slow=50)
    ma20_scalar, ma50_scalar, _ = calc_ma_cross(closes, fast=20, slow=50)
    assert r["ma20"][-1] == ma20_scalar
    assert r["ma50"][-1] == ma50_scalar


# ─── MACD série ────────────────────────────────────────────────────

def test_macd_series_length_matches_closes():
    closes = [float(i) for i in range(1, 80)]
    r = calc_macd_series(closes)
    assert len(r["macd_line"]) == len(r["signal_line"]) == len(r["histogram"]) == 79


def test_macd_series_last_macd_matches_scalar():
    closes = [float(i) for i in range(1, 80)]
    series = calc_macd_series(closes)
    scalar_macd, scalar_sig, _ = calc_macd(closes)
    last_macd = next(v for v in reversed(series["macd_line"]) if v is not None)
    last_sig  = next(v for v in reversed(series["signal_line"]) if v is not None)
    assert last_macd == scalar_macd
    assert last_sig  == scalar_sig


def test_macd_series_histogram_is_macd_minus_signal():
    closes = [float(i) for i in range(1, 80)]
    r = calc_macd_series(closes)
    for i, h in enumerate(r["histogram"]):
        if h is not None:
            assert abs(h - (r["macd_line"][i] - r["signal_line"][i])) < 1e-6


# ─── ATR ───────────────────────────────────────────────────────────

def test_atr_constant_true_range():
    # high-low = 2 em todo pregão, sem gaps → TR=2 → ATR=2
    closes = [10.0] * 20
    highs  = [11.0] * 20
    lows   = [9.0]  * 20
    assert calc_atr(highs, lows, closes, period=14) == 2.0


def test_atr_none_when_insufficient():
    closes = [10.0] * 5
    highs  = [11.0] * 5
    lows   = [9.0]  * 5
    assert calc_atr(highs, lows, closes, period=14) is None


# ─── SMA / tendência ───────────────────────────────────────────────

def test_sma_last_window():
    assert calc_sma([float(i) for i in range(1, 11)], 5) == 8.0  # média de 6..10


def test_sma_none_when_insufficient():
    assert calc_sma([1.0, 2.0], 5) is None


def test_trend_alta_when_rising_above_mas():
    closes = [float(i) for i in range(1, 261)]  # uptrend forte
    assert classify_trend(closes) == "ALTA"


def test_trend_baixa_when_falling_below_mas():
    closes = [float(260 - i) for i in range(260)]  # downtrend forte
    assert classify_trend(closes) == "BAIXA"


def test_trend_lateral_when_flat():
    assert classify_trend([10.0] * 260) == "LATERAL"


def test_trend_lateral_when_no_ma200():
    assert classify_trend([float(i) for i in range(1, 100)]) == "LATERAL"


# ─── Volume / estrutura ────────────────────────────────────────────

def test_avg_volume_last_20():
    vols = [100.0] * 19 + [200.0]
    assert calc_avg_volume(vols, period=20) == 105.0


def test_avg_volume_none_when_insufficient():
    assert calc_avg_volume([100.0] * 5, period=20) is None


def test_vol_confirm_true_on_surge():
    vols = [100.0] * 19 + [200.0]  # média 105, último 200 > 1.5*105=157.5
    assert vol_confirm(vols, 1.5) is True


def test_vol_confirm_false_when_normal():
    vols = [100.0] * 20
    assert vol_confirm(vols, 1.5) is False


def test_recent_low_and_high():
    assert _recent_low([5.0, 3.0, 4.0, 9.0], 3) == 3.0
    assert _recent_high([5.0, 3.0, 4.0, 9.0], 3) == 9.0


# ─── Contexto ──────────────────────────────────────────────────────

def test_build_context_keys_and_trend():
    closes = [float(i) for i in range(1, 261)]
    highs  = [c + 0.5 for c in closes]
    lows   = [c - 0.5 for c in closes]
    vols   = [100.0] * 260
    ctx = build_context(closes, highs, lows, vols)
    for key in ("closes", "highs", "lows", "volumes", "rsi", "macd_hist",
                "bb_lower", "bb_middle", "ma20", "ma50", "ma200",
                "trend", "atr", "vol_confirm"):
        assert key in ctx
    assert ctx["trend"] == "ALTA"
    assert ctx["atr"] is not None
    assert len(ctx["rsi"]) == len(closes)


# ─── Detectores ────────────────────────────────────────────────────

def _ctx(trend="ALTA", rsi=None, macd_hist=None, closes=None, lows=None,
         highs=None, bb_lower=None, bb_middle=None, ma20=None, ma50=100.0,
         vol_confirm=False):
    """Monta um contexto mínimo para testar detectores de forma determinística."""
    closes = closes if closes is not None else [100.0, 101.0]
    return {
        "closes": closes,
        "highs": highs if highs is not None else list(closes),
        "lows": lows if lows is not None else list(closes),
        "volumes": [100.0] * len(closes),
        "rsi": rsi if rsi is not None else [40.0, 42.0],
        "macd_hist": macd_hist if macd_hist is not None else [-1.0, -0.5],
        "bb_lower": bb_lower if bb_lower is not None else [90.0] * len(closes),
        "bb_middle": bb_middle if bb_middle is not None else [100.0] * len(closes),
        "ma20": ma20 if ma20 is not None else [99.0] * len(closes),
        "ma50": ma50,
        "ma200": 80.0,
        "trend": trend,
        "atr": 2.0,
        "vol_confirm": vol_confirm,
    }


def test_pullback_fires_in_uptrend_with_rsi_dip_and_turn():
    ctx = _ctx(trend="ALTA",
               rsi=[60.0, 45.0, 47.0],     # recuo p/ faixa 35-50 + virando pra cima
               closes=[100.0, 98.0, 99.0]) # repique
    out = detect_pullback(ctx)
    assert out is not None
    assert out["setup_type"] == "PULLBACK"
    assert out["trigger"]
    assert out["strength"] >= 1


def test_pullback_none_when_not_uptrend():
    ctx = _ctx(trend="LATERAL", rsi=[60.0, 45.0, 47.0], closes=[100.0, 98.0, 99.0])
    assert detect_pullback(ctx) is None


def test_pullback_none_without_turning_trigger():
    # recuo presente mas tudo caindo: RSI caindo, macd caindo, preço caindo
    ctx = _ctx(trend="ALTA",
               rsi=[60.0, 47.0, 45.0],
               macd_hist=[-0.5, -1.0],
               closes=[100.0, 99.0, 97.0])
    assert detect_pullback(ctx) is None


def test_reversal_fires_on_oversold_turn_and_reclaim():
    ctx = _ctx(trend="LATERAL",
               rsi=[25.0, 28.0],                    # sobrevenda + virando pra cima
               closes=[88.0, 95.0],                 # reconquistou a banda inferior
               bb_lower=[90.0, 90.0])               # tocou(<=90) ontem, hoje 95>90
    out = detect_reversal(ctx)
    assert out is not None
    assert out["setup_type"] == "REVERSAL"


def test_reversal_none_in_downtrend():
    ctx = _ctx(trend="BAIXA", rsi=[25.0, 28.0], closes=[88.0, 95.0],
               bb_lower=[90.0, 90.0])
    assert detect_reversal(ctx) is None


def test_reversal_none_when_not_reclaimed():
    # ainda abaixo da banda inferior hoje
    ctx = _ctx(trend="LATERAL", rsi=[25.0, 28.0], closes=[88.0, 89.0],
               bb_lower=[90.0, 90.0])
    assert detect_reversal(ctx) is None


def test_breakout_fires_on_new_high_with_volume():
    closes = [100.0] * 21 + [112.0]          # rompe a máxima dos 20 anteriores
    highs  = [110.0] * 21 + [112.0]          # resistência ~110
    ctx = _ctx(trend="LATERAL", closes=closes, highs=highs, ma50=100.0,
               vol_confirm=True)
    out = detect_breakout(ctx)
    assert out is not None
    assert out["setup_type"] == "BREAKOUT"


def test_breakout_none_without_volume():
    closes = [100.0] * 21 + [112.0]
    highs  = [110.0] * 21 + [112.0]
    ctx = _ctx(trend="LATERAL", closes=closes, highs=highs, ma50=100.0,
               vol_confirm=False)
    assert detect_breakout(ctx) is None


def test_breakout_none_below_ma50():
    closes = [100.0] * 21 + [112.0]
    highs  = [110.0] * 21 + [112.0]
    ctx = _ctx(trend="LATERAL", closes=closes, highs=highs, ma50=120.0,
               vol_confirm=True)
    assert detect_breakout(ctx) is None


# ─── Níveis de risco ───────────────────────────────────────────────

def test_levels_stop_clamped_by_atr_floor():
    # fundo recente muito perto (99.5) → stop deve respeitar piso 1×ATR (=2) → 98.0
    ctx = _ctx(closes=[100.0], highs=[100.0], lows=[99.5])
    ctx["lows"] = [99.5] * 10
    ctx["atr"] = 2.0
    lv = calc_levels("REVERSAL", ctx)
    assert lv["entry"] == 100.0
    assert lv["stop"] == 98.0           # 100 - max(0.5, 1*2)


def test_levels_rr_computed():
    ctx = _ctx(closes=[100.0], highs=[100.0], lows=[100.0])
    ctx["lows"] = [95.0] * 10           # stop estrutural 95 (dentro do clamp 2..6)
    ctx["atr"] = 2.0
    ctx["bb_middle"] = [110.0]
    ctx["ma50"] = 110.0
    lv = calc_levels("REVERSAL", ctx)   # alvo = min(110,110)=110, capado por 100+3*2=106
    assert lv["stop"] == 95.0
    assert lv["target"] == 106.0
    assert lv["rr"] == round((106.0 - 100.0) / (100.0 - 95.0), 2)  # 1.2


def test_levels_none_without_atr():
    ctx = _ctx(closes=[100.0])
    ctx["atr"] = None
    assert calc_levels("PULLBACK", ctx) is None


def test_levels_breakout_target_excludes_breakout_candle():
    # Resistência 105 nos 20 pregões anteriores; o candle de hoje crava 120 (gap).
    # A altura do measured move deve usar a resistência (105), não a máxima de hoje (120).
    closes = [100.0] * 21 + [120.0]
    highs  = [105.0] * 21 + [120.0]
    lows   = [98.0] * 22
    ctx = _ctx(trend="LATERAL", closes=closes, highs=highs, lows=lows,
               ma50=100.0, vol_confirm=True)
    ctx["atr"] = 50.0   # ATR alto p/ o teto não capar o alvo e expor a altura
    lv = calc_levels("BREAKOUT", ctx)
    # altura = 105 - 98 = 7 → alvo = 120 + 7 = 127 (não 120 + (120-98)=142)
    assert lv["target"] == 127.0


# ─── Nota e orquestração ───────────────────────────────────────────

def test_grade_a_for_strong_pullback():
    setup = {"setup_type": "PULLBACK", "strength": 3, "vol_confirm": True}
    levels = {"rr": 2.5}
    ctx = {"trend": "ALTA", "below_avgs": 0, "vol_rising": False}
    score, grade = grade_setup(setup, levels, ctx)
    # 30 (ALTA) + 24 (3 gatilhos) + 15 (vol) + 20 (rr forte) = 89
    assert score == 89
    assert grade == "A"


def test_grade_c_for_weak_setup():
    setup = {"setup_type": "REVERSAL", "strength": 1, "vol_confirm": False}
    levels = {"rr": 1.5}
    ctx = {"trend": "LATERAL", "below_avgs": 0, "vol_rising": False}
    score, grade = grade_setup(setup, levels, ctx)
    # 12 + 8 + 0 + 10 = 30
    assert score == 30
    assert grade == "C"


def test_analyze_ticker_no_setup_returns_base():
    closes = [10.0] * 260            # flat → nenhum setup
    highs  = [10.5] * 260
    lows   = [9.5] * 260
    vols   = [100.0] * 260
    out = analyze_ticker("FLAT3", closes, highs, lows, vols)
    assert out["ticker"] == "FLAT3"
    assert out["setup_type"] is None
    assert out["is_setup"] is False
    assert out["trend"] == "LATERAL"
    assert "updated_at" in out


def test_analyze_ticker_detects_setup_with_levels():
    # uptrend longo + rompimento com volume → algum setup qualifica
    base   = [100.0] * 220
    closes = base + [112.0]
    highs  = [110.0] * 220 + [112.0]
    lows   = [98.0] * 221
    vols   = [100.0] * 220 + [400.0]   # surto de volume
    out = analyze_ticker("BRK3", closes, highs, lows, vols)
    assert out["setup_type"] in ("PULLBACK", "BREAKOUT", "REVERSAL")
    assert out["is_setup"] is True
    assert out["entry"] == 112.0
    assert out["rr"] is not None and out["rr"] >= 1.5
    assert out["grade"] in ("A", "B", "C")


# ─── Piso de volatilidade ──────────────────────────────────────────

def test_vol_sufficient_floor():
    # ATR/preço abaixo do piso (0,5%) → insuficiente; acima → ok
    assert _vol_sufficient(0.02, 33.8) is False    # ~0.06%
    assert _vol_sufficient(0.5, 33.8) is True       # ~1.48%
    assert _vol_sufficient(None, 33.8) is False
    assert _vol_sufficient(1.0, 0.0) is False


def test_pick_best_setup_drops_low_volatility_setup():
    # Rompimento válido em forma, mas ATR ínfimo → reprovado como quase-setup com reject_reason explícito
    closes = [100.0] * 21 + [112.0]
    highs  = [110.0] * 21 + [112.0]
    ctx = _ctx(trend="LATERAL", closes=closes, highs=highs, ma50=100.0, vol_confirm=True)
    ctx["lows"] = [98.0] * 22
    ctx["atr"] = 0.01                                # 0.01/112 ≈ 0.009% << 0.5%
    cand = _pick_best_setup(ctx)
    assert cand is not None
    assert cand["is_setup"] is False
    assert cand["grade"] is None
    assert cand["reject_reason"] is not None
    assert "volatilidade" in cand["reject_reason"]
