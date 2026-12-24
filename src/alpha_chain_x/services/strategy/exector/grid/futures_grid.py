# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from alpha_chain_x.services.strategy.exector.grid.base_grid import BaseGrid
from alpha_chain_x.services.strategy.exector.grid.grid_hooks import FuturesGridHooks


class FuturesGridStrategy(BaseGrid):
    def __init__(self, strategy_instance, api_info):
        super().__init__(strategy_instance, api_info)
        self._logic = FuturesGridHooks(self)

    async def initialize(self):
        await super().initialize()
        self.order_manager.log_all_positions()

    def _can_place_order(self, side):
        return self._logic.can_place_order(side)

    def _cal_close_quantity(self, order):
        return self._logic.cal_close_quantity(order)

    def _calc_order_cap(self):
        return self._logic.calc_order_cap()

    async def _pre_grid_logic(self, indicators):
        return await self._logic.pre_grid_logic(indicators)

    async def _handle_h4_trend(self, indicators, current_price):
        return await self._logic.handle_h4_trend(indicators, current_price)

    def is_trend_allow_open(self, side):
        return self._logic.is_trend_allow_open(side)