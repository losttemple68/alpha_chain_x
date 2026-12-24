# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from __future__ import annotations
from decimal import Decimal
from typing import List

from alpha_chain_x.core.strategy.base.trading_strategy import BaseTradingStrategy
from alpha_chain_x.core.strategy.risk.monitor import RiskMonitor
from alpha_chain_x.models.enums.exchange_enum import PositionSide, QuoteCoin
from alpha_chain_x.models.pydantic_models.internal.exchange.order import PositionRisk


class MockRiskMonitor(RiskMonitor):
    def __init__(self, strategy: "BaseTradingStrategy"):
        super().__init__(strategy)
        self.total_balance = Decimal("1000")  # 回测初始资金（可配置）

    async def initialize(self):
        self._position_risk = []
        self.logger.info("[MockRiskMonitor] 回测模式：跳过风控轮询任务")

    def build_current_positions_from_orders(
        self,
        current_price: Decimal,
        update_time: int,
    ) -> None:
        """
        从订单构建持仓 + 计算所有保证金（持仓+挂单）+ 爆仓检查
        """
        try:
            strategy = self.strategy
            order_manager = strategy.order_manager
            leverage = strategy.leverage

            # 1. 动态计算保证金率（根据杠杆）
            initial_rate = Decimal("1") / Decimal(leverage)
            maint_rate = initial_rate / Decimal("2")

            # 2. 汇总已成交持仓（多/空）
            long_qty, short_qty = Decimal(0), Decimal(0)
            long_entry, short_entry = Decimal(0), Decimal(0)

            for order_id in order_manager.get_active_order_ids():
                order = order_manager.get_order(order_id)
                if not order or order.executed_qty <= 0:
                    continue

                qty = order.executed_qty
                if order.position_side == PositionSide.LONG:
                    long_qty += qty
                    long_entry = order.avg_fill_price
                else:
                    short_qty += qty
                    short_entry = order.avg_fill_price

            # 3. 构建 PositionRisk（已成交持仓）
            positions: List[PositionRisk] = []
            position_margin = Decimal(0)
            total_maint_margin = Decimal(0)
            total_upnl = Decimal(0)

            # 多仓
            if long_qty > 0:
                notional = long_qty * current_price
                upnl = (current_price - long_entry) * long_qty
                im = notional * initial_rate
                mm = notional * maint_rate

                positions.append(
                    PositionRisk(
                        symbol=strategy.symbol,
                        position_side=PositionSide.LONG,
                        position_amt=long_qty,
                        entry_price=long_entry,
                        mark_price=current_price,
                        unrealized_profit=upnl,
                        notional=notional,
                        initial_margin=im,
                        maint_margin=mm,
                        margin_asset=QuoteCoin.USDT,
                        liquidation_price=Decimal(0),
                        update_time=update_time,
                    )
                )
                position_margin += im
                total_maint_margin += mm
                total_upnl += upnl

            # 空仓
            if short_qty > 0:
                notional = short_qty * current_price
                upnl = (short_entry - current_price) * short_qty
                im = notional * initial_rate
                mm = notional * maint_rate

                positions.append(
                    PositionRisk(
                        symbol=strategy.symbol,
                        position_side=PositionSide.SHORT,
                        position_amt=short_qty,
                        entry_price=short_entry,
                        mark_price=current_price,
                        unrealized_profit=upnl,
                        notional=notional,
                        initial_margin=im,
                        maint_margin=mm,
                        margin_asset=QuoteCoin.USDT,
                        liquidation_price=Decimal(0),
                        update_time=update_time,
                    )
                )
                position_margin += im
                total_maint_margin += mm
                total_upnl += upnl

            # 4. 计算：未成交挂单 预占保证金（币安规则）
            order_pre_occupy = self._calculate_open_order_pre_occupy_margin(leverage)

            # 5. 计算账户真实可用资金
            available_balance = self.total_balance - position_margin - order_pre_occupy

            # 6. 爆仓判断（有效保证金 < 维持保证金）
            equity = self.total_balance + total_upnl  # 账户权益 = 本金 + 持仓盈亏
            is_liquidated = equity < total_maint_margin

            # 7. 保存数据到策略/风控
            self.strategy.available_balance = available_balance
            # self.strategy.position_margin = position_margin
            # self.strategy.order_pre_occupy = order_pre_occupy
            # self.strategy.is_liquidated = is_liquidated

            # 8. 更新持仓
            # self.logger.debug(f"回测执行: 持仓信息: {positions}")
            self.on_position_risk_update(positions)
        except Exception as e:
            self.logger.exception(f"回测执行异常: {str(e)}")

    def _calculate_open_order_pre_occupy_margin(self, leverage: int) -> Decimal:
        """
        私有：计算所有未成交挂单的预占保证金
        规则：挂单名义价值 / 杠杆
        """
        pre_occupy = Decimal("0")
        strategy = self.strategy

        for order_id in strategy.order_manager.get_pending_order_ids():
            order = strategy.order_manager.get_order(order_id)
            if not order:
                continue

            order_notional = order.order_qty * order.order_price
            pre_occupy += order_notional / Decimal(leverage)

        return pre_occupy
