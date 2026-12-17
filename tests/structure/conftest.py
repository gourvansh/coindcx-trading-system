"""Fixtures and helpers for structure tests. No network."""

from __future__ import annotations

from trading_bot.data.candles import Candle


def make_ohlc(
    rows: list[tuple[float, float, float, float]],
    *,
    pair: str = "BTCINR",
    timeframe: str = "15m",
    source: str = "native",
    start: int = 1_700_000_000,
    step: int = 900,
    volume: float = 100.0,
) -> list[Candle]:
    """rows: (open, high, low, close)."""
    out: list[Candle] = []
    for i, (o, h, l, c) in enumerate(rows):
        out.append(
            Candle(
                pair=pair,
                timeframe=timeframe,
                open_time=start + i * step,
                open=float(o),
                high=float(h),
                low=float(l),
                close=float(c),
                volume=float(volume),
                source=source,  # type: ignore[arg-type]
            )
        )
    return out


def uptrend_hh_hl() -> list[Candle]:
    """Hand-built uptrend with clear swing highs/lows (pivot N=2).

    Swing lows near indices 2, 7, 12 (rising) → HL
    Swing highs near indices 4, 9, 14 (rising) → HH
    """
    # Each row engineered so fractal pivots land where intended.
    rows = [
        # 0-1 lead-in
        (100, 101, 99, 100),
        (100, 102, 99.5, 101),
        # 2 swing low ~98
        (101, 101.5, 98, 99),
        (99, 100, 98.5, 99.5),
        # 4 swing high ~108
        (99.5, 108, 99, 107),
        (107, 107.5, 105, 106),
        (106, 106.5, 103, 104),
        # 7 swing low ~102 (HL vs 98)
        (104, 104.5, 102, 103),
        (103, 105, 102.5, 104),
        # 9 swing high ~115 (HH vs 108)
        (104, 115, 103.5, 114),
        (114, 114.5, 111, 112),
        (112, 113, 109, 110),
        # 12 swing low ~107 (HL)
        (110, 110.5, 107, 108),
        (108, 111, 107.5, 110),
        # 14 swing high ~122 (HH)
        (110, 122, 109.5, 121),
        (121, 121.5, 118, 119),
        (119, 120, 117, 118),
        # continuation closes above last high for BOS
        (118, 124, 117.5, 123),
        (123, 125, 122, 124),
        (124, 126, 123, 125),
    ]
    return make_ohlc(rows)


def downtrend_lh_ll() -> list[Candle]:
    """Hand-built downtrend with LH / LL pivots."""
    rows = [
        (120, 121, 119, 120),
        (120, 122, 119.5, 121),
        # 2 swing high ~128
        (121, 128, 120.5, 127),
        (127, 127.5, 125, 126),
        # 4 swing low ~112
        (126, 126.5, 112, 113),
        (113, 115, 112.5, 114),
        (114, 116, 113, 115),
        # 7 swing high ~122 (LH vs 128)
        (115, 122, 114.5, 121),
        (121, 121.5, 118, 119),
        # 9 swing low ~105 (LL)
        (119, 119.5, 105, 106),
        (106, 108, 105.5, 107),
        (107, 109, 106, 108),
        # 12 swing high ~116 (LH)
        (108, 116, 107.5, 115),
        (115, 115.5, 112, 113),
        # 14 swing low ~98 (LL)
        (113, 113.5, 98, 99),
        (99, 101, 98.5, 100),
        (100, 102, 99, 101),
        # close below last low for bearish BOS
        (101, 101.5, 95, 96),
        (96, 97, 94, 95),
        (95, 96, 93, 94),
    ]
    return make_ohlc(rows)


def ranging_series() -> list[Candle]:
    """Tight range for consolidation / equal highs-lows."""
    # Oscillate 100-105 with repeated touches
    base = []
    pattern = [
        (102, 105, 101.5, 104),
        (104, 104.5, 102, 103),
        (103, 103.5, 100, 101),  # low touch ~100
        (101, 102, 100.2, 101.5),
        (101.5, 105, 101, 104.5),  # high touch ~105
        (104.5, 104.8, 102.5, 103),
        (103, 103.2, 100, 100.5),  # low ~100
        (100.5, 101.5, 100.1, 101),
        (101, 105, 100.8, 104),  # high ~105
        (104, 104.2, 102, 103),
        (103, 103.5, 100, 101),
        (101, 102, 100.3, 101.2),
        (101.2, 105, 101, 104.2),
        (104.2, 104.5, 102.5, 103),
        (103, 103.2, 100, 100.8),
        (100.8, 101.5, 100.2, 101),
        (101, 104.8, 100.9, 104),
        (104, 104.5, 102, 103),
        (103, 103.5, 100.1, 101),
        (101, 102, 100, 101.5),
        (101.5, 105, 101, 104.5),
        (104.5, 104.8, 102, 103),
        (103, 103.2, 100, 101),
        (101, 102, 100.2, 101.5),
        (101.5, 104.9, 101, 104),
    ]
    for row in pattern:
        base.append(row)
    return make_ohlc(base)


def choch_from_uptrend() -> list[Candle]:
    """Uptrend HH/HL then close below last HL → bearish CHoCH."""
    rows = [
        (100, 101, 99, 100),
        (100, 102, 99.5, 101),
        (101, 101.5, 98, 99),       # SL 98
        (99, 100, 98.5, 99.5),
        (99.5, 108, 99, 107),       # SH 108
        (107, 107.5, 105, 106),
        (106, 106.5, 103, 104),
        (104, 104.5, 102, 103),     # SL 102 HL
        (103, 105, 102.5, 104),
        (104, 115, 103.5, 114),     # SH 115 HH
        (114, 114.5, 111, 112),
        (112, 113, 109, 110),
        (110, 110.5, 107, 108),     # SL 107 HL
        (108, 111, 107.5, 110),
        (110, 118, 109.5, 117),     # SH 118 HH
        (117, 117.5, 114, 115),
        (115, 116, 113, 114),
        # CHoCH: close below last swing low 107
        (114, 114.5, 104, 105),
        (105, 106, 103, 104),
        (104, 105, 102, 103),
    ]
    return make_ohlc(rows)


def wick_only_break_series() -> list[Candle]:
    """Wick above swing high but close back below - not close BOS."""
    rows = [
        (100, 101, 99, 100),
        (100, 102, 99.5, 101),
        (101, 101.5, 98, 99),
        (99, 100, 98.5, 99.5),
        (99.5, 108, 99, 107),       # SH 108
        (107, 107.5, 105, 106),
        (106, 106.5, 103, 104),
        (104, 104.5, 102, 103),     # SL 102
        (103, 105, 102.5, 104),
        (104, 107, 103.5, 106),
        (106, 107, 105, 106),
        (106, 107, 105, 106),
        # wick above 108, close below
        (106, 110, 105.5, 107),
        (107, 108, 106, 107),
        (107, 108, 106, 107),
    ]
    return make_ohlc(rows)


def fake_breakout_series() -> list[Candle]:
    """Consolidation then close break then reclaim = fake breakout."""
    # Build ~20 bar tight range then break and reclaim
    rows: list[tuple[float, float, float, float]] = []
    for i in range(22):
        # stay in 100-102
        if i % 4 == 0:
            rows.append((101.2, 102, 100.8, 101.6))
        elif i % 4 == 1:
            rows.append((101.6, 101.9, 100.9, 101.2))
        elif i % 4 == 2:
            rows.append((101.2, 101.4, 100, 100.4))
        else:
            rows.append((100.4, 101.0, 100.1, 100.8))
    # confirmed close break above
    rows.append((100.8, 104, 100.7, 103.5))
    # reclaim inside within 3 bars
    rows.append((103.5, 103.8, 101.0, 101.5))
    rows.append((101.5, 101.8, 100.5, 101.0))
    return make_ohlc(rows)


def breakout_retest_series() -> list[Candle]:
    """Consolidation, close breakout, then retest hold."""
    rows: list[tuple[float, float, float, float]] = []
    for i in range(22):
        if i % 4 == 0:
            rows.append((101.2, 102, 100.8, 101.6))
        elif i % 4 == 1:
            rows.append((101.6, 101.9, 100.9, 101.2))
        elif i % 4 == 2:
            rows.append((101.2, 101.4, 100, 100.4))
        else:
            rows.append((100.4, 101.0, 100.1, 100.8))
    # breakout close above ~102
    rows.append((100.8, 105, 100.7, 104))
    rows.append((104, 105, 103.5, 104))
    # retest near 102, hold above
    rows.append((104, 104.2, 102.0, 102.4))
    rows.append((102.4, 106, 102.1, 105))
    return make_ohlc(rows)
