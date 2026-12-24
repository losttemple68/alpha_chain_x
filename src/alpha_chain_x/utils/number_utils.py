# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import decimal

import numpy as np
from decimal import ROUND_FLOOR, Decimal, InvalidOperation
from typing import Any, Optional, cast
from alpha_chain_x.core.constants import  DECIMAL_ZERO


def safe_float(value: Any, default: float = 0.0) -> float:
    """安全转换为浮点数"""
    if value is None:
        return default
    
    try:
        if isinstance(value, str):
            value = value.strip().replace(',', '')

        return float(value)
    except (ValueError, TypeError, AttributeError):
        return default
    

def is_equal_with_precision(self, p1: Decimal, p2: Decimal) -> bool:
    """带精度容错的数值相等判断"""
    return abs(p1 - p2) < Decimal("0.00001")


def safe_float_to_decimal(val: float | np.float64, default: Decimal = DECIMAL_ZERO) -> Decimal:
    """
    安全将TA-Lib输出浮点/numpy浮点转为Decimal，拦截 NaN / inf / 非法数值格式
    :param val: 普通float 或 np.float64
    :param default: 转换失败兜底值，默认DECIMAL_ZERO
    :return: 合法Decimal
    """
    # 过滤无效浮点
    if np.isnan(val) or np.isinf(val):
        return default
    try:
        # str替代repr，避免科学计数、nan字符串导致Decimal解析报错
        return Decimal(str(val))
    except InvalidOperation:
        return default
    

def cast_ts(ts_val: Optional[int]) -> int:
    """
    把可能为空的毫秒时间戳转为安全整数Ts
    :param ts_val: 原始时间戳，可能为None
    :return: 合法整数Ts；None时返回 0
    """
    return cast(int, ts_val) if ts_val is not None else 0


def cast_decimal(val, default: Decimal = DECIMAL_ZERO) -> Decimal:
    """
    安全转为 Decimal 类型，兼容 int/float/str/None 等脏数据
    :param val: 原始价格/成交量字段值（可能 None / int / float / str）
    :param default: 转换失败/空值时默认值
    :return: Decimal 类型值
    """
    if val is None:
        return default
    try:
        return Decimal(val)
    except (ValueError, TypeError, decimal.InvalidOperation):
        return default


def calc_adjust_quantity(raw_quantity: Decimal | float | str, quantity_precision: int) -> Decimal:
    """
    根据数量精度向下截断(FLOOR)，用于交易所下单数量对齐步长，不四舍五入
    :param raw_quantity: 原始数值，支持 float/str/Decimal；优先 str/Decimal，规避浮点误差
    :param quantity_precision: 小数位，BTCUSDT合约=3
    :return: 调整后Decimal
    """
    if not isinstance(raw_quantity, Decimal):
        raw_quantity = Decimal(str(raw_quantity))

    step = Decimal("10") ** (-quantity_precision)
    adjusted = (raw_quantity / step).to_integral_value(rounding=ROUND_FLOOR) * step
    return adjusted


def calc_adjust_price(raw_price: Decimal | float | str, price_precision: int) -> Decimal:
    """
    价格向下截断对齐精度
    :param raw_price: 原始价格
    :param price_precision: 价格小数位，BTCUSDT合约=2
    :return: 调整后Decimal
    """
    if not isinstance(raw_price, Decimal):
        raw_price = Decimal(str(raw_price))

    step = Decimal("10") ** (-price_precision)
    adjusted = (raw_price / step).to_integral_value(rounding=ROUND_FLOOR) * step
    return adjusted


def decimal_to_str(val: Decimal) -> str:
    return format(val, 'f')


def get_decimal_precision(val: Decimal) -> int:
    """从十进制步进值计算小数精度位数"""
    return -val.as_tuple().exponent