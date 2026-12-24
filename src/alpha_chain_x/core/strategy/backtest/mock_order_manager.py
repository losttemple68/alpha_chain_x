# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from alpha_chain_x.core.strategy.base.trading_strategy import BaseTradingStrategy

from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.core.strategy.manager.order_manager import OrderManager
from alpha_chain_x.db.database.session import get_async_session
from alpha_chain_x.models.enums.exchange_enum import PositionSide, QuoteCoin, Symbol
from alpha_chain_x.models.enums.order_enum import OrderSide, OrderStatus, OrderType
from alpha_chain_x.models.pydantic_models.internal.exchange.order import OrderUpdateData
from alpha_chain_x.models.sql_models.backtest_trade import BacktestTrade
from alpha_chain_x.utils.order_utils import generate_unique_id, is_close_position


class MockOrderManager(OrderManager):
    """模拟（回测）专用订单管理器"""

    def __init__(self, task_id: str, strategy: "BaseTradingStrategy"):
        super().__init__(strategy)
        self.task_id: str = task_id

    async def _recover_strategy_state(self):
        self.logger.info("[MockOrderManager] 回测模式：跳过历史订单恢复")
        self.store.clear_all()

    async def _persist_order(self, order_data: OrderUpdateData):
        calc_profit = self._calc_internal_realized_pnl(order_data)
        self.logger.debug(f"[MockOrderManager] 回测模式：计算内部盈亏: {calc_profit}")
        order_data.realized_pnl = calc_profit

        async with get_async_session() as session:
            await self._save_order_and_trade_to_db(order_data, session)

        await self.strategy.profit_service.update_profit_change(order_data, calc_profit, session)

    async def _save_order_and_trade_to_db(self, order_data: OrderUpdateData, session):
        try:
            if order_data.order_status != OrderStatus.FILLED:
                return

            backtest_trade = BacktestTrade.from_order_data(
                strategy_id=self.strategy.strategy_id,
                user_id=self.strategy.user_id,
                task_id=self.task_id,
                data=order_data,
            )
            session.add(backtest_trade)
        except Exception as e:
            self.logger.exception(f"[MockOrderManager] 保存回测成交失败: {str(e)}")

    async def _persist_summary(self, session):
        pass

    async def create_backtest_order(
        self,
        symbol: Symbol,
        side: OrderSide,
        position_side: PositionSide,
        quantity: Decimal,
        price: Decimal,
        order_type: OrderType,
        client_order_id: str,
        order_status: OrderStatus,
    ) -> str:
        order_id = generate_unique_id()
        is_close = is_close_position(position_side, side)

        self.logger.debug(
            f"client_order_id:{client_order_id}, status:{order_status} "
            f"position_side:{position_side}, side:{side}, is_close:{is_close}"
        )
        order = OrderUpdateData(
            symbol=symbol,
            position_side=position_side,
            trade_time=self.strategy._get_current_time(),
            order_id=order_id,
            client_order_id=client_order_id,
            is_close=is_close,
            order_type=order_type,
            order_status=order_status,
            order_price=price,
            avg_fill_price=price,
            order_qty=quantity,
            executed_qty=quantity,
            fill_qty=DECIMAL_ZERO,
            trade_fee=DECIMAL_ZERO,
            fee_currency=QuoteCoin.USDT,
            realized_pnl=DECIMAL_ZERO,
        )

        await self.on_order_update(order)
        return order_id
