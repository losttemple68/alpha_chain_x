# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import numpy as np
import talib
from typing import List
from decimal import Decimal
from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.models.pydantic_models.internal.exchange.market import Kline
from alpha_chain_x.utils.number_utils import safe_float_to_decimal


def _build_atr_np_array(klines: List[Kline], period: int) -> np.ndarray:
    highs: List[Decimal] = []
    lows: List[Decimal] = []
    closes: List[Decimal] = []
    for k in klines:
        h = k.high if k.high is not None else DECIMAL_ZERO
        l = k.low if k.low is not None else DECIMAL_ZERO
        c = k.close if k.close is not None else DECIMAL_ZERO
        highs.append(h)
        lows.append(l)
        closes.append(c)

    high_arr = np.array([float(v) for v in highs], dtype=np.float64)
    low_arr = np.array([float(v) for v in lows], dtype=np.float64)
    close_arr = np.array([float(v) for v in closes], dtype=np.float64)

    return talib.ATR(high_arr, low_arr, close_arr, timeperiod=period)


def calculate_atr(klines: List[Kline], period: int) -> Decimal:
    if len(klines) < period + 1:
        return DECIMAL_ZERO

    atr_np = _build_atr_np_array(klines, period)
    mask = ~np.isnan(atr_np)
    valid_atr_arr = atr_np[mask]
    if valid_atr_arr.size == 0:
        return DECIMAL_ZERO

    last_atr = valid_atr_arr[-1]
    # 使用公共方法
    return safe_float_to_decimal(last_atr)


def calculate_atr_series(klines: List[Kline], period: int) -> List[Decimal]:
    bar_cnt = len(klines)
    series = [DECIMAL_ZERO] * bar_cnt
    if bar_cnt <= period:
        return series

    atr_np = _build_atr_np_array(klines, period)
    for idx, val in enumerate(atr_np):
        # 使用公共方法
        series[idx] = safe_float_to_decimal(val)

    return series