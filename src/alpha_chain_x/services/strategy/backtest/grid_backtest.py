# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from __future__ import annotations

from alpha_chain_x.core.strategy.backtest.base_backtest import BaseBacktestStrategy
from alpha_chain_x.models.enums.exchange_enum import PositionSide
from alpha_chain_x.models.enums.order_enum import OrderSide
from alpha_chain_x.models.pydantic_models.internal.account_dto import UserApiKeyDTO
from alpha_chain_x.models.pydantic_models.internal.exchange.order import OrderUpdateData
from alpha_chain_x.models.pydantic_models.internal.strategy.backtest import BacktestParams
from alpha_chain_x.services.strategy.exector.grid.base_grid import BaseGrid
from alpha_chain_x.services.strategy.exector.grid.grid_hooks import (
    FuturesGridHooks,
    SpotGridHooks,
)
from alpha_chain_x.utils.order_utils import get_order_side


class BaseGridBacktest(BaseBacktestStrategy, BaseGrid):
    """
    网格回测通用基类。

    继承关系：
      - BaseBacktestStrategy：回测底座（Mock 服务、撮合、净值、on_bar 抽象）
      - BaseGrid：网格业务骨架（_state / _store / _order_mgr / 主循环）

    MRO：BaseBacktestStrategy 在前，保证 Mock 服务装配先于 BaseGrid 的
    GridOrderManager 构造；BaseTradingStrategy.__init__ 只执行一次。

    回测通用能力：
      - on_bar：驱动 _run_grid_logic
      - _is_order_match：默认按多空开平匹配（子类可覆盖）
      - _get_current_time：回测时钟 = current_timestamp
      - 禁用实盘异步刷新任务
    """

    def __init__(self, strategy_instance: BacktestParams, api_info: UserApiKeyDTO):
        super().__init__(strategy_instance, api_info)
        self._grid_refresh_task = None

    async def on_bar(self):
        if not self.status.is_active:
            return
        await self._run_grid_logic()

    def _get_current_time(self) -> int:
        return self.current_timestamp

    def _is_order_match(self, order: OrderUpdateData) -> bool:
        """通用撮合：BUY 价到即成交，SELL 价到即成交（多空开平通用）。"""
        price = order.order_price
        side = get_order_side(order.position_side, order.is_close)

        if side == OrderSide.BUY and self.current_price <= price:
            if order.position_side == PositionSide.LONG:
                self.logger.info(f"[开多] current_price: {self.current_price}, order_price: {price}")
            elif order.position_side == PositionSide.SHORT and order.is_close:
                self.logger.info(f"[平空] current_price: {self.current_price}, order_price: {price}")
            return True

        if side == OrderSide.SELL and self.current_price >= price:
            if order.position_side == PositionSide.SHORT and not order.is_close:
                self.logger.info(f"[开空匹配] 当前价{self.current_price} ≥ 挂单价{price}")
            elif order.position_side == PositionSide.LONG and order.is_close:
                self.logger.info(f"[平多匹配] 当前价{self.current_price} ≥ 挂单价{price}")
            return True

        return False


class FuturesGridStrategyBacktest(BaseGridBacktest):
    """
    合约网格回测。

    钩子实现全部委托 FuturesGridHooks（与实盘 FuturesGridStrategy 共享同一份逻辑），
    本类只做「回测底座 + 钩子转发」，不含业务代码。
    """

    def __init__(self, strategy_instance: BacktestParams, api_info: UserApiKeyDTO):
        super().__init__(strategy_instance, api_info)
        self._logic = FuturesGridHooks(self)

    # ---------- BaseGrid 钩子：一行委托 ----------

    def _can_place_order(self, side: PositionSide) -> bool:
        return self._logic.can_place_order(side)

    def _cal_close_quantity(self, order: OrderUpdateData):
        return self._logic.cal_close_quantity(order)

    def _calc_order_cap(self):
        return self._logic.calc_order_cap()

    async def _pre_grid_logic(self, indicators) -> bool:
        return await self._logic.pre_grid_logic(indicators)

    async def _handle_h4_trend(self, indicators, current_price) -> bool:
        return await self._logic.handle_h4_trend(indicators, current_price)

    def is_trend_allow_open(self, side: PositionSide) -> bool:
        return self._logic.is_trend_allow_open(side)


class SpotGridStrategyBacktest(BaseGridBacktest):
    """
    现货网格回测。

    钩子实现委托 SpotGridHooks（与实盘 SpotGridStrategy 共享同一份逻辑）。
    现货无止盈调整 / 劣仓巡检 / H4 趋势管控，对应钩子沿用 BaseGrid 默认实现
    （_pre_grid_logic 返回 False、_handle_h4_trend 返回 False、
    is_trend_allow_open 返回 True），不在此处覆盖。
    """

    def __init__(self, strategy_instance: BacktestParams, api_info: UserApiKeyDTO):
        super().__init__(strategy_instance, api_info)
        self._logic = SpotGridHooks(self)

    # ---------- BaseGrid 钩子：一行委托 ----------

    def _can_place_order(self, side: PositionSide) -> bool:
        return self._logic.can_place_order(side)

    def _cal_close_quantity(self, order: OrderUpdateData):
        return self._logic.cal_close_quantity(order)

    def _calc_order_cap(self):
        return self._logic.calc_order_cap()