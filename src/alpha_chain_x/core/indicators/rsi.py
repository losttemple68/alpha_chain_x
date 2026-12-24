# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import talib
import numpy as np
from typing import List
from decimal import Decimal
from alpha_chain_x.models.pydantic_models.internal.exchange.market import Kline


def rsi_series(
    klines: List[Kline],
    period: int
) -> List[Decimal]:
    """
    标准 RSI 全序列（Welles Wilder 原版，TA-Lib）
    返回和输入klines等长的RSI序列，不足计算长度位置填充 ZERO_DEC(Decimal('0'))
    """
    total = len(klines)
    ZERO_DEC = Decimal('0')
    result = [ZERO_DEC] * total

    # RSI 最少需要 period + 1 根K线
    if total < period + 1:
        return result

    # 提取收盘价数组
    close_arr = np.array([float(k.close) for k in klines], dtype=np.float64)
    rsi_result = talib.RSI(close_arr, timeperiod=period)

    # 回填有效值，nan 保持为 0
    for idx in range(total):
        val = rsi_result[idx]
        if not np.isnan(val):
            result[idx] = Decimal(str(val))

    return result


def calculate_rsi(
    klines: List[Kline],
    period: int
) -> Decimal:
    """
    标准 RSI 相对强弱指标（Welles Wilder 原版，与交易软件完全一致）
    基于 TA-Lib 实现，算法同源
    """
    # RSI 最少需要 period + 1 根K线
    if len(klines) < period + 1:
        return Decimal('0')

    # 提取收盘价数组，转为numpy浮点数组（TA-Lib要求）
    close_arr = np.array([float(k.close) for k in klines], dtype=np.float64)

    # TA-Lib RSI 默认就是 Wilder 算法，和原版公式完全一致
    rsi_result = talib.RSI(close_arr, timeperiod=period)

    # 取最后一根有效值，TA-Lib前序位置为nan
    last_val = rsi_result[-1]
    if np.isnan(last_val):
        return Decimal('0')

    return Decimal(str(last_val))