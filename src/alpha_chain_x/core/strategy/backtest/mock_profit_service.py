# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal

from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.core.strategy.service.profit_service import ProfitService
from alpha_chain_x.models.enums.exchange_enum import PositionSide
from alpha_chain_x.models.pydantic_models.internal.exchange.order import OrderUpdateData
from alpha_chain_x.models.sql_models.strategy_profit_summary import StrategyProfitSummary


class MockProfitService(ProfitService):
    """回测专用 - 内存版盈亏服务"""

    def __init__(self, strategy):
        super().__init__(strategy)
        self._long_profit: StrategyProfitSummary | None = None
        self._short_profit: StrategyProfitSummary | None = None

    async def initialize(self):
        self._long_profit = StrategyProfitSummary(
            strategy_id=self.strategy.strategy_id,
            current_asset=self.strategy.initial_capital,
            user_id=self.strategy.user_id,
        )
        self._long_profit.init_value()

        self._short_profit = StrategyProfitSummary(
            strategy_id=self.strategy.strategy_id,
            current_asset=self.strategy.initial_capital,
            user_id=self.strategy.user_id,
        )
        self._short_profit.init_value()

        self.logger.info("mock profit-service --- init complete, in-memory summary ready ---")

    def get_long_short_profit(self) -> tuple[StrategyProfitSummary, StrategyProfitSummary]:
        if self._long_profit is None or self._short_profit is None:
            raise RuntimeError("MockProfitService 未初始化，请先调用 initialize()")
        return self._long_profit, self._short_profit

    async def update_profit_change(
        self,
        order_data: OrderUpdateData,
        calc_profit: Decimal,
        session=None,
    ):
        self.logger.debug(f"MockProfitService.update_profit_change 收到订单 {order_data.order_id}")
        if not order_data:
            self.logger.warning("MockProfitService.update_profit_change 收到空 order_data，跳过")
            return

        if order_data.executed_qty == DECIMAL_ZERO:
            self.logger.debug("订单无成交，跳过盈亏更新")
            return

        flow, profit = self.calculate_trade_flow_and_profit(order_data)
        trade_fee = order_data.trade_fee

        target = (
            self._long_profit
            if order_data.position_side == PositionSide.LONG
            else self._short_profit
        )
        if target is None:
            self.logger.warning("MockProfitService 尚未 initialize，跳过盈亏更新")
            return

        # 与基类保持一致：update_profit_stat(profit, calc_profit, trade_fee, turnover)
        turnover = order_data.executed_qty * order_data.avg_fill_price
        target.update_profit_stat(profit, calc_profit, trade_fee, turnover)

    def calculate_trade_flow_and_profit(self, order_data: OrderUpdateData):
        """
        返回：(flow 账户流水, profit 本次收益)
        - 收益 = 赚/亏的钱（不含手续费）
        - 流水 = 真正进/出钱包的钱（含手续费）
        """
        if not order_data.is_close:
            # 开仓：合约不开仓本金，流水仅扣开仓手续费；开仓无结算收益
            flow = -order_data.trade_fee
            profit = DECIMAL_ZERO
            return flow, profit

        # 平仓 / 部分平仓
        # realized_pnl：已扣【开仓手续费 + 持仓资金费】，不含本次平仓手续费
        profit = order_data.realized_pnl
        # 真实账户流水 = 已实现盈亏 - 平仓手续费
        flow = profit - order_data.trade_fee
        return flow, profit