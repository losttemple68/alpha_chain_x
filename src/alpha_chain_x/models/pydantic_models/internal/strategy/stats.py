# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from pydantic import BaseModel

from alpha_chain_x.core.constants import DECIMAL_ZERO


class PositionStats(BaseModel):
    # ==================== 基础信息 ====================
    symbol: str = ""  # 交易对代码，例如 BTCUSDT
    margin_asset: str = "USDT"  # 保证金币种，默认 USDT

    # ==================== 持仓数量（张数） ====================
    long_qty: Decimal = DECIMAL_ZERO  # 多仓持仓数量（正数）
    short_qty: Decimal = DECIMAL_ZERO  # 空仓持仓数量（正数）
    net_qty: Decimal = DECIMAL_ZERO  # 净持仓数量 = long_qty - short_qty

    # ==================== 仓位名义价值（USDT） ====================
    long_notional: Decimal = DECIMAL_ZERO  # 多仓名义价值（仓位面额）
    short_notional: Decimal = DECIMAL_ZERO  # 空仓名义价值（仓位面额）
    total_notional: Decimal = DECIMAL_ZERO  # 总名义价值 = 多仓 + 空仓
    net_notional: Decimal = DECIMAL_ZERO  # 净名义价值 = 多仓 - 空仓

    # ==================== 未实现盈亏 ====================
    total_unrealized_profit: Decimal = DECIMAL_ZERO  # 总未实现盈亏（多仓 + 空仓）

    # ==================== 保证金占用 ====================
    total_initial_margin: Decimal = DECIMAL_ZERO  # 总开仓占用保证金
    total_maint_margin: Decimal = DECIMAL_ZERO  # 总维持保证金（爆仓临界保证金）

    # ==================== 风险与持仓状态 ====================
    is_hedged: bool = False  # 是否为对冲状态（同时持有多仓 + 空仓）
    has_position: bool = False  # 是否持有任何有效仓位
