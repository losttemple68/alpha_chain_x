# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import numpy as np
import talib
from typing import List
from decimal import Decimal
from alpha_chain_x.models.pydantic_models.internal.exchange.market import Kline
from alpha_chain_x.models.pydantic_models.internal.exchange.indicator import ADXResult


def adx_series(klines: List[Kline], period: int) -> List[ADXResult]:
    """
    批量向量化计算整条K线序列ADX/PLUS_DI/MINUS_DI
    返回与输入klines等长的ADXResult数组，无效位置填充默认空ADXResult
    """
    total = len(klines)
    result = [ADXResult()] * total

    # 提取数组
    high_arr = np.array([float(k.high) for k in klines], dtype=np.float64)
    low_arr = np.array([float(k.low) for k in klines], dtype=np.float64)
    close_arr = np.array([float(k.close) for k in klines], dtype=np.float64)

    # TA-Lib向量化计算
    adx_np = talib.ADX(high_arr, low_arr, close_arr, timeperiod=period)
    plus_di_np = talib.PLUS_DI(high_arr, low_arr, close_arr, timeperiod=period)
    minus_di_np = talib.MINUS_DI(high_arr, low_arr, close_arr, timeperiod=period)

    # 遍历填充有效值
    for idx in range(total):
        adx_val = adx_np[idx]
        plus_di_val = plus_di_np[idx]
        minus_di_val = minus_di_np[idx]

        if not (np.isnan(adx_val) or np.isnan(plus_di_val) or np.isnan(minus_di_val)):
            result[idx] = ADXResult(
                adx=Decimal(f"{adx_val:.12f}"),
                plus_di=Decimal(f"{plus_di_val:.12f}"),
                minus_di=Decimal(f"{minus_di_val:.12f}")
            )
        # 无效位置保持默认 ADXResult()

    return result


def calculate_adx_di(klines: List[Kline], period: int) -> ADXResult:
    required = period * 2 + 1
    if len(klines) < required:
        return ADXResult()

    high_arr = np.array([float(k.high) for k in klines], dtype=np.float64)
    low_arr = np.array([float(k.low) for k in klines], dtype=np.float64)
    close_arr = np.array([float(k.close) for k in klines], dtype=np.float64)

    adx_np = talib.ADX(high_arr, low_arr, close_arr, timeperiod=period)
    plus_di_np = talib.PLUS_DI(high_arr, low_arr, close_arr, timeperiod=period)
    minus_di_np = talib.MINUS_DI(high_arr, low_arr, close_arr, timeperiod=period)

    valid_mask = ~np.isnan(adx_np) & ~np.isnan(plus_di_np) & ~np.isnan(minus_di_np)
    valid_idx = np.where(valid_mask)[0]
    if len(valid_idx) == 0:
        return ADXResult()

    last_idx = valid_idx[-1]
    return ADXResult(
        adx=Decimal(f"{adx_np[last_idx]:.12f}"),
        plus_di=Decimal(f"{plus_di_np[last_idx]:.12f}"),
        minus_di=Decimal(f"{minus_di_np[last_idx]:.12f}")
    )